import sys
from pathlib import Path

import pytest
from fakes import FakeGateway, fake_speech

from pipeline.kit import KitMaker, Request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from example_from_run import week


@pytest.fixture
def events(settings, tone):
    return list(KitMaker(settings, FakeGateway(), fake_speech).run(Request(source=tone(30), pilot=True, glossary=["Okonkwo"])))


def test_a_real_run_becomes_an_example(events):
    made = week(events, "BarTime Debrief, a real recording", "BarTime Debrief", "#741d2a")
    assert list(made["pieces"]) == ["recap", "monday", "tuesday", "wednesday", "thursday", "friday", "social"]
    assert "BarTime Debrief" in made["pieces"]["monday"]["html"] and made["example"] and made["levels"]


def test_unfinished_or_misquoted_weeks_are_refused(events):
    with pytest.raises(SystemExit, match="Missing: friday"):
        week([e for e in events if e.get("piece", {}).get("id") != "friday"], "x", "x", "#741d2a")
    monday = next(e["piece"] for e in events if e.get("piece", {}).get("id") == "monday")
    monday["email"]["blocks"][0]["text"] = "He said “this was never said at all by anyone”."
    with pytest.raises(SystemExit, match="monday needs fixing"):
        week(events, "x", "x", "#741d2a")
