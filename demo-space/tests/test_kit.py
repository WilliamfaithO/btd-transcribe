import pytest
from fakes import GOOD_QUOTE, FakeGateway, email, fake_speech

from pipeline.config import UserError
from pipeline.kit import KitMaker, Request


@pytest.fixture
def make(settings, tone):
    def go(gateway=None, speech=fake_speech, **req):
        gateway = gateway or FakeGateway()
        maker = KitMaker(settings, gateway, speech)
        req = {"pilot": True, "glossary": ["Okonkwo"], **req}
        return list(maker.run(Request(source=tone(30), **req))), gateway

    return go


def pieces(events):
    return {e["piece"]["id"]: e["piece"] for e in events if e["type"] == "piece"}


def last(prompt):
    return prompt[-1]["content"]


def test_pilot_gets_the_whole_week(make):
    events, gateway = make()
    assert set(pieces(events)) == {"recap", "monday", "tuesday", "wednesday", "thursday", "friday", "social"}
    assert events[-1]["type"] == "done" and events[-1]["failed"] == 0 and events[-1]["cost"] > 0
    transcript = next(e for e in events if e["type"] == "transcript")
    assert transcript["fixes"] == [{"from": "Okon kwo", "to": "Okonkwo", "count": 1}]
    assert all(p["problems"] == [] for p in pieces(events).values())


def test_public_gets_a_taster_and_no_cost_figure(make):
    events, _ = make(pilot=False)
    assert set(pieces(events)) == {"recap", "monday"}
    assert "cost" not in events[-1]


def test_invented_brief_quotes_are_dropped_and_days_sorted(make):
    brief = next(e for e in make()[0] if e["type"] == "brief")["brief"]
    assert [q["text"] for q in brief["quotes"]] == [GOOD_QUOTE]
    assert brief["quotes"][0]["end"] > brief["quotes"][0]["start"] > 0
    assert [d["day"] for d in brief["week"]][0] == "Monday"


def test_each_day_is_told_what_the_others_cover(make):
    _, gateway = make()
    tuesday = next(last(m) for n, _, m in gateway.calls if n == "email" and "Write the Tuesday email" in last(m))
    assert "angle Tuesday" in tuesday and "- Monday: angle Monday" in tuesday
    assert "- Tuesday:" not in tuesday and "{" not in tuesday.split("</brief>")[1]


def bad_email():
    return email(blocks=[
        {"type": "paragraph", "text": "As he put it, \u201cthe storm always passes in time\u201d.", "reference": ""},
        {"type": "quote", "text": "Peace is a boat for everyone.", "reference": ""},
        {"type": "scripture", "text": "Be still and know that I am God.", "reference": "Psalm 46:10"},
    ])


def test_wrong_quotes_are_sent_back_and_fixed(make):
    def writer(messages):
        return email() if "<problems>" in last(messages) else bad_email()

    events, gateway = make(FakeGateway(email=writer), pilot=False)
    assert pieces(events)["recap"]["problems"] == []
    revision = next(last(m) for n, _, m in gateway.calls if n == "email" and "<problems>" in last(m))
    for wrong in ("the storm always passes in time", "Peace is a boat for everyone.", "Be still and know", "Psalm 46:10"):
        assert wrong in revision


def test_quotes_still_wrong_after_rewrite_never_ship(make):
    events, _ = make(FakeGateway(email=lambda m: bad_email()), pilot=False)
    piece = pieces(events)["recap"]
    assert piece["removed_quotes"] == 2
    assert "Peace is a boat for everyone" not in piece["html"] + piece["plain"]
    assert "Be still and know" not in piece["html"] + piece["plain"]
    # The unread verse is dropped whole, reference included, so only the inline quote still needs a person.
    assert "Psalm 46:10" not in piece["html"] + piece["plain"]
    assert {p["excerpt"] for p in piece["problems"]} == {"the storm always passes in time"}
    assert piece["references"] == []


def test_reference_nobody_mentioned_is_flagged_for_a_person(make):
    draft = {**bad_email(), "blocks": [{"type": "paragraph", "text": "It is all there in Psalm 46:10.", "reference": ""}]}
    events, _ = make(FakeGateway(email=lambda m: draft), pilot=False)
    piece = pieces(events)["recap"]
    assert "Psalm 46:10" in {p["excerpt"] for p in piece["problems"]}
    assert piece["references"] == ["Psalm 46:10"]


def test_one_failed_piece_does_not_lose_the_rest(make):
    def writer(messages):
        if "Write the Wednesday email" in last(messages):
            raise UserError("The writing service is busy.")
        return email()

    events, _ = make(FakeGateway(email=writer))
    assert len(pieces(events)) == 6
    assert [e["id"] for e in events if e["type"] == "piece_failed"] == ["wednesday"]
    assert events[-1]["failed"] == 1


def test_failed_check_is_disclosed(make):
    def broken(messages):
        raise UserError("down")

    events, _ = make(FakeGateway(problems=broken), pilot=False)
    assert "read this one closely" in pieces(events)["recap"]["problems"][0]["why"]


def test_failed_brief_ends_with_one_error(make):
    def broken(messages):
        raise UserError("The writing service is busy.")

    events, _ = make(FakeGateway(brief=broken))
    assert events[-1] == {"type": "error", "message": "The writing service is busy."}


def test_unexpected_crash_is_not_shown_raw(make):
    def broken(messages):
        raise RuntimeError("secret path")

    events, _ = make(FakeGateway(brief=broken))
    assert events[-1]["type"] == "error" and "secret" not in events[-1]["message"]


def test_shared_context_is_identical_so_caching_works(make):
    _, gateway = make()
    starts = {str(m[:2]) for n, _, m in gateway.calls if n in ("brief", "email", "posts")}
    assert len(starts) == 1
