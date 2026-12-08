"""Subtitle helpers: extract to ASS, normalise the canvas, build force_style."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .paths import NO_WINDOW


def build_force_style(
    font: str,
    size: int,
    colour: tuple[int, int, int],
    outline: int,
    shadow: int,
    margin: int,
) -> str:
    """ASS colour is &HAABBGGRR (opaque)."""
    red, green, blue = colour
    primary = f"&H00{blue:02X}{green:02X}{red:02X}"
    font = re.sub(r"[,']", " ", font).strip() or "Arial"
    parts = [
        f"FontName={font}",
        f"FontSize={size}",
        f"PrimaryColour={primary}",
        "OutlineColour=&H00000000",
        "BackColour=&H80000000",
        "BorderStyle=1",
        f"Outline={outline}",
        f"Shadow={shadow}",
        "Alignment=2",
        f"MarginV={margin}",
        "MarginL=30",
        "MarginR=30",
    ]
    return ",".join(parts)


def extract_to_ass(src: Path, ordinal: int | None, out: Path, ffmpeg: Path) -> None:
    """Convert a text subtitle stream (or an external file) to ASS."""
    cmd = [
        str(ffmpeg), "-hide_banner", "-loglevel", "error", "-y", "-nostdin",
        "-i", str(src),
    ]
    if ordinal is not None:
        cmd += ["-map", f"0:s:{ordinal}"]
    cmd += ["-c:s", "ass", "-f", "ass", str(out)]
    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8",
        errors="replace", creationflags=NO_WINDOW,
    )
    if proc.returncode != 0 or not out.is_file():
        raise RuntimeError(proc.stderr.strip() or "Could not extract the subtitle track")


def _set_key(text: str, key: str, value: str) -> str:
    pattern = re.compile(rf"^{re.escape(key)}:.*$", re.MULTILINE)
    if pattern.search(text):
        return pattern.sub(f"{key}: {value}", text, count=1)
    return text.replace("[Script Info]", f"[Script Info]\n{key}: {value}", 1)


def normalise_ass(path: Path, width: int, height: int) -> None:
    """Make the subtitle canvas match the output size so the style scales at 1:1."""
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    text = _set_key(text, "PlayResX", str(width))
    text = _set_key(text, "PlayResY", str(height))
    text = _set_key(text, "ScaledBorderAndShadow", "yes")
    text = _set_key(text, "WrapStyle", "0")
    path.write_text(text, encoding="utf-8")
