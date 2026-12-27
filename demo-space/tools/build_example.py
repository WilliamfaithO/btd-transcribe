"""Builds the two finished weeks shown on the page, from invented talks, through the real quote checks."""

import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import example_talk

from pipeline import email_html
from pipeline.kit import DAYS, code_problems, moments
from pipeline.thread import fit_thread
from pipeline.transcript import Transcript, align

SENDER, COLOUR = "Harbour Street Church", "#1b5e6b"
TALK = """Good morning, Harbour Street. If you have a Bible, find Mark chapter 4, verse 35. Jesus has been teaching all day, and at the end of it he says to his friends, let us go across to the other side. That is the whole plan. No map, no forecast. Just, let us go across.
My grandmother lived two streets from the water, and every night of her life she put a lamp in the front window. When I was about seven I asked her why, because nobody in our family fished. She said, the lamp is not for us, it is for whoever is still out there. I have thought about that sentence for forty years.
So a storm comes up, and the boat is filling, and where is Jesus? He is asleep on a cushion. And they wake him with a question I think most of us have prayed. Do you not care? Notice he does not tell them off for asking it. He gets up and deals with the wind first. The hard conversation comes after the water is calm.
Here is what I want you to take home. Peace is not the weather, peace is who is in the boat. If your peace depends on the forecast you will lose it by Tuesday. The storm was real and he was in it with them.
And one more thing, because it is easy to miss. Mark says other boats were with him. Other boats! We never talk about them. When the wind stopped, it stopped for them too, and they may never have known why. Your calm can reach people who never find out where it came from.
So this week, put a lamp in the window. Think of one person who is still out there and ring them. Do not send a message. Ring them. You do not need good advice. You just need to be a light that is on."""


def b(kind, text, reference=""):
    return {"type": kind, "text": text, "reference": reference}


def mail(subject, preheader, headline, *blocks):
    return {"subject": subject, "preheader": preheader, "headline": headline, "blocks": list(blocks)}


EMAILS = {
    "Recap": mail(
        "The lamp in the front window", "What we heard on Sunday, and one phone call to make", "Peace is who is in the boat",
        b("paragraph", "A grandmother who lived two streets from the water put a lamp in her front window every night. Nobody in the family fished. When her seven-year-old grandson asked why she bothered, she told him:"),
        b("quote", "the lamp is not for us, it is for whoever is still out there."),
        b("paragraph", "That lamp sat beside Mark’s story of the storm this Sunday. Jesus has taught all day. He tells his friends they are crossing to the other side, and gives them no map and no forecast. Then the wind gets up, the boat starts to fill, and he is asleep on a cushion."),
        b("scripture", "let us go across to the other side.", "Mark 4:35"),
        b("paragraph", "They wake him with a question many of us have prayed: do you not care? He doesn’t scold them for asking. He deals with the wind first."),
        b("quote", "Peace is not the weather, peace is who is in the boat."),
        b("paragraph", "And there were other boats out that night. When the wind stopped, it stopped for them as well."),
        b("action", "This week, think of one person who is still out there, and ring them. No message. A call."),
    ),
    "Monday": mail(
        "No map, no forecast", "The whole plan was one sentence", "“Let us go across”",
        b("paragraph", "At the end of a long day of teaching, Jesus gave his friends the plan. It was one sentence long. They were going to the other side."),
        b("quote", "That is the whole plan. No map, no forecast."),
        b("paragraph", "Most Mondays we would like more than that. We want to know how the week ends before we get into it. The disciples got a direction and good company, and they pushed off."),
        b("action", "Name one thing you have been putting off until you know how it turns out. What would pushing off look like today?"),
    ),
    "Tuesday": mail(
        "If the calm has gone already", "It’s Tuesday. How is it holding up?", "Not the forecast",
        b("paragraph", "On Sunday we were warned about today."),
        b("quote", "If your peace depends on the forecast you will lose it by Tuesday."),
        b("paragraph", "So, how is it going? If the week has already turned, you haven’t failed at anything. The storm in Mark’s story was a real one, with real water coming into the boat. What the disciples had was someone in it with them."),
        b("action", "When something goes wrong today, stop for one breath before you fix it, and say who is in the boat."),
    ),
    "Wednesday": mail(
        "You’re allowed to ask that", "The prayer that sounds like a complaint", "Do you not care?",
        b("paragraph", "It is a blunt thing to say to someone you have just woken up. The disciples said it anyway, with the boat filling."),
        b("quote", "Notice he does not tell them off for asking it."),
        b("paragraph", "He got up and dealt with the wind first. The hard conversation waited until the water was calm. If you have a question you’ve been too polite to pray, this story has room for it."),
        b("action", "Write the question down exactly as you would say it. Then pray it that way."),
    ),
    "Thursday": mail(
        "The other boats", "A detail in the story that’s easy to miss", "They may never have known why",
        b("paragraph", "Mark mentions, almost in passing, that other boats were on the water that night. We hear nothing more about them. But the same wind was hitting them, and the same calm reached them."),
        b("quote", "Your calm can reach people who never find out where it came from."),
        b("paragraph", "Think of the people near you when you are having a hard day: the next desk, the back seat, the other end of the phone. How you carry it gets to them too."),
        b("action", "Who is in the boat next to yours today?"),
    ),
    "Friday": mail(
        "Have you rung them yet?", "There’s still time today", "Be a light that is on",
        b("paragraph", "On Sunday we were each asked to think of one person who is still out there, and to ring them. If you did, thank you. If their name has been sitting at the back of your mind since then, today is a good day."),
        b("quote", "You do not need good advice. You just need to be a light that is on."),
        b("paragraph", "You could open by saying you were thinking about them. That’s plenty."),
        b("action", "Ring them before you finish for the day."),
    ),
}
POSTS = [
    ("Facebook", "Every night, a grandmother two streets from the water put a lamp in her front window. Nobody in the family fished. “The lamp is not for us, it is for whoever is still out there.” On Sunday we were asked to do the same thing with a phone. Think of one person who is having a rough time and ring them. You don’t need good advice. Who came to mind just now?"),
    ("Instagram", "Peace is not the weather, peace is who is in the boat.\n\nFrom Sunday’s message on the storm in Mark 4. If the week has already turned on you, the storm being real doesn’t mean you are in it alone.\n\n#HarbourStreet"),
    ("LinkedIn", "In the story of Jesus calming the storm there is a detail people skip: other boats were out there too. When the wind stopped, it stopped for them as well, and they may never have known why.\n\nIt’s a useful picture for anyone who leads a team. People nearby feel how you handle a bad day, including people you will never hear from.\n\n“Your calm can reach people who never find out where it came from.”"),
    ("Thread", "My grandmother put a lamp in her front window every night. Nobody in our family fished.\n\nI asked her why. “The lamp is not for us, it is for whoever is still out there.”\n\nMost of us know someone who is still out there this week.\n\nYou don’t need good advice for them. Ring them. Be a light that is on."),
]
QUOTES = [
    ("The lamp is not for us, it is for whoever is still out there.", "A whole story in one line."),
    ("Peace is not the weather, peace is who is in the boat.", "The main idea, and easy to remember."),
    ("If your peace depends on the forecast you will lose it by Tuesday.", "Gets a laugh, then lands."),
    ("The storm was real and he was in it with them.", "Short and comforting on its own."),
    ("Your calm can reach people who never find out where it came from.", "A fresh point most people haven’t heard."),
]



