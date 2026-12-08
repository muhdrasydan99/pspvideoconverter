"""The XMB-style interface, painted entirely with QPainter."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QColor, QDesktopServices, QFont, QFontMetrics, QFontMetricsF, QLinearGradient,
    QPainter, QPainterPath, QPen, QPixmap, QRadialGradient,
)
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QInputDialog, QMessageBox, QWidget,
)

from .. import theme
from ..encoder import EncodeWorker, Job, Settings
from ..media import (
    SUB_EXTS, VIDEO_EXTS, MediaInfo, external_subtitle, hhmmss, human_size,
    lang_name, probe,
)
from ..paths import FFMPEG, FFPROBE
from .icons import draw_icon

CATEGORIES = [
    ("video", "Video"), ("audio", "Audio"), ("subs", "Subtitles"),
    ("output", "Output"), ("convert", "Convert"),
]

RESOLUTIONS = [(480, 272), (368, 208), (320, 240)]
BITRATES = [600, 800, 1000, 1200, 1500]
AUDIO_BITRATES = [96, 128, 160, 192]
FIT_LABELS = {"pad": "Pad (black bars)", "crop": "Crop to fill", "stretch": "Stretch"}
SUB_MODES = [("off", "Off"), ("embedded", "Embedded track"), ("external", "External file")]
SUB_MODE_LABEL = dict(SUB_MODES)
FONT_CHOICES = [
    "Arial", "Segoe UI", "Tahoma", "Verdana", "Trebuchet MS", "Georgia",
    "Consolas", "Courier New", "Impact",
]
COLOUR_CHOICES = [
    ((255, 255, 255), "White"), ((255, 235, 59), "Yellow"),
    ((128, 222, 234), "Cyan"), ((174, 255, 174), "Green"),
    ((255, 205, 210), "Pink"), ((255, 183, 77), "Orange"),
]
THUMB_TIMES = [3, 5, 10, 15, 20]

VIDEO_FILTER = "Video files (" + " ".join(f"*{e}" for e in sorted(VIDEO_EXTS)) + ");;All files (*.*)"
SUB_FILTER = "Subtitles (" + " ".join(f"*{e}" for e in sorted(SUB_EXTS)) + ");;All files (*.*)"

ALIGN_LEFT_VCENTER = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
ALIGN_RIGHT_VCENTER = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
ALIGN_CENTER_TOP = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop
ALIGN_CENTER = Qt.AlignmentFlag.AlignCenter


@dataclass
class Row:
    key: str
    label: str
    value: str = ""
    action: Callable[[], None] | None = None
    cycle: Callable[[int], None] | None = None
    enabled: bool = True
    swatch: tuple[int, int, int] | None = None
    pill: str = ""


@dataclass
class JobState:
    status: str = "queued"      # queued | running | done | error | cancelled
    percent: float = 0.0
    speed: float = 0.0
    eta: float = 0.0
    note: str = ""


class XmbView(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("PSP Video Converter")
        self.setMinimumSize(960, 540)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.settings = Settings()
        self.files: list[MediaInfo] = []
        self.states: list[JobState] = []

        self.cat = 0
        self.row = 0
        self.phase = 0.0
        self.dragging = False
        self.running = False
        self.cancel_requested = False
        self.worker: EncodeWorker | None = None
        self.current_index = -1
        self.message = "Drop videos anywhere to begin"
        self.message_kind = "info"

        self._content: QPixmap | None = None
        self._bg: QPixmap | None = None
        self._vig: QPixmap | None = None
        self._wave = theme.WaveLayer()
        self._dirty = True
        self._cat_rects: list[QRectF] = []
        self._row_rects: list[QRectF] = []
        self._button_rect: QRectF | None = None

        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # ------------------------------------------------------------------
    # files
    # ------------------------------------------------------------------
    def add_paths(self, paths: list[Path]) -> None:
        videos = [p for p in paths if p.suffix.lower() in VIDEO_EXTS]
        subs = [p for p in paths if p.suffix.lower() in SUB_EXTS]

        if FFPROBE is None:
            QMessageBox.critical(self, "ffmpeg missing",
                                 "ffprobe was not found. Put ffmpeg in the "
                                 "PSPConverter\\ffmpeg\\bin folder or on PATH.")
            return

        added = 0
        first_error = ""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for path in videos:
                try:
                    info = probe(path)
                except Exception as exc:  # noqa: BLE001
                    if not first_error:
                        first_error = f"{path.name}: {exc}"
                    continue
                self.files.append(info)
                self.states.append(JobState())
                added += 1
        finally:
            QApplication.restoreOverrideCursor()

        if subs:
            self.settings.sub_mode = "external"
            self.settings.sub_file = str(subs[0])
            self.message = f"External subtitles attached: {subs[0].name}"
            self.message_kind = "info"
        elif added == 1:
            info = self.files[-1]
            sidecar = external_subtitle(info.path)
            if sidecar is not None:
                self.settings.sub_mode = "external"
                self.settings.sub_file = str(sidecar)
                self.message = f"Attached {sidecar.name}"
            elif info.subs:
                self.settings.sub_mode = "embedded"
                texts = [s for s in info.subs if not s.bitmap]
                self.settings.sub_track = (texts[0] if texts else info.subs[0]).ordinal
                self.message = "Subtitles will be burned"
            else:
                self.message = f"Added {info.path.name}"
        elif added:
            self.message = f"Added {added} videos"
        elif first_error:
            self.message = first_error
            self.message_kind = "error"
        self._dirty = True
        self.update()

    # ------------------------------------------------------------------
    # layout / painting
    # ------------------------------------------------------------------
    def _design(self) -> tuple[QRectF, float]:
        scale = min(self.width() / theme.W, self.height() / theme.H)
        width, height = theme.W * scale, theme.H * scale
        return (QRectF((self.width() - width) / 2, (self.height() - height) / 2,
                       width, height), scale)

    def _to_design(self, point) -> QPointF:
        rect, scale = self._design()
        return QPointF((point.x() - rect.x()) / scale, (point.y() - rect.y()) / scale)

    def _tick(self) -> None:
        self.phase = (self.phase + 0.6) % theme.W
        if self.isVisible():
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        rect, scale = self._design()
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.save()
        painter.translate(rect.topLeft())
        painter.scale(scale, scale)
        painter.setClipRect(QRectF(0, 0, theme.W, theme.H))

        if self._bg is None:
            self._bg = theme.background_pixmap()
        if self._vig is None:
            self._vig = theme.vignette_pixmap()
        if self._content is None or self._dirty:
            self._content = self._build_content()
            self._dirty = False

        painter.drawPixmap(0, 0, self._bg)
        offset = int(self.phase) % theme.W
        painter.drawPixmap(0, 0, theme.W, theme.H,
                           self._wave.pixmap(theme.W, theme.H),
                           offset, 0, theme.W, theme.H)
        painter.drawPixmap(0, 0, self._vig)
        painter.drawPixmap(0, 0, theme.W, theme.H, self._content)

        if self.dragging:
            pen = QPen(QColor(127, 208, 255, 190), 2)
            painter.setPen(pen)
            painter.setBrush(QColor(90, 170, 255, 18))
            painter.drawRoundedRect(QRectF(16, 16, theme.W - 32, theme.H - 32), 10, 10)
            painter.setPen(theme.ACCENT)
            painter.setFont(theme.ui_font(18, QFont.Weight.DemiBold, spacing=4))
            painter.drawText(QRectF(0, 320, theme.W, 40), ALIGN_CENTER, "DROP TO ADD")

        painter.restore()

    def _build_content(self) -> QPixmap:
        # Supersample the UI layer so text stays crisp when the window is
        # larger than the 1280x720 design or on HiDPI screens.
        ss = 2
        pm = QPixmap(theme.W * ss, theme.H * ss)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.scale(ss, ss)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        self._paint_header(p)
        self._paint_categories(p)
        self._paint_items(p)
        self._paint_side(p)
        self._paint_footer(p)
        p.end()
        return pm

    def _paint_header(self, p: QPainter) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(92, 192, 255, 30))
        p.drawEllipse(QPointF(62, 41), 12, 12)
        p.setBrush(theme.ACCENT)
        p.drawEllipse(QPointF(62, 41), 3.6, 3.6)

        brand_font = theme.ui_font(12, QFont.Weight.DemiBold, spacing=3.2)
        p.setFont(brand_font)
        fm = QFontMetrics(brand_font)
        x = 76.0
        baseline = 45.0
        p.setPen(QColor(213, 232, 255))
        p.drawText(QPointF(x, baseline), "PSP")
        x += fm.horizontalAdvance("PSP") + 12
        p.setPen(QColor(72, 97, 127))
        p.drawText(QPointF(x, baseline), "▸")
        x += fm.horizontalAdvance("▸") + 12
        p.setPen(QColor(213, 232, 255))
        p.drawText(QPointF(x, baseline), "VIDEO")

        s = self.settings
        meta = f"{len(self.files)} FILE{'S' if len(self.files) != 1 else ''} · {s.width}×{s.height} · AVC BASELINE 3.0"
        p.setFont(theme.ui_font(11, spacing=2.2))
        p.setPen(QColor(104, 127, 158))
        p.drawText(QRectF(700, 28, 524, 26), ALIGN_RIGHT_VCENTER, meta)

    def _paint_categories(self, p: QPainter) -> None:
        self._cat_rects = []
        for index, (kind, label) in enumerate(CATEGORIES):
            cx = 120 + 142 * index
            selected = index == self.cat
            self._cat_rects.append(QRectF(cx - 70, 84, 140, 88))

            if selected:
                glow = QRadialGradient(QPointF(cx, 112), 44)
                glow.setColorAt(0.0, QColor(110, 195, 255, 62))
                glow.setColorAt(1.0, QColor(110, 195, 255, 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(glow)
                p.drawEllipse(QPointF(cx, 112), 46, 46)

            tile = QPixmap(280, 148)
            tile.fill(Qt.GlobalColor.transparent)
            tp = QPainter(tile)
            tp.scale(2, 2)
            tp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            tp.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            colour = QColor(244, 250, 255) if selected else QColor(109, 127, 151)
            if selected:
                icon_rect = QRectF(70 - 22.4, 4 - 2.4, 44.8, 44.8)
            else:
                icon_rect = QRectF(50, 4, 40, 40)
            draw_icon(tp, kind, icon_rect, colour)
            tp.setFont(theme.ui_font(
                13, QFont.Weight.DemiBold if selected else QFont.Weight.Medium))
            tp.setPen(colour)
            tp.drawText(QRectF(0, 54, 140, 18), ALIGN_CENTER_TOP, label)
            tp.end()

            p.drawPixmap(QRectF(cx - 70, 88, 140, 74), tile, QRectF(tile.rect()))

            # Mirror only the icon: reflecting the label reads as a duplicate.
            mirror_src = QPixmap(280, 96)
            mirror_src.fill(Qt.GlobalColor.transparent)
            mp = QPainter(mirror_src)
            mp.scale(2, 2)
            mp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            draw_icon(mp, kind, icon_rect, colour)
            mp.end()

            mirrored = theme.reflection(mirror_src, 68)
            p.setOpacity(0.20 if selected else 0.12)
            p.drawImage(QRectF(cx - 70, 162, 140, 34), mirrored)
            p.setOpacity(1.0)

    # -- settings pages -------------------------------------------------
    def _rows(self) -> list[Row]:
        s = self.settings
        if self.cat == 0:
            return [
                Row("res", "Resolution", f"{s.width} × {s.height}",
                    cycle=self._step_res),
                Row("vbr", "Video bitrate", f"{s.vbitrate} kbps",
                    cycle=lambda d: self._step_attr("vbitrate", BITRATES, d)),
                Row("sharp", "Sharpen", "On" if s.sharpen else "Off",
                    cycle=lambda d: self._toggle("sharpen")),
                Row("fit", "Fit mode", FIT_LABELS[s.fit],
                    cycle=lambda d: self._step_attr(
                        "fit", list(FIT_LABELS.keys()), d)),
            ]
        if self.cat == 1:
            tracks = self.files[0].audio if self.files else []
            if tracks:
                track = tracks[min(s.audio_track, len(tracks) - 1)]
                lang = lang_name(track.language) or "und"
                value = f"{track.ordinal} · {lang} · {track.codec} · {track.channels}ch"
            else:
                value = "No audio tracks found"
            return [
                Row("atrack", "Audio track", value,
                    cycle=lambda d: self._step_track("audio", d),
                    enabled=bool(tracks)),
                Row("abr", "Audio bitrate", f"{s.abitrate} kbps",
                    cycle=lambda d: self._step_attr(
                        "abitrate", AUDIO_BITRATES, d)),
                Row("mix", "Output", "Stereo · 48 kHz"),
            ]
        if self.cat == 2:
            subs = self.files[0].subs if self.files else []
            if subs:
                sub = subs[min(s.sub_track, len(subs) - 1)]
                lang = lang_name(sub.language) or "und"
                track_value = f"{sub.ordinal} · {lang} · {sub.codec}"
                if sub.bitmap:
                    track_value += " · bitmap"
            else:
                track_value = "No subtitle tracks found"
            file_value = Path(s.sub_file).name if s.sub_file else "Choose a file…"
            return [
                Row("smode", "Burn subtitles", SUB_MODE_LABEL[s.sub_mode],
                    cycle=lambda d: self._step_sub_mode(d),
                    pill="ON" if s.sub_mode != "off" else ""),
                Row("strack", "Subtitle track", track_value,
                    cycle=lambda d: self._step_track("sub", d),
                    enabled=s.sub_mode == "embedded" and bool(subs)),
                Row("sfile", "Subtitle file", file_value, action=self._pick_sub,
                    enabled=s.sub_mode == "external"),
                Row("font", "Font", s.font,
                    cycle=lambda d: self._step_attr("font", FONT_CHOICES, d)),
                Row("size", "Size", str(s.font_size),
                    cycle=lambda d: self._step_range("font_size", 12, 26, d)),
                Row("colour", "Colour", dict((c, n) for c, n in COLOUR_CHOICES)[s.colour],
                    cycle=self._step_colour, swatch=s.colour),
                Row("outline", "Outline", f"{s.outline} px",
                    cycle=lambda d: self._step_range("outline", 0, 3, d)),
                Row("shadow", "Shadow", f"{s.shadow}",
                    cycle=lambda d: self._step_range("shadow", 0, 2, d)),
                Row("margin", "Bottom margin", str(s.margin),
                    cycle=lambda d: self._step_margin(d)),
            ]
        if self.cat == 3:
            folder = "Same as source" if not s.out_dir else self._elide_path(s.out_dir)
            return [
                Row("dir", "Output folder", folder, action=self._pick_outdir),
                Row("suffix", "Filename suffix", f'"{s.suffix}"', action=self._edit_suffix),
                Row("thumb", "Generate .THM", "On" if s.thumb else "Off",
                    cycle=lambda d: self._toggle("thumb")),
                Row("ttime", "Thumbnail frame", f"00:{s.thumb_time:02d}",
                    cycle=lambda d: self._step_attr("thumb_time", THUMB_TIMES, d)),
            ]
        total = sum(f.duration for f in self.files)
        return [
            Row("add", "Add videos…", "Ctrl+O", action=self._pick_videos),
            Row("start", "Start conversion", "Enter" if not self.running else "",
                action=self._start, enabled=bool(self.files) and not self.running),
            Row("clear", "Clear queue", "", action=self._clear,
                enabled=bool(self.files) and not self.running),
            Row("open", "Open output folder", "", action=self._open_output),
            Row("sum1", "Queue",
                f"{len(self.files)} file{'s' if len(self.files) != 1 else ''} · {hhmmss(total)}"),
            Row("sum2", "Profile", f"{s.width}×{s.height} · {s.vbitrate} kbps · AAC {s.abitrate}"),
            Row("sum3", "Subtitles", SUB_MODE_LABEL[s.sub_mode]),
        ]

    def _paint_items(self, p: QPainter) -> None:
        rows = self._rows()
        if self.row >= len(rows):
            self.row = max(0, len(rows) - 1)
        self._row_rects = []
        label_font = theme.ui_font(16)
        label_sel_font = theme.ui_font(16, QFont.Weight.Medium)
        value_font = theme.ui_font(15)

        for index, row in enumerate(rows):
            rect = QRectF(58, 236 + index * 42, 640, 42)
            self._row_rects.append(rect)
            selected = index == self.row
            if selected:
                grad = QLinearGradient(rect.left(), 0, rect.right(), 0)
                grad.setColorAt(0.00, QColor(96, 180, 255, 52))
                grad.setColorAt(0.62, QColor(96, 180, 255, 10))
                grad.setColorAt(1.00, QColor(96, 180, 255, 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(grad)
                p.drawRoundedRect(rect, 4, 4)
                p.fillRect(QRectF(rect.left(), rect.top() + 10, 2, rect.height() - 20),
                           theme.ACCENT)
                label_colour = QColor(255, 255, 255) if row.enabled else QColor(255, 255, 255, 90)
                value_colour = QColor(168, 220, 255) if row.enabled else QColor(168, 220, 255, 80)
            else:
                p.setPen(QPen(theme.SEPARATOR, 1))
                p.drawLine(QPointF(rect.left(), rect.bottom()),
                           QPointF(rect.right(), rect.bottom()))
                label_colour = QColor(167, 186, 211) if row.enabled else QColor(167, 186, 211, 80)
                value_colour = QColor(217, 233, 255) if row.enabled else QColor(217, 233, 255, 70)

            p.setFont(label_sel_font if selected else label_font)
            p.setPen(label_colour)
            p.drawText(QRectF(rect.left() + 18, rect.top(), 300, rect.height()),
                       ALIGN_LEFT_VCENTER, row.label)

            right = rect.right() - 18
            if row.pill:
                pill_rect = QRectF(right - 36, rect.center().y() - 9, 36, 18)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(184, 230, 255))
                p.drawRoundedRect(pill_rect, 9, 9)
                p.setFont(theme.ui_font(9, QFont.Weight.Bold, spacing=1.2))
                p.setPen(QColor(3, 19, 31))
                p.drawText(pill_rect, ALIGN_CENTER, row.pill)
                right -= 44

            if row.swatch:
                p.setFont(value_font)
                fm = QFontMetrics(value_font)
                available = max(40, right - 19 - (rect.left() + 318))
                text = fm.elidedText(row.value, Qt.TextElideMode.ElideRight, int(available))
                width = fm.horizontalAdvance(text)
                p.setPen(value_colour)
                p.drawText(QPointF(right - width, rect.center().y() + 5), text)
                swatch = QRectF(right - width - 19, rect.center().y() - 5.5, 11, 11)
                p.setPen(QPen(QColor(0, 0, 0, 70), 1))
                p.setBrush(QColor(*row.swatch))
                p.drawRoundedRect(swatch, 2, 2)
                continue

            p.setFont(value_font)
            fm = QFontMetrics(value_font)
            available = max(40, right - (rect.left() + 318))
            text = fm.elidedText(row.value, Qt.TextElideMode.ElideRight, int(available))
            width = fm.horizontalAdvance(text)
            p.setPen(value_colour)
            p.drawText(QPointF(right - width, rect.center().y() + 5), text)

    # -- side panel ------------------------------------------------------
    def _paint_side(self, p: QPainter) -> None:
        card = QRectF(924, 92, 300, 170)
        self._paint_preview(p, card)

        qy = 278
        count = len(self.files)
        shown = min(count, 4)
        qh = 96 if count == 0 else 32 + shown * 34 + (26 if count > 4 else 0)
        self._panel(p, QRectF(924, qy, 300, qh))

        p.setFont(theme.ui_font(10, spacing=2.2))
        p.setPen(QColor(126, 149, 180))
        p.drawText(QRectF(938, qy + 9, 120, 18), ALIGN_LEFT_VCENTER, "QUEUE")
        label = f"{count}" if count == 0 else f"{self._done_count()} / {count}"
        p.drawText(QRectF(1100, qy + 9, 110, 18), ALIGN_RIGHT_VCENTER, label)

        if count == 0:
            p.setFont(theme.ui_font(12, spacing=2.0))
            p.setPen(QColor(139, 163, 194))
            p.drawText(QRectF(924, qy + 38, 300, 20), ALIGN_CENTER, "DROP VIDEOS HERE")
            p.setFont(theme.ui_font(10))
            p.setPen(QColor(91, 112, 143))
            p.drawText(QRectF(924, qy + 60, 300, 18), ALIGN_CENTER, "or press Ctrl+O")
        else:
            for index in range(shown):
                self._paint_queue_row(p, index, QRectF(924, qy + 32 + index * 34, 300, 34))
            if count > 4:
                p.setFont(theme.ui_font(10))
                p.setPen(QColor(91, 112, 143))
                p.drawText(QRectF(924, qy + 32 + shown * 34, 300, 26), ALIGN_CENTER,
                           f"+{count - shown} more")

        if self.files:
            self._paint_source(p, QRectF(924, qy + qh + 14, 300, 108))

    def _paint_preview(self, p: QPainter, card: QRectF) -> None:
        s = self.settings
        p.save()
        path = QPainterPath()
        path.addRoundedRect(card, 6, 6)
        p.setClipPath(path)

        sky = QLinearGradient(0, card.top(), 0, card.bottom())
        sky.setColorAt(0.00, QColor("#07131f"))
        sky.setColorAt(0.34, QColor("#0d2334"))
        sky.setColorAt(0.52, QColor("#1d4359"))
        sky.setColorAt(0.575, QColor("#2f6270"))
        sky.setColorAt(0.58, QColor("#123043"))
        sky.setColorAt(1.00, QColor("#081219"))
        p.fillRect(card, sky)

        sun = QRadialGradient(QPointF(card.left() + 218, card.top() + 90), 34)
        sun.setColorAt(0.0, QColor(255, 227, 180))
        sun.setColorAt(0.42, QColor(244, 171, 99))
        sun.setColorAt(1.0, QColor(244, 171, 99, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(sun)
        p.drawEllipse(QPointF(card.left() + 218, card.top() + 90), 32, 32)

        haze = QLinearGradient(0, card.top() + 92, 0, card.top() + 110)
        haze.setColorAt(0.0, QColor(244, 171, 99, 40))
        haze.setColorAt(1.0, QColor(244, 171, 99, 0))
        p.fillRect(QRectF(card.left(), card.top() + 92, card.width(), 18), haze)

        p.setBrush(QColor("#0b1e2b"))
        p.drawEllipse(QRectF(card.left() - 46, card.bottom() - 60, 250, 90))
        p.setBrush(QColor("#0e2434"))
        p.drawEllipse(QRectF(card.right() - 190, card.bottom() - 48, 240, 80))

        shade = QLinearGradient(0, card.bottom() - 70, 0, card.bottom())
        shade.setColorAt(0.0, QColor(0, 0, 0, 0))
        shade.setColorAt(1.0, QColor(0, 0, 0, 218))
        p.fillRect(QRectF(card.left(), card.bottom() - 70, card.width(), 70), shade)

        scale = card.width() / max(1, s.width)
        px = max(7.0, s.font_size * scale)
        font = QFont(s.font)
        font.setPixelSize(max(1, int(round(px))))
        text = "Are you ready for the hunt?"
        fm = QFontMetricsF(font)
        x = card.center().x() - fm.horizontalAdvance(text) / 2
        baseline = card.bottom() - s.margin * scale - 2
        colour = QColor(*s.colour)
        if s.sub_mode == "off":
            colour.setAlpha(115)

        outline_pen = QPen(QColor(0, 0, 0, 210 if s.sub_mode != "off" else 70))
        outline_pen.setWidthF(max(0.8, s.outline * scale * 1.9))
        outline_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

        text_path = QPainterPath()
        text_path.addText(x, baseline, font, text)

        if s.shadow:
            shadow_path = QPainterPath()
            shadow_path.addText(x, baseline + s.shadow * scale + 1, font, text)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 160))
            p.drawPath(shadow_path)
        if s.outline:
            p.setPen(outline_pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(text_path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(colour)
        p.drawPath(text_path)
        p.restore()

        p.setPen(QPen(theme.PANEL_BORDER, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(card, 6, 6)

        badge = QRectF(card.left() + 10, card.top() + 9, 116, 18)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(4, 10, 18, 150))
        p.drawRoundedRect(badge, 3, 3)
        p.setPen(QPen(QColor(140, 190, 240, 50), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(badge, 3, 3)
        p.setFont(theme.ui_font(8, spacing=1.8))
        p.setPen(QColor(159, 196, 230))
        p.drawText(badge, ALIGN_CENTER, f"PREVIEW {s.width}×{s.height}")

        if s.sub_mode == "off":
            tag = QRectF(card.right() - 106, card.top() + 9, 96, 17)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(4, 10, 18, 140))
            p.drawRoundedRect(tag, 3, 3)
            p.setFont(theme.ui_font(8, spacing=1.4))
            p.setPen(QColor(120, 140, 168))
            p.drawText(tag, ALIGN_CENTER, "SUBTITLES OFF")

    def _paint_queue_row(self, p: QPainter, index: int, rect: QRectF) -> None:
        info = self.files[index]
        state = self.states[index] if index < len(self.states) else JobState()
        colours = {
            "done": theme.GREEN, "running": theme.ACCENT,
            "error": theme.RED, "cancelled": theme.YELLOW,
        }
        dot = colours.get(state.status, QColor(74, 95, 125))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(dot.red(), dot.green(), dot.blue(), 50))
        p.drawEllipse(QPointF(rect.left() + 19, rect.center().y()), 5, 5)
        p.setBrush(dot)
        p.drawEllipse(QPointF(rect.left() + 19, rect.center().y()), 2.8, 2.8)

        p.setFont(theme.ui_font(12))
        p.setPen(QColor(182, 200, 224))
        fm = QFontMetrics(theme.ui_font(12))
        name = fm.elidedText(info.path.name, Qt.TextElideMode.ElideMiddle, 172)
        p.drawText(QRectF(rect.left() + 32, rect.top(), 180, rect.height()),
                   ALIGN_LEFT_VCENTER, name)

        if state.status == "running":
            label, colour = f"{state.percent:.0f}%", theme.ACCENT
        elif state.status == "done":
            label, colour = "DONE", theme.GREEN
        elif state.status == "error":
            label, colour = "ERROR", theme.RED
        elif state.status == "cancelled":
            label, colour = "STOPPED", theme.YELLOW
        else:
            label, colour = "QUEUED", QColor(107, 131, 163)
        p.setFont(theme.ui_font(9, spacing=0.6))
        p.setPen(colour)
        p.drawText(QRectF(rect.right() - 70, rect.top(), 56, rect.height()),
                   ALIGN_RIGHT_VCENTER, label)

    def _paint_source(self, p: QPainter, rect: QRectF) -> None:
        self._panel(p, rect)
        # Follow whichever file is encoding, otherwise the first in the queue.
        index = self.current_index if 0 <= self.current_index < len(self.files) else 0
        info = self.files[index]
        p.setFont(theme.ui_font(10, spacing=2.2))
        p.setPen(QColor(126, 149, 180))
        p.drawText(QRectF(rect.left() + 14, rect.top() + 10, 200, 16),
                   ALIGN_LEFT_VCENTER, "SOURCE")

        p.setFont(theme.ui_font(13, QFont.Weight.Medium))
        p.setPen(QColor(222, 236, 255))
        fm = QFontMetrics(theme.ui_font(13, QFont.Weight.Medium))
        p.drawText(QRectF(rect.left() + 14, rect.top() + 28, 272, 20),
                   ALIGN_LEFT_VCENTER,
                   fm.elidedText(info.path.name, Qt.TextElideMode.ElideMiddle, 268))

        p.setFont(theme.ui_font(11))
        p.setPen(QColor(139, 163, 194))
        lines = [
            f"{hhmmss(info.duration)}  ·  {human_size(info.size)}",
            f"{info.width}×{info.height}  ·  {info.video_codec or '?'}  ·  {info.fps:.2f} fps",
            f"{len(info.audio)} audio  ·  {len(info.subs)} subtitle",
        ]
        for index, line in enumerate(lines):
            p.drawText(QRectF(rect.left() + 14, rect.top() + 53 + index * 17, 272, 16),
                       ALIGN_LEFT_VCENTER, line)

    def _panel(self, p: QPainter, rect: QRectF) -> None:
        p.setPen(QPen(theme.PANEL_BORDER, 1))
        p.setBrush(theme.PANEL_BG)
        p.drawRoundedRect(rect, 6, 6)

    # -- footer ----------------------------------------------------------
    def _paint_footer(self, p: QPainter) -> None:
        pct = 0.0
        speed = 0.0
        eta = 0.0
        if self.running and 0 <= self.current_index < len(self.states):
            state = self.states[self.current_index]
            pct, speed, eta = state.percent, state.speed, state.eta

        if self.running and 0 <= self.current_index < len(self.files):
            text = self.files[self.current_index].path.name
            colour = QColor(157, 180, 208)
        else:
            text = self.message
            colour = {
                "error": theme.RED, "warn": theme.YELLOW, "info": QColor(157, 180, 208),
            }.get(self.message_kind, QColor(157, 180, 208))

        text = " ".join(str(text).split())

        p.setFont(theme.ui_font(12))
        fm = QFontMetrics(theme.ui_font(12))
        p.setPen(colour)
        p.drawText(QRectF(58, 630, 300, 40), ALIGN_LEFT_VCENTER,
                   fm.elidedText(text, Qt.TextElideMode.ElideMiddle, 296))

        track = QRectF(376, 648, 524, 5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(140, 180, 230, 36))
        p.drawRoundedRect(track, 2.5, 2.5)
        if pct > 0:
            filled = QRectF(track.left(), track.top(), track.width() * pct / 100, track.height())
            glow = QRectF(filled.left() - 2, filled.top() - 3, filled.width() + 4, filled.height() + 6)
            p.setBrush(QColor(110, 195, 255, 40))
            p.drawRoundedRect(glow, 4, 4)
            fill = QLinearGradient(track.left(), 0, track.right(), 0)
            fill.setColorAt(0.0, QColor(63, 155, 224))
            fill.setColorAt(1.0, QColor(154, 223, 255))
            p.setBrush(fill)
            p.drawRoundedRect(filled, 2.5, 2.5)

        p.setFont(theme.ui_font(11, spacing=1.0))
        p.setPen(QColor(139, 163, 192))
        if self.running:
            stats = f"{pct:.0f}%     {speed:.1f}×     ETA {hhmmss(eta)}"
        else:
            stats = "READY" if self.files else "IDLE"
        p.drawText(QRectF(914, 630, 170, 40), ALIGN_RIGHT_VCENTER, stats)

        can_start = bool(self.files) and not self.running
        self._button_rect = QRectF(1100, 636, 124, 28)
        active = can_start or self.running
        border = QColor(150, 200, 255, 90 if active else 30)
        p.setPen(QPen(border, 1))
        p.setBrush(QColor(90, 160, 230, 26 if active else 10))
        p.drawRoundedRect(self._button_rect, 14, 14)
        p.setFont(theme.ui_font(10, QFont.Weight.Medium, spacing=2.0))
        p.setPen(QColor(207, 230, 255) if active else QColor(120, 140, 166))
        p.drawText(self._button_rect, ALIGN_CENTER, "CANCEL" if self.running else "START")

        hint_font = theme.ui_font(10, spacing=1.4)
        p.setFont(hint_font)
        p.setPen(theme.DIM)
        p.drawText(QRectF(0, 684, theme.W, 20), ALIGN_CENTER,
                   "← →  CATEGORY     ↑ ↓  ITEM     ENTER  SELECT     ESC  BACK"
                   "     —     DRAG & DROP VIDEOS ANYWHERE")

    # ------------------------------------------------------------------
    # state helpers
    # ------------------------------------------------------------------
    def _done_count(self) -> int:
        return sum(1 for state in self.states if state.status == "done")

    def _invalidate(self) -> None:
        self._dirty = True
        self.update()

    def _set_message(self, text: str, kind: str = "info") -> None:
        self.message = text
        self.message_kind = kind
        self._invalidate()

    def _step_attr(self, attr: str, values: list, direction: int) -> None:
        current = getattr(self.settings, attr)
        try:
            index = values.index(current)
        except ValueError:
            index = 0
        setattr(self.settings, attr, values[(index + direction) % len(values)])
        self._invalidate()

    def _step_range(self, attr: str, low: int, high: int, direction: int) -> None:
        value = getattr(self.settings, attr) + direction
        if value > high:
            value = low
        elif value < low:
            value = high
        setattr(self.settings, attr, value)
        self._invalidate()

    def _step_res(self, direction: int) -> None:
        s = self.settings
        try:
            index = RESOLUTIONS.index((s.width, s.height))
        except ValueError:
            index = 0
        s.width, s.height = RESOLUTIONS[(index + direction) % len(RESOLUTIONS)]
        self._invalidate()

    def _step_margin(self, direction: int) -> None:
        value = self.settings.margin + 5 * direction
        if value > 40:
            value = 5
        elif value < 5:
            value = 40
        self.settings.margin = value
        self._invalidate()

    def _step_colour(self, direction: int) -> None:
        colours = [c for c, _ in COLOUR_CHOICES]
        try:
            index = colours.index(self.settings.colour)
        except ValueError:
            index = 0
        self.settings.colour = colours[(index + direction) % len(colours)]
        self._invalidate()

    def _step_sub_mode(self, direction: int) -> None:
        modes = [m for m, _ in SUB_MODES]
        try:
            index = modes.index(self.settings.sub_mode)
        except ValueError:
            index = 0
        self.settings.sub_mode = modes[(index + direction) % len(modes)]
        self._invalidate()

    def _step_track(self, kind: str, direction: int) -> None:
        if not self.files:
            return
        tracks = self.files[0].audio if kind == "audio" else self.files[0].subs
        if not tracks:
            return
        attr = "audio_track" if kind == "audio" else "sub_track"
        setattr(self.settings, attr,
                (getattr(self.settings, attr) + direction) % len(tracks))
        self._invalidate()

    def _toggle(self, attr: str) -> None:
        setattr(self.settings, attr, not getattr(self.settings, attr))
        self._invalidate()

    def _elide_path(self, value: str) -> str:
        fm = QFontMetrics(theme.ui_font(15))
        return fm.elidedText(value, Qt.TextElideMode.ElideMiddle, 250)

    # ------------------------------------------------------------------
    # dialogs
    # ------------------------------------------------------------------
    def _start_dir(self) -> str:
        if self.files:
            return str(self.files[-1].path.parent)
        return str(Path.home())

    def _pick_videos(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "Add videos", self._start_dir(), VIDEO_FILTER)
        if files:
            self.add_paths([Path(f) for f in files])

    def _pick_sub(self) -> None:
        start = self._start_dir()
        if self.settings.sub_file:
            start = str(Path(self.settings.sub_file).parent)
        file, _ = QFileDialog.getOpenFileName(
            self, "Choose subtitle file", start, SUB_FILTER)
        if file:
            self.settings.sub_mode = "external"
            self.settings.sub_file = file
            self._set_message(f"External subtitles: {Path(file).name}")

    def _pick_outdir(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Output folder", self.settings.out_dir or self._start_dir())
        if folder:
            self.settings.out_dir = folder
            self._invalidate()

    def _edit_suffix(self) -> None:
        text, ok = QInputDialog.getText(
            self, "Filename suffix", "Appended before .mp4:",
            text=self.settings.suffix)
        if ok:
            self.settings.suffix = text.strip()
            self._invalidate()

    def _open_output(self) -> None:
        if self.settings.out_dir:
            target = Path(self.settings.out_dir)
        elif self.files:
            target = self.files[0].path.parent
        else:
            target = Path.home()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def _clear(self) -> None:
        if self.running:
            return
        self.files.clear()
        self.states.clear()
        self._set_message("Queue cleared")

    # ------------------------------------------------------------------
    # conversion
    # ------------------------------------------------------------------
    def _start(self) -> None:
        if self.running:
            return
        if not self.files:
            self._set_message("Add a video first", "warn")
            return
        if FFMPEG is None or FFPROBE is None:
            QMessageBox.critical(self, "ffmpeg missing",
                                 "ffmpeg and ffprobe must be available in "
                                 "PSPConverter\\ffmpeg\\bin or on PATH.")
            return
        s = copy.deepcopy(self.settings)
        if s.sub_mode == "external" and not (s.sub_file and Path(s.sub_file).is_file()):
            self.cat = 2
            self.row = 2
            self._set_message("Choose an external subtitle file first", "warn")
            return

        jobs: list[Job] = []
        for info in self.files:
            out_dir = Path(s.out_dir) if s.out_dir else info.path.parent
            stem = info.path.stem + s.suffix
            out = out_dir / f"{stem}.mp4"
            if out.resolve() == info.path.resolve():
                out = out_dir / f"{stem}_psp.mp4"
            jobs.append(Job(info, s, out, out.with_suffix(".thm")))

        self.states = [JobState() for _ in jobs]
        self.current_index = -1
        self.cancel_requested = False
        self.running = True
        self.cat = 4
        self.row = 0
        self._set_message("Starting…")

        worker = EncodeWorker(jobs, FFMPEG, self)
        worker.jobStarted.connect(self._on_job_started)
        worker.jobProgress.connect(self._on_progress)
        worker.jobFinished.connect(self._on_job_finished)
        worker.allFinished.connect(self._on_all_finished)
        worker.status.connect(self._on_status)
        self.worker = worker
        worker.start()

    def _cancel(self) -> None:
        if not self.running or self.worker is None:
            return
        self.cancel_requested = True
        self.worker.cancel()
        self._set_message("Cancelling…", "warn")

    def _on_button(self) -> None:
        if self.running:
            self._cancel()
        else:
            self._start()

    def _on_job_started(self, index: int) -> None:
        if index < len(self.states):
            self.states[index].status = "running"
        self.current_index = index
        self._invalidate()

    def _on_progress(self, index: int, percent: float, speed: float, eta: float) -> None:
        if index < len(self.states):
            state = self.states[index]
            state.percent = percent
            state.speed = speed
            state.eta = eta
        self._invalidate()

    def _on_job_finished(self, index: int, ok: bool, note: str) -> None:
        if index < len(self.states):
            state = self.states[index]
            state.status = "done" if ok else ("cancelled" if self.cancel_requested else "error")
            state.note = note
            if ok:
                state.percent = 100.0
        if not ok and note and not self.cancel_requested:
            self.message = note
            self.message_kind = "error"
        self._invalidate()

    def _on_status(self, text: str) -> None:
        self.message = text

    def _on_all_finished(self) -> None:
        self.running = False
        if self.cancel_requested:
            for state in self.states:
                if state.status in ("queued", "running"):
                    state.status = "cancelled"
            self._set_message("Conversion cancelled", "warn")
        else:
            done = self._done_count()
            failed = sum(1 for s in self.states if s.status == "error")
            if failed:
                self._set_message(f"Finished — {done} converted, {failed} failed", "error")
            else:
                self._set_message(f"Finished — {done} file{'s' if done != 1 else ''} ready")
        self.cancel_requested = False
        worker = self.worker
        self.worker = None
        if worker is not None:
            worker.wait(500)
            worker.deleteLater()
        self.current_index = -1
        self._invalidate()

    # ------------------------------------------------------------------
    # input
    # ------------------------------------------------------------------
    def _activate(self) -> None:
        rows = self._rows()
        if not rows:
            return
        row = rows[self.row]
        if not row.enabled:
            return
        if row.action is not None:
            row.action()
        elif row.cycle is not None:
            row.cycle(1)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.setFocus()
        point = self._to_design(event.position())
        for index, rect in enumerate(self._cat_rects):
            if rect.contains(point):
                self.cat = index
                self.row = 0
                self._invalidate()
                return
        for index, rect in enumerate(self._row_rects):
            if rect.contains(point):
                if self.row == index:
                    self._activate()
                else:
                    self.row = index
                    self._invalidate()
                return
        if self._button_rect is not None and self._button_rect.contains(point):
            self._on_button()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        point = self._to_design(event.position())
        for index, rect in enumerate(self._cat_rects):
            if rect.contains(point):
                if self.cat != index:
                    self.cat = index
                    self.row = 0
                    self._invalidate()
                return
        for index, rect in enumerate(self._row_rects):
            if rect.contains(point) and self.row != index:
                self.row = index
                self._invalidate()
                return

    def wheelEvent(self, event) -> None:  # noqa: N802
        point = self._to_design(event.position())
        rows = self._rows()
        for index, rect in enumerate(self._row_rects):
            if rect.contains(point) and index < len(rows):
                row = rows[index]
                if row.enabled and row.cycle is not None:
                    row.cycle(1 if event.angleDelta().y() < 0 else -1)
                return

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key == Qt.Key.Key_Escape:
            if self.running:
                self._cancel()
            return
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier and key == Qt.Key.Key_O:
            self._pick_videos()
            return
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            step = -1 if key == Qt.Key.Key_Left else 1
            self.cat = (self.cat + step) % len(CATEGORIES)
            self.row = 0
            self._invalidate()
            return
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            rows = self._rows()
            if not rows:
                return
            step = -1 if key == Qt.Key.Key_Up else 1
            self.row = (self.row + step) % len(rows)
            self._invalidate()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._activate()
            return
        super().keyPressEvent(event)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            self.dragging = True
            self.update()
            event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self.dragging = False
        self.update()

    def dropEvent(self, event) -> None:  # noqa: N802
        self.dragging = False
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls()
                 if url.isLocalFile()]
        if paths:
            self.add_paths(paths)
        self.update()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self.worker is not None and self.running:
            self._cancel()
            if not self.worker.wait(5000):
                self.worker.terminate()
                self.worker.wait(1000)
        event.accept()
