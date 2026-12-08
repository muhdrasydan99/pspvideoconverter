"""Build and run the PSP encoding pipeline (video, burned subtitles, thumbnail)."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from .media import MediaInfo
from .paths import NO_WINDOW
from .subtitles import build_force_style, extract_to_ass, normalise_ass

KNOWN_PROGRESS_KEYS = {
    "frame", "fps", "stream_0_0_q", "bitrate", "total_size", "out_time_us",
    "out_time_ms", "out_time", "dup_frames", "drop_frames", "speed", "progress",
}


@dataclass
class Settings:
    width: int = 480
    height: int = 272
    vbitrate: int = 800
    sharpen: bool = True
    fit: str = "pad"            # pad | crop | stretch
    audio_track: int = 0
    abitrate: int = 160
    sub_mode: str = "off"       # off | embedded | external
    sub_track: int = 0
    sub_file: str = ""
    font: str = "Arial"
    font_size: int = 15
    colour: tuple[int, int, int] = (255, 255, 255)
    outline: int = 1
    shadow: int = 0
    margin: int = 20
    out_dir: str = ""
    suffix: str = "_psp"
    thumb: bool = True
    thumb_time: int = 5


@dataclass
class Job:
    media: MediaInfo
    settings: Settings
    out_path: Path
    thumb_path: Path


@dataclass
class SubPlan:
    kind: str = "none"          # none | text | bitmap
    ass: Path | None = None
    track: int = 0
    note: str = ""


def _scale_chain(s: Settings) -> str:
    width, height = s.width, s.height
    if s.fit == "crop":
        chain = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase:"
            f"flags=lanczos,crop={width}:{height},setsar=1"
        )
    elif s.fit == "stretch":
        chain = f"scale={width}:{height}:flags=lanczos,setsar=1"
    else:
        chain = (
            f"scale={width}:{height}:force_original_aspect_ratio=decrease:"
            f"flags=lanczos,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1"
        )
    if s.sharpen:
        chain += ",unsharp=5:5:0.6:3:3:0.0"
    return chain


def _encoder_args(s: Settings) -> list[str]:
    maxrate = int(round(s.vbitrate * 1.25))
    bufsize = int(round(s.vbitrate * 1.875))
    return [
        "-c:v", "libx264",
        "-profile:v", "baseline",
        "-level", "3.0",
        "-pix_fmt", "yuv420p",
        "-bf", "0",
        "-refs", "1",
        "-color_primaries", "bt709",
        "-color_trc", "smpte170m",
        "-colorspace", "bt709",
        "-b:v", f"{s.vbitrate}k",
        "-maxrate", f"{maxrate}k",
        "-bufsize", f"{bufsize}k",
        "-video_track_timescale", "90000",
        "-c:a", "aac",
        "-b:a", f"{s.abitrate}k",
        "-ar", "48000",
        "-ac", "2",
        "-brand", "mp42",
        "-f", "mp4",
    ]


def build_command(job: Job, plan: SubPlan, ffmpeg: Path) -> list[str]:
    s = job.settings
    cmd = [
        str(ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-i", str(job.media.path),
    ]
    if plan.kind == "bitmap":
        # Mirrors the batch file's image-subtitle path exactly (no -sn here;
        # the graph pulls the subtitle stream itself).
        chain = _scale_chain(s)
        fc = (
            f"[0:v:0]{chain},format=yuv420p[v];"
            f"[0:s:{plan.track}]scale={s.width}:{s.height}:flags=lanczos[s];"
            f"[v][s]overlay=0:0:format=auto[out]"
        )
        cmd += ["-filter_complex", fc, "-map", "[out]"]
    else:
        cmd += ["-map", "0:v:0"]
    cmd += [
        "-map", f"0:a:{s.audio_track}?",
        "-dn", "-map_metadata", "-1",
    ]
    if plan.kind != "bitmap":
        cmd += ["-sn"]
    if plan.kind == "none":
        cmd += ["-vf", f"{_scale_chain(s)},format=yuv420p"]
    elif plan.kind == "text":
        style = build_force_style(
            s.font, s.font_size, tuple(s.colour), s.outline, s.shadow, s.margin
        )
        cmd += [
            "-vf",
            f"{_scale_chain(s)},subtitles=subs.ass:force_style='{style}',format=yuv420p",
        ]
    cmd += _encoder_args(s)
    cmd += ["-progress", "pipe:1", "-nostats", str(job.out_path)]
    return cmd


def build_thumb_command(job: Job, ffmpeg: Path) -> list[str]:
    seek = max(0, int(job.settings.thumb_time))
    if job.media.duration > 0:
        # Never seek past the end of a short clip.
        seek = min(seek, max(0, int(job.media.duration) - 1))
    return [
        str(ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-ss", f"{seek // 3600:02d}:{(seek % 3600) // 60:02d}:{seek % 60:02d}",
        "-i", str(job.media.path),
        "-frames:v", "1",
        "-vf",
        "scale=160:120:force_original_aspect_ratio=decrease:flags=lanczos,"
        "pad=160:120:(ow-iw)/2:(oh-ih)/2,setsar=1",
        "-q:v", "2", "-pix_fmt", "yuvj420p", "-f", "image2", "-update", "1",
        str(job.thumb_path),
    ]


def _hms_to_seconds(value: str) -> float:
    try:
        parts = value.split(":")
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except ValueError:
        pass
    return 0.0


class EncodeWorker(QThread):
    jobStarted = Signal(int)
    jobProgress = Signal(int, float, float, float)   # index, percent, speed, eta
    jobFinished = Signal(int, bool, str)
    allFinished = Signal()
    status = Signal(str)

    def __init__(self, jobs: list[Job], ffmpeg: Path, parent=None):
        super().__init__(parent)
        self.jobs = jobs
        self.ffmpeg = ffmpeg
        self._cancel = False
        self._proc: subprocess.Popen | None = None
        self._errors: list[str] = []

    # -- cancellation -------------------------------------------------
    def cancel(self) -> None:
        self._cancel = True
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    # -- pipeline -----------------------------------------------------
    def run(self) -> None:
        for index, job in enumerate(self.jobs):
            if self._cancel:
                break
            self.jobStarted.emit(index)
            try:
                ok, message = self._run_job(index, job)
            except Exception as exc:  # noqa: BLE001 - report anything to the UI
                ok, message = False, str(exc)
            self.jobFinished.emit(index, ok, message)
            if self._cancel:
                break
        self.allFinished.emit()

    def _run_job(self, index: int, job: Job) -> tuple[bool, str]:
        tmp = Path(tempfile.mkdtemp(prefix="pspconvert_"))
        try:
            plan = self._prepare_subs(job, tmp)
            if plan.note:
                self.status.emit(plan.note)
            cmd = build_command(job, plan, self.ffmpeg)
            self.status.emit(f"Encoding {job.media.path.name}")
            ok, message = self._run_ffmpeg(index, cmd, job.media.duration,
                                           cwd=tmp if plan.kind == "text" else None)
            if not ok:
                self._remove(job.out_path)
                return False, message
            if job.settings.thumb:
                self.status.emit("Writing thumbnail")
                thumb = subprocess.run(
                    build_thumb_command(job, self.ffmpeg),
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", creationflags=NO_WINDOW,
                )
                if thumb.returncode != 0:
                    # A missing .THM is not worth failing the whole file.
                    self.status.emit("Thumbnail failed (video is still fine)")
            return True, plan.note
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            self._proc = None

    def _prepare_subs(self, job: Job, tmp: Path) -> SubPlan:
        s = job.settings
        if s.sub_mode == "off":
            return SubPlan()
        if s.sub_mode == "external":
            source = Path(s.sub_file) if s.sub_file else None
            if source is None or not source.is_file():
                return SubPlan(note="External subtitle missing - encoding without subtitles")
            ass = tmp / "subs.ass"
            try:
                extract_to_ass(source, None, ass, self.ffmpeg)
                normalise_ass(ass, s.width, s.height)
            except Exception:  # noqa: BLE001 - never lose the video over subs
                return SubPlan(note="Subtitle file could not be read - encoding without subtitles")
            return SubPlan("text", ass)
        subs = job.media.subs
        if not subs:
            return SubPlan(note="This file has no subtitles - encoding without them")
        chosen = subs[s.sub_track] if 0 <= s.sub_track < len(subs) else None
        if chosen is None:
            texts = [sub for sub in subs if not sub.bitmap]
            chosen = texts[0] if texts else subs[0]
        if chosen.bitmap:
            return SubPlan("bitmap", track=chosen.ordinal,
                           note="Bitmap subtitles may not be positioned perfectly")
        ass = tmp / "subs.ass"
        try:
            extract_to_ass(job.media.path, chosen.ordinal, ass, self.ffmpeg)
            normalise_ass(ass, s.width, s.height)
        except Exception:  # noqa: BLE001 - tag extraction can be unreliable
            return SubPlan(note="Subtitle track could not be read - encoding without it")
        return SubPlan("text", ass)

    def _run_ffmpeg(self, index: int, cmd: list[str], duration: float,
                    cwd: Path | None) -> tuple[bool, str]:
        self._errors = []
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace",
            creationflags=NO_WINDOW, cwd=str(cwd) if cwd else None,
        )
        self._proc = proc
        current = 0.0
        speed = 0.0
        last_emit = 0.0
        try:
            assert proc.stdout is not None
            for raw in proc.stdout:
                line = raw.strip()
                if not line:
                    continue
                key, sep, value = line.partition("=")
                if sep and key in KNOWN_PROGRESS_KEYS:
                    if key == "out_time_us":
                        try:
                            current = int(value) / 1_000_000
                        except ValueError:
                            pass
                    elif key == "out_time_ms":
                        try:
                            current = int(value) / 1_000_000
                        except ValueError:
                            pass
                    elif key == "out_time":
                        current = max(current, _hms_to_seconds(value))
                    elif key == "speed":
                        try:
                            speed = float(value.rstrip("x"))
                        except ValueError:
                            pass
                    elif key == "progress" and value == "end":
                        current = duration
                    if duration > 0:
                        percent = max(0.0, min(100.0, current / duration * 100))
                        eta = (duration - current) / speed if speed > 0 else 0.0
                        now = time.time()
                        if now - last_emit >= 0.25 or percent >= 99.9:
                            self.jobProgress.emit(index, percent, speed, max(0.0, eta))
                            last_emit = now
                else:
                    self._errors.append(line)
                    if len(self._errors) > 40:
                        del self._errors[:10]
            code = proc.wait()
        finally:
            self._proc = None
        if self._cancel:
            return False, "Cancelled"
        if code != 0:
            detail = " | ".join(self._errors[-4:]) if self._errors else ""
            return False, detail or f"ffmpeg exited with code {code}"
        self.jobProgress.emit(index, 100.0, speed, 0.0)
        return True, ""

    @staticmethod
    def _remove(path: Path) -> None:
        try:
            if path.exists():
                path.unlink()
        except OSError:
            pass
