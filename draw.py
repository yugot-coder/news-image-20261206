#!/usr/bin/env python3
"""news-image-20261206 -- "THE WORLD TODAY": Sunday 6 December 2026.

A one-page broadsheet poster summing up the world news of Sunday
6 December 2026, drawn with the Python standard library only: this
file parses DejaVu TrueType fonts itself (cmap format 4, glyf
outlines), rasterises glyphs with 4x supersampling, draws the page
on an RGB canvas and writes a PNG with zlib -- no Pillow, no network,
no timestamps, so the output is fully deterministic.

Layout: masthead naming the day, one hero story (Bitcoin's crash
deepens into Sunday) with a price chart, six grid stories and an
"Also Today" strip. Every picture element is a simple shape drawn
here -- no photographs, no copied artwork. Every story carries its
source and date on the page.

Run:  python3 draw.py            -> writes entry.png beside this file
The grader entrypoint (main.py, stdlib only) ships that PNG.
"""

import math
import struct
import zlib
from pathlib import Path

W, H = 1024, 1024
SS = 4  # glyph supersampling factor

PAPER = (247, 243, 232)
PANEL = (255, 252, 245)
INK = (22, 20, 16)
GRAY = (96, 90, 78)
HAIR = (178, 170, 152)
RED = (178, 26, 26)
NAVY = (24, 42, 76)
TEAL = (16, 94, 82)
GOLD = (146, 106, 16)
SKY = (198, 218, 234)
SEA = (44, 90, 126)
SAND = (232, 214, 178)
WHITE = (255, 255, 255)
ORANGE = (214, 110, 20)

FD = "/usr/share/fonts/truetype/dejavu"
SERIF_B = FD + "/DejaVuSerif-Bold.ttf"
SERIF = FD + "/DejaVuSerif.ttf"
SANS_B = FD + "/DejaVuSans-Bold.ttf"
SANS = FD + "/DejaVuSans.ttf"

HERE = Path(__file__).resolve().parent


