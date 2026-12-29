import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fakes import FakeGateway, email, fake_speech
from fastapi.testclient import TestClient
from gradio.utils import get_upload_folder

import app as site
from pipeline.codes import Codes, StorageProblem
from pipeline.config import Settings, UserError
from pipeline.kit import KitMaker
from pipeline.limits import Limits

TODAY = datetime.now(UTC).date()
SOON = TODAY + timedelta(days=30)
PASSWORD = "a long pässword for tests"


def test_a_code_works_runs_out_and_can_be_topped_up(settings):
    codes = Codes(settings)
    code, shown = codes.create("Grace", 1, SOON)
    codes.reserve(f" {code.upper()} ")  # pasted with spaces, or typed in capitals
    with pytest.raises(UserError, match="no recordings left"):
        codes.reserve(code)
    assert codes.look_up(code)["left"] == 0
    assert codes.update(shown["id"], add=2)["left"] == 2
    codes.reserve(code)
    codes.give_back(code)
    assert codes.look_up(code)["left"] == 2


def test_expired_and_turned_off(settings):
    codes = Codes(settings)
    code, shown = codes.create("Grace", 5, TODAY)
    codes.reserve(code)  # still good on its last day
    codes.update(shown["id"], off=True)
    with pytest.raises(UserError, match="turned off"):
        codes.reserve(code)
    codes.update(shown["id"], off=False)
    old, _ = codes.create("Late", 5, TODAY - timedelta(days=1))
    with pytest.raises(UserError, match="expired"):
        codes.reserve(old)
    codes.reserve(code)


def test_two_uploads_cannot_share_the_last_recording(settings):
    codes = Codes(settings)
    code, _ = codes.create("Grace", 3, SOON)

    def attempt(_):
        try:
            codes.reserve(code)
            return 1
        except UserError:
            return 0

    with ThreadPoolExecutor(16) as pool:
        assert sum(pool.map(attempt, range(40))) == 3


def test_survives_a_restart_and_never_stores_the_code(settings):
    code, _ = Codes(settings).create("Grace", 2, SOON)
    Codes(settings).reserve(code)
    assert Codes(settings).look_up(code)["left"] == 1
    assert code not in Codes(settings).path.read_text(encoding="utf-8")
    assert Codes(settings).look_up("btd-aaaaa-bbbbb-ccccc-ddddd") is None and Codes(settings).look_up("") is None


@pytest.mark.parametrize("damage", ["", "{", "[]", '{"codes": 3}'])
def test_damaged_storage_is_never_overwritten(settings, damage):
    codes = Codes(settings)
    code, _ = codes.create("Grace", 2, SOON)
    codes.path.write_text(damage, encoding="utf-8")
    for call in (lambda: codes.create("New", 1, SOON), lambda: codes.reserve(code), lambda: codes.look_up(code), codes.all):
        with pytest.raises(StorageProblem):
            call()
    assert codes.path.read_text(encoding="utf-8") == damage


def test_refuses_to_make_codes_that_would_vanish(settings, monkeypatch, tmp_path):
    codes = Codes(replace(settings, durable=False))
    with pytest.raises(StorageProblem, match="lost"):
        codes.create("Grace", 1, SOON)
    assert not codes.path.exists()
    monkeypatch.setenv("SPACE_ID", "someone/space")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    assert Settings().durable is False


# --- through the real server ---

@pytest.fixture
def web(settings, monkeypatch):
    settings = replace(settings, owner_code=PASSWORD, showcase=True)
    monkeypatch.setattr(site, "settings", settings)
    monkeypatch.setattr(site, "codes", Codes(settings))
    monkeypatch.setattr(site, "limits", Limits(replace(settings, pilot_daily=20)))
    monkeypatch.setattr(site, "maker", KitMaker(settings, FakeGateway(), fake_speech))
    return TestClient(site.app)


def sign_in(password=PASSWORD):
    from urllib.parse import quote
    return {"x-owner": quote(password)}


def test_owner_page_needs_the_password(web, monkeypatch):
    assert web.get("/owner/codes").status_code == 401
    assert web.get("/owner/codes", headers=sign_in("wrong")).status_code == 401
    assert web.post("/owner/codes", json={"name": "x", "recordings": 1, "expires": str(SOON)}).status_code == 401
    assert web.get("/owner/codes", headers=sign_in()).json()["codes"] == []
    monkeypatch.setattr(site, "settings", replace(site.settings, owner_code=""))
    assert web.get("/owner/codes", headers=sign_in("")).status_code == 503


def test_short_owner_password_is_ignored(monkeypatch):
    monkeypatch.setenv("OWNER_CODE", "too short")
    assert Settings().owner_code == ""


