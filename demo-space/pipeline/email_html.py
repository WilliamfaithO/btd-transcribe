"""One email design, built from tables and inline styles so Outlook and Gmail both cope."""

from __future__ import annotations

import re
from html import escape

FONT = "Georgia,'Times New Roman',serif"
SANS = "-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"


def safe_colour(value: str, default: str = "#1f4e79") -> str:
    return value if re.fullmatch(r"#[0-9a-fA-F]{6}", value or "") else default


def text_on(colour: str) -> str:
    """White or near-black, whichever has the higher contrast on this colour."""
    def linear(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(int(colour[i : i + 2], 16) / 255) for i in (1, 3, 5))
    light = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return "#ffffff" if 1.05 / (light + 0.05) >= (light + 0.05) / 0.06 else "#1a1a1a"


def _said(text: str) -> str:
    """A quote on its own line starts with a capital, even if lifted from mid-sentence."""
    return text[:1].upper() + text[1:]


def _lines(text: str) -> str:
    return escape(text).replace("\n", "<br>")


def _block(block: dict, colour: str) -> str:
    kind, text, ref = block["type"], block.get("text", ""), block.get("reference", "")
    if kind == "quote":
        return (
            f'<tr><td style="padding:10px 32px 22px"><table role="presentation" width="100%" '
            f'cellpadding="0" cellspacing="0"><tr><td style="border-left:4px solid {colour};'
            f'padding:4px 0 4px 18px;font:italic 21px/1.45 {FONT};color:#1a1a1a">'
            f"\u201c{_lines(_said(text))}\u201d</td></tr></table></td></tr>"
        )
    if kind == "scripture":
        verse = f"\u201c{_lines(_said(text))}\u201d<br>" if text else ""
        return (
            f'<tr><td style="padding:6px 32px 22px"><table role="presentation" width="100%" '
            f'cellpadding="0" cellspacing="0"><tr><td bgcolor="#f3f4f6" style="padding:18px 20px;'
            f'font:18px/1.5 {FONT};color:#1a1a1a">{verse}'
            f'<strong style="font:600 14px/1.8 {SANS}">{escape(ref)}</strong></td></tr></table></td></tr>'
        )
    if kind == "action":
        return (
            f'<tr><td style="padding:6px 32px 22px"><table role="presentation" width="100%" '
            f'cellpadding="0" cellspacing="0"><tr><td style="border:2px solid {colour};'
            f'padding:16px 20px;font:600 17px/1.5 {SANS};color:#1a1a1a">{_lines(text)}'
            "</td></tr></table></td></tr>"
        )
    return (
        f'<tr><td style="padding:0 32px 18px;font:17px/1.6 {SANS};color:#2b2b2b">'
        f"{_lines(text)}</td></tr>"
    )


def render(email: dict, sender: str, colour: str) -> str:
    colour = safe_colour(colour)
    body = "".join(_block(b, colour) for b in email["blocks"])
    head = (
        f'<tr><td bgcolor="{colour}" style="padding:20px 32px;font:600 16px/1.4 {SANS};'
        f'color:{text_on(colour)}">{escape(sender)}</td></tr>'
        if sender
        else f'<tr><td bgcolor="{colour}" style="height:10px;font-size:0;line-height:0">&nbsp;</td></tr>'
    )
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(email['subject'])}</title></head>"
        '<body style="margin:0;padding:0;background:#e9ebee">'
        f'<div style="display:none;max-height:0;overflow:hidden">{escape(email["preheader"])}</div>'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="#e9ebee">'
        '<tr><td align="center" style="padding:24px 12px">'
        '<!--[if mso]><table role="presentation" width="600"><tr><td><![endif]-->'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="#ffffff" '
        f'style="max-width:600px">{head}'
        f'<tr><td style="padding:32px 32px 18px;font:700 29px/1.25 {FONT};color:#1a1a1a">'
        f"{escape(email['headline'])}</td></tr>{body}"
        '<tr><td style="padding:0 0 16px;font-size:0;line-height:0">&nbsp;</td></tr></table>'
        "<!--[if mso]></td></tr></table><![endif]--></td></tr></table></body></html>"
    )


def plain(email: dict) -> str:
    parts = [email["headline"]]
    for b in email["blocks"]:
        if b["type"] == "quote":
            parts.append(f"\u201c{_said(b['text'])}\u201d")
        elif b["type"] == "scripture":
            parts.append((f"\u201c{_said(b['text'])}\u201d\n" if b.get("text") else "") + b.get("reference", ""))
        else:
            parts.append(b["text"])
    return "\n\n".join(parts)