# ------------------------------------------------------------------ fonts
class Font:
    """Minimal TrueType reader: cmap format 4, hmtx, loca + glyf."""

    def __init__(self, path):
        self.data = Path(path).read_bytes()
        d = self.data
        ntab = struct.unpack_from(">H", d, 4)[0]
        self.tables = {}
        for i in range(ntab):
            off = 12 + 16 * i
            tag = d[off:off + 4].decode("latin-1")
            toff, tlen = struct.unpack_from(">II", d, off + 8)
            self.tables[tag] = (toff, tlen)
        head = self.tables["head"][0]
        self.upm = struct.unpack_from(">H", d, head + 18)[0]
        self.loca_fmt = struct.unpack_from(">h", d, head + 50)[0]
        self.num_glyphs = struct.unpack_from(
            ">H", d, self.tables["maxp"][0] + 4)[0]
        self.num_hmetrics = struct.unpack_from(
            ">H", d, self.tables["hhea"][0] + 34)[0]
        self.segments, self.glyph_array, self.array_off = self._read_cmap()
        self._cache = {}

    def _read_cmap(self):
        d = self.data
        base = self.tables["cmap"][0]
        nsub = struct.unpack_from(">H", d, base + 2)[0]
        sub = None
        for i in range(nsub):
            plat, enc, soff = struct.unpack_from(
                ">HHI", d, base + 4 + 8 * i)
            fmt = struct.unpack_from(">H", d, base + soff)[0]
            if fmt == 4 and (plat, enc) in ((3, 1), (0, 3), (0, 4)):
                sub = base + soff
                break
        if sub is None:
            raise ValueError("no cmap format 4 in " + str(base))
        nseg = struct.unpack_from(">H", d, sub + 6)[0] // 2
        p = sub + 14
        ends = struct.unpack_from(">%dH" % nseg, d, p)
        p += 2 * nseg + 2
        starts = struct.unpack_from(">%dH" % nseg, d, p)
        p += 2 * nseg
        deltas = struct.unpack_from(">%dh" % nseg, d, p)
        p += 2 * nseg
        ro_addr = p
        ranges = struct.unpack_from(">%dH" % nseg, d, p)
        p += 2 * nseg
        array_off = p
        nglyph = (len(d) - p) // 2
        glyphs = struct.unpack_from(">%dH" % nglyph, d, p)
        segs = []
        for i in range(nseg):
            segs.append((starts[i], ends[i], deltas[i], ranges[i],
                         ro_addr + 2 * i))
        return segs, glyphs, array_off

    def glyph_id(self, ch):
        code = ord(ch)
        for lo, hi, delta, ro, addr in self.segments:
            if lo <= code <= hi:
                if ro == 0:
                    return (code + delta) % 65536
                idx = (addr - self.array_off) // 2 + ro // 2 + (code - lo)
                g = self.glyph_array[idx] if 0 <= idx < len(self.glyph_array) else 0
                return (g + delta) % 65536 if g else 0
        return 0

    def advance(self, gid):
        hm = self.tables["hmtx"][0]
        i = gid if gid < self.num_hmetrics else self.num_hmetrics - 1
        return struct.unpack_from(">H", self.data, hm + 4 * i)[0]

    def _loca(self, gid):
        lo = self.tables["loca"][0]
        if self.loca_fmt == 0:
            a = struct.unpack_from(">H", self.data, lo + 2 * gid)[0] * 2
            b = struct.unpack_from(">H", self.data, lo + 2 * gid + 2)[0] * 2
        else:
            a = struct.unpack_from(">I", self.data, lo + 4 * gid)[0]
            b = struct.unpack_from(">I", self.data, lo + 4 * gid + 4)[0]
        return a, b

    def outline(self, gid):
        """(contours, x_min, y_min, x_max, y_max); contour points are
        (x, y, on_curve) in font units."""
        if gid in self._cache:
            return self._cache[gid]
        d = self.data
        go = self.tables["glyf"][0]
        a, b = self._loca(gid)
        if b <= a:
            res = ([], 0, 0, 0, 0)
            self._cache[gid] = res
            return res
        p = go + a
        ncont, xmin, ymin, xmax, ymax = struct.unpack_from(">hhhhh", d, p)
        if ncont < 0:
            res = self._composite(p, xmin, ymin, xmax, ymax)
            self._cache[gid] = res
            return res
        p += 10
        ends = struct.unpack_from(">%dH" % ncont, d, p)
        p += 2 * ncont
        n_instr = struct.unpack_from(">H", d, p)[0]
        p += 2 + n_instr
        npts = ends[-1] + 1
        flags = []
        while len(flags) < npts:
            fl = d[p]
            p += 1
            flags.append(fl)
            if fl & 0x08:
                flags.extend([fl] * d[p])
                p += 1
        xs, ys = [], []
        x = 0
        for fl in flags:
            if fl & 0x02:
                v = d[p]
                p += 1
                x += v if fl & 0x10 else -v
            elif fl & 0x10:
                pass
            else:
                x += struct.unpack_from(">h", d, p)[0]
                p += 2
            xs.append(x)
        y = 0
        for fl in flags:
            if fl & 0x04:
                v = d[p]
                p += 1
                y += v if fl & 0x20 else -v
            elif fl & 0x20:
                pass
            else:
                y += struct.unpack_from(">h", d, p)[0]
                p += 2
            ys.append(y)
        contours, start = [], 0
        for end in ends:
            contours.append([(xs[i], ys[i], bool(flags[i] & 1))
                             for i in range(start, end + 1)])
            start = end + 1
        res = (contours, xmin, ymin, xmax, ymax)
        self._cache[gid] = res
        return res

    def _composite(self, p, xmin, ymin, xmax, ymax):
        d = self.data
        p += 10
        contours = []
        while True:
            flags, comp = struct.unpack_from(">HH", d, p)
            p += 4
            if flags & 0x0001:
                dx, dy = struct.unpack_from(">hh", d, p)
                p += 4
            else:
                dx, dy = struct.unpack_from(">bb", d, p)
                p += 2
            sx = sy = 1.0
            if flags & 0x0008:
                sx = sy = struct.unpack_from(">h", d, p)[0] / 16384.0
                p += 2
            elif flags & 0x0040:
                sx = struct.unpack_from(">h", d, p)[0] / 16384.0
                sy = struct.unpack_from(">h", d, p + 2)[0] / 16384.0
                p += 4
            elif flags & 0x0080:
                vals = struct.unpack_from(">hhhh", d, p)
                sx, _, _, sy = (v / 16384.0 for v in vals)
                p += 8
            sub = self.outline(comp)[0]
            for contour in sub:
                contours.append([(int(round(x * sx + dx)),
                                  int(round(y * sy + dy)), on)
                                 for (x, y, on) in contour])
            if not flags & 0x0020:
                break
        return (contours, xmin, ymin, xmax, ymax)


