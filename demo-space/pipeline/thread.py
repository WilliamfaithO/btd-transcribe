"""Keeps every post in a thread inside X's limit, without asking a model."""

from __future__ import annotations

import re

LIMIT = 280
# X counts these characters as one and everything else, such as emoji, as two.
SINGLE = ((0, 4351), (8192, 8205), (8208, 8223), (8242, 8247))
LINK = re.compile(r"https?://\S+")


def x_length(text: str) -> int:
    links = len(LINK.findall(text))
    rest = LINK.sub("", text)
    return links * 23 + sum(1 if any(a <= ord(c) <= b for a, b in SINGLE) else 2 for c in rest)


def _pack(pieces: list[str], limit: int) -> list[str]:
    out: list[str] = []
    for piece in pieces:
        joined = f"{out[-1]} {piece}" if out else piece
        if out and x_length(joined) <= limit:
            out[-1] = joined
        else:
            out.append(piece)
    return out


def fit_thread(posts: list[str], limit: int = LIMIT) -> list[str]:
    """Splits a post that is too long at the end of a sentence, or between words if one sentence is too long."""
    out = []
    for post in (p.strip() for p in posts):
        if not post:
            continue
        if x_length(post) <= limit:
            out.append(post)
            continue
        pieces = []
        for sentence in re.findall(r"\S.*?(?:[.!?…][\"”’)]*(?=\s|$)|\n|$)", post):
            sentence = sentence.strip()
            pieces += [sentence] if x_length(sentence) <= limit else _pack(sentence.split(), limit)
        out += _pack([p for p in pieces if p], limit)
    return out
