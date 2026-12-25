"""Recording in, checked week of emails out."""

from __future__ import annotations

import contextvars
import json
import logging
import queue
import secrets
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

from . import bible, email_html, speech
from .config import Settings, UserError
from .llm import Gateway, Meter
from .thread import fit_thread
from .transcript import Transcript, quoted_passages

log = logging.getLogger("btd.kit")
KINDS = {"talk": "a talk or panel at an event", "podcast": "a podcast or show", "sermon": "a sermon or church message",
         "class": "a class or workshop", "video": "a video for an online audience"}
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
SOCIAL = {"facebook": "Facebook", "instagram": "Instagram", "linkedin": "LinkedIn"}


def _obj(**props) -> dict:
    return {
        "type": "object",
        "properties": props,
        "required": list(props),
        "additionalProperties": False,
    }


def _list(item: dict) -> dict:
    return {"type": "array", "items": item}


TEXT = {"type": "string"}
FIXES = _obj(fixes=_list(_obj(find=TEXT, replace=TEXT)))
BRIEF = _obj(
    title=TEXT,
    main_idea=TEXT,
    points=_list(TEXT),
    stories=_list(TEXT),
    scripture=_list(TEXT),
    quotes=_list(_obj(text=TEXT, why=TEXT)),
    week=_list(_obj(day={"type": "string", "enum": DAYS}, angle=TEXT, action=TEXT)),
)
EMAIL = _obj(
    subject=TEXT,
    preheader=TEXT,
    headline=TEXT,
    blocks=_list(
        _obj(
            type={"type": "string", "enum": ["paragraph", "quote", "scripture", "action"]},
            text=TEXT,
            reference={"type": "string", "description": "Scripture blocks only. Otherwise empty."},
        )
    ),
)
POSTS = _obj(facebook=TEXT, instagram=TEXT, linkedin=TEXT, thread=_list(TEXT))
PROBLEMS = _obj(
    problems=_list(
        _obj(
            kind={"type": "string", "enum": ["unsupported", "misquote", "distorted", "cliche"]},
            excerpt=TEXT,
            why=TEXT,
        )
    )
)


@dataclass
class Request:
    source: Path
    pilot: bool = False
    language: str | None = None
    sender: str = ""
    colour: str = "#1f4e79"
    glossary: list[str] = field(default_factory=list)
    samples: str = ""
    kind: str = ""


def _strings(value) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)


def code_problems(draft: dict, transcript: Transcript, cited: set[str]) -> list[dict]:
    """Checks that need no judgement, so no model is asked."""
    out = []
    for block in draft.get("blocks", []):
        said = block["text"].strip()
        if block["type"] == "quote" and transcript.find(said) is None:
            out.append({"kind": "misquote", "excerpt": said, "why": "These exact words are not in the recording."})
        if block["type"] == "scripture" and said and transcript.find(said) is None:
            out.append({"kind": "misquote", "excerpt": said, "why": "This verse was not read aloud with this wording."})
    for text in _strings(draft):
        for passage in quoted_passages(text):
            if transcript.find(passage) is None:
                out.append({"kind": "misquote", "excerpt": passage, "why": "Quoted words that are not in the recording."})
        for ref in bible.find_references(text):
            if not ref["real"]:
                out.append({"kind": "unsupported", "excerpt": ref["reference"], "why": "This Bible reference does not exist."})
            elif ref["chapter_key"] not in cited:
                out.append({"kind": "unsupported", "excerpt": ref["reference"], "why": "The speaker did not cite this reference."})
    unique = {(p["excerpt"], p["why"]): p for p in out}
    return list(unique.values())


def moments(draft: dict, transcript: Transcript) -> list[list[float]]:
    """Where in the recording this email quotes from, so the page can point at it."""
    said = [b["text"] for b in draft.get("blocks", []) if b["type"] in ("quote", "scripture") and b["text"].strip()]
    said += [p for t in _strings(draft) for p in quoted_passages(t)]
    found = {transcript.when(s) for s in said} - {None}
    return [[round(a, 1), round(b, 1)] for a, b in sorted(found)]


