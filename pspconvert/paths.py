"""Locate the ffmpeg/ffprobe binaries used by the converter."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

# Source checkout: <root>/PSPConverter/pspconvert/paths.py
# Frozen build: PyInstaller points __file__ inside the bundle, so use the exe.
if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
else:
    APP_DIR = Path(__file__).resolve().parent.parent
    BUNDLE_DIR = APP_DIR

ROOT_DIR = APP_DIR.parent

# Avoid a console window flashing up for every subprocess on Windows.
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def _search_bases() -> list[Path]:
    bases: list[Path] = []
    env = os.environ.get("FFMPEG_PATH")
    if env:
        p = Path(env).expanduser()
        bases.append(p if p.is_dir() else p.parent)
    # BUNDLE_DIR holds the copy shipped with a frozen build; APP_DIR lets the
    # user override it by dropping a new ffmpeg folder next to the exe.
    for base in (BUNDLE_DIR, APP_DIR, ROOT_DIR, Path.cwd()):
        if base not in bases:
            bases.append(base)
    return bases


def _find(name: str) -> Path | None:
    exe = name + (".exe" if os.name == "nt" else "")
    for base in _search_bases():
        for candidate in (
            base / "ffmpeg" / "bin" / exe,
            base / "bin" / exe,
            base / exe,
        ):
            if candidate.is_file():
                return candidate
    found = shutil.which(name)
    return Path(found) if found else None


FFMPEG = _find("ffmpeg")
FFPROBE = _find("ffprobe")


def missing_tools() -> list[str]:
    missing = []
    if FFMPEG is None:
        missing.append("ffmpeg")
    if FFPROBE is None:
        missing.append("ffprobe")
    return missing
