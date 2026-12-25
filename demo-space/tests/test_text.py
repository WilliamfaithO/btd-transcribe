from fakes import GOOD_QUOTE, SERMON, timed

from pipeline import bible, email_html
from pipeline.transcript import Transcript, align, quoted_passages


def make(text=SERMON, words=None):
    return Transcript(align(text, timed(text) if words is None else words, 0, 60))


def test_quote_must_match_word_for_word():
    t = make()
    assert t.find("peace is KNOWING who is in the boat") is not None
    assert t.find("Peace is knowing who was in the boat") is None
    assert t.find("is knowing who is in the bo") is None
    assert t.find("") is None


def test_quote_time_points_at_the_words():
    t = make()
    start, end = t.when(GOOD_QUOTE)
    first, last = int(start / 0.5), int(end / 0.5)
    assert " ".join(SERMON.split()[first:last]) == GOOD_QUOTE


def test_align_survives_missing_and_different_timed_words():
    words = timed("one two three four five")
    del words[2]
    out = align("One, two three - four five!", words, offset=100)
    assert [w.text for w in out] == ["One,", "two", "three", "-", "four", "five!"]
    assert out[0].start == 100
    assert out[4].start == 101.5
    assert all(a.start <= b.start for a, b in zip(out, out[1:], strict=False))


def test_align_without_any_times_spreads_evenly():
    out = align("a b c d", [], offset=10, seconds=8)
    assert [w.start for w in out] == [10, 12, 14, 16]


def test_corrections_only_insert_glossary_terms():
    t = make()
    fixes = [
        {"find": "Okon kwo", "replace": "Okonkwo"},
        {"find": "the storm", "replace": "the devil"},
        {"find": "not said", "replace": "Okonkwo"},
        {"find": "", "replace": "Okonkwo"},
    ]
    assert t.correct(fixes, ["Okonkwo"]) == [{"from": "Okon kwo", "to": "Okonkwo", "count": 1}]
    assert "grandmother Okonkwo used" in t.text
    assert "the devil" not in t.text


def test_correction_keeps_punctuation_and_does_not_add_words():
    t = make("We met Pastor Addy, and Addy's wife. Obi came.")
    t.correct([{"find": "Addy", "replace": "Ade"}, {"find": "Obi", "replace": "Obi Nwosu"}], ["Ade", "Obi Nwosu"])
    assert t.text == "We met Pastor Ade, and Addy's wife. Obi came."


def test_paragraphs_keep_every_word():
    t = make(SERMON * 5)
    assert " ".join(p["text"] for p in t.paragraphs()) == t.text


def test_quoted_passages_ignore_short_scare_quotes():
    assert quoted_passages('He said \u201cgo home\u201d and "this is a longer passage" too') == ["this is a longer passage"]


def test_bible_references():
    found = {r["reference"]: r["real"] for r in bible.find_references(
        "See First Corinthians 13:4-7, psalm 23:1, 2 Peter 9:1, Jude 1:3, Song of Songs 2:4 and John 3:16. In Mark 5 people came."
    )}
    assert found == {
        "1 Corinthians 13:4-7": True, "Psalm 23:1": True, "2 Peter 9:1": False,
        "Jude 1:3": True, "Song of Solomon 2:4": True, "John 3:16": True,
    }


def test_email_escapes_everything_and_rejects_bad_colour():
    nasty = "<script>alert(1)</script>"
    out = email_html.render(
        {"subject": nasty, "preheader": nasty, "headline": nasty,
         "blocks": [{"type": k, "text": nasty, "reference": nasty} for k in ("paragraph", "quote", "scripture", "action")]},
        nasty, 'red" onload="x',
    )
    assert "<script" not in out and "onload" not in out


def test_header_text_is_readable_on_any_colour():
    assert email_html.text_on("#ffffff") == "#1a1a1a"
    assert email_html.text_on("#ffd54a") == "#1a1a1a"
    assert email_html.text_on("#1f4e79") == "#ffffff"
