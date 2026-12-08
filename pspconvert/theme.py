"""Colours, fonts, background painting and the XMB wave."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QPointF, Qt
from PySide6.QtGui import (
    QColor, QFont, QFontDatabase, QImage, QLinearGradient, QPainter,
    QPainterPath, QPixmap, QRadialGradient,
)
from PySide6.QtWidgets import QGraphicsBlurEffect, QGraphicsPixmapItem, QGraphicsScene

W, H = 1280, 720

BG_TOP = QColor("#173250")
BG_MID = QColor("#0b1626")
BG_LOW = QColor("#060a12")
BG_BOTTOM = QColor("#03050a")

TEXT = QColor(233, 243, 255)
LABEL = QColor(167, 186, 211)
VALUE = QColor(217, 233, 255)
MUTED = QColor(109, 127, 151)
DIM = QColor(79, 100, 134)
ACCENT = QColor(127, 208, 255)
ACCENT_SOFT = QColor(96, 180, 255)
GREEN = QColor(95, 214, 160)
RED = QColor(255, 138, 138)
YELLOW = QColor(255, 205, 110)

SEPARATOR = QColor(150, 190, 240, 18)
PANEL_BG = QColor(10, 20, 34, 140)
PANEL_BORDER = QColor(130, 185, 255, 28)

FONT_STACK = [
    "Segoe UI Variable Display", "Segoe UI", "Tahoma", "Verdana", "Arial",
]

_font_family: str | None = None
_font_cache: dict[tuple, QFont] = {}


def ui_family() -> str:
    global _font_family
    if _font_family is None:
        families = set(QFontDatabase.families())
        _font_family = next((f for f in FONT_STACK if f in families), "Arial")
    return _font_family


def ui_font(size: int, weight: QFont.Weight = QFont.Weight.Normal,
            family: str | None = None, spacing: float = 0.0) -> QFont:
    key = (size, int(weight), family, spacing)
    cached = _font_cache.get(key)
    if cached is not None:
        return cached
    font = QFont(family or ui_family())
    font.setPixelSize(size)
    font.setWeight(weight)
    if spacing:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    _font_cache[key] = font
    return font


def _blur(image: QImage, radius: float) -> QImage:
    scene = QGraphicsScene()
    item = QGraphicsPixmapItem(QPixmap.fromImage(image))
    effect = QGraphicsBlurEffect()
    effect.setBlurRadius(radius)
    effect.setBlurHints(QGraphicsBlurEffect.BlurHint.QualityHint)
    item.setGraphicsEffect(effect)
    scene.addItem(item)
    out = QImage(image.size(), QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    scene.render(painter, QRectF(out.rect()), QRectF(image.rect()))
    painter.end()
    return out


class WaveLayer:
    """Two screens wide so it can scroll seamlessly behind the content."""

    def __init__(self) -> None:
        self._pm: QPixmap | None = None
        self._size: tuple[int, int] = (0, 0)

    def pixmap(self, width: int, height: int) -> QPixmap:
        if self._pm is not None and self._size == (width, height):
            return self._pm
        total = width * 2
        image = QImage(total, height, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        step = width // 6
        for index, x in enumerate(range(-step, total + step, step)):
            band = 120 + (index * 53) % 150
            alpha = 26 + (index * 17) % 26
            skew = 110
            path = QPainterPath()
            path.moveTo(x, 0)
            path.lineTo(x + band, 0)
            path.lineTo(x + band + skew, height)
            path.lineTo(x + skew, height)
            path.closeSubpath()
            grad = QLinearGradient(x, 0, x + band, 0)
            grad.setColorAt(0.0, QColor(90, 170, 255, 0))
            grad.setColorAt(0.35, QColor(110, 185, 255, alpha // 2))
            grad.setColorAt(0.50, QColor(175, 222, 255, alpha))
            grad.setColorAt(0.58, QColor(198, 232, 255, int(alpha * 1.35)))
            grad.setColorAt(0.70, QColor(110, 185, 255, alpha // 2))
            grad.setColorAt(1.0, QColor(90, 170, 255, 0))
            p.fillPath(path, grad)
        p.end()

        image = _blur(image, 30)

        # Fade the ribbon out at the top and bottom.
        p = QPainter(image)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        fade = QLinearGradient(0, 0, 0, height)
        fade.setColorAt(0.00, QColor(0, 0, 0, 0))
        fade.setColorAt(0.22, QColor(0, 0, 0, 190))
        fade.setColorAt(0.62, QColor(0, 0, 0, 220))
        fade.setColorAt(1.00, QColor(0, 0, 0, 0))
        p.fillRect(image.rect(), fade)
        p.end()

        self._pm = QPixmap.fromImage(image)
        self._size = (width, height)
        return self._pm


def background_pixmap() -> QPixmap:
    pm = QPixmap(W, H)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    grad = QLinearGradient(0, 0, 0, H)
    grad.setColorAt(0.00, BG_TOP)
    grad.setColorAt(0.38, BG_MID)
    grad.setColorAt(0.68, BG_LOW)
    grad.setColorAt(1.00, BG_BOTTOM)
    p.fillRect(0, 0, W, H, grad)

    glow = QRadialGradient(QPointF(W / 2, H * 0.56), W * 0.52)
    glow.setColorAt(0.0, QColor(70, 160, 255, 44))
    glow.setColorAt(0.55, QColor(60, 140, 230, 16))
    glow.setColorAt(1.0, QColor(40, 90, 170, 0))
    p.fillRect(0, 0, W, H, glow)
    p.end()
    return pm


def vignette_pixmap() -> QPixmap:
    pm = QPixmap(W, H)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    grad = QRadialGradient(QPointF(W / 2, H * 0.46), W * 0.62)
    grad.setColorAt(0.00, QColor(0, 0, 0, 0))
    grad.setColorAt(0.62, QColor(0, 0, 0, 0))
    grad.setColorAt(1.00, QColor(0, 0, 0, 150))
    p.fillRect(0, 0, W, H, grad)
    p.end()
    return pm


def reflection(source: QPixmap, height: int) -> QImage:
    """Flip a slice of the scene vertically and fade it out downwards."""
    image = source.toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    flipped = image.mirrored(False, True)
    flipped = flipped.copy(0, 0, flipped.width(), min(height, flipped.height()))
    p = QPainter(flipped)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    fade = QLinearGradient(0, 0, 0, flipped.height())
    fade.setColorAt(0.0, QColor(0, 0, 0, 235))
    fade.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.fillRect(flipped.rect(), fade)
    p.end()
    return flipped