_FONTS = {}


def get_font(path):
    if path not in _FONTS:
        _FONTS[path] = Font(path)
    return _FONTS[path]


def _flatten(contour):
    """Contour of (x, y, on) -> flat polygon of (float x, float y)."""
    n = len(contour)
    if n == 0:
        return []
    start = next((i for i, (_, _, on) in enumerate(contour) if on), None)
    if start is None:
        poly = [((contour[-1][0] + contour[0][0]) / 2.0,
                 (contour[-1][1] + contour[0][1]) / 2.0)]
        order = list(range(n))
    else:
        poly = [(float(contour[start][0]), float(contour[start][1]))]
        order = [(start + i) % n for i in range(1, n + 1)]
    cur = poly[0]
    i = 0
    while i < len(order):
        x, y, on = contour[order[i]]
        if on:
            poly.append((float(x), float(y)))
            cur = (float(x), float(y))
            i += 1
            continue
        j = order[(i + 1) % len(order)] if i + 1 < len(order) else order[0]
        nx, ny, non = contour[j]
        if non:
            end, nxt = (float(nx), float(ny)), i + 2
        else:
            end, nxt = ((x + nx) / 2.0, (y + ny) / 2.0), i + 1
        dist = max(abs(x - cur[0]), abs(y - cur[1]),
                   abs(end[0] - x), abs(end[1] - y))
        steps = max(2, int(dist / 24.0) + 1)
        for s in range(1, steps + 1):
            t = s / steps
            mt = 1.0 - t
            poly.append((mt * mt * cur[0] + 2 * mt * t * x + t * t * end[0],
                         mt * mt * cur[1] + 2 * mt * t * y + t * t * end[1]))
        cur = end
        i = nxt
    return poly


class Glyph:
    __slots__ = ("bmp", "w", "h", "xoff", "yoff", "adv")


_GLYPH = {}


