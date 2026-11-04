"""桌台二维码：segno 出矩阵，本模块直接渲染为 SVG / PNG（PNG 用纯 zlib 手写，不引 Pillow）。"""
from __future__ import annotations

import struct
import zlib
from typing import List

import segno


def _matrix(content: str) -> List[List[int]]:
    qr = segno.make(content, error="m")
    return [[1 if cell else 0 for cell in row] for row in qr.matrix]


def render_svg(content: str, scale: int = 8, border: int = 2, dark: str = "#111111", light: str = "#ffffff") -> str:
    matrix = _matrix(content)
    size = len(matrix)
    full = size + border * 2
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" shape-rendering="crispEdges">'
        % (full * scale, full * scale, full, full),
        '<rect width="%d" height="%d" fill="%s"/>' % (full, full, light),
        '<g fill="%s">' % dark,
    ]
    for y, row in enumerate(matrix):
        x = 0
        while x < size:
            if row[x]:
                start = x
                while x < size and row[x]:
                    x += 1
                parts.append('<rect x="%d" y="%d" width="%d" height="1"/>' % (start + border, y + border, x - start))
            else:
                x += 1
    parts.append("</g></svg>")
    return "".join(parts)


def render_png(content: str, scale: int = 10, border: int = 2) -> bytes:
    matrix = _matrix(content)
    size = len(matrix)
    full = size + border * 2
    width = height = full * scale
    raw = bytearray()
    for py in range(height):
        raw.append(0)  # filter type 0
        y = py // scale - border
        for px in range(width):
            x = px // scale - border
            if 0 <= x < size and 0 <= y < size and matrix[y][x]:
                raw.extend(b"\x00\x00\x00")
            else:
                raw.extend(b"\xff\xff\xff")
    compressed = zlib.compress(bytes(raw), 9)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", compressed)
            + chunk(b"IEND", b""))
