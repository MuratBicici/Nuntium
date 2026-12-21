"""python tools/make_icon.py   ->   src/nuntium/icon.png and packaging/nuntium.ico"""

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath

HERE = Path(__file__).resolve().parent.parent


def gradient(x1, y1, x2, y2, first, last):
    g = QLinearGradient(x1, y1, x2, y2)
    g.setColorAt(0, QColor(first))
    g.setColorAt(1, QColor(last))
    return g


def draw(size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 256, size / 256)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(gradient(0, 0, 256, 256, "#2a2f52", "#12141f"))
    p.drawRoundedRect(QRectF(8, 8, 240, 240), 58, 58)
    # a bell with a lit dot: something new
    body = QPainterPath()
    body.moveTo(128, 52)
    body.cubicTo(88, 52, 74, 84, 74, 116)
    body.lineTo(74, 150)
    body.lineTo(58, 172)
    body.lineTo(198, 172)
    body.lineTo(182, 150)
    body.lineTo(182, 116)
    body.cubicTo(182, 84, 168, 52, 128, 52)
    p.setBrush(gradient(60, 52, 196, 172, "#949edb", "#ba94db"))
    p.drawPath(body)
    p.drawRoundedRect(QRectF(118, 40, 20, 20), 10, 10)
    p.setBrush(QColor(255, 255, 255, 70))
    p.drawEllipse(QRectF(110, 178, 36, 26))
    p.setBrush(gradient(166, 44, 206, 84, "#ba94db", "#f4c6d7"))
    p.drawEllipse(QRectF(162, 40, 46, 46))
    p.end()
    return image


def png(size: int) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    draw(size).save(buffer, "PNG")
    return bytes(buffer.data().data())


app = QGuiApplication(sys.argv)
draw(256).save(str(HERE / "src" / "nuntium" / "icon.png"))
sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
pictures = [png(size) for size in sizes]
header, offset = struct.pack("<HHH", 0, 1, len(sizes)), 6 + 16 * len(sizes)
for size, data in zip(sizes, pictures, strict=True):
    header += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
    offset += len(data)
(HERE / "packaging" / "nuntium.ico").write_bytes(header + b"".join(pictures))
