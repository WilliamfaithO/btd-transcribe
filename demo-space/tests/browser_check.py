"""Drives the real page in Edge against fake AI services. Run: python tests/browser_check.py <screenshot folder>"""

import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
os.environ.update(AI_GATEWAY_API_KEY="x", OPENROUTER_API_KEY="x", ACCESS_CODES="grace-test-code", DATA_DIR=tempfile.mkdtemp())

import imageio_ffmpeg
from fakes import FakeGateway, email, fake_speech
from playwright.sync_api import sync_playwright

import app as site
from pipeline.config import UserError

shots = Path(sys.argv[1])
shots.mkdir(parents=True, exist_ok=True)
seen = {}


def writer(messages):
    time.sleep(0.4)
    task = messages[-1]["content"]
    if "Write the Thursday email" in task and not seen.get("thursday"):
        seen["thursday"] = True
        raise UserError("Your free GPU time for today is used up.")
    if "Write the Friday email" in task and not seen.get("friday"):
        seen["friday"] = True
        raise UserError("busy")
    if "Write the Tuesday email" in task or "<problems>" in task:
        return email(blocks=[{"type": "paragraph", "text": "He said \u201cthis was never said at all\u201d.", "reference": ""}])
    day = re.search(r"Write the (\w+) (?:recap )?email", task).group(1).title()
    return email(headline=f"Headline for {day}")


def speech(path, *rest):
    seen["bytes"] = path.stat().st_size
    time.sleep(0.5)
    return fake_speech(path, *rest)


real_run = site.maker.run


def run(req):
    seen["upload"] = (req.source.suffix, req.source.stat().st_size, req.source.read_bytes()[:4])
    yield from real_run(req)


site.maker.run = run
site.maker.llm, site.maker.speech_call = FakeGateway(email=writer), speech
threading.Thread(target=lambda: site.app.launch(server_port=7871, prevent_thread_lock=True, ssr_mode=False, quiet=True), daemon=True).start()
time.sleep(6)

work = Path(tempfile.mkdtemp())


def media(name, seconds):
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-f", "lavfi", "-i", f"testsrc=s=640x360:d={seconds}", "-f", "lavfi", "-i", f"sine=300:d={seconds}",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(work / name)], check=True, capture_output=True)
    return str(work / name)


clip, long_clip = media("service.mp4", 40), media("long.mp4", 660)
junk = work / "notes.mp3"
junk.write_text("not audio at all")
results = []


def check(name, ok):
    results.append(ok)
    print("PASS" if ok else "FAIL", name, flush=True)


