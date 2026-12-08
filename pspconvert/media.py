"""Probe video files with ffprobe and describe their streams."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .paths import FFPROBE, NO_WINDOW

VIDEO_EXTS = {
    ".mp4", ".m4v", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm",
    ".ts", ".m2ts", ".mts", ".mpg", ".mpeg", ".vob", ".ogv", ".3gp", ".divx",
}
SUB_EXTS = {".srt", ".ass", ".ssa", ".vtt", ".sub"}

BITMAP_SUB_CODECS = {
    "hdmv_pgs_subtitle", "dvd_subtitle", "dvb_subtitle", "xsub", "dvb_teletext",
}

_LANGS = {
    "eng": "English", "jpn": "Japanese", "spa": "Spanish", "fre": "French",
    "fra": "French", "ger": "German", "deu": "German", "ita": "Italian",
    "por": "Portuguese", "rus": "Russian", "chi": "Chinese", "zho": "Chinese",
    "kor": "Korean", "ara": "Arabic", "hin": "Hindi", "dut": "Dutch",
    "nld": "Dutch", "pol": "Polish", "swe": "Swedish", "nor": "Norwegian",
    "dan": "Danish", "fin": "Finnish", "tur": "Turkish", "und": "",
}


def lang_name(code: str) -> str:
    code = (code or "").strip().lower()
    return _LANGS.get(code, code.upper() if code else "")


@dataclass
class AudioStream:
    ordinal: int
    index: int
    codec: str
    language: str = ""
    title: str = ""
    channels: int = 2
    default: bool = False


@dataclass
class SubStream:
    ordinal: int
    index: int
    codec: str
    language: str = ""
    title: str = ""
    default: bool = False

    @property
    def bitmap(self) -> bool:
        return self.codec in BITMAP_SUB_CODECS


@dataclass
class MediaInfo:
    path: Path
    duration: float = 0.0
    width: int = 0
    height: int = 0
    video_codec: str = ""
    fps: float = 0.0
    size: int = 0
    audio: list[AudioStream] = field(default_factory=list)
    subs: list[SubStream] = field(default_factory=list)


def _ratio(value: str) -> float:
    try:
        if "/" in value:
            num, den = value.split("/", 1)
            return float(num) / float(den) if float(den) else 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _tag(stream: dict, key: str) -> str:
    tags = stream.get("tags") or {}
    return str(tags.get(key, "") or "")


def probe(path: Path) -> MediaInfo:
    if FFPROBE is None:
        raise RuntimeError("ffprobe was not found")
    cmd = [
        str(FFPROBE), "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ]
    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8",
        errors="replace", creationflags=NO_WINDOW,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "ffprobe could not read the file")
    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Could not parse ffprobe output: {exc}") from exc

    fmt = data.get("format") or {}
    streams = data.get("streams") or []

    info = MediaInfo(path=path)
    info.duration = _ratio(fmt.get("duration", "0"))
    try:
        info.size = int(fmt.get("size", 0))
    except (TypeError, ValueError):
        info.size = 0

    audio_ord = 0
    sub_ord = 0
    for stream in streams:
        kind = stream.get("codec_type")
        disp = stream.get("disposition") or {}
        is_default = bool(disp.get("default"))
        if kind == "video" and not info.video_codec and not disp.get("attached_pic"):
            info.video_codec = str(stream.get("codec_name", ""))
            info.width = int(stream.get("width") or 0)
            info.height = int(stream.get("height") or 0)
            info.fps = _ratio(stream.get("avg_frame_rate", "0"))
        elif kind == "audio":
            info.audio.append(AudioStream(
                ordinal=audio_ord,
                index=int(stream.get("index", 0)),
                codec=str(stream.get("codec_name", "")),
                language=_tag(stream, "language"),
                title=_tag(stream, "title"),
                channels=int(stream.get("channels") or 2),
                default=is_default,
            ))
            audio_ord += 1
        elif kind == "subtitle":
            info.subs.append(SubStream(
                ordinal=sub_ord,
                index=int(stream.get("index", 0)),
                codec=str(stream.get("codec_name", "")),
                language=_tag(stream, "language"),
                title=_tag(stream, "title"),
                default=is_default,
            ))
            sub_ord += 1

    if info.duration <= 0:
        durations = [_ratio(s.get("duration", "0")) for s in streams]
        info.duration = max(durations or [0.0])
    return info


def external_subtitle(path: Path) -> Path | None:
    """Return a subtitle sitting next to the video with the same base name."""
    for ext in (".srt", ".ass", ".ssa", ".vtt"):
        candidate = path.with_suffix(ext)
        if candidate.is_file() and candidate != path:
            return candidate
    return None


def hhmmss(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def human_size(num: int) -> str:
    value = float(num)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"
