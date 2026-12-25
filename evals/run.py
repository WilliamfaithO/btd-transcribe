"""Compare speech models and writing models on your own recordings.

    python evals/run.py speech     transcripts side by side, for checking names by hand
    python evals/run.py writers    blind test: the same emails by three models, names hidden

Uses real, paid services. Results go to evals/results/.
"""

from __future__ import annotations

import argparse
import dataclasses
import difflib
import html
import json
import random
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "demo-space"))

from pipeline import email_html, speech
from pipeline.config import Settings, UserError
from pipeline.kit import KitMaker, Request
from pipeline.llm import Gateway, Meter
from pipeline.speech import OpenRouterSpeech

SPEECH = ["cohere/transcribe-2", "microsoft/mai-transcribe-2.5", "openai/whisper-large-v3"]
WRITERS = ["anthropic/claude-opus-5.6", "openai/gpt-6.3-astra", "google/gemini-4-carbon"]
MEDIA = {".mp3", ".m4a", ".wav", ".ogg", ".flac", ".mp4", ".mov", ".mkv", ".webm"}
OUT = HERE / "results"
STYLE = """<!doctype html><meta charset=utf-8><style>body{font:16px/1.5 system-ui;margin:24px;color:#17233b}
.row{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:20px}iframe{width:100%;height:760px;border:1px solid #ccc}
del{background:#ffd9d6}ins{background:#d3f0d8;text-decoration:none}button{font:inherit;padding:8px 14px}label{margin-right:16px}</style>"""


def recordings() -> list[Path]:
    found = sorted(p for p in (HERE / "recordings").iterdir() if p.suffix.lower() in MEDIA)
    if not found:
        sys.exit("Add recordings to evals/recordings first.")
    return found


def beside(recording: Path, kind: str) -> str:
    path = recording.with_name(f"{recording.stem}.{kind}.txt")
    return path.read_text(encoding="utf-8") if path.exists() else ""


def terms(recording: Path) -> list[str]:
    return [t.strip() for t in beside(recording, "glossary").splitlines() if t.strip()]


def listen(settings: Settings, recording: Path, glossary: list[str]):
    meter = Meter()
    started = time.perf_counter()
    call = OpenRouterSpeech(settings.openrouter_key)
    transcript, seconds, used = speech.transcribe(recording, settings, call, "en", glossary, 4 * 3600, meter)
    return transcript, {"seconds": round(seconds), "took": round(time.perf_counter() - started), "cost": round(meter.dollars, 4), "used": used}


def differences(a: str, b: str) -> str:
    left, right, out = a.split(), b.split(), []
    for op, i, j, k, m in difflib.SequenceMatcher(None, left, right, autojunk=False).get_opcodes():
        if op == "equal":
            out.append(html.escape(" ".join(left[i:j])))
            continue
        if j > i:
            out.append(f"<del>{html.escape(' '.join(left[i:j]))}</del>")
        if m > k:
            out.append(f"<ins>{html.escape(' '.join(right[k:m]))}</ins>")
    return " ".join(out)


def compare_speech(settings: Settings) -> None:
    page = [STYLE, "<h1>Speech models</h1><p>Each model is compared with the first. Red is the first model's wording, green is the other's. Check names and scripture against the recording.</p>"]
    for recording in recordings():
        glossary, base = terms(recording), None
        page.append(f"<h2>{html.escape(recording.name)}</h2>")
        for model in SPEECH:
            # The same model as its own backup, so a failure can't silently swap models.
            only = dataclasses.replace(settings, speech=model, speech_backup=model)
            try:
                transcript, facts = listen(only, recording, glossary)
            except UserError as exc:
                page.append(f"<h3>{model}</h3><p>Failed: {html.escape(str(exc))}</p>")
                continue
            spelled = {t: transcript.text.count(t) for t in glossary}
            page.append(f"<h3>{model}</h3><p>{html.escape(json.dumps({**facts, 'glossary terms found': spelled}, ensure_ascii=False))}</p>")
            body = html.escape(transcript.text) if base is None else differences(base, transcript.text)
            page.append(f"<details><summary>Transcript</summary><p>{body}</p></details>")
            base = base or transcript.text
            print(recording.name, model, facts, flush=True)
    save("speech.html", "".join(page))


def compare_writers(settings: Settings) -> None:
    page = [STYLE, "<h1>Which would you send?</h1><p>The same recording, written by three models. Names are hidden and the order changes each time. Choose, then save your answers before opening key.json.</p>"]
    key, costs = {}, {}
    for n, recording in enumerate(recordings()):
        glossary, samples = terms(recording), beside(recording, "samples")
        transcript, facts = listen(settings, recording, glossary)
        KitMaker(settings, Gateway(settings.gateway_key), None).fix_names(transcript, glossary, Meter())
        written = {}
        for model in WRITERS:
            maker = KitMaker(dataclasses.replace(settings, writer=model), Gateway(settings.gateway_key), None)
            meter, started = Meter(), time.perf_counter()
            req = Request(source=recording, sender="", samples=samples)
            try:
                context = maker.context(transcript, samples)
                brief = maker.make_brief(context, transcript, meter)
                written[model] = [maker.email(day, req, context, brief, transcript, meter) for day in (None, "Wednesday")]
            except UserError as exc:
                print(recording.name, model, "failed:", exc, flush=True)
                continue
            flags = sum(len(p["problems"]) + p["removed_quotes"] for p in written[model])
            costs[f"{recording.name} | {model}"] = {"cost": round(meter.dollars, 3), "took": round(time.perf_counter() - started), "problems left": flags}
            print(recording.name, model, costs[f"{recording.name} | {model}"], flush=True)
        for i, label in enumerate(["Sunday recap", "Wednesday"]):
            order = random.sample(list(written), len(written))
            question = f"{n + 1}{'ab'[i]}"
            key[question] = {"recording": recording.name, **{letter: m for letter, m in zip("ABC", order, strict=False)}}
            page.append(f"<h2>{question}. {html.escape(recording.stem)}: {label}</h2><div class=row>")
            for letter, model in zip("ABC", order, strict=False):
                draft = written[model][i]["email"]
                source = html.escape(email_html.render(draft, "", "#444444"), quote=True)
                page.append(f"<div><h3>{letter}: {html.escape(draft['subject'])}</h3><iframe sandbox srcdoc=\"{source}\"></iframe></div>")
            page.append("</div><p>" + "".join(f"<label><input type=radio name=q{question} value={x}> {x}</label>" for x in [*"ABC"[: len(order)], "None"]) + "</p>")
        costs[f"{recording.name} | speech"] = facts
    page.append("""<button onclick="const a={};document.querySelectorAll('input:checked').forEach(i=>a[i.name.slice(1)]=i.value);
const l=document.createElement('a');l.href=URL.createObjectURL(new Blob([JSON.stringify(a,null,1)]));l.download='answers.json';l.click()">Save my answers</button>""")
    save("blind-test.html", "".join(page))
    save("key.json", json.dumps({"key": key, "facts": costs}, indent=1, ensure_ascii=False))


def save(name: str, text: str) -> None:
    OUT.mkdir(exist_ok=True)
    (OUT / name).write_text(text, encoding="utf-8")
    print("Saved", OUT / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("test", choices=["speech", "writers"])
    choice = parser.parse_args().test
    current = Settings(data_dir=Path(tempfile.gettempdir()))
    if not current.openrouter_key or (choice == "writers" and not current.gateway_key):
        sys.exit("Set OPENROUTER_API_KEY and AI_GATEWAY_API_KEY first. See .env.example.")
    (compare_speech if choice == "speech" else compare_writers)(current)
