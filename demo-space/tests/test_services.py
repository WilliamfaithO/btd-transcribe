import json
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fakes import SERMON, client, fake_speech, timed

from pipeline import audio, llm, speech
from pipeline.config import Settings, UserError
from pipeline.limits import Limits
from pipeline.llm import Gateway, Meter
from pipeline.speech import OpenRouterSpeech, SpeechFailed, transcribe

# --- limits ---

def test_access_code(settings):
    limits = Limits(settings)
    assert limits.is_pilot(" grace-2026 ") is True
    assert limits.is_pilot("") is False
    with pytest.raises(UserError, match="access code"):
        limits.is_pilot("grace-2027")


def test_no_codes_configured_means_no_pilots(tmp_path):
    with pytest.raises(UserError):
        Limits(Settings(access_codes=(), data_dir=tmp_path)).is_pilot("anything")


def test_caps_hold_across_restart_and_do_not_store_addresses(settings):
    Limits(settings).take(False, "1.1.1.1")
    Limits(settings).take(False, "1.1.1.1")
    with pytest.raises(UserError, match="today's limit"):
        Limits(settings).take(False, "1.1.1.1")
    Limits(settings).take(False, "2.2.2.2")
    with pytest.raises(UserError, match="full for today"):
        Limits(settings).take(False, "3.3.3.3")
    Limits(settings).take(True, "grace-2026")  # pilots are not blocked by the public cap
    stored = (settings.data_dir / "usage.json").read_text()
    assert "1.1.1.1" not in stored and "grace" not in stored


def test_cap_is_exact_under_parallel_requests(settings):
    limits = Limits(settings)

    def attempt(i):
        try:
            limits.take(False, f"visitor{i}")
            return 1
        except UserError:
            return 0

    with ThreadPoolExecutor(16) as pool:
        assert sum(pool.map(attempt, range(40))) == settings.public_daily


def test_weak_codes_and_misplaced_keys_are_ignored(monkeypatch):
    monkeypatch.setenv("ACCESS_CODES", "short, vck_abcdefghijklmnop, grace-9f3k2m7q")
    assert Settings().access_codes == ("grace-9f3k2m7q",)


def test_abandoned_uploads_are_swept(tmp_path):
    import os
    import time

    import app

    for name, age in (("old", 5 * 3600), ("new", 60)):
        (tmp_path / name).mkdir()
        f = tmp_path / name / "audio.ogg"
        f.write_text("x")
        os.utime(f, (time.time() - age,) * 2)
    assert app.sweep(tmp_path) == 1
    assert (tmp_path / "new" / "audio.ogg").exists()


def test_showcase_settings(monkeypatch):
    monkeypatch.setenv("SHOWCASE", "true")
    monkeypatch.setenv("CONTACT_URL", "javascript:alert(1)")
    assert Settings().showcase and Settings().contact_url == ""
    monkeypatch.setenv("CONTACT_URL", "https://example.com/form")
    assert Settings().contact_url == "https://example.com/form"


# --- audio ---

def test_prepare_shrinks_and_measures(tone, tmp_path):
    out, seconds = audio.prepare(tone(30), tmp_path, 60)
    assert abs(seconds - 30) < 0.5
    assert out.stat().st_size < 30 * 32000 / 8 * 1.2


def test_prepare_refuses_long_and_unreadable(tone, tmp_path):
    with pytest.raises(UserError, match="longer than 1 minutes"):
        audio.prepare(tone(90), tmp_path, 60)
    fake = tmp_path / "x.mp3"
    fake.write_text("not audio")
    with pytest.raises(UserError, match="couldn't read"):
        audio.prepare(fake, tmp_path, 60)


def test_playlist_cannot_read_from_the_network(tmp_path):
    sneaky = tmp_path / "x.m3u8"
    sneaky.write_text("#EXTM3U\n#EXTINF:10,\nhttp://127.0.0.1:9/a.ts\n#EXT-X-ENDLIST\n")
    with pytest.raises(UserError):
        audio.prepare(sneaky, tmp_path, 60)


def test_split_cuts_in_pauses(tone, tmp_path, monkeypatch):
    monkeypatch.setattr(audio, "CHUNK_SECONDS", 60)
    monkeypatch.setattr(audio.cut_points, "__defaults__", (60,))
    small, seconds = audio.prepare(tone(200), tmp_path, 600)
    parts = audio.split(small, seconds, tmp_path)
    assert parts[0][1] == 0 and len(parts) >= 2
    for _, start in parts[1:]:
        assert 9 <= start % 10 <= 10  # the beeps stop for the last second of every ten


def test_cut_points_without_silence():
    assert audio.cut_points(3700, [], 1200) == [1200, 2400, 3600]
    assert audio.cut_points(1230, [], 1200) == []


