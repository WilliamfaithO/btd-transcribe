"""Showcase mode in a real browser, with no keys: python tests/showcase_check.py <screenshot folder>"""

import json
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

for name in ("AI_GATEWAY_API_KEY", "OPENROUTER_API_KEY", "ACCESS_CODES"):
    os.environ.pop(name, None)
os.environ.update(SHOWCASE="true", CONTACT_URL="https://example.com/form", CONTACT_FIELD="entry.42", DATA_DIR=tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from gradio_client import Client, handle_file
from playwright.sync_api import sync_playwright

import app as site

out, results, base = Path(sys.argv[1]), [], "http://127.0.0.1:7872"
threading.Thread(target=lambda: site.app.launch(server_port=7872, prevent_thread_lock=True, ssr_mode=False, quiet=True), daemon=True).start()
for _ in range(40):
    try:
        httpx.get(base + "/config.json").raise_for_status()
        break
    except httpx.HTTPError:
        time.sleep(0.5)


def check(name, ok):
    results.append(ok)
    print("PASS" if ok else "FAIL", name, flush=True)


with sync_playwright() as p:
    page = p.chromium.launch(channel="msedge").new_page(viewport={"width": 1280, "height": 900})
    page.set_default_timeout(8000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base)
    page.wait_for_selector("iframe")
    page.wait_for_timeout(700)
    check("opens on a finished week with no error", page.locator(".pane.lit").count() == 6 and not page.is_visible("#error"))
    links = page.eval_on_selector_all("[data-offer]", "all => all.map(a => [a.dataset.offer, a.href, a.checkVisibility()])")
    right = all(seen and parse_qs(urlparse(href).query).get("entry.42") == [offer] for offer, href, seen in links)
    check(f"every offer opens the form with the right choice ({len({o for o, _, _ in links})} offers)", right and len(links) == 6 and len({o for o, _, _ in links}) == 4)
    prices = page.inner_text("#offers")
    check("prices are shown", all(x in prices for x in ("₦10,000", "$10", "₦25,000", "$25", "₦99,000", "$99")))
    body = re.sub(r"access codes?", "", page.inner_text("body"), flags=re.I)
    check("customers only ever read 'access code'", not re.search(r"\bcodes?\b", body, re.I))
    check("making a week waits for an access code", (page.is_disabled("#go") and "access code" in page.inner_text("#limits")) or "switched on" in page.inner_text("#limits"))
    page.screenshot(path=out / "7-showcase.png", full_page=True)
    page.click("[data-tab=social]")
    page.screenshot(path=out / "9-thread.png", full_page=True)
    page.click("[data-tab=quotes]")
    page.click("text=Make image >> nth=3")
    page.wait_for_timeout(500)
    page.screenshot(path=out / "10-card.png")
    page.click("#closeCard")
    page.click("[data-id=recap]")
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(300)
    page.screenshot(path=out / "8-showcase-phone.png", full_page=True)
    check("fits a phone", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
    check(f"no browser errors {errors}", not errors)

sample = Path(tempfile.mkdtemp()) / "a.mp3"
sample.write_bytes(b"x" * 100)
reply = Client(base, verbose=False).predict(handle_file(str(sample)), {}, api_name="/make_kit")
check("server refuses uploads too", "needs an access code" in json.loads(reply)["message"])
os._exit(0 if all(results) else 1)