def rasterize(font_path, size, ch):
    """Bitmap glyph (coverage 0..255) with pen offsets and advance."""
    key = (font_path, size, ch)
    if key in _GLYPH:
        return _GLYPH[key]
    font = get_font(font_path)
    gid = font.glyph_id(ch)
    contours, xmin, ymin, xmax, ymax = font.outline(gid)
    g = Glyph()
    g.adv = font.advance(gid) * size / font.upm
    if not contours or xmax <= xmin or ymax <= ymin:
        g.bmp, g.w, g.h, g.xoff, g.yoff = b"", 0, 0, 0, 0
        _GLYPH[key] = g
        return g
    scale = size * SS / font.upm
    wss = int((xmax - xmin) * scale) + 2
    hss = int((ymax - ymin) * scale) + 2
    buf = bytearray(wss * hss)
    polys = []
    for contour in contours:
        poly = _flatten(contour)
        polys.append([((x - xmin) * scale + 0.5,
                       (ymax - y) * scale + 0.5) for (x, y) in poly])
    for j in range(hss):
        yc = j + 0.5
        xs = []
        for poly in polys:
            m = len(poly)
            for i in range(m):
                x0, y0 = poly[i]
                x1, y1 = poly[(i + 1) % m]
                if y0 == y1:
                    continue
                if (y0 <= yc < y1) or (y1 <= yc < y0):
                    xs.append(x0 + (yc - y0) * (x1 - x0) / (y1 - y0))
        xs.sort()
        for k in range(0, len(xs) - 1, 2):
            xa = max(0, int(xs[k] + 0.5))
            xb = min(wss, int(xs[k + 1] + 0.5))
            for x in range(xa, xb):
                buf[j * wss + x] = 255
    w = (wss + SS - 1) // SS
    h = (hss + SS - 1) // SS
    bmp = bytearray(w * h)
    for j in range(h):
        for i in range(w):
            tot = cnt = 0
            for dj in range(SS):
                for di in range(SS):
                    yy, xx = j * SS + dj, i * SS + di
                    if yy < hss and xx < wss:
                        tot += buf[yy * wss + xx]
                        cnt += 1
            bmp[j * w + i] = tot // cnt if cnt else 0
    g.bmp = bytes(bmp)
    g.w, g.h = w, h
    g.xoff = int(xmin * size / font.upm)
    g.yoff = -int(ymax * size / font.upm + 0.5)
    _GLYPH[key] = g
    return g


def text_width(font_path, size, text):
    font = get_font(font_path)
    return sum(font.advance(font.glyph_id(ch)) * size / font.upm
               for ch in text)


def wrap_text(font_path, size, text, max_w):
    lines, cur = [], ""
    for word in text.split(" "):
        trial = (cur + " " + word).strip()
        if text_width(font_path, size, trial) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


