import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg
import pytest

sys.path.insert(0, str(Path(__file__).parent))

from pipeline.config import Settings


@pytest.fixture(scope="session")
def tone(tmp_path_factory):
    """Make a short WAV of beeps with pauses."""

    def make(seconds):
        out = tmp_path_factory.mktemp("audio") / f"{seconds}.wav"
        source = f"aevalsrc='0.3*sin(880*PI*t)*lt(mod(t,10),9)':s=16000:d={seconds}"
        subprocess.run(
            [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-f", "lavfi", "-i", source, str(out)],
            check=True, capture_output=True,
        )
        return out

    return make


@pytest.fixture
def settings(tmp_path):
    return Settings(
        gateway_key="g", openrouter_key="o", access_codes=("grace-2026",), data_dir=tmp_path,
        public_daily=3, visitor_daily=2, pilot_daily=2,
    )