with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge")
    page = browser.new_context(viewport={"width": 1280, "height": 900}).new_page()
    page.set_default_timeout(8000)
    errors, uploads = [], []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: uploads.append(r.post_data_buffer) if "/upload" in r.url else None)
    outside = []
    page.on("request", lambda r: outside.append(r.url) if r.url.startswith("http") and "localhost:7871" not in r.url else None)
    page.goto("http://localhost:7871/")
    page.wait_for_function("document.querySelector('#limits').textContent.length > 5")
    page.screenshot(path=shots / "1-home.png", full_page=True)

    page.wait_for_selector("iframe")
    check("opens on a finished example", page.locator(".pane.lit").count() == 6 and page.locator(".wave i.on").count() > 0)
    page.click("[data-example=church]")
    page.wait_for_function("document.querySelector('#title').textContent.includes('Harbour')")
    page.click("[data-id=thursday]")
    page.wait_for_timeout(1200)
    page.screenshot(path=shots / "2-example.png", full_page=True)
    page.click("[data-tab=quotes]")
    page.screenshot(path=shots / "3-quotes.png", full_page=True)
    check("the form stays in view beside the example", page.is_visible("#form"))

    page.set_input_files("#file", long_clip)
    page.click("#go")
    page.wait_for_selector("#error:not([hidden])", timeout=30000)
    check("long clip refused before upload", "up to 10 minutes" in page.inner_text("#error") and not uploads)

    page.set_input_files("#file", str(junk))
    page.click("#go")
    page.wait_for_selector("#form:not([hidden])", timeout=30000)
    page.wait_for_function("document.querySelector('#error').textContent.length > 5")
    check("unreadable file explained", "couldn’t read" in page.inner_text("#error").replace("'", "’"))

    page.click("#voice summary")
    page.fill("#sender", "Grace Chapel")
    page.fill("#code", "wrong")
    page.set_input_files("#file", clip)
    page.click("#go")
    page.wait_for_function("document.querySelector('#error').textContent.includes('access code')", timeout=30000)
    check("wrong access code explained", page.is_visible("#form"))

    page.fill("#code", "grace-test-code")
    page.fill("#glossary", "Okonkwo")
    page.click("#go")
    page.wait_for_selector(".pane.working", timeout=30000)
    page.wait_for_timeout(500)
    page.screenshot(path=shots / "4-writing.png", full_page=True)
    page.wait_for_function("document.querySelector('#status').textContent.includes('not finished')", timeout=60000)
    page.wait_for_selector("#finish")
    check("used-up time is explained and not retried", "GPU time" in page.inner_text("#error") and "failed" in page.get_attribute("[data-id=thursday]", "class"))
    later = page.context.new_page()
    later.goto(page.url)
    for tab, name in ((later, "after coming back"), (page, "on the same page")):
        tab.click("#finish")
        tab.wait_for_function("document.querySelector('#status').textContent.includes('week is ready')", timeout=20000)
        check(f"an unfinished week can be finished {name}", tab.is_hidden("#finish") and "lit" in tab.get_attribute("[data-id=thursday]", "class"))
    later.close()
    check("a failed day is written again by itself", seen.get("friday") and "finish" not in page.inner_text("#window"))
    check("all six days lit", page.locator(".pane.lit").count() == 6)
    # The browser client uploads the prepared file, which must be far smaller than the video.
    suffix, size, magic = seen["upload"]
    check(f"only small audio is uploaded ({size} of {Path(clip).stat().st_size} bytes)", suffix == ".ogg" and magic == b"OggS" and size < 250_000)

    def each_day():
        got = {}
        for day in ("recap", "monday", "wednesday", "thursday", "friday"):
            page.click(f"[data-id={day}]")
            page.wait_for_timeout(250)
            got[day] = page.frame_locator("iframe").locator("body").inner_text()
        return all(f"Headline for {d.title()}" in text for d, text in got.items())

    check("every day shows its own email", each_day())
    page.click("[data-id=monday]")
    page.click("text=Write this one again")
    page.wait_for_function("document.querySelector('#status').textContent.includes('new version')")
    check("one email can be rewritten", "Headline for Monday" in page.frame_locator("iframe").locator("body").inner_text())
    page.click("[data-id=tuesday]")
    check("problem is shown", "this was never said at all" in page.inner_text(".check"))
    page.screenshot(path=shots / "5-problem.png", full_page=True)
    page.click(".side >> text=Edit")
    page.fill(".edit textarea", "A fixed <b>paragraph</b>.")
    page.click("text=Save changes")
    page.wait_for_selector("iframe")
    page.wait_for_timeout(300)
    body = page.frame_locator("iframe").locator("body").inner_text()
    check("edit is saved, escaped, and clears the problem", "A fixed <b>paragraph</b>." in body and page.locator(".check").count() == 0)
    page.click(".side .buttons button >> nth=0")
    check("approved mail becomes a voice sample", "A fixed" in page.input_value("#samples"))
    page.click("[data-tab=social]")
    check("each thread post copies alone", page.locator(".thread li").count() == 2 and page.locator(".thread li button").count() == 2 and "3 of 280" in page.inner_text(".thread"))
    page.click("[data-tab=quotes]")
    page.click("text=Make image >> nth=0")
    for shape in ("1350", "1080", "1920"):
        page.select_option("#shape", shape)
        page.wait_for_function(f"document.querySelector('#canvas').height === {shape}")
        page.wait_for_timeout(150)
        with page.expect_download() as saved:
            page.click("#saveCard")
        image = Path(saved.value.path()).read_bytes()
        (shots / f"card-{shape}.png").write_bytes(image)
        size = (int.from_bytes(image[16:20], "big"), int.from_bytes(image[20:24], "big"))
        check(f"quote image downloads at {size}", image[:4] == b"\x89PNG" and size == (1080, int(shape)) and saved.value.suggested_filename.endswith(".png"))
    page.click("#closeCard")
    page.click("[data-tab=transcript]")
    page.click(".time >> nth=0")
    page.wait_for_timeout(400)
    check("transcript plays from the recording", page.evaluate("!document.querySelector('#player').paused"))
    page.reload()
    page.wait_for_selector("iframe")
    check("week survives a reload", page.locator(".pane.lit").count() == 6 and "approved" in page.get_attribute("[data-id=tuesday]", "class"))
    check("every day is still right after a reload", each_day())

    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(500)
    page.screenshot(path=shots / "6-phone.png", full_page=True)
    check("email preview is not cut off after resizing", page.evaluate("(f => f.clientHeight >= f.contentDocument.body.scrollHeight)(document.querySelector('iframe'))"))
    check("no sideways scroll on a phone", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
    check(f"no browser errors {errors[:3]}", not errors)
    check(f"nothing loaded from other sites {sorted(set(outside))[:3]}", not outside)
    browser.close()

from gradio.utils import get_upload_folder

left = [f for f in Path(get_upload_folder()).rglob("*.ogg") if time.time() - f.stat().st_mtime < 300]
check("recording deleted from the server", not left)
sys.stdout.flush()
os._exit(0 if all(results) else 1)
