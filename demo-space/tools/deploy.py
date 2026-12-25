"""Publish to a Hugging Face Space: python tools/deploy.py OWNER/NAME [--gpu]"""

import shutil
import sys
import tempfile
from pathlib import Path

from huggingface_hub import HfApi

here = Path(__file__).resolve().parent.parent
space, gpu = sys.argv[1], "--gpu" in sys.argv
with tempfile.TemporaryDirectory() as tmp:
    out = Path(tmp) / "space"
    skip = shutil.ignore_patterns("__pycache__")
    for name in ("pipeline", "static"):
        shutil.copytree(here / name, out / name, ignore=skip)
    shutil.copytree(here.parent / "prompts", out / "prompts")
    for name in ("app.py", "README.md", "requirements.txt"):
        shutil.copy(here / name, out / name)
    if gpu:
        with (out / "requirements.txt").open("a", encoding="utf-8") as f:
            f.write((here / "requirements-zerogpu.txt").read_text(encoding="utf-8"))
    HfApi().upload_folder(repo_id=space, repo_type="space", folder_path=out, delete_patterns=["*"], commit_message="Publish")
print("Published", space)
