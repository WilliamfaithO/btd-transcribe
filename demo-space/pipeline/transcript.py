"""The transcript as timed words, and the exact-match checks that depend on it."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher


@dataclass
class Word:
    text: str
    start: float
    end: float


def norm(token: str) -> str:
    """Compare words by letters and digits only, ignoring case and punctuation."""
    token = unicodedata.normalize("NFKC", token).lower()
    return "".join(c for c in token if c.isalnum())


def norm_words(text: str) -> list[str]:
    # A spaced or long dash separates words; a hyphen inside a word does not.
    return [n for n in (norm(t) for t in re.split(r"[\s\u2013\u2014]+", text)) if n]


def align(text: str, timed: list[dict], offset: float = 0.0, seconds: float = 0.0) -> list[Word]:
    """Attach times to the punctuated text. Unmatched words borrow a neighbour's time."""
    tokens = text.split()
    times = []
    for item in timed or []:
        raw = item.get("word") or item.get("text") or ""
        try:
            start, end = float(item["start"]), float(item["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if norm(raw):
            times.append((norm(raw), start, end))
    if not tokens:
        return []
    if not times:
        step = seconds / len(tokens)
        return [Word(t, offset + i * step, offset + (i + 1) * step) for i, t in enumerate(tokens)]

    spoken = [(i, norm(t)) for i, t in enumerate(tokens) if norm(t)]
    found: dict[int, tuple[float, float]] = {}
    matcher = SequenceMatcher(None, [n for _, n in spoken], [t[0] for t in times], autojunk=False)
    for block in matcher.get_matching_blocks():
        for k in range(block.size):
            _, start, end = times[block.b + k]
            found[spoken[block.a + k][0]] = (start, end)
    words, last = [], times[0][1]
    for i, token in enumerate(tokens):
        start, end = found.get(i, (last, last))
        words.append(Word(token, offset + start, offset + end))
        last = end
    return words


class Transcript:
    def __init__(self, words: list[Word]):
        self.words = words
        self._index()

    def _index(self) -> None:
        self._norm: list[str] = []
        self._pos: list[int] = []
        for i, word in enumerate(self.words):
            for part in norm_words(word.text):
                self._norm.append(part)
                self._pos.append(i)
        self._joined = " " + " ".join(self._norm) + " "

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    def find(self, quote: str) -> tuple[int, int] | None:
        """Word range (inclusive) where the quote was said, or None if it was not."""
        wanted = norm_words(quote)
        if not wanted:
            return None
        at = self._joined.find(" " + " ".join(wanted) + " ")
        if at < 0:
            return None
        first = self._joined[: at + 1].count(" ") - 1
        return self._pos[first], self._pos[first + len(wanted) - 1]

    def when(self, quote: str) -> tuple[float, float] | None:
        span = self.find(quote)
        return (self.words[span[0]].start, self.words[span[1]].end) if span else None

    def paragraphs(self, max_words: int = 90) -> list[dict]:
        """Readable paragraphs with a start time, broken at sentence ends."""
        out: list[dict] = []
        current: list[Word] = []
        for i, word in enumerate(self.words):
            current.append(word)
            ends = word.text.rstrip("\"'\u201d\u2019").endswith((".", "?", "!"))
            gap = i + 1 < len(self.words) and self.words[i + 1].start - word.end > 1.2
            if (ends and (len(current) >= max_words * 0.6 or (gap and len(current) > 15))) or len(
                current
            ) >= max_words * 2:
                out.append({"t": round(current[0].start, 1), "text": " ".join(w.text for w in current)})
                current = []
        if current:
            out.append({"t": round(current[0].start, 1), "text": " ".join(w.text for w in current)})
        return out

    def correct(self, fixes: list[dict], glossary: list[str]) -> list[dict]:
        """Apply suggested spelling fixes. Only an exact glossary term may be put in."""
        allowed = {g.strip() for g in glossary if g.strip()}
        applied = []
        for fix in fixes:
            find, replace = fix.get("find", "").strip(), fix.get("replace", "").strip()
            size = len(norm_words(find))
            if replace not in allowed or not 1 <= size <= 5:
                continue
            # "Obi" -> "Obi Nwosu" would add words that were not said, not fix a mishearing.
            if f" {' '.join(norm_words(find))} " in f" {' '.join(norm_words(replace))} ":
                continue
            count = search_from = 0
            while (span := self._find_from(find, search_from)) is not None:
                a, b = span
                old = self.words[a : b + 1]
                tail = re.search(r"(?:['\u2019]s)?[^\w\s]*$", old[-1].text)
                merged = Word(replace + (tail.group(0) if tail else ""), old[0].start, old[-1].end)
                self.words[a : b + 1] = [merged]
                self._index()
                search_from = a + 1
                count += 1
            if count:
                applied.append({"from": find, "to": replace, "count": count})
        return applied

    def _find_from(self, phrase: str, start_word: int) -> tuple[int, int] | None:
        wanted = norm_words(phrase)
        size = len(wanted)
        for i in range(len(self._norm) - size + 1):
            if self._pos[i] >= start_word and self._norm[i : i + size] == wanted:
                return self._pos[i], self._pos[i + size - 1]
        return None


QUOTED = re.compile(r"[\u201c\"]([^\u201c\u201d\"]{1,600})[\u201d\"]")


def quoted_passages(text: str, min_words: int = 4) -> list[str]:
    """Passages in quotation marks long enough to be a claim about what was said."""
    return [q for q in QUOTED.findall(text) if len(norm_words(q)) >= min_words]
