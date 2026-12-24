"""Every clip, line and sound of the page and the demo decodes from its first to its last frame (needs ffmpeg)."""

from __future__ import annotations

import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SLOWEST = 120  # seconds for one file
KINDS = {".mp4", ".mp3", ".wav", ".m4a", ".ogg", ".webm"}


def media_files(root: Path) -> list[Path]:
    folders = (root / "src" / "ducklet" / "ui" / "assets", root / "docs")
    return sorted(p for folder in folders for p in folder.rglob("*") if p.suffix in KINDS)


def fault(ffmpeg: str, path: Path) -> str:
    command = [ffmpeg, "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-"]
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=SLOWEST)
    except subprocess.TimeoutExpired:
        return f"{path.name}: not decoded after {SLOWEST} s"
    words = (done.stderr.strip() or f"exit code {done.returncode}").splitlines()
    return f"{path.name}: {words[0]}" if done.returncode or done.stderr.strip() else ""


def check_media(root: Path, needed: bool = False) -> list[str]:
    """The files that do not decode, with the reason. Without ffmpeg nothing is decoded, which is a fault when `needed`:
    asked for by name, or on GitHub, where the recordings of four friends are decoded nowhere else."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        words = "no clip and no recording was decoded: ffmpeg is not installed"
        print(f"media: skipped, {words}")
        return [f"media: {words}"] if needed else []
    files = media_files(root)
    with ThreadPoolExecutor(4) as pool:
        faults = [f for f in pool.map(lambda path: fault(ffmpeg, path), files) if f]
    print(f"media: {len(files)} files decoded, {len(faults)} with a fault")
    return faults
