"""Generate the XCSE application icon and logo PNG (pure Python, no dependencies).

Draws a custom glitch-style Xbox-inspired emblem: graphite rounded tile, green
orb, white X, and red / green / gold / cyan glitch bars. Not a Microsoft logo.

Usage: python tools/make_icon.py
Outputs: assets/xcse.ico (16, 32, 48, 64, 256 px) and assets/xcse_logo.png (256 px).
"""
from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return low if value < low else high if value > high else value


class Canvas:
    """Tiny premultiplied-alpha RGBA canvas with anti-aliased signed-distance shapes."""

    def __init__(self, size: int):
        self.size = size
        self.scale = size / 256.0
        self.data = [[(0.0, 0.0, 0.0, 0.0) for _ in range(size)] for _ in range(size)]

    def blend(self, x: int, y: int, color: tuple, alpha: float) -> None:
        a = clamp(alpha)
        if a <= 0.0:
            return
        r, g, b = (color[0] / 255.0, color[1] / 255.0, color[2] / 255.0)
        dr, dg, db, da = self.data[y][x]
        self.data[y][x] = (r * a + dr * (1 - a), g * a + dg * (1 - a), b * a + db * (1 - a), a + da * (1 - a))

    def _coverage(self, distance_256: float) -> float:
        # distance in 0..256 space -> pixel-space signed distance; 0.5 px feather
        return clamp(0.5 - distance_256 * self.scale, 0.0, 1.0)

    def _pixel(self, x: int, y: int) -> tuple[float, float]:
        return ((x + 0.5) / self.scale, (y + 0.5) / self.scale)

    @staticmethod
    def _sdf_round_rect(px: float, py: float, cx: float, cy: float, hx: float, hy: float, r: float) -> float:
        qx = abs(px - cx) - (hx - r)
        qy = abs(py - cy) - (hy - r)
        outside = math.hypot(max(qx, 0.0), max(qy, 0.0))
        inside = min(max(qx, qy), 0.0)
        return outside + inside - r

    def rounded_rect(self, x0, y0, x1, y1, radius, color, alpha=1.0, feather=True):
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        hx, hy = (x1 - x0) / 2, (y1 - y0) / 2
        for y in range(self.size):
            for x in range(self.size):
                px, py = self._pixel(x, y)
                d = self._sdf_round_rect(px, py, cx, cy, hx, hy, min(radius, hx, hy))
                cov = self._coverage(d) if feather else (1.0 if d <= 0 else 0.0)
                if cov > 0:
                    self.blend(x, y, color, cov * alpha)

    def rounded_rect_stroke(self, x0, y0, x1, y1, radius, width, color, alpha=1.0):
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        hx, hy = (x1 - x0) / 2, (y1 - y0) / 2
        half = width / 2
        for y in range(self.size):
            for x in range(self.size):
                px, py = self._pixel(x, y)
                d = self._sdf_round_rect(px, py, cx, cy, hx, hy, min(radius, hx, hy))
                cov = self._coverage(abs(d + half) - half)
                if cov > 0:
                    self.blend(x, y, color, cov * alpha)

    def circle(self, cx, cy, radius, color, alpha=1.0):
        for y in range(self.size):
            for x in range(self.size):
                px, py = self._pixel(x, y)
                d = math.hypot(px - cx, py - cy) - radius
                cov = self._coverage(d)
                if cov > 0:
                    self.blend(x, y, color, cov * alpha)

    def ring(self, cx, cy, radius, width, color, alpha=1.0):
        half = width / 2
        for y in range(self.size):
            for x in range(self.size):
                px, py = self._pixel(x, y)
                d = abs(math.hypot(px - cx, py - cy) - radius) - half
                cov = self._coverage(d)
                if cov > 0:
                    self.blend(x, y, color, cov * alpha)

    def line(self, x0, y0, x1, y1, width, color, alpha=1.0):
        half = width / 2
        dx, dy = x1 - x0, y1 - y0
        length_sq = dx * dx + dy * dy
        for y in range(self.size):
            for x in range(self.size):
                px, py = self._pixel(x, y)
                t = clamp(((px - x0) * dx + (py - y0) * dy) / length_sq, 0.0, 1.0)
                d = math.hypot(px - (x0 + t * dx), py - (y0 + t * dy)) - half
                cov = self._coverage(d)
                if cov > 0:
                    self.blend(x, y, color, cov * alpha)

    def background(self):
        top, bottom = (16, 24, 31), (6, 9, 12)
        for y in range(self.size):
            for x in range(self.size):
                px, py = self._pixel(x, y)
                d = self._sdf_round_rect(px, py, 128, 128, 124, 124, 48)
                cov = self._coverage(d)
                if cov > 0:
                    t = clamp((py - 4) / 248)
                    color = tuple(top[i] + (bottom[i] - top[i]) * t for i in range(3))
                    self.blend(x, y, color, cov)

    def to_rgba_bytes(self) -> bytes:
        out = bytearray()
        for y in range(self.size):
            out.append(0)  # PNG filter: none
            for x in range(self.size):
                r, g, b, a = self.data[y][x]
                if a <= 0.0:
                    out += b"\x00\x00\x00\x00"
                else:
                    out += bytes((
                        int(round(clamp(r / a) * 255)),
                        int(round(clamp(g / a) * 255)),
                        int(round(clamp(b / a) * 255)),
                        int(round(clamp(a) * 255)),
                    ))
        return bytes(out)