# ------------------------------------------------------------------ canvas
class Canvas:
    def __init__(self, w, h, bg):
        self.w, self.h = w, h
        self.buf = bytearray(w * h * 3)
        self.rect(0, 0, w, h, bg)

    def rect(self, x, y, w, h, color):
        x0, y0 = max(0, int(x)), max(0, int(y))
        x1, y1 = min(self.w, int(x + w)), min(self.h, int(y + h))
        r, g, b = color
        for yy in range(y0, y1):
            base = (yy * self.w + x0) * 3
            for xx in range(x0, x1):
                o = base + (xx - x0) * 3
                self.buf[o] = r
                self.buf[o + 1] = g
                self.buf[o + 2] = b

    def outline(self, x, y, w, h, color, t=1):
        self.rect(x, y, w, t, color)
        self.rect(x, y + h - t, w, t, color)
        self.rect(x, y, t, h, color)
        self.rect(x + w - t, y, t, h, color)

    def line(self, x0, y0, x1, y1, color, width=1):
        x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
        steps = max(abs(x1 - x0), abs(y1 - y0), 1) * 2 + 1
        r = width // 2
        for s in range(steps + 1):
            t = s / steps
            cx = int(x0 + (x1 - x0) * t)
            cy = int(y0 + (y1 - y0) * t)
            self.rect(cx - r, cy - r, width, width, color)

    def circle(self, cx, cy, rad, color):
        rad = int(rad)
        for dy in range(-rad, rad + 1):
            dx = int((rad * rad - dy * dy) ** 0.5)
            self.rect(cx - dx, cy + dy, 2 * dx + 1, 1, color)

    def ring(self, cx, cy, rad, color, width=3):
        rad = int(rad)
        for dy in range(-rad, rad + 1):
            dx = int((rad * rad - dy * dy) ** 0.5)
            inner = int(((rad - width) ** 2 - dy * dy) ** 0.5) \
                if abs(dy) < rad - width else 0
            self.rect(cx - dx, cy + dy, dx - inner, 1, color)
            self.rect(cx + inner, cy + dy, dx - inner + 1, 1, color)

    def polygon(self, points, color):
        if len(points) < 3:
            return
        y0, y1 = int(min(p[1] for p in points)), int(max(p[1] for p in points))
        for j in range(y0, y1 + 1):
            yc = j + 0.5
            xs = []
            m = len(points)
            for i in range(m):
                x0, ya = points[i]
                x1, yb = points[(i + 1) % m]
                if ya == yb:
                    continue
                if (ya <= yc < yb) or (yb <= yc < ya):
                    xs.append(x0 + (yc - ya) * (x1 - x0) / (yb - ya))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                xa = int(xs[k] + 0.5)
                xb = int(xs[k + 1] + 0.5)
                if xb > xa:
                    self.rect(xa, j, xb - xa, 1, color)

    def blit(self, glyph, x, y, color):
        if glyph.w == 0:
            return
        r, g, b = color
        for j in range(glyph.h):
            yy = y + j
            if yy < 0 or yy >= self.h:
                continue
            for i in range(glyph.w):
                a = glyph.bmp[j * glyph.w + i]
                if a == 0:
                    continue
                xx = x + i
                if xx < 0 or xx >= self.w:
                    continue
                o = (yy * self.w + xx) * 3
                if a == 255:
                    self.buf[o] = r
                    self.buf[o + 1] = g
                    self.buf[o + 2] = b
                else:
                    self.buf[o] = (r * a + self.buf[o] * (255 - a)) // 255
                    self.buf[o + 1] = (g * a + self.buf[o + 1] * (255 - a)) // 255
                    self.buf[o + 2] = (b * a + self.buf[o + 2] * (255 - a)) // 255

    def text(self, x, y_baseline, text, font_path, size, color):
        pen = float(x)
        for ch in text:
            g = rasterize(font_path, size, ch)
            if g.w:
                self.blit(g, int(pen + g.xoff), int(y_baseline + g.yoff), color)
            pen += g.adv
        return pen

    def text_center(self, cx, y_baseline, text, font_path, size, color):
        w = text_width(font_path, size, text)
        return self.text(cx - w / 2, y_baseline, text, font_path, size, color)

    def para(self, x, y, text, font_path, size, color, max_w, leading,
             max_lines=None):
        yy = y
        lines = wrap_text(font_path, size, text, max_w)
        if max_lines:
            lines = lines[:max_lines]
        for line in lines:
            self.text(x, yy + size, line, font_path, size, color)
            yy += leading
        return yy


def _chunk(tag, data):
    return (struct.pack(">I", len(data)) + tag + data +
            struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def write_png(cv, path):
    raw = bytearray()
    for j in range(cv.h):
        raw.append(0)
        raw += cv.buf[j * cv.w * 3:(j + 1) * cv.w * 3]
    ihdr = struct.pack(">IIBBBBB", cv.w, cv.h, 8, 2, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) +
           _chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
           _chunk(b"IEND", b""))
    Path(path).write_bytes(png)
    return len(png)


# ------------------------------------------------------------------ helpers
def rule(cv, x0, y, x1, width=1, color=INK):
    cv.rect(x0, y, x1 - x0, width, color)


def kicker(cv, x, y, text):
    cv.text(x, y + 14, text, SANS_B, 14, RED)
    w = text_width(SANS_B, 14, text)
    rule(cv, x + w + 8, y + 8, x + w + 34, width=2, color=RED)


