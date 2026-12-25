"""Cohere Transcribe 2 on Hugging Face ZeroGPU. Imported when ENGINE=gpu or PUBLIC_SPEECH=zerogpu."""

from __future__ import annotations

import spaces
import torch
from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

MODEL_ID = "CohereLabs/cohere-transcribe-2.0"
processor = AutoProcessor.from_pretrained(MODEL_ID)
model = AutoModelForSpeechSeq2Seq.from_pretrained(MODEL_ID, device_map="cuda", dtype=torch.bfloat16)


def _duration(path: str, language: str | None, seconds: float) -> int:
    # Visitors without a login have about two minutes a day, so ask for as little as is safe.
    return int(min(110, 25 + seconds / 30))


@spaces.GPU(duration=_duration)
def transcribe(path: str, language: str | None, seconds: float) -> dict:
    inputs = processor.apply_transcription_request(path, language=language).to(
        model.device, dtype=model.dtype
    )
    outputs = model.generate(**inputs, return_alignment_logits=True)
    index = inputs["audio_chunk_index"]
    texts = processor.decode(outputs.sequences, skip_special_tokens=True, audio_chunk_index=index)
    aligned = processor.align_word_timestamps(
        texts, outputs.alignment_logits, inputs["attention_mask"],
        language=language, audio_chunk_index=index,
    )
    words = [
        {"word": c["text"], "start": float(c["timestamp"][0]), "end": float(c["timestamp"][1])}
        for c in aligned[0]["chunks"]
        if c.get("timestamp") and None not in c["timestamp"]
    ]
    return {"text": texts[0], "words": words}
