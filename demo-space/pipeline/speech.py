"""Speech to text: Cohere first, MAI as backup."""

from __future__ import annotations

import logging
import tempfile
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import httpx

from . import audio
from .batch import gpu_problem
from .config import Settings, UserError
from .llm import RETRY, Meter
from .transcript import Transcript, align

log = logging.getLogger("btd.speech")
URL = "https://openrouter.ai/api/v1/audio/transcriptions"
COHERE_LANGUAGES = {"ar", "de", "el", "en", "es", "fr", "it", "ja", "ko", "nl", "pl", "pt", "vi", "zh"}


class SpeechFailed(Exception):
    pass


class OpenRouterSpeech:
    def __init__(self, key: str, client: httpx.Client | None = None, pause: float = 2.0):
        self.key, self.pause = key, pause
        self.client = client or httpx.Client(timeout=httpx.Timeout(300, connect=15))

    def __call__(
        self, path: Path, model: str, language: str | None, glossary: list[str], meter: Meter
    ) -> dict:
        data: dict = {
            "model": model,
            "response_format": "verbose_json",
            "timestamp_granularities[]": ["word"],
        }
        if language:
            data["language"] = language
        if glossary and "mai-transcribe" in model:  # Cohere has no vocabulary option.
            data["keyterms[]"] = glossary[:1000]
        for attempt in range(2):
            try:
                response = self.client.post(
                    URL,
                    data=data,
                    files={"file": (path.name, path.read_bytes(), "audio/mpeg")},
                    headers={"Authorization": f"Bearer {self.key}"},
                )
            except httpx.TransportError as exc:
                if attempt:
                    raise SpeechFailed(type(exc).__name__) from exc
                time.sleep(self.pause)
                continue
            if response.status_code in RETRY and not attempt:
                time.sleep(self.pause)
                continue
            if response.status_code >= 400:
                raise SpeechFailed(f"HTTP {response.status_code}")
            try:
                payload = response.json()
                text = payload["text"]
            except (ValueError, KeyError, TypeError) as exc:
                raise SpeechFailed("unusable response") from exc
            cost = (payload.get("usage") or {}).get("cost")
            meter.add(float(cost) if isinstance(cost, (int, float)) else None)
            return {"text": text or "", "words": payload.get("words") or []}
        raise SpeechFailed("no response")


def transcribe(
    source: Path,
    settings: Settings,
    call: Callable,
    language: str | None,
    glossary: list[str],
    max_seconds: float,
    meter: Meter,
    progress: Callable[[int, int], None] = lambda done, total: None,
    local: Callable[[str, str | None, float], dict] | None = None,
    levels: list[int] | None = None,
) -> tuple[Transcript, float, list[str]]:
    """Returns the transcript, its length, and the models that were used."""
    order = [settings.speech, settings.speech_backup]
    if language and language not in COHERE_LANGUAGES:
        order = [m for m in order if "cohere/" not in m] or order

    used: set[str] = set()
    lock = threading.Lock()

    with tempfile.TemporaryDirectory(prefix="btd-") as tmp:
        folder = Path(tmp)
        small, seconds = audio.prepare(source, folder, max_seconds)
        if levels is not None:
            levels.extend(audio.levels(small))

        if local and (not language or language in COHERE_LANGUAGES):
            progress(0, 1)
            try:
                result = local(str(small), language, seconds)
            except Exception as exc:
                raise gpu_problem(exc) from exc
            words = align(result["text"], result["words"], 0.0, seconds)
            used.add("cohere-transcribe-2 (shared GPU)")
            progress(1, 1)
        else:
            parts = audio.split(small, seconds, folder)
            progress(0, len(parts))

            def one(index: int) -> tuple[int, list]:
                path, offset = parts[index]
                length = (parts[index + 1][1] if index + 1 < len(parts) else seconds) - offset
                for model in order:
                    try:
                        got = call(path, model, language, glossary, meter)
                    except SpeechFailed as exc:
                        log.warning("speech model %s failed: %s", model, exc)
                        continue
                    with lock:
                        used.add(model)
                    return index, align(got["text"], got["words"], offset, length)
                raise UserError("Transcription isn't available right now. Try again in a few minutes.")

            done: dict[int, list] = {}
            with ThreadPoolExecutor(4) as pool:
                jobs = [pool.submit(one, i) for i in range(len(parts))]
                try:
                    for job in as_completed(jobs):
                        index, found = job.result()
                        done[index] = found
                        progress(len(done), len(parts))
                except BaseException:
                    pool.shutdown(wait=False, cancel_futures=True)
                    raise
            words = [w for i in sorted(done) for w in done[i]]

    if len(words) < 40:
        raise UserError("We couldn't hear enough speech in this recording to write from.")
    return Transcript(words), seconds, sorted(used)