def remove_bad_quotes(draft: dict, transcript: Transcript) -> int:
    """Last resort: a quote that is still wrong after a rewrite never reaches the reader."""
    kept, removed = [], 0
    for block in draft.get("blocks", []):
        wrong = bool(block["text"].strip()) and transcript.find(block["text"]) is None
        if block["type"] == "quote" and (wrong or not block["text"].strip()):
            removed += 1
            continue
        if block["type"] == "scripture" and wrong:
            removed += 1
            continue
        if block["type"] == "scripture" and not block["text"].strip():
            continue  # A bare reference on its own line says nothing. It belongs in a sentence.
        kept.append(block)
    if "blocks" in draft:
        draft["blocks"] = kept
    return removed


KEEP_SECONDS = 36 * 3600


class KitMaker:
    def __init__(self, settings: Settings, gateway: Gateway, speech_call: Callable, local=None):
        self.s, self.llm, self.speech_call, self.local = settings, gateway, speech_call, local
        # Plans stay in memory past a day, because a visitor's free GPU time takes a day to come back.
        self._plans: dict[str, dict] = {}
        self._plans_lock = threading.Lock()

    # --- steps -------------------------------------------------------------

    def fix_names(self, transcript: Transcript, glossary: list[str], meter: Meter) -> list[dict]:
        if not glossary:
            return []
        prompt = f"{self.s.prompt('correct')}\n\n<glossary>\n" + "\n".join(glossary)
        prompt += f"\n</glossary>\n\n<transcript>\n{transcript.text}\n</transcript>"
        try:
            got = self.llm.json(
                self.s.checker, [{"role": "user", "content": prompt}], "fixes", FIXES, meter
            )
        except UserError:
            log.warning("name correction skipped")
            return []
        return transcript.correct(got["fixes"], glossary)

    def context(self, transcript: Transcript, samples: str, kind: str = "") -> list[dict]:
        """The part every writing call shares, marked for caching so it is billed in full once."""
        parts = [f"<transcript>\n{transcript.text}\n</transcript>"]
        if kind in KINDS:
            parts.insert(0, f"This is {KINDS[kind]}.")
        if samples.strip():
            parts.append(f"<writing_samples>\n{samples.strip()[:20000]}\n</writing_samples>")
        return [
            {"role": "system", "content": self.s.prompt("system")},
            {
                "role": "user",
                "content": "\n\n".join(parts),
                "cache_control": {"type": "ephemeral"},
            },
        ]

    def make_brief(self, context: list[dict], transcript: Transcript, meter: Meter) -> dict:
        ask = [*context, {"role": "user", "content": self.s.prompt("brief")}]
        brief = self.llm.json(self.s.writer, ask, "brief", BRIEF, meter)
        quotes = []
        for quote in brief["quotes"]:
            when = transcript.when(quote["text"])
            if when:
                quotes.append({**quote, "start": round(when[0], 1), "end": round(when[1], 1)})
        brief["quotes"] = quotes
        by_day = {d["day"]: d for d in brief["week"]}
        brief["week"] = [by_day[d] for d in DAYS if d in by_day]
        if len(brief["week"]) < len(DAYS):
            raise UserError("We couldn't find enough in this recording for a full week.")
        return brief

    def write(
        self, task: str, name: str, schema: dict, context: list[dict], brief: dict,
        transcript: Transcript, meter: Meter,
    ) -> tuple[dict, list[dict], int]:
        """Write, check, rewrite once if needed. Returns draft, open problems, quotes removed."""
        plan = {k: brief[k] for k in ("title", "main_idea", "points", "stories", "scripture")}
        plan["quotes"] = [q["text"] for q in brief["quotes"]]
        ask = [
            *context,
            {"role": "user", "content": f"<brief>\n{json.dumps(plan, ensure_ascii=False)}\n</brief>\n\n{task}"},
        ]
        cited = {r["chapter_key"] for r in bible.find_references("\n".join(brief["scripture"])) if r["real"]}
        draft = self.llm.json(self.s.writer, ask, name, schema, meter)
        problems = code_problems(draft, transcript, cited) + self.judge(draft, transcript, meter)
        if problems:
            listed = json.dumps(problems, ensure_ascii=False)
            again = [
                *ask,
                {"role": "assistant", "content": json.dumps(draft, ensure_ascii=False)},
                {"role": "user", "content": f"{self.s.prompt('revise')}\n\n<problems>\n{listed}\n</problems>"},
            ]
            try:
                draft = self.llm.json(self.s.writer, again, name, schema, meter)
                problems = self.judge(draft, transcript, meter)
            except UserError:
                log.warning("rewrite failed for %s; keeping the first draft with its warnings", name)
                problems = [p for p in problems if p["why"]]
        removed = remove_bad_quotes(draft, transcript)
        hard = code_problems(draft, transcript, cited)
        # Style notes are for the rewrite. Only matters of truth are worth a person's time.
        soft = [p for p in problems if p["kind"] != "cliche"]
        shown = {p["excerpt"]: p for p in [*soft, *hard] if self._still_there(p["excerpt"], draft)}
        return draft, list(shown.values()), removed

    @staticmethod
    def _still_there(excerpt: str, draft: dict) -> bool:
        return bool(excerpt.strip()) and any(excerpt.strip() in t for t in _strings(draft))

    def judge(self, draft: dict, transcript: Transcript, meter: Meter) -> list[dict]:
        if not self.llm.checks_claims:
            return []
        content = (
            f"<transcript>\n{transcript.text}\n</transcript>\n\n{self.s.prompt('check')}\n\n"
            f"<draft>\n{json.dumps(draft, ensure_ascii=False)}\n</draft>"
        )
        try:
            got = self.llm.json(
                self.s.checker, [{"role": "user", "content": content}], "problems", PROBLEMS, meter
            )
        except UserError:
            return [{"kind": "unchecked", "excerpt": draft.get("headline", ""),
                     "why": "The second check didn't run, so read this one closely."}]
        return got["problems"]

    # --- pieces ------------------------------------------------------------

    def email_task(self, brief: dict, day: str | None) -> str:
        if day is None:
            return self.s.prompt("recap")
        plan = next(d for d in brief["week"] if d["day"] == day)
        others = "\n".join(f"- {d['day']}: {d['angle']}" for d in brief["week"] if d["day"] != day)
        text = self.s.prompt("day")
        for key, value in {"day": day, "angle": plan["angle"], "action": plan["action"], "others": others}.items():
            text = text.replace("{" + key + "}", value)
        return text

    def email(self, day: str | None, req: Request, context, brief, transcript, meter) -> dict:
        draft, problems, removed = self.write(
            self.email_task(brief, day), "email", EMAIL, context, brief, transcript, meter
        )
        refs = {r["reference"] for t in _strings(draft) for r in bible.find_references(t)}
        refs |= {b["reference"] for b in draft["blocks"] if b["type"] == "scripture" and b["reference"]}
        return {
            "id": (day or "Recap").lower(),
            "kind": "email",
            "label": day or "Recap",
            "moments": moments(draft, transcript),
            "email": draft,
            "html": email_html.render(draft, req.sender, req.colour),
            "plain": email_html.plain(draft),
            "problems": problems,
            "removed_quotes": removed,
            "references": sorted(refs),
        }

    def social(self, context, brief, transcript, meter) -> dict:
        draft, problems, _ = self.write(
            self.s.prompt("social"), "posts", POSTS, context, brief, transcript, meter
        )
        posts = [{"name": SOCIAL[k], "text": draft[k]} for k in SOCIAL]
        parts = fit_thread(draft["thread"])
        posts.append({"name": "Thread for X", "text": "\n\n".join(parts), "parts": parts})
        refs = {r["reference"] for t in _strings(draft) for r in bible.find_references(t)}
        return {"id": "social", "kind": "social", "label": "Social posts", "posts": posts,
                "problems": problems, "references": sorted(refs)}

    # --- the whole job -----------------------------------------------------

    def _remember(self, **plan) -> str:
        ticket = secrets.token_urlsafe(24)
        with self._plans_lock:
            old = time.time() - KEEP_SECONDS
            self._plans = {k: p for k, p in self._plans.items() if p["at"] > old}
            while len(self._plans) >= 100:
                self._plans.pop(next(iter(self._plans)))
            self._plans[ticket] = {**plan, "at": time.time(), "left": 21}
        return ticket

    def again(self, ticket: str, ids: list[str]) -> Iterator[dict]:
        """Write some pieces of an earlier week again, from the same plan."""
        with self._plans_lock:
            plan = self._plans.get(ticket)
            if not plan or plan["at"] < time.time() - KEEP_SECONDS:
                raise UserError("The server no longer has this week. Add the recording again to write more of it.")
            ids = [i for i in dict.fromkeys(ids) if i in plan["allowed"]]
            if not ids or plan["left"] < len(ids):
                raise UserError("You've used all the rewrites for this week. You can still edit by hand.")
            plan["left"] -= len(ids)

        def work(emit: Callable, stop: threading.Event) -> None:
            failed = self._write_all(ids, plan, Meter(), emit, stop)
            with self._plans_lock:
                plan["left"] += failed  # Only finished rewrites count.
            emit({"type": "done"})

        return self._stream(work)

    def run(self, req: Request) -> Iterator[dict]:
        return self._stream(lambda emit, stop: self._work(req, emit, stop))

    def _stream(self, job: Callable) -> Iterator[dict]:
        """Yields progress events. Work happens in a thread so progress can stream."""
        events: queue.Queue = queue.Queue()
        stop = threading.Event()

        def work() -> None:
            try:
                job(events.put, stop)
            except UserError as exc:
                events.put({"type": "error", "message": str(exc)})
            except Exception as exc:
                log.error("kit failed: %s", type(exc).__name__, exc_info=True)
                events.put({"type": "error", "message": "Something went wrong on our side. Please try again."})
            finally:
                events.put(None)

        # Hugging Face finds out whose GPU allowance to use from the request context, so keep it.
        threading.Thread(target=contextvars.copy_context().run, args=(work,), daemon=True).start()
        try:
            while (event := events.get()) is not None:
                yield event
        finally:
            stop.set()

    def _work(self, req: Request, emit: Callable[[dict], None], stop: threading.Event) -> None:
        meter = Meter()
        minutes = self.s.pilot_minutes if req.pilot else self.s.public_minutes

        emit({"type": "step", "step": "listen", "done": 0, "total": 1})
        levels: list[int] = []
        transcript, seconds, models = speech.transcribe(
            req.source, self.s, self.speech_call, req.language, req.glossary, minutes * 60, meter,
            lambda done, total: emit({"type": "step", "step": "listen", "done": done, "total": total}),
            local=self.local if self.s.engine == "gpu" or not req.pilot else None,
            levels=levels,
        )
        if stop.is_set():
            return
        fixes = self.fix_names(transcript, req.glossary, meter)
        emit({"type": "transcript", "paragraphs": transcript.paragraphs(), "seconds": round(seconds),
              "fixes": fixes, "models": models, "levels": levels})
        if stop.is_set():
            return

        emit({"type": "step", "step": "plan", "done": 0, "total": 1})
        context = self.context(transcript, req.samples, req.kind)
        brief = self.make_brief(context, transcript, meter)
        ids = ["recap", *(d.lower() for d in DAYS), "social"] if req.pilot else ["recap", "monday"]
        plan = {"req": req, "context": context, "brief": brief, "transcript": transcript, "allowed": ids}
        emit({"type": "brief", "brief": brief, "ticket": self._remember(**plan)})
        failed = self._write_all(ids, plan, meter, emit, stop)
        if stop.is_set():
            return
        log.info("kit done pilot=%s seconds=%d cost=%.3f complete=%s failed=%d",
                 req.pilot, seconds, meter.dollars, meter.known, failed)
        done = {"type": "done", "failed": failed, "pilot": req.pilot, "claims_checked": self.llm.checks_claims}
        if req.pilot:
            done["cost"] = round(meter.dollars, 3)
            done["cost_complete"] = meter.known
        emit(done)

    def _write_all(self, ids: list[str], plan: dict, meter: Meter, emit: Callable, stop: threading.Event) -> int:
        context, brief, transcript = plan["context"], plan["brief"], plan["transcript"]

        def write(name: str) -> dict:
            if name == "social":
                return self.social(context, brief, transcript, meter)
            day = None if name == "recap" else name.title()
            return self.email(day, plan["req"], context, brief, transcript, meter)

        failed = 0
        with ThreadPoolExecutor(len(ids)) as pool:
            running = {pool.submit(contextvars.copy_context().run, write, name): name for name in ids}
            for future in as_completed(running):
                if stop.is_set():
                    pool.shutdown(wait=False, cancel_futures=True)
                    break
                try:
                    emit({"type": "piece", "piece": future.result()})
                except Exception as exc:
                    failed += 1
                    if not isinstance(exc, UserError):
                        log.error("piece failed: %s", type(exc).__name__, exc_info=True)
                    message = str(exc) if isinstance(exc, UserError) else "This one didn't finish."
                    emit({"type": "piece_failed", "id": running[future], "message": message})
        return failed