def test_owner_can_make_and_change_a_code(web):
    made = web.post("/owner/codes", headers=sign_in(), json={"name": "Grace", "recordings": 1, "expires": str(SOON)}).json()
    assert made["left"] == 1 and made["code"].startswith("btd-")
    listed = web.get("/owner/codes", headers=sign_in()).json()["codes"]
    assert listed[0]["name"] == "Grace" and "code" not in listed[0]
    assert web.post(f"/owner/codes/{made['id']}", headers=sign_in(), json={"add": 4}).json()["left"] == 5
    assert web.post("/owner/codes/nope", headers=sign_in(), json={"add": 4}).status_code == 404
    past = {"name": "Grace", "recordings": 1, "expires": str(TODAY - timedelta(days=2))}
    assert web.post("/owner/codes", headers=sign_in(), json=past).status_code == 400
    assert web.post("/owner/codes", headers=sign_in(), json={**past, "recordings": 0}).status_code == 422
    assert web.post("/access", json={"code": made["code"]}).json() == {"left": 5, "expires": str(SOON), "expired": False, "off": False}
    assert web.post("/access", json={"code": "grace-2026"}).json() == {}


def upload(tone, tmp_path_factory, name="a.wav"):
    from pathlib import Path
    folder = Path(get_upload_folder()) / tmp_path_factory.mktemp("up").name
    folder.mkdir(parents=True, exist_ok=True)
    copy = folder / name
    copy.write_bytes(tone(30).read_bytes())
    return {"path": str(copy)}


def make(tone, tmp_path_factory, code, stop_after=None):
    events = []
    stream = site.make_kit(upload(tone, tmp_path_factory), {"code": code}, None)
    for line in stream:
        events.append(json.loads(line))
        if events[-1]["type"] == stop_after:
            stream.close()
            break
    return events


def test_a_finished_week_uses_one_recording(web, tone, tmp_path_factory):
    code, _ = site.codes.create("Grace", 1, SOON)
    events = make(tone, tmp_path_factory, code)
    assert events[-1]["type"] == "done" and events[-1]["pilot"] and "cost" not in events[-1]
    assert sum(e["type"] == "piece" for e in events) == 7
    assert "no recordings left" in make(tone, tmp_path_factory, code)[-1]["message"]
    assert site.codes.look_up(code)["left"] == 0


def test_a_failure_before_the_plan_is_given_back(web, tone, tmp_path_factory, monkeypatch):
    code, _ = site.codes.create("Grace", 1, SOON)

    def broken(messages):
        raise UserError("busy")

    monkeypatch.setattr(site, "maker", KitMaker(site.settings, FakeGateway(brief=broken), fake_speech))
    assert make(tone, tmp_path_factory, code)[-1]["type"] == "error"
    assert site.codes.look_up(code)["left"] == 1
    assert make(tone, tmp_path_factory, code, stop_after="step")  # they closed the page
    assert site.codes.look_up(code)["left"] == 1


def test_a_failure_after_the_plan_still_counts(web, tone, tmp_path_factory, monkeypatch):
    code, _ = site.codes.create("Grace", 1, SOON)

    def broken(messages):
        raise UserError("busy")

    monkeypatch.setattr(site, "maker", KitMaker(site.settings, FakeGateway(email=broken), fake_speech))
    events = make(tone, tmp_path_factory, code)
    assert site.codes.look_up(code)["left"] == 0
    ticket = next(e["ticket"] for e in events if e["type"] == "brief")
    monkeypatch.setitem(site.maker.llm.answers, "email", lambda messages: email())
    again = [json.loads(line) for line in site.write_again(ticket, ["recap", "monday"], None)]
    assert [e["type"] for e in again] == ["piece", "piece", "done"]  # finishing costs nothing more


def test_damaged_storage_does_not_lock_out_the_owner(web, tone, tmp_path_factory):
    site.codes.path.write_text("{", encoding="utf-8")
    assert make(tone, tmp_path_factory, "grace-2026")[-1]["type"] == "done"
    assert "try again later" in make(tone, tmp_path_factory, "btd-aaaaa-bbbbb-ccccc-ddddd")[-1]["message"]
    assert web.post("/access", json={"code": "btd-aaaaa"}).json() == {}
    assert web.get("/owner/codes", headers=sign_in()).status_code == 503


def test_browsers_check_for_updates_before_reusing_saved_files(web):
    for path in ("/static/app.js", "/static/example-talk.json", "/static/style.css"):
        first = web.get(path)
        assert first.status_code == 200 and first.headers["cache-control"] == "no-cache"
        assert web.get(path, headers={"If-None-Match": first.headers["etag"]}).status_code == 304
