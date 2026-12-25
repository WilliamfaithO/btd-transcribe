import contextvars
import json
import re

import pytest
from fakes import BRIEF, POSTS, SERMON, email, timed

from pipeline.batch import LocalWriter
from pipeline.config import UserError
from pipeline.kit import KitMaker, Request
from pipeline.llm import Meter

SCHEMA = {"type": "object", "properties": {"a": {"type": "string"}}}
ASK = [{"role": "user", "content": "one"}, {"role": "user", "content": "two"}]


def answer(chat):
    task = chat[-1]["content"]
    if "linkedin" in task and '"facebook"' in task:
        return json.dumps(POSTS)
    if re.search(r"Write the \w+ (recap )?email", task):
        return "Sure:\n```json\n" + json.dumps(email()) + "\n```"
    return json.dumps(BRIEF)


def test_whole_week_needs_few_gpu_visits_and_keeps_the_visitor(tone, settings):
    import dataclasses

    who = contextvars.ContextVar("who", default="nobody")
    visits = []

    def generate(chats, max_new):
        visits.append((who.get(), len(chats)))
        assert all([m["role"] for m in c][:2] == ["system", "user"] for c in chats)
        return [answer(c) for c in chats]

    def listen(path, language, seconds):
        visits.append((who.get(), "speech"))
        return {"text": SERMON, "words": timed(SERMON)}

    maker = KitMaker(dataclasses.replace(settings, engine="gpu"), LocalWriter(generate, gather=0.3), None, listen)
    who.set("ada")
    events = list(maker.run(Request(source=tone(30), pilot=True, kind="podcast")))
    done = events[-1]
    assert done["type"] == "done" and done["failed"] == 0 and done["claims_checked"] is False
    assert visits == [("ada", "speech"), ("ada", 1), ("ada", 7)]
    transcript = next(e for e in events if e["type"] == "transcript")
    assert len(transcript["levels"]) == 180 and max(transcript["levels"]) == 100
    recap = next(e["piece"] for e in events if e["type"] == "piece" and e["piece"]["id"] == "recap")
    assert recap["moments"]


def test_bad_answer_is_retried_then_explained():
    replies = iter(["no json here", '{"b": 1}'])
    with pytest.raises(UserError):
        LocalWriter(lambda chats, n: [next(replies)], gather=0).json("m", ASK, "x", SCHEMA, Meter())


def test_quota_message_is_helpful():
    def spent(chats, n):
        raise RuntimeError("You have exceeded your free GPU quota (60s requested vs. 12s left)")

    with pytest.raises(UserError, match="come back tomorrow"):
        LocalWriter(spent, gather=0).json("m", ASK, "x", SCHEMA, Meter())


def test_rewrites_need_a_real_ticket_and_run_out(settings, tone):
    from fakes import FakeGateway, fake_speech

    maker = KitMaker(settings, FakeGateway(), fake_speech)
    events = list(maker.run(Request(source=tone(30))))
    ticket = next(e["ticket"] for e in events if e["type"] == "brief")
    again = list(maker.again(ticket, ["monday", "friday"]))
    assert [e["piece"]["id"] for e in again if e["type"] == "piece"] == ["monday"]  # friday needs a code
    with pytest.raises(UserError, match="no longer has this week"):
        maker.again("made-up", ["monday"])
    with pytest.raises(UserError, match="used all"):
        for _ in range(30):
            list(maker.again(ticket, ["monday"]))


def test_failed_rewrites_are_not_counted(settings, tone):
    from fakes import FakeGateway, fake_speech

    spent = {"on": False}

    def writer(messages):
        if spent["on"]:
            raise UserError("used up")
        return email()

    maker = KitMaker(settings, FakeGateway(email=writer), fake_speech)
    ticket = next(e["ticket"] for e in maker.run(Request(source=tone(30))) if e["type"] == "brief")
    spent["on"] = True
    for _ in range(30):
        list(maker.again(ticket, ["monday"]))
    spent["on"] = False
    assert "piece" in {e["type"] for e in maker.again(ticket, ["monday"])}