def drawn(seconds: float, transcript: Transcript, seed: str, bars: int = 180) -> list[int]:
    """Invented talks have no recording, so draw one: loud where there are words, dips between sentences."""
    rng = random.Random(seed)
    ends = [w.end for w in transcript.words if w.text.rstrip().endswith((".", "?", "!"))]
    out = []
    for i in range(bars):
        t = seconds * (i + 0.5) / bars
        pause = min((abs(t - e) for e in ends), default=9) < seconds / bars * 0.55
        out.append(int((22 if pause else 58 + 22 * math.sin(i / 7)) + rng.random() * 20))
    return out


def build(name, sender, colour, talk, emails, posts, quotes, cited, seconds):
    transcript = Transcript(align(talk, [], 0, seconds))
    pieces = {}
    if list(emails) != ["Recap", *DAYS]:
        raise SystemExit(f"{name}: wrong days")
    for day, draft in emails.items():
        if problems := code_problems(draft, transcript, cited):
            raise SystemExit(f"{name} {day}: {problems}")
        pieces[day.lower()] = {
            "id": day.lower(), "kind": "email", "label": day, "email": draft, "problems": [], "removed_quotes": 0,
            "references": sorted({b["reference"] for b in draft["blocks"] if b["reference"]}),
            "moments": moments(draft, transcript),
            "html": email_html.render(draft, sender, colour), "plain": email_html.plain(draft),
        }
    posts = [{"name": n, "text": t} for n, t in posts]
    if problems := code_problems({"posts": posts}, transcript, cited):
        raise SystemExit(f"{name} posts: {problems}")
    for post in posts:
        if post["name"] == "Thread":
            post.update(name="Thread for X", parts=fit_thread(post["text"].split("\n\n")))
    pieces["social"] = {"id": "social", "kind": "social", "label": "Social posts", "posts": posts, "problems": [], "references": []}
    found = []
    for text, why in quotes:
        start, end = transcript.when(text)
        found.append({"text": text, "why": why, "start": round(start, 1), "end": round(end, 1)})
    week = {
        "example": True, "done": True, "pilot": True, "failed": {}, "approved": {}, "expected": [], "fixes": [],
        "label": f"{sender}, an invented example",
        "sender": sender, "colour": colour, "pieces": pieces, "brief": {"quotes": found},
        "seconds": seconds, "levels": drawn(seconds, transcript, name),
        "paragraphs": [{"t": round(transcript.when(p[:60].rsplit(" ", 1)[0])[0], 1), "text": p} for p in talk.split("\n")],
    }
    out = Path(__file__).resolve().parent.parent / "static" / f"example-{name}.json"
    out.write_text(json.dumps(week, ensure_ascii=False), encoding="utf-8")
    print("ok", name, [len(p.get("moments", [])) for p in pieces.values()])


build("church", SENDER, COLOUR, TALK, EMAILS, POSTS, QUOTES, {"Mark 4"}, 214)
t = example_talk
build("talk", t.SENDER, t.COLOUR, t.TALK, t.EMAILS, t.POSTS, t.QUOTES, set(), 186)
