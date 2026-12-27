"""Turns a saved live run into a finished week for the page.

    python tools/example_from_run.py ../evals/results/run.json talk "BarTime Debrief" "#741d2a" "Seun Runsewe at BarTime Debrief, a real recording"

Writes a private draft next to the run. Add --approved to put it on the public page, only after
the owner and the speaker have said yes, because the page shows the whole transcript.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import email_html
from pipeline.kit import DAYS, code_problems
from pipeline.transcript import Transcript, align

WEEK = ["recap", *(d.lower() for d in DAYS), "social"]


def week(events: list[dict], name: str, sender: str, colour: str) -> dict:
    heard = next(e for e in events if e["type"] == "transcript")
    plan = next(e for e in events if e["type"] == "brief")["brief"]
    pieces = {e["piece"]["id"]: e["piece"] for e in events if e["type"] == "piece"}  # a later rewrite wins
    if missing := [d for d in WEEK if d not in pieces]:
        raise SystemExit(f"Not a full week. Missing: {', '.join(missing)}")
    transcript = Transcript(align("\n".join(p["text"] for p in heard["paragraphs"]), [], 0, heard["seconds"]))
    for key, piece in pieces.items():
        draft = piece.get("email") or {"posts": piece["posts"]}
        if problems := piece["problems"] + code_problems(draft, transcript, set(piece["references"])):
            raise SystemExit(f"{key} needs fixing first: {problems}")
        if "email" in piece:
            piece["html"], piece["plain"] = email_html.render(draft, sender, colour), email_html.plain(draft)
    return {
        "example": True, "done": True, "pilot": True, "failed": {}, "approved": {}, "expected": [], "fixes": [],
        "label": name, "sender": sender, "colour": colour, "pieces": {d: pieces[d] for d in WEEK},
        "brief": {"quotes": plan["quotes"]}, "seconds": heard["seconds"], "levels": heard["levels"],
        "paragraphs": heard["paragraphs"],
    }


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--approved"]
    run, slot, sender, colour = Path(args[0]), args[1], args[2], args[3]
    label = args[4] if len(args) > 4 else f"{sender}, a real recording"
    made = week(json.loads(run.read_text(encoding="utf-8")), label, sender, colour)
    static = Path(__file__).resolve().parent.parent / "static"
    out = (static if "--approved" in sys.argv else run.parent) / f"example-{slot}.json"
    out.write_text(json.dumps(made, ensure_ascii=False), encoding="utf-8")
    print("Wrote", out)
