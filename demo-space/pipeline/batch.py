"""Runs a local model with the same interface as llm.Gateway, joining one kit's requests into batches."""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable

from .config import UserError
from .llm import Meter

log = logging.getLogger("btd.batch")


def gpu_problem(exc: Exception) -> UserError:
    """Hugging Face reports quota trouble as ordinary errors, so read the message."""
    text = str(exc).lower()
    if "quota" in text or "duration" in text:
        return UserError(
            "Your free GPU time for today is used up. If you're not signed in to Hugging Face, sign in for more. Otherwise, come back tomorrow."
        )
    log.error("gpu call failed: %s: %s", type(exc).__name__, str(exc)[:200])
    return UserError("The free GPU didn't finish the job. Please try again.")


def find_object(text: str) -> dict:
    """Open models often wrap JSON in a code fence or a sentence."""
    found, _ = json.JSONDecoder(strict=False).raw_decode(text[text.index("{"):])
    return found


def fits(value, schema: dict) -> bool:
    kind = schema.get("type")
    if kind == "object":
        return isinstance(value, dict) and all(k in value and fits(value[k], s) for k, s in schema["properties"].items())
    if kind == "array":
        return isinstance(value, list) and all(fits(v, schema["items"]) for v in value)
    return isinstance(value, str) and value in schema.get("enum", [value])


class LocalWriter:
    key = "local"
    checks_claims = False

    def __init__(self, generate: Callable[[list[list[dict]], int], list[str]], gather: float = 0.8):
        self.generate, self.gather = generate, gather
        self._waiting: dict[int, list[dict]] = {}
        self._lock = threading.Lock()

    def json(self, model: str, messages: list[dict], name: str, schema: dict, meter: Meter, max_tokens: int = 2400) -> dict:
        chat = self._merge(messages)
        chat[-1]["content"] += "\n\nReply with one JSON object only, matching this schema:\n" + json.dumps(schema)
        for attempt in range(2):
            text = self._ask(id(meter), chat, max_tokens)
            try:
                result = find_object(text)
                if fits(result, schema):
                    meter.add(0.0)
                    return result
            except ValueError:
                pass
            log.warning("%s: attempt %d was not usable", name, attempt + 1)
        raise UserError("The free writer didn't finish this one.")

    @staticmethod
    def _merge(messages: list[dict]) -> list[dict]:
        """Open models expect strict turns, so join neighbours with the same role."""
        out: list[dict] = []
        for m in messages:
            if out and out[-1]["role"] == m["role"]:
                out[-1]["content"] += "\n\n" + m["content"]
            else:
                out.append({"role": m["role"], "content": m["content"]})
        return out

    def _ask(self, kit: int, chat: list[dict], max_tokens: int) -> str:
        job: dict = {"chat": chat, "ready": threading.Event()}
        with self._lock:
            line = self._waiting.setdefault(kit, [])
            line.append(job)
            first = len(line) == 1
        if first:
            # Requests from the same kit arrive together. One GPU visit for all is far cheaper.
            time.sleep(self.gather)
            with self._lock:
                jobs = self._waiting.pop(kit)
            try:
                for j, text in zip(jobs, self.generate([j["chat"] for j in jobs], max_tokens), strict=True):
                    j["text"] = text
            except Exception as exc:
                for j in jobs:
                    j["error"] = gpu_problem(exc)
            finally:
                for j in jobs:
                    j["ready"].set()
        job["ready"].wait()
        if "error" in job:
            raise job["error"]
        return job["text"]
