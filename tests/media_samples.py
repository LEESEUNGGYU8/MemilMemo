"""시험에 쓸 작은 동영상(AVI 안의 JPEG)과 PDF 를 그 자리에서 만든다."""
from __future__ import annotations

import struct

from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QRectF
from PySide6.QtGui import QColor, QImage, QPageSize, QPainter, QPdfWriter


def _jpeg(i: int, count: int, w: int, h: int, dark: int) -> bytes:
    image = QImage(w, h, QImage.Format_RGB32)
    image.fill(QColor("#000000" if i < dark else "#FFFFFF"))
    p = QPainter(image)
    if i >= dark:
        p.fillRect(0, 0, int(w * (i + 1) / count), 20, QColor("#C0392B"))
    p.end()
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    image.save(buf, "JPEG", 80)
    return bytes(buf.data())


def _chunk(tag: bytes, data: bytes) -> bytes:
    return tag + struct.pack("<I", len(data)) + data + (b"\0" if len(data) % 2 else b"")


def video(path, frames: int = 60, w: int = 320, h: int = 180, fps: int = 20,
          dark: int = 0) -> str:
    """길이 frames/fps 초의 동영상. 앞의 ``dark`` 장면은 검은 화면이다."""
    write_avi(path, [_jpeg(i, frames, w, h, dark) for i in range(frames)], w, h, fps)
    return str(path)


def write_avi(path, pictures: list[bytes], w: int, h: int, fps: int) -> None:
    """JPEG 그림을 차례로 이은 동영상(소리 없음)을 쓴다."""
    frames, big = len(pictures), max(map(len, pictures))
    avih = struct.pack("<14I", 1000000 // fps, big * fps, 0, 0x10, frames, 0, 1, big, w, h,
                       0, 0, 0, 0)
    strh = struct.pack("<4s4sIHHIIIIIIIIhhhh", b"vids", b"MJPG", 0, 0, 0, 0, 1, fps, 0, frames,
                       big, 0xFFFFFFFF, 0, 0, 0, w, h)
    strf = struct.pack("<IiiHH4sIiiII", 40, w, h, 1, 24, b"MJPG", w * h * 3, 0, 0, 0, 0)
    body = index = b""
    offset = 4
    for picture in pictures:
        c = _chunk(b"00dc", picture)
        index += struct.pack("<4sIII", b"00dc", 0x10, offset, len(picture))
        offset += len(c)
        body += c
    stream = _chunk(b"LIST", b"strl" + _chunk(b"strh", strh) + _chunk(b"strf", strf))
    data = (b"AVI " + _chunk(b"LIST", b"hdrl" + _chunk(b"avih", avih) + stream)
            + _chunk(b"LIST", b"movi" + body) + _chunk(b"idx1", index))
    path.write_bytes(_chunk(b"RIFF", data))


def pdf(path, pages: int = 3) -> str:
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.A5))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0))
    writer.setResolution(72)
    p = QPainter(writer)
    for i in range(pages):
        if i:
            writer.newPage()
        p.fillRect(QRectF(0, 0, writer.width(), writer.height() * (i + 1) / (pages + 1)),
                   QColor.fromHsv(i * 40 % 360, 160, 220))
    p.end()
    return str(path)
