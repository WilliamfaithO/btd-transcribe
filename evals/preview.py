"""Turn a saved live run into one local page to read: python evals/preview.py RUN.json OUT.html"""

import html
import json
import sys
from pathlib import Path

events = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
pieces = {e["piece"]["id"]: e["piece"] for e in events if e["type"] == "piece"}
brief = next(e["brief"] for e in events if e["type"] == "brief")
esc = html.escape
out = [f"<h1>{esc(brief['title'])}</h1><p>{esc(brief['main_idea'])}</p>"]
for name in ("recap", "monday", "tuesday", "wednesday", "thursday", "friday"):
    piece = pieces.get(name)
    if not piece:
        out.append(f"<h2>{name.title()}</h2><p><b>Not written.</b></p>")
        continue
    mail = piece["email"]
    out.append(f"<h2>{esc(piece['label'])}: {esc(mail['subject'])}</h2><p>{esc(mail['preheader'])}</p>")
    out += [f"<p class=check>Check: {esc(p['excerpt'])}. {esc(p['why'])}</p>" for p in piece["problems"]]
    out.append(f'<iframe sandbox srcdoc="{esc(piece["html"])}"></iframe>')
if "social" in pieces:
    out.append("<h2>Social posts</h2>")
    out += [f"<h3>{esc(p['name'])}</h3><p class=post>{esc(p['text'])}</p>" for p in pieces["social"]["posts"]]
out.append("<h2>Quotes</h2><ul>")
for q in brief["quotes"]:
    out.append(f"<li>{int(q['start'] // 60)}:{int(q['start'] % 60):02d} “{esc(q['text'])}”</li>")
style = (
    "body{font:17px/1.55 system-ui;max-width:760px;margin:40px auto;padding:0 20px;background:#e8edf2;color:#1a2a42}"
    "iframe{width:100%;height:760px;border:0}.post{white-space:pre-wrap;background:#fff;padding:18px;border-radius:12px}"
    ".check{background:#fff0de;padding:10px 14px}"
)
page = f"<!doctype html><meta charset=utf-8><title>Sample week</title><style>{style}</style>{''.join(out)}</ul>"
Path(sys.argv[2]).write_text(page, encoding="utf-8")
print("Wrote", sys.argv[2], "with", sorted(pieces))
