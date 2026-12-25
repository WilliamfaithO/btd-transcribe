from pipeline.thread import fit_thread, x_length


def test_counts_like_x():
    assert x_length("abc") == 3
    assert x_length("\U0001f399") == 2
    assert x_length("see https://example.com/a/very/long/address/indeed") == 4 + 23


def test_short_posts_are_untouched():
    assert fit_thread(["One.", " Two. ", ""]) == ["One.", "Two."]


def test_long_posts_split_at_sentences_and_lose_nothing():
    post = " ".join(f"This is sentence number {n}, and it says a little more." for n in range(12))
    parts = fit_thread([post])
    assert len(parts) > 1 and all(x_length(p) <= 280 and p.endswith(".") for p in parts)
    assert " ".join(parts) == post


def test_one_endless_sentence_still_fits():
    post = "word " * 150
    parts = fit_thread([post])
    assert all(x_length(p) <= 280 for p in parts)
    assert " ".join(parts).split() == post.split()