# --- speech ---

def run(settings, call, tone, **kw):
    args = {"language": "en", "glossary": [], "max_seconds": 600, "meter": Meter(), **kw}
    return transcribe(tone(30), settings, call, **args)


def test_backup_model_is_used_when_the_first_fails(settings, tone):
    def call(path, model, *rest):
        if "cohere" in model:
            raise SpeechFailed("HTTP 502")
        return fake_speech(path, model, *rest)

    transcript, _, used = run(settings, call, tone)
    assert used == ["microsoft/mai-transcribe-2.5"]
    assert transcript.text == SERMON


def test_unsupported_language_goes_straight_to_backup(settings, tone):
    asked = []

    def call(path, model, *rest):
        asked.append(model)
        return fake_speech(path, model, *rest)

    run(settings, call, tone, language="sw")
    assert asked == ["microsoft/mai-transcribe-2.5"]


def test_both_models_down_gives_a_plain_message(settings, tone):
    def call(*args):
        raise SpeechFailed("HTTP 500")

    with pytest.raises(UserError, match="isn't available right now"):
        run(settings, call, tone)


def test_silence_is_reported(settings, tone):
    with pytest.raises(UserError, match="enough speech"):
        run(settings, lambda *a: {"text": "", "words": []}, tone)


def test_long_recording_is_joined_in_order(settings, tone, monkeypatch):
    monkeypatch.setattr(audio, "CHUNK_SECONDS", 60)
    monkeypatch.setattr(audio.cut_points, "__defaults__", (60,))
    import time

    def call(path, model, *rest):
        index = int(path.stem.removeprefix("part"))
        time.sleep(0.2 if index == 0 else 0)  # the first part finishes last
        text = f"part{index} " + "word " * 30
        return {"text": text, "words": timed(text)}

    transcript, _, _ = transcribe(tone(200), settings, call, "en", [], 600, Meter())
    starts = [w.start for w in transcript.words]
    assert starts == sorted(starts)
    assert transcript.text.index("part0") < transcript.text.index("part1")
    assert next(w.start for w in transcript.words if w.text == "part1") > 50


def test_speech_request_shape(tmp_path):
    seen = {}

    def handler(request):
        seen["body"] = request.read()
        return httpx.Response(200, json={"text": "hi", "words": [], "usage": {"cost": 0.02}})

    clip = tmp_path / "a.mp3"
    clip.write_bytes(b"ID3xx")
    meter = Meter()
    call = OpenRouterSpeech("k", client(handler), pause=0)
    call(clip, "microsoft/mai-transcribe-2.5", "en", ["Okonkwo"], meter)
    assert b'name="keyterms[]"' in seen["body"] and b"verbose_json" in seen["body"] and b"ID3xx" in seen["body"]
    assert meter.dollars == 0.02
    call(clip, "cohere/transcribe-2", None, ["Okonkwo"], meter)
    assert b"keyterms" not in seen["body"] and b'name="language"' not in seen["body"]


def test_speech_retries_once_then_fails(tmp_path):
    clip = tmp_path / "a.mp3"
    clip.write_bytes(b"x")
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(503)

    with pytest.raises(SpeechFailed):
        OpenRouterSpeech("k", client(handler), pause=0)(clip, "m", None, [], Meter())
    assert len(calls) == 2


# --- writing service ---

def reply(content, **usage):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}], "usage": usage})


def ask(handler, meter=None):
    return Gateway("k", client(handler)).json("anthropic/claude-opus-5.6", [], "x", {}, meter or Meter())


def test_gateway_retries_busy_and_bad_json(monkeypatch):
    monkeypatch.setattr(llm, "_wait", lambda *a: None)
    replies = [httpx.Response(529), reply("not json"), reply('{"a": 1}')]
    assert ask(lambda r: replies.pop(0)) == {"a": 1}


def test_gateway_does_not_retry_a_refused_key(monkeypatch):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(401, json={"error": "secret detail"})

    with pytest.raises(UserError) as caught:
        ask(handler)
    assert len(calls) == 1 and "secret" not in str(caught.value)


def test_cost_counts_cached_tokens():
    meter = Meter()
    ask(lambda r: reply("{}", prompt_tokens=1_000_000, completion_tokens=100_000,
                        prompt_tokens_details={"cached_tokens": 500_000}), meter)
    assert meter.dollars == pytest.approx(2.0 + 0.2 + 2.0)


def test_request_body_is_valid_json_schema_mode():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.read()))
        return reply("{}")

    ask(handler)
    assert seen["response_format"]["type"] == "json_schema"
    assert speech.URL.startswith("https://") and llm.URL.startswith("https://")
