"""Generate assets/psp.ico (developer script, not shipped in the app)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath,
    QPen, QRadialGradient,
)
from PIL import Image

HERE = Path(__file__).resolve().parent


def render(size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    s = float(size)

    body = QPainterPath()
    body.addRoundedRect(QRectF(1, 1, s - 2, s - 2), s * 0.20, s * 0.20)
    grad = QLinearGradient(0, 0, 0, s)
    grad.setColorAt(0.0, QColor("#1d3b5c"))
    grad.setColorAt(0.55, QColor("#0d1c31"))
    grad.setColorAt(1.0, QColor("#05080f"))
    p.fillPath(body, grad)

    p.save()
    p.setClipPath(body)
    glow = QRadialGradient(QPointF(s * 0.5, s * 0.46), s * 0.62)
    glow.setColorAt(0.0, QColor(90, 180, 255, 90))
    glow.setColorAt(0.55, QColor(70, 150, 240, 28))
    glow.setColorAt(1.0, QColor(40, 90, 170, 0))
    p.fillRect(QRectF(0, 0, s, s), glow)
    p.restore()

    p.setPen(QPen(QColor(160, 210, 255, 55), max(1.0, s * 0.008)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(body)

    # Screen outline
    screen = QRectF(s * 0.175, s * 0.265, s * 0.65, s * 0.47)
    p.setPen(QPen(QColor("#cfeaff"), max(1.2, s * 0.030)))
    p.setBrush(QColor(127, 208, 255, 26))
    p.drawRoundedRect(screen, s * 0.055, s * 0.055)

    # Play triangle
    tri = QPainterPath()
    tri.moveTo(s * 0.435, s * 0.375)
    tri.lineTo(s * 0.645, s * 0.50)
    tri.lineTo(s * 0.435, s * 0.625)
    tri.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#f2f9ff"))
    p.drawPath(tri)
    p.end()
    return image


def main() -> None:
    app = QGuiApplication([])
    base = render(256)
    base.save(str(HERE / "psp_256.png"))

    image = Image.open(HERE / "psp_256.png").convert("RGBA")
    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    image.save(HERE / "psp.ico", format="ICO", sizes=sizes)
    print("wrote", HERE / "psp.ico")
    del app


if __name__ == "__main__":
    main()
