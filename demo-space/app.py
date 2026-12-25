"""BTD Transcribe: the Space's web server."""

from __future__ import annotations

import json
import logging
import os
import shutil
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Literal

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")

import gradio as gr
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from gradio.data_classes import FileData
from gradio.utils import get_upload_folder
from pydantic import BaseModel, Field

from pipeline import email_html
from pipeline.config import Settings, UserError
from pipeline.kit import KitMaker, Request
from pipeline.limits import Limits
from pipeline.llm import Gateway
from pipeline.speech import OpenRouterSpeech

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)

HERE = Path(__file__).resolve().parent
settings = Settings()
limits = Limits(settings)

local_speech = None
if settings.engine == "gpu" or settings.public_speech == "zerogpu":
    from pipeline.speech_gpu import transcribe as local_speech

if settings.engine == "gpu":
    from pipeline.batch import LocalWriter
    from pipeline.writer_gpu import generate

    writer = LocalWriter(generate)
else:
    writer = Gateway(settings.gateway_key)
maker = KitMaker(settings, writer, OpenRouterSpeech(settings.openrouter_key), local_speech)
app = gr.Server(title="BTD Transcribe")


def visitor(request: gr.Request | None) -> str:
    if request is None:
        return "unknown"
    # The first entry can be forged, so this only shares the demo fairly between honest
    # visitors. The overall daily cap is what protects the budget.
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def uploaded(file: dict) -> Path:
    root = Path(get_upload_folder()).resolve()
    path = Path(str((file or {}).get("path") or "")).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise UserError("We couldn't find your upload. Please choose the file again.")
    return path


@app.api(name="make_kit", concurrency_limit=3)
def make_kit(file: FileData, options: dict, request: gr.Request) -> Iterator[str]:
    # Events go out as JSON text on purpose. Gradio's browser client streams differences and
    # patches objects in place, so with dicts a later email overwrites an earlier one.
    path = None
    try:
        path = uploaded(file)
        code = str(options.get("code") or "").strip()[:200]
        pilot = limits.is_pilot(code)
        if settings.showcase and not pilot:
            raise UserError("Making a week needs an access code for now. You can still explore the examples.")
        limits.take(pilot, code if pilot else visitor(request))
        words = [w.strip()[:80] for w in str(options.get("glossary") or "").splitlines()]
        events = maker.run(
            Request(
                source=path,
                pilot=pilot,
                language=str(options.get("language") or "").strip()[:5] or None,
                sender=str(options.get("sender") or "").strip()[:80],
                colour=str(options.get("colour") or ""),
                glossary=[w for w in words if w][:300],
                samples=str(options.get("samples") or "")[:20000],
                kind=str(options.get("kind") or ""),
            )
        )
        for event in events:
            yield json.dumps(event, ensure_ascii=False)
    except UserError as exc:
        yield json.dumps({"type": "error", "message": str(exc)})
    finally:
        # Recordings are never kept: Gradio gives each upload its own folder.
        if path and path.parent != Path(get_upload_folder()).resolve():
            shutil.rmtree(path.parent, ignore_errors=True)


@app.api(name="write_again", concurrency_limit=3)
def write_again(ticket: str, ids: list, request: gr.Request) -> Iterator[str]:
    """A separate request on purpose: Hugging Face's GPU pass lasts about two minutes, and this gets a new one."""
    try:
        for event in maker.again(str(ticket)[:100], [str(i)[:20] for i in ids[:10]]):
            yield json.dumps(event, ensure_ascii=False)
    except UserError as exc:
        yield json.dumps({"type": "error", "message": str(exc)})


class Block(BaseModel):
    type: Literal["paragraph", "quote", "scripture", "action"]
    text: str = Field(max_length=5000)
    reference: str = Field("", max_length=100)


class Email(BaseModel):
    subject: str = Field(max_length=300)
    preheader: str = Field(max_length=500)
    headline: str = Field(max_length=300)
    blocks: list[Block] = Field(max_length=60)


class Edit(BaseModel):
    email: Email
    sender: str = Field("", max_length=80)
    colour: str = Field("", max_length=7)


@app.post("/render")
def render(edit: Edit) -> dict:
    """Rebuild an email after someone edits it. No AI, so no cost."""
    email = edit.email.model_dump()
    return {"html": email_html.render(email, edit.sender, edit.colour), "plain": email_html.plain(email)}


@app.get("/config.json")
def public_config() -> dict:
    return {
        "public_minutes": settings.public_minutes,
        "pilot_minutes": settings.pilot_minutes,
        "ready": bool(writer.key and (settings.openrouter_key or local_speech)),
        "contact": settings.contact_url,
        "showcase": settings.showcase,
    }


@app.get("/")
def home() -> FileResponse:
    return FileResponse(HERE / "static" / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

def sweep(folder: Path, max_age: float = 3 * 3600) -> int:
    """Delete uploads that were never turned into a week, such as when someone closes the page."""
    removed = 0
    for path in folder.glob("*/*") if folder.is_dir() else []:
        try:
            if path.is_file() and time.time() - path.stat().st_mtime > max_age:
                path.unlink()
                removed += 1
        except OSError:
            continue
    return removed


def sweep_forever() -> None:
    while True:
        sweep(Path(get_upload_folder()))
        time.sleep(1800)


if __name__ == "__main__":
    threading.Thread(target=sweep_forever, daemon=True).start()
    app.launch(show_error=False, ssr_mode=False, max_file_size="1gb", footer_links=[], run_history=False)
