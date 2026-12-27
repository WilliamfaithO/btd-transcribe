"""Makes and uses an access code in a real browser, with fake AI services: python tests/codes_check.py <screenshot folder>"""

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
PASSWORD = "owner password for tests"
os.environ.update(AI_GATEWAY_API_KEY="x", OPENROUTER_API_KEY="x", ACCESS_CODES="grace-test-code", OWNER_CODE=PASSWORD,
                  PILOT_MAX_MINUTES="60", SHOWCASE="true", CONTACT_URL="https://example.com/form", DATA_DIR=tempfile.mkdtemp())

import httpx
import imageio_ffmpeg
from fakes import FakeGateway, fake_speech
from playwright.sync_api import sync_playwright

import app as site

out, results, base = Path(sys.argv[1]), [], "http://localhost:7873"
out.mkdir(parents=True, exist_ok=True)
site.maker.llm, site.maker.speech_call = FakeGateway(), fake_speech
threading.Thread(target=lambda: site.app.launch(server_port=7873, prevent_thread_lock=True, ssr_mode=False, quiet=True), daemon=True).start()
clip = Path(tempfile.mkdtemp()) / "talk.wav"
subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-f", "lavfi", "-i", "sine=300:d=20", str(clip)], check=True, capture_output=True)
for _ in range(40):
    try:
        httpx.get(base + "/config.json").raise_for_status()
        break
    except httpx.HTTPError:
        time.sleep(0.5)


def check(name, ok):
    results.append(bool(ok))
    print("PASS" if ok else "FAIL", name, flush=True)


with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge")
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    owner = context.new_page()
    errors = []
    for tab in (owner, customer := context.new_page()):
        tab.set_default_timeout(8000)
        tab.on("pageerror", lambda e: errors.append(str(e)))
        tab.on("dialog", lambda d: d.accept())

    owner.goto(base + "/access-codes")
    owner.fill("#password", "not the password")
    owner.click("text=Open")
    owner.wait_for_selector("#error:not([hidden])")
    check("a wrong owner password is refused", "isn't right" in owner.inner_text("#error") and owner.is_hidden("#desk"))
    owner.fill("#password", PASSWORD)
    owner.click("text=Open")
    owner.wait_for_selector("#desk:not([hidden])")
    check("an empty list says what to do", owner.is_visible("#none"))
    owner.fill("#name", "Grace <b>Chapel</b>")
    owner.click("text=Make access code")
    owner.wait_for_selector("#made:not([hidden])")
    message = owner.input_value("#message")
    code = re.search(r"btd(-[a-z2-9]{5}){4}", message).group()
    check("the message has everything a customer needs", "1 recording of up to 60 minutes." in message and base in message)
    check("the list shows the name as typed", "Grace <b>Chapel</b>" in owner.inner_text("#list") and code not in owner.inner_text("#list"))
    owner.screenshot(path=out / "11-owner.png", full_page=True)

    customer.goto(base)
    customer.click("#voice summary")
    customer.fill("#code", code)
    customer.wait_for_function("document.querySelector('#limits').textContent.includes('1 recording left')")
    customer.set_input_files("#file", str(clip))
    check("a customer sees what is left", customer.is_enabled("#go"))
    customer.screenshot(path=out / "12-customer.png", full_page=True)
    customer.click("#go")
    customer.wait_for_function("document.querySelector('#status').textContent.includes('week is ready')", timeout=40000)
    customer.wait_for_function("document.querySelector('#limits').textContent.includes('no recordings left')")
    check("a finished week uses the recording, and the button stops", customer.is_disabled("#go") and customer.locator(".pane.lit").count() == 6)
    customer.reload()
    customer.wait_for_function("document.querySelector('#limits').textContent.includes('no recordings left')")

    owner.click("text=Add 5 recordings")
    owner.wait_for_function("document.querySelector('#list').textContent.includes('5 left of 6 recordings')")
    customer.reload()
    customer.wait_for_function("document.querySelector('#limits').textContent.includes('5 recordings left')")
    check("added recordings show straight away", True)
    owner.click("text=Turn off")
    owner.wait_for_selector("text=Turned off")
    customer.reload()
    customer.wait_for_function("document.querySelector('#limits').textContent.includes('turned off')")
    check("a turned off access code stops working", True)

    for tab, name in ((owner, "13-owner-phone"), (customer, "14-customer-phone")):
        tab.set_viewport_size({"width": 390, "height": 844})
        tab.wait_for_timeout(300)
        tab.screenshot(path=out / f"{name}.png", full_page=True)
        check(f"fits a phone ({name})", tab.evaluate("document.documentElement.scrollWidth <= innerWidth"))
    check(f"no browser errors {errors[:3]}", not errors)

os._exit(0 if all(results) else 1)
