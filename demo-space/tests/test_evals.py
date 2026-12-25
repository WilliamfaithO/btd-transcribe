import importlib.util
import json
import shutil
from pathlib import Path

from fakes import FakeGateway, fake_speech


def test_both_comparisons_run_and_hide_names(tone, tmp_path, monkeypatch, settings):
    spec = importlib.util.spec_from_file_location("evals_run", Path(__file__).parents[2] / "evals" / "run.py")
    run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run)
    (tmp_path / "recordings").mkdir()
    shutil.copy(tone(30), tmp_path / "recordings" / "sunday.wav")
    (tmp_path / "recordings" / "sunday.glossary.txt").write_text("Okonkwo\n")
    monkeypatch.setattr(run, "HERE", tmp_path)
    monkeypatch.setattr(run, "OUT", tmp_path / "results")
    monkeypatch.setattr(run, "OpenRouterSpeech", lambda key: fake_speech)
    monkeypatch.setattr(run, "Gateway", lambda key: FakeGateway())
    run.compare_speech(settings)
    run.compare_writers(settings)
    page = (tmp_path / "results" / "blind-test.html").read_text(encoding="utf-8")
    assert not any(model in page or model.split("/")[1] in page for model in run.WRITERS)
    key = json.loads((tmp_path / "results" / "key.json").read_text(encoding="utf-8"))["key"]
    assert sorted(key["1a"][x] for x in "ABC") == sorted(run.WRITERS)
    assert "cohere/transcribe-2" in (tmp_path / "results" / "speech.html").read_text(encoding="utf-8")
