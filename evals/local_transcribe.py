"""Free transcription on this computer. The audio never leaves it.

    python evals/local_transcribe.py "evals/recordings/talk.mp3" [language]

Needs `faster-whisper` and `imageio-ffmpeg`. Saves after every 5 minutes of audio, so if the
power goes off, run the same command again and it carries on from there.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from faster_whisper import WhisperModel

RATE, CHUNK = 16000, 300
source, language = Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None
out = Path(__file__).parent / "results" / f"{source.stem}.words.json"
out.parent.mkdir(exist_ok=True)
state = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {"next": 0.0, "words": []}
names = source.with_name(f"{source.stem}.glossary.txt")
hint = ", ".join(names.read_text(encoding="utf-8").split("\n"))[:600] if names.exists() else None

raw = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(source), "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"],
                     capture_output=True, check=True).stdout
audio = np.frombuffer(raw, np.int16)
total = len(audio) / RATE
model = WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=3)
while state["next"] < total - 1:
    start, began = state["next"], time.time()
    piece = audio[int(start * RATE):int((start + CHUNK) * RATE)].astype(np.float32) / 32768
    segments, info = model.transcribe(piece, beam_size=2, word_timestamps=True, vad_filter=True, language=language, hotwords=hint)
    segments = list(segments)
    last = start + CHUNK >= total
    # The final sentence may be cut by the chunk edge, so it is heard again in the next chunk.
    keep = segments if last or len(segments) < 2 else segments[:-1]
    state["words"] += [{"word": w.word.strip(), "start": round(start + w.start, 2), "end": round(start + w.end, 2)} for s in keep for w in s.words]
    state["next"] = total if last else start + (segments[-1].start if len(segments) > 1 else CHUNK)
    temp = out.with_suffix(".tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, out)
    print(f"{state['next'] / 60:.1f} of {total / 60:.1f} min, {len(state['words'])} words, {time.time() - began:.0f}s", flush=True)
print("Finished:", out)
