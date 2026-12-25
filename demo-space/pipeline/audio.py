"""Shrink, measure and split audio with the bundled ffmpeg."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import imageio_ffmpeg

from .config import UserError

CHUNK_SECONDS = 20 * 60
SEARCH_SECONDS = 60


def _run(args: list[str], timeout: int = 900) -> str:
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-nostdin", *args]
    try:
        done = subprocess.run(
            cmd, check=False, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise UserError("This file took too long to read. Try exporting it as MP3 first.") from exc
    if done.returncode:
        raise UserError("We couldn't read any audio in this file. Try an MP3, M4A, WAV or MP4.")
    return done.stderr


def _seconds(stamp: str) -> float:
    h, m, s = stamp.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def prepare(source: Path, folder: Path, max_seconds: float) -> tuple[Path, float]:
    """Convert to small mono MP3. Returns the file and its length in seconds.

    Reads at most a little over the limit, so an enormous file cannot tie up the server.
    """
    out = folder / "audio.mp3"
    log = _run(
        # "file:" plus the protocol list stops a crafted playlist from reaching other files or URLs.
        ["-protocol_whitelist", "file", "-i", f"file:{source}", "-t", str(max_seconds + 5)]
        + ["-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000", "-b:a", "32k", str(out)]
    )
    times = re.findall(r"time=(\d+:\d\d:\d\d(?:\.\d+)?)", log)
    seconds = _seconds(times[-1]) if times else 0.0
    if seconds < 1:
        raise UserError("This recording is empty.")
    if seconds > max_seconds:
        raise UserError(f"This recording is longer than {int(max_seconds // 60)} minutes.")
    return out, seconds


def cut_points(seconds: float, silences: list[float], chunk: float = CHUNK_SECONDS) -> list[float]:
    """Choose cuts about every `chunk` seconds, moved to the nearest pause."""
    cuts: list[float] = []
    target = chunk
    while target < seconds - SEARCH_SECONDS:
        near = [s for s in silences if abs(s - target) <= SEARCH_SECONDS]
        cut = min(near, key=lambda s: abs(s - target)) if near else target
        cuts.append(cut)
        target = cut + chunk
    return cuts


def split(audio: Path, seconds: float, folder: Path) -> list[tuple[Path, float]]:
    """Split at pauses. Returns (file, start time) pairs."""
    if seconds <= CHUNK_SECONDS + SEARCH_SECONDS:
        return [(audio, 0.0)]
    log = _run(["-i", str(audio), "-af", "silencedetect=noise=-32dB:d=0.35", "-f", "null", "-"])
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", log)]
    ends = [float(x) for x in re.findall(r"silence_end: (-?[\d.]+)", log)]
    pauses = [(a + b) / 2 for a, b in zip(starts, ends, strict=False)]
    edges = [0.0, *cut_points(seconds, pauses), seconds]
    parts = []
    for i, (a, b) in enumerate(zip(edges, edges[1:], strict=False)):
        part = folder / f"part{i}.mp3"
        _run(["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(audio)]
             + ["-ac", "1", "-ar", "16000", "-b:a", "32k", str(part)])
        parts.append((part, a))
    return parts