# ------------------------------------------------------------------- icons
def icon_star(cv, x, y, s):
    """Five-point star in a navy disc."""
    cv.circle(x + s // 2, y + s // 2, s // 2, NAVY)
    cx, cy, r = x + s / 2, y + s / 2, s * 0.34
    pts = []
    for k in range(10):
        ang = -3.14159 / 2 + k * 3.14159 / 5
        rr = r if k % 2 == 0 else r * 0.45
        pts.append((cx + rr * math.cos(ang),
                    cy + rr * math.sin(ang)))
    cv.polygon(pts, GOLD)


def icon_flame(cv, x, y, s):
    """Flame: orange outer, red inner."""
    cv.polygon([(x + s * 0.5, y + s * 0.02), (x + s * 0.78, y + s * 0.35),
                (x + s * 0.95, y + s * 0.62), (x + s * 0.82, y + s * 0.95),
                (x + s * 0.18, y + s * 0.95), (x + s * 0.05, y + s * 0.62),
                (x + s * 0.22, y + s * 0.35)], ORANGE)
    cv.polygon([(x + s * 0.5, y + s * 0.35), (x + s * 0.68, y + s * 0.55),
                (x + s * 0.62, y + s * 0.85), (x + s * 0.38, y + s * 0.85),
                (x + s * 0.32, y + s * 0.55)], RED)


def icon_mine(cv, x, y, s):
    """Mountain with a mine entrance."""
    cv.polygon([(x, y + s), (x + s * 0.5, y + s * 0.1),
                (x + s, y + s)], (120, 110, 95))
    cv.polygon([(x + s * 0.32, y + s * 0.55), (x + s * 0.68, y + s * 0.55),
                (x + s * 0.68, y + s), (x + s * 0.32, y + s)], INK)
    cv.polygon([(x + s * 0.5, y + s * 0.55), (x + s * 0.5, y + s * 0.2),
                (x + s * 0.85, y + s * 0.32)], RED)


def icon_flag(cv, x, y, s):
    """Chequered flag on a pole."""
    cv.rect(x + s * 0.08, y, 3, s, INK)
    for r in range(3):
        for c in range(4):
            if (r + c) % 2 == 0:
                cv.rect(x + s * 0.14 + c * s * 0.2,
                        y + s * 0.08 + r * s * 0.2,
                        s * 0.2, s * 0.2, INK)
    cv.outline(x + s * 0.14, y + s * 0.08, s * 0.8, s * 0.6, INK, 1)


def icon_dome(cv, x, y, s):
    """Parliament dome on columns."""
    cv.polygon([(x + s * 0.25, y + s * 0.45), (x + s * 0.25, y + s * 0.2),
                (x + s * 0.5, y), (x + s * 0.75, y + s * 0.2),
                (x + s * 0.75, y + s * 0.45)], NAVY)
    cv.rect(x + s * 0.2, y + s * 0.45, s * 0.6, s * 0.08, NAVY)
    for i in range(4):
        cx = x + s * (0.26 + i * 0.16)
        cv.rect(cx, y + s * 0.55, s * 0.07, s * 0.4, NAVY)
    cv.rect(x + s * 0.15, y + s * 0.95, s * 0.7, s * 0.05, NAVY)


def icon_gavel(cv, x, y, s):
    """Gavel: head, handle, sound block."""
    cv.rect(x + s * 0.1, y + s * 0.12, s * 0.55, s * 0.22, INK)
    cv.rect(x + s * 0.62, y + s * 0.12, s * 0.1, s * 0.22, GOLD)
    cv.line(x + s * 0.35, y + s * 0.34, x + s * 0.75, y + s * 0.8, INK, 4)
    cv.rect(x + s * 0.55, y + s * 0.82, s * 0.4, s * 0.1, INK)


def icon_chart(cv, x, y, w, h):
    """Bitcoin daily closes, 2-6 Dec 2026, in $ thousands."""
    cv.rect(x, y, w, h, NAVY)
    cv.outline(x, y, w, h, INK, 2)
    cv.text(x + 14, y + 22, "BITCOIN, DAILY CLOSE, $ THOUSANDS",
            SANS_B, 12, (200, 210, 225))
    pts = [("2 Dec", 58.9), ("3 Dec", 52.9), ("4 Dec", 45.5),
           ("5 Dec", 45.0), ("6 Dec", 43.2)]
    px0, px1 = x + 46, x + w - 16
    py0, py1 = y + 44, y + h - 46
    lo, hi = 40.0, 62.0

    def X(i):
        return px0 + (px1 - px0) * i / (len(pts) - 1)

    def Y(v):
        return py1 - (py1 - py0) * (v - lo) / (hi - lo)

    for gv in (40, 50, 60):
        gy = Y(gv)
        cv.line(px0, gy, px1, gy, (70, 95, 130), 1)
        cv.text(px0 - 34, gy + 4, str(gv), SANS, 11, (200, 210, 225))
    cv.line(px0, py1, px1, py1, (200, 210, 225), 1)
    for i in range(len(pts) - 1):
        cv.line(X(i), Y(pts[i][1]), X(i + 1), Y(pts[i + 1][1]), RED, 4)
    for i, (lab, v) in enumerate(pts):
        cv.circle(int(X(i)), int(Y(v)), 5, WHITE)
        cv.ring(int(X(i)), int(Y(v)), 5, RED, 2)
        lx = min(max(X(i) - 16, x + 8), x + w - 52)
        cv.text(lx, Y(v) - 12, "$%.1fk" % v, SANS_B, 11, WHITE)
        lx2 = min(X(i) - 12, x + w - 40)
        cv.text(lx2, py1 + 15, lab, SANS, 11, (200, 210, 225))
    cv.text(x + 14, y + h - 12, "2 Dec open $59.7k  >  6 Dec ~$43.2k",
            SANS, 11, (200, 210, 225))


# -------------------------------------------------------------------- page
def main():
    cv = Canvas(W, H, PAPER)
    cv.outline(12, 12, W - 24, H - 24, INK, 3)
    cv.outline(20, 20, W - 40, H - 40, INK, 1)

    # ---- masthead ------------------------------------------------------
    cv.text(40, 48, "No. 340", SANS, 14, GRAY)
    rt = "SUNDAY EDITION  •  ONE DAY'S WORLD NEWS"
    cv.text(W - 40 - text_width(SANS, 14, rt), 48, rt, SANS, 14, GRAY)
    rule(cv, 40, 56, W - 40, 1, HAIR)

    size = 78
    while size > 40:
        if text_width(SERIF_B, size, "THE WORLD TODAY") <= 920:
            break
        size -= 2
    cv.text_center(W // 2, 62 + size, "THE WORLD TODAY", SERIF_B, size, INK)
    rule(cv, 40, 152, W - 40, 2)
    cv.text_center(W // 2, 190, "SUNDAY 6 DECEMBER 2026", SERIF_B, 30, INK)
    cv.text_center(W // 2, 214,
                   "From Fort Hood to Fujian, Abu Dhabi to Wall Street — the day in full",
                   SERIF, 19, GRAY)
    rule(cv, 40, 222, W - 40, 2)

    # ---- hero: Bitcoin crash -------------------------------------------
    cv.text_center(W // 2, 232 + 54, "BITCOIN'S CRASH DEEPENS",
                   SERIF_B, 54, INK)
    cv.text_center(W // 2, 314,
                   "From $59,700 to about $43,200 in four days",
                   SERIF_B, 25, INK)

    icon_chart(cv, 48, 334, 404, 174)

    dx, dw = 480, 496
    y = cv.para(dx, 336,
                "Bitcoin slid to about $43,200 early on Sunday, days after "
                "crashing below $42,000 on Friday and touching $40,907 on "
                "Saturday — its lowest since January 2024.",
                SERIF, 17, INK, dw, 22)
    y = cv.para(dx, y + 8,
                "The trigger: a 2 December US warning that AI advances "
                "threaten encryption, confirmed on Saturday by OpenAI and "
                "Anthropic.",
                SERIF, 17, INK, dw, 22)
    cv.text(dx, y + 20, "DOWN 27% IN A WEEK  •  $3.9BN LIQUIDATED",
            SANS_B, 14, RED)
    cv.text(dx, y + 38, "Sources: Finnhub 6 Dec, CNBC 5 Dec, CoinGlass",
            SANS, 12, GRAY)

    rule(cv, 40, 522, W - 40, 2)

    # ---- grid: six stories ----------------------------------------------
    stories = [
        ("FORT HOOD", "Firing squad ends 17-year wait",
         "Nidal Hasan, who killed 13 in 2009, is executed by a 14-soldier "
         "firing squad — the first since WWII. AP, 5 Dec", icon_star),
        ("CHINA", "Tunnel fire kills 26",
         "A truck tyre fire traps a bus in the Jikeng Tunnel, Ningde; 22 "
         "die at the scene, four in hospital. CCTV, 5 Dec",
         icon_flame),
        ("PAKISTAN", "Eight killed in mine attack",
         "Militants storm the Reko Diq mine; Australian and South "
         "African staff among the dead. Reuters, 5 Dec",
         icon_mine),
        ("ABU DHABI", "Finale day: Hadjar on pole",
         "Isack Hadjar takes his first F1 pole for the finale at Yas "
         "Marina today. Motorsport.com, 5 Dec", icon_flag),
        ("WASHINGTON", "Waltz to be press secretary",
         "Trump names UN ambassador Mike Waltz as White House press "
         "secretary from 1 January. AP, 5 Dec", icon_dome),
        ("COURTS", "Bolton jailed for six months",
         "Ex-Trump adviser John Bolton gets six months in prison for "
         "mishandling classified material. AP, 5 Dec",
         icon_gavel),
    ]
    cw, ch, gx, gy = 304, 150, 8, 14
    x0, y0 = 40, 536
    for i, (kick, head, body, icon) in enumerate(stories):
        cx0 = x0 + (i % 3) * (cw + gx)
        cy0 = y0 + (i // 3) * (ch + gy)
        cv.outline(cx0, cy0, cw, ch, HAIR, 1)
        kicker(cv, cx0 + 12, cy0 + 10, kick)
        icon(cv, cx0 + cw - 52, cy0 + 8, 40)
        cv.para(cx0 + 12, cy0 + 34, head, SERIF_B, 20, INK, cw - 24 - 48,
                23, max_lines=2)
        cv.para(cx0 + 12, cy0 + 86, body, SERIF, 14, INK, cw - 24, 17,
                max_lines=3)

    # ---- Also Today strip ----------------------------------------------
    ay = 862
    rule(cv, 40, ay, W - 40, 2)
    cv.text_center(W // 2, ay + 22, "—  ALSO TODAY  —", SANS_B, 15, INK)
    rule(cv, 40, ay + 30, W - 40, 1, HAIR)
    strip = [
        ("NVIDIA", "Delays its quarterly 10-Q over control weaknesses. "
         "5 Dec."),
        ("CHINA", "Reuters: China tested a satellite missile interception."),
        ("YEMEN", "Saudi coalition strikes Houthi sites after Riyadh "
         "threats."),
        ("TRUMP MEDIA", "Pays $25m to meet a bitcoin loan margin call. "
         "5 Dec."),
    ]
    sw, sgap = 224, 8
    for i, (lead, text) in enumerate(strip):
        sx = 40 + i * (sw + sgap)
        if i:
            cv.line(sx - 5, ay + 40, sx - 5, ay + 94, HAIR, 1)
        cv.text(sx, ay + 54, lead, SANS_B, 13, RED)
        cv.para(sx, ay + 60, text, SERIF, 14, INK, sw, 17, max_lines=2)

    # ---- footer ---------------------------------------------------------
    rule(cv, 40, 966, W - 40, 1, HAIR)
    cv.text_center(W // 2, 988,
                   "Compiled Sunday 6 December 2026 from reports of the day  •  THE WORLD TODAY",
                   SERIF, 13, GRAY)

    n = write_png(cv, HERE / "entry.png")
    print("wrote entry.png", (W, H), n, "bytes")


if __name__ == "__main__":
    main()
