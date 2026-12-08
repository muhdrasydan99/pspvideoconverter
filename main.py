"""Launch the PSP Video Converter."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

from pspconvert.media import AudioStream, MediaInfo, SubStream
from pspconvert.ui.scene import JobState, XmbView


def _say(text: str) -> None:
    """print() silently disappears in a windowed exe; never let it crash."""
    stream = sys.stdout
    if stream is None:
        return
    try:
        print(text, file=stream)
    except Exception:  # noqa: BLE001
        pass


def dark_palette() -> QPalette:
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor("#0b1220"))
    pal.setColor(QPalette.ColorRole.WindowText, QColor("#dbe8fa"))
    pal.setColor(QPalette.ColorRole.Base, QColor("#0e1829"))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#132238"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#132238"))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor("#e8f2ff"))
    pal.setColor(QPalette.ColorRole.Text, QColor("#dbe8fa"))
    pal.setColor(QPalette.ColorRole.Button, QColor("#122036"))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor("#dbe8fa"))
    pal.setColor(QPalette.ColorRole.BrightText, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.Highlight, QColor("#2f7fd0"))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.Link, QColor("#7fc9ff"))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#6d7f97"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#5a6b80"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#5a6b80"))
    return pal


def _demo_file(name: str, duration: int, size: int, subs: int = 1) -> MediaInfo:
    path = Path("D:/Anime/Night Train") / name
    return MediaInfo(
        path=path,
        duration=duration,
        width=1920,
        height=1080,
        video_codec="h264",
        fps=23.976,
        size=size,
        audio=[
            AudioStream(0, 1, "aac", "jpn", "", 2, True),
            AudioStream(1, 2, "aac", "eng", "", 2, False),
        ],
        subs=[
            SubStream(i, 3 + i, "subrip" if i == 0 else "hdmv_pgs_subtitle",
                      "eng" if i == 0 else "jpn")
            for i in range(subs)
        ],
    )


def populate_demo(view: XmbView) -> None:
    view.files = [
        _demo_file("ep01 - the_long_road.mkv", 1421, 1_982_334_976),
        _demo_file("ep02 - night_train.mkv", 1385, 2_134_887_168),
        _demo_file("ep03 - cold_open.mkv", 1450, 1_845_221_376),
        _demo_file("ep04 - the_return.mkv", 1399, 2_001_112_064, subs=2),
    ]
    view.states = [
        JobState("done", 100.0),
        JobState("running", 62.0, 1.8, 42.0),
        JobState("queued"),
        JobState("queued"),
    ]
    view.settings.sub_mode = "embedded"
    view.settings.sub_track = 0
    view.cat = 2
    view.row = 0
    view.running = True
    view.current_index = 1
    view.message = "Encoding ep02 - night_train.mkv"


def _write_report(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def selftest(report_path: Path) -> int:
    """Exercise the bundled ffmpeg end to end without showing any UI.

    Used to verify a portable build on a machine with no Python or ffmpeg.
    """
    from PySide6.QtCore import QCoreApplication

    from pspconvert.encoder import EncodeWorker, Job, Settings
    from pspconvert.media import probe
    from pspconvert.paths import FFMPEG, FFPROBE, NO_WINDOW

    lines: list[str] = ["PSP Video Converter self-test"]
    lines.append(f"frozen: {getattr(sys, 'frozen', False)}")
    lines.append(f"executable: {sys.executable}")
    lines.append(f"ffmpeg: {FFMPEG}")
    lines.append(f"ffprobe: {FFPROBE}")
    if FFMPEG is None or FFPROBE is None:
        lines.append("RESULT: FAIL (binaries not found)")
        _write_report(report_path, lines)
        return 1

    version = subprocess.run(
        [str(FFMPEG), "-version"], capture_output=True, text=True,
        encoding="utf-8", errors="replace", creationflags=NO_WINDOW,
    )
    first = (version.stdout or "").splitlines()
    lines.append(f"ffmpeg exit: {version.returncode}")
    lines.append(f"ffmpeg version: {first[0] if first else '?'}")

    ok = version.returncode == 0
    tmp = Path(tempfile.mkdtemp(prefix="pspconvert_selftest_"))
    try:
        srt = tmp / "subs.srt"
        srt.write_text(
            "1\n00:00:00,500 --> 00:00:03,000\nPortable build subtitle test.\n\n",
            encoding="utf-8",
        )
        clip = tmp / "clip.mkv"
        gen = subprocess.run(
            [
                str(FFMPEG), "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24:duration=4",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                "-i", str(srt),
                "-map", "0:v", "-map", "1:a", "-map", "2:s",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30",
                "-c:a", "aac", "-c:s", "srt", str(clip),
            ],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", creationflags=NO_WINDOW,
        )
        lines.append(f"test clip exit: {gen.returncode}")
        ok = ok and gen.returncode == 0 and clip.is_file()
        if ok:
            info = probe(clip)
            lines.append(
                f"probe: {info.duration:.2f}s {info.width}x{info.height} "
                f"{info.video_codec} audio={len(info.audio)} subs={len(info.subs)}"
            )
            QCoreApplication.instance() or QCoreApplication([])
            settings = Settings(thumb=True)
            settings.sub_mode = "embedded"
            settings.sub_track = 0
            out = tmp / "clip_psp.mp4"
            thumb = tmp / "clip_psp.thm"
            job = Job(info, settings, out, thumb)
            worker = EncodeWorker([job], FFMPEG)
            converted, note = worker._run_job(0, job)
            lines.append(f"encode ok: {converted} note: {note!r}")
            lines.append(f"video: {out.exists()} bytes={out.stat().st_size if out.exists() else 0}")
            lines.append(f"thumb: {thumb.exists()}")
            ok = converted and out.is_file() and thumb.is_file()
    except Exception as exc:  # noqa: BLE001 - the report explains the failure
        lines.append(f"EXCEPTION: {exc}")
        ok = False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    lines.append("RESULT: " + ("PASS" if ok else "FAIL"))
    _write_report(report_path, lines)
    return 0 if ok else 1


def main() -> int:
    args = sys.argv[1:]

    if "--selftest" in args:
        index = args.index("--selftest")
        target = Path(args[index + 1]) if index + 1 < len(args) else Path("selftest.txt")
        return selftest(target)

    shot = None
    if "--shot" in args:
        index = args.index("--shot")
        if index + 1 < len(args):
            shot = Path(args[index + 1])

    app = QApplication(sys.argv)
    app.setApplicationName("PSP Video Converter")
    app.setStyle("Fusion")
    app.setPalette(dark_palette())
    app.setFont(QFont("Segoe UI", 9))

    view = XmbView()
    if "--demo" in args:
        populate_demo(view)
    view.resize(1280, 720)

    if shot is not None:
        # Render headlessly with the native platform so real fonts are used,
        # without ever showing a window.
        for _ in range(24):
            view._tick()
        shot.parent.mkdir(parents=True, exist_ok=True)
        view.grab().save(str(shot))
        _say(f"Saved {shot}")
        return 0

    view.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