def draw(size: int) -> Canvas:
    c = Canvas(size)
    c.background()
    c.rounded_rect_stroke(5, 5, 251, 251, 44, 3.0, (30, 58, 48), 0.9)

    # Orb: dark inner disc, green rim, glow line.
    c.circle(128, 128, 66, (13, 38, 25), 0.98)
    c.ring(128, 128, 71, 8, (119, 239, 154), 0.98)
    c.circle(128, 128, 57, (15, 44, 29), 0.75)

    # White X.
    c.line(90, 92, 166, 164, 15, (244, 255, 246), 0.98)
    c.line(90, 164, 166, 92, 15, (244, 255, 246), 0.98)

    # Glitch bars (after the X so they cut through it).
    red = (225, 45, 57)
    green = (119, 239, 154)
    gold = (224, 182, 76)
    cyan = (85, 200, 255)
    c.rounded_rect(14, 120, 114, 129, 4, red, 0.98)
    c.rounded_rect(18, 132, 58, 135, 2, red, 0.75)
    c.rounded_rect(148, 80, 242, 88, 4, green, 0.98)
    c.rounded_rect(70, 210, 190, 217, 3, gold, 0.96)
    c.rounded_rect(166, 40, 240, 46, 3, cyan, 0.92)
    c.rounded_rect(214, 140, 242, 146, 3, green, 0.9)
    c.rounded_rect(104, 24, 152, 31, 3, gold, 0.95)
    # Offset ring fragments for a glitch effect.
    c.rounded_rect(6, 96, 16, 101, 2, green, 0.85)
    c.rounded_rect(240, 170, 250, 175, 2, red, 0.85)
    return c


def png_bytes(size: int, rgba: bytes) -> bytes:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(rgba, 9)) + chunk(b"IEND", b""))


def build() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    sizes = [256, 64, 48, 32, 16]
    images = []
    for size in sizes:
        canvas = draw(size)
        images.append((size, png_bytes(size, canvas.to_rgba_bytes())))
    (ASSETS / "xcse_logo.png").write_bytes(images[0][1])
    # ICO container with PNG-compressed images (supported by Windows Vista and later).
    header = struct.pack("<HHH", 0, 1, len(images))
    entries = b""
    payload = b""
    offset = 6 + 16 * len(images)
    for size, data in images:
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        payload += data
        offset += len(data)
    (ASSETS / "xcse.ico").write_bytes(header + entries + payload)
    print(f"Wrote {ASSETS / 'xcse.ico'} ({len(images)} sizes) and {ASSETS / 'xcse_logo.png'}")


if __name__ == "__main__":
    build()
