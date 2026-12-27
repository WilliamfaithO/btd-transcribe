"""Writing on Hugging Face ZeroGPU with an open model. Imported only when ENGINE=gpu.

Free to run: the time counts against each visitor's own daily GPU allowance.
"""

from __future__ import annotations

import spaces
import torch
from transformers import AutoModelForMultimodalLM, AutoProcessor

MODEL_ID = "google/gemma-4-12B-it"
processor = AutoProcessor.from_pretrained(MODEL_ID, padding_side="left")
model = AutoModelForMultimodalLM.from_pretrained(MODEL_ID, dtype=torch.bfloat16, device_map="cuda")


def _duration(chats: list[list[dict]], max_new_tokens: int) -> int:
    return min(110, 50 + 8 * len(chats))


@spaces.GPU(duration=_duration)
def generate(chats: list[list[dict]], max_new_tokens: int) -> list[str]:
    inputs = processor.apply_chat_template(
        chats, tokenize=True, return_dict=True, return_tensors="pt", padding=True,
        add_generation_prompt=True, enable_thinking=False,
    ).to(model.device)
    with torch.inference_mode():
        # Seven pieces each carry the whole transcript. Read in one go, a 26-minute recording ran out
        # of GPU memory, so read it in chunks. The model still sees every word.
        out = model.generate(
            **inputs, max_new_tokens=max_new_tokens, do_sample=True, temperature=0.7, top_p=0.95,
            prefill_chunk_size=2048,
        )
    return processor.batch_decode(out[:, inputs["input_ids"].shape[-1]:], skip_special_tokens=True)
