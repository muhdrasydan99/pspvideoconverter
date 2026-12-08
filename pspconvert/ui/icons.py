"""Thin-line XMB icons drawn with QPainter (no image assets needed)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen


def draw_icon(painter: QPainter, kind: str, rect: QRectF, color: QColor) -> None:
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    scale = min(rect.width(), rect.height()) / 24.0
    painter.translate(rect.center())
    painter.scale(scale, scale)
    painter.translate(-12, -12)

    pen = QPen(color, 1.55)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if kind == "video":
        painter.drawRoundedRect(QRectF(2.5, 5, 19, 14), 2.5, 2.5)
        path = QPainterPath(QPointF(10, 9.4))
        path.lineTo(15, 12)
        path.lineTo(10, 14.6)
        path.closeSubpath()
        painter.drawPath(path)
    elif kind == "audio":
        for x, y1, y2 in (
            (4, 9.5, 14.5), (7.5, 7, 17), (11, 4.5, 19.5),
            (14.5, 8, 16), (18, 6, 18), (21, 10, 14),
        ):
            painter.drawLine(QPointF(x, y1), QPointF(x, y2))
    elif kind == "subs":
        painter.drawRoundedRect(QRectF(2.5, 5.5, 19, 13), 3, 3)
        painter.drawLine(QPointF(6.5, 11), QPointF(10.5, 11))
        painter.drawLine(QPointF(13, 11), QPointF(17.5, 11))
        painter.drawLine(QPointF(6.5, 14.2), QPointF(13.5, 14.2))
    elif kind == "output":
        path = QPainterPath(QPointF(3, 7.5))
        path.arcTo(QRectF(3, 5.5, 3, 3), 180, -90)
        path.lineTo(9, 7.5)
        path.lineTo(11, 9.5)
        path.lineTo(19, 9.5)
        path.arcTo(QRectF(17, 7.5, 4, 4), 90, -90)
        path.lineTo(21, 17.5)
        path.arcTo(QRectF(17, 15.5, 4, 4), 0, -90)
        path.lineTo(5, 19.5)
        path.arcTo(QRectF(3, 15.5, 4, 4), 270, -90)
        path.lineTo(3, 9.5)
        path.closeSubpath()
        painter.drawPath(path)
    elif kind == "convert":
        painter.drawEllipse(QPointF(12, 12), 9, 9)
        painter.drawLine(QPointF(9, 12), QPointF(15, 12))
        path = QPainterPath(QPointF(12.6, 8.8))
        path.lineTo(15.8, 12)
        path.lineTo(12.6, 15.2)
        painter.drawPath(path)
    painter.restore()
