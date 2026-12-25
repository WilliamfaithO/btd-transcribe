"""Stand-ins for the paid services."""

import json
import threading

import httpx

SERMON = (
    "Good morning church. Turn with me to Mark chapter four. Jesus said to them, let us go over to the other side. "
    "My grandmother Okon kwo used to keep a lamp in the window every night. She told me the lamp is not for the storm, "
    "the lamp is for the person still out in it. Peace is not the absence of the storm. Peace is knowing who is in the boat. "
    "So this week I want you to call one person who is still out in the storm. Do not send a text. Call them."
)
GOOD_QUOTE = "Peace is knowing who is in the boat."


def timed(text, step=0.5):
    return [{"word": w, "start": i * step, "end": (i + 1) * step} for i, w in enumerate(text.split())]


def email(**over):
    base = {
        "subject": "Who is in the boat",
        "preheader": "And who is still out there",
        "headline": "The lamp in the window",
        "blocks": [
            {"type": "paragraph", "text": "A lamp in a window was for the person still out in it.", "reference": ""},
            {"type": "quote", "text": GOOD_QUOTE, "reference": ""},
            {"type": "action", "text": "Call one person today.", "reference": ""},
        ],
    }
    return {**base, **over}


BRIEF = {
    "title": "The Other Side",
    "main_idea": "Peace comes from who is with you.",
    "points": ["Go to the other side"],
    "stories": ["The lamp in the window"],
    "scripture": ["Mark 4:35"],
    "quotes": [{"text": GOOD_QUOTE, "why": "Short and complete"}, {"text": "Words nobody ever said here", "why": "x"}],
    "week": [
        {"day": d, "angle": f"angle {d}", "action": f"action {d}"}
        for d in ["Friday", "Monday", "Tuesday", "Wednesday", "Thursday"]
    ],
}
POSTS = {"facebook": "fb", "instagram": "ig", "linkedin": "li", "thread": ["one", "two"]}


class FakeGateway:
    """Answers by schema name. Pass a function to override one."""

    checks_claims = True
    key = "fake"

    def __init__(self, **answers):
        self.answers = {
            "fixes": {"fixes": [{"find": "Okon kwo", "replace": "Okonkwo"}]},
            "brief": BRIEF,
            "email": lambda messages: email(),
            "posts": POSTS,
            "problems": {"problems": []},
            **answers,
        }
        self.calls = []
        self._lock = threading.Lock()

    def json(self, model, messages, name, schema, meter, max_tokens=0):
        with self._lock:
            self.calls.append((name, model, messages))
        answer = self.answers[name]
        meter.add(0.01)
        result = answer(messages) if callable(answer) else answer
        return json.loads(json.dumps(result))


def fake_speech(path, model, language, glossary, meter):
    meter.add(0.001)
    return {"text": SERMON, "words": timed(SERMON)}


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))
