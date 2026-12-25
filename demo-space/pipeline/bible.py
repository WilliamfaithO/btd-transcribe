"""Find Bible references and catch ones that cannot exist."""

from __future__ import annotations

import re

_BOOKS = """Genesis 50|Exodus 40|Leviticus 27|Numbers 36|Deuteronomy 34|Joshua 24|Judges 21|Ruth 4
1 Samuel 31|2 Samuel 24|1 Kings 22|2 Kings 25|1 Chronicles 29|2 Chronicles 36|Ezra 10|Nehemiah 13
Esther 10|Job 42|Psalms 150|Proverbs 31|Ecclesiastes 12|Song of Solomon 8|Isaiah 66|Jeremiah 52
Lamentations 5|Ezekiel 48|Daniel 12|Hosea 14|Joel 3|Amos 9|Obadiah 1|Jonah 4|Micah 7|Nahum 3
Habakkuk 3|Zephaniah 3|Haggai 2|Zechariah 14|Malachi 4|Matthew 28|Mark 16|Luke 24|John 21|Acts 28
Romans 16|1 Corinthians 16|2 Corinthians 13|Galatians 6|Ephesians 6|Philippians 4|Colossians 4
1 Thessalonians 5|2 Thessalonians 3|1 Timothy 6|2 Timothy 4|Titus 3|Philemon 1|Hebrews 13|James 5
1 Peter 5|2 Peter 3|1 John 5|2 John 1|3 John 1|Jude 1|Revelation 22"""
CHAPTERS = {
    e.rsplit(" ", 1)[0]: int(e.rsplit(" ", 1)[1]) for e in _BOOKS.replace("\n", "|").split("|")
}
_ALIASES = {"Psalm": "Psalms", "Song of Songs": "Song of Solomon", "Revelations": "Revelation"}
_ORDINALS = {"first": "1", "second": "2", "third": "3", "i": "1", "ii": "2", "iii": "3",
             "1st": "1", "2nd": "2", "3rd": "3"}

_names = sorted({re.sub(r"^\d ", "", b) for b in CHAPTERS} | set(_ALIASES), key=len, reverse=True)
# Verse is required: "Mark 5" or "Job 3" in running text is too often not a reference.
REFERENCE = re.compile(
    r"\b(?:(first|second|third|1st|2nd|3rd|iii|ii|i|[123])\s+)?(" + "|".join(_names) + r")\s+"
    r"(\d{1,3})\s*:\s*(\d{1,3})(?:\s*[-\u2013]\s*(\d{1,3}))?",
    re.IGNORECASE,
)


def find_references(text: str) -> list[dict]:
    out = []
    for m in REFERENCE.finditer(text):
        ordinal, name, chapter, verse, to = m.groups()
        title = next(n for n in _names if n.lower() == name.lower())
        title = _ALIASES.get(title, title)
        number = _ORDINALS.get((ordinal or "").lower(), ordinal or "")
        book = f"{number} {title}" if f"{number} {title}" in CHAPTERS else title
        label = "Psalm" if book == "Psalms" else book
        out.append(
            {
                "reference": f"{label} {int(chapter)}:{int(verse)}" + (f"-{int(to)}" if to else ""),
                "chapter_key": f"{book} {int(chapter)}",
                "real": book in CHAPTERS and 1 <= int(chapter) <= CHAPTERS[book],
            }
        )
    return out
