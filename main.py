#!/usr/bin/env python3
"""Corgi Astronaut Slurping Ramen in Zero Gravity.

A single original procedural illustration, drawn pixel by pixel with the
Python standard library only. The scene is rendered on a 2x supersampled
canvas and box-downsampled to 1024x1024 for smooth edges, then encoded
as PNG with a small hand-rolled encoder (zlib + struct).
"""

import math
import os
import struct
import zlib
from pathlib import Path

OUT_W = 1024
OUT_H = 1024
SS = 2                      # supersample factor
W = OUT_W * SS
H = OUT_H * SS


def C(hexstr):
    """'#rrggbb' -> (r, g, b) tuple."""
    h = hexstr.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


# ---------------------------------------------------------------- palette
INK       = C("#2b2140")   # soft dark outline
WALL_TOP  = C("#3a2d5e")
WALL_BOT  = C("#1d1638")
WALL_PAN  = C("#46376e")
WALL_LINE = C("#2a2050")
METAL     = C("#9aa7c7")
METAL_DK  = C("#5d6a92")
METAL_LT  = C("#d7def2")
SPACE     = C("#0a1030")
EARTH     = C("#2e7fe0")
EARTH_DK  = C("#1b56b8")
LAND      = C("#3fbf72")
LAND_DK   = C("#2a9a58")
CLOUD     = C("#ffffff")
ORANGE    = C("#f59b3c")
ORANGE_DK = C("#d97a24")
CREAM     = C("#fff3e0")
PINK      = C("#ff9db4")
PINK_DK   = C("#f26d8d")
SUIT      = C("#f4f6fb")
SUIT_SH   = C("#c9d2e8")
SUIT_DK   = C("#8fa0c4")
RED       = C("#e63b3b")
RED_DK    = C("#b81f2a")
GOLD      = C("#ffc94d")
NOODLE    = C("#ffd873")
NOODLE_DK = C("#eda93a")
SOUP      = C("#f2a13d")
WOOD      = C("#8a5a33")
WOOD_DK   = C("#6b4223")
TEAL      = C("#2fd4c4")
WHITE     = C("#ffffff")
BLACK     = C("#241a33")


class Canvas:
    """Tiny RGB raster with alpha-blended shape primitives.

    All public coordinates are in final-image (1024) space; internally
    everything is scaled by SS.
    """

    def __init__(self):
        self.px = bytearray(W * H * 3)

    # -- low level -------------------------------------------------------
    def _blend(self, x, y, color, alpha):
        if 0 <= x < W and 0 <= y < H:
            i = (y * W + x) * 3
            if alpha >= 255:
                self.px[i] = color[0]
                self.px[i + 1] = color[1]
                self.px[i + 2] = color[2]
            elif alpha > 0:
                a = alpha / 255.0
                b = 1.0 - a
                self.px[i] = int(color[0] * a + self.px[i] * b)
                self.px[i + 1] = int(color[1] * a + self.px[i + 1] * b)
                self.px[i + 2] = int(color[2] * a + self.px[i + 2] * b)

    _tables = {}

    def _span(self, y, x0, x1, color, alpha):
        """Fill a horizontal run fast (slice assignment / translate)."""
        if y < 0 or y >= H:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        if x1 < x0:
            return
        base = (y * W + x0) * 3
        n = x1 - x0 + 1
        if alpha >= 255:
            self.px[base:base + n * 3] = bytes(color) * n
        elif alpha > 0:
            key = (color, alpha)
            tables = self._tables.get(key)
            if tables is None:
                a = alpha / 255.0
                tables = tuple(
                    bytes(int(color[ch] * a + v * (1 - a)) for v in range(256))
                    for ch in range(3))
                self._tables[key] = tables
            for ch in range(3):
                seg = bytes(self.px[base + ch:base + n * 3:3])
                self.px[base + ch:base + n * 3:3] = seg.translate(tables[ch])

    # -- shapes ----------------------------------------------------------
    def vgradient(self, top, bottom):
        for y in range(H):
            t = y / (H - 1)
            r = int(top[0] + (bottom[0] - top[0]) * t)
            g = int(top[1] + (bottom[1] - top[1]) * t)
            b = int(top[2] + (bottom[2] - top[2]) * t)
            row = bytes((r, g, b)) * W
            self.px[y * W * 3:(y + 1) * W * 3] = row

    def ellipse(self, cx, cy, rx, ry, color, alpha=255, angle=0.0, clip=None):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        if angle == 0.0:
            # scanline fast path: one span per row
            for y in range(int(cy - ry), int(cy + ry) + 1):
                t = 1.0 - ((y - cy) / ry) ** 2
                if t < 0:
                    continue
                dx = rx * math.sqrt(t)
                x0, x1 = int(cx - dx), int(cx + dx)
                if clip is not None:
                    ccx, ccy, cr = clip[0] * SS, clip[1] * SS, clip[2] * SS
                    ct = cr * cr - (y - ccy) ** 2
                    if ct < 0:
                        continue
                    cdx = math.sqrt(ct)
                    x0 = max(x0, int(ccx - cdx))
                    x1 = min(x1, int(ccx + cdx))
                self._span(y, x0, x1, color, alpha)
            return
        ca, sa = math.cos(angle), math.sin(angle)
        ext = max(rx, ry) + 2
        x0, x1 = int(cx - ext), int(cx + ext)
        y0, y1 = int(cy - ext), int(cy + ext)
        for y in range(y0, y1 + 1):
            dy = y - cy
            for x in range(x0, x1 + 1):
                dx = x - cx
                u = (dx * ca + dy * sa) / rx
                v = (-dx * sa + dy * ca) / ry
                if u * u + v * v <= 1.0:
                    if clip is not None:
                        ccx, ccy, cr = clip[0] * SS, clip[1] * SS, clip[2] * SS
                        if (x - ccx) ** 2 + (y - ccy) ** 2 > cr * cr:
                            continue
                    self._blend(x, y, color, alpha)

    def circle(self, cx, cy, r, color, alpha=255, clip=None):
        self.ellipse(cx, cy, r, r, color, alpha, 0.0, clip)

    def ring(self, cx, cy, r, thick, color, alpha=255):
        cx, cy, r, thick = cx * SS, cy * SS, r * SS, thick * SS
        ext = r + thick / 2 + 2
        for y in range(int(cy - ext), int(cy + ext) + 1):
            for x in range(int(cx - ext), int(cx + ext) + 1):
                d = math.hypot(x - cx, y - cy)
                if abs(d - r) <= thick / 2:
                    self._blend(x, y, color, alpha)

    def arc(self, cx, cy, r, thick, a0, a1, color, alpha=255):
        cx, cy, r, thick = cx * SS, cy * SS, r * SS, thick * SS
        ext = r + thick / 2 + 2
        for y in range(int(cy - ext), int(cy + ext) + 1):
            for x in range(int(cx - ext), int(cx + ext) + 1):
                dx, dy = x - cx, y - cy
                d = math.hypot(dx, dy)
                if abs(d - r) <= thick / 2:
                    ang = math.atan2(dy, dx)
                    while ang < a0:
                        ang += 2 * math.pi
                    if a0 <= ang <= a1:
                        self._blend(x, y, color, alpha)

    def polygon(self, pts, color, alpha=255, clip=None):
        pts = [(x * SS, y * SS) for x, y in pts]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        n = len(pts)
        for y in range(int(min(ys)), int(max(ys)) + 1):
            hits = []
            j = n - 1
            for i in range(n):
                xi, yi = pts[i]
                xj, yj = pts[j]
                if (yi > y) != (yj > y):
                    hits.append(xi + (y - yi) * (xj - xi) / (yj - yi))
                j = i
            hits.sort()
            for k in range(0, len(hits) - 1, 2):
                x0, x1 = int(hits[k]), int(hits[k + 1])
                if clip is not None:
                    ccx, ccy, cr = clip[0] * SS, clip[1] * SS, clip[2] * SS
                    ct = cr * cr - (y - ccy) ** 2
                    if ct < 0:
                        continue
                    cdx = math.sqrt(ct)
                    x0 = max(x0, int(ccx - cdx))
                    x1 = min(x1, int(ccx + cdx))
                self._span(y, x0, x1, color, alpha)

    def line(self, x0, y0, x1, y1, thick, color, alpha=255):
        x0, y0, x1, y1, thick = x0 * SS, y0 * SS, x1 * SS, y1 * SS, thick * SS
        vx, vy = x1 - x0, y1 - y0
        length2 = vx * vx + vy * vy or 1.0
        pad = thick / 2 + 2
        for y in range(int(min(y0, y1) - pad), int(max(y0, y1) + pad) + 1):
            for x in range(int(min(x0, x1) - pad), int(max(x0, x1) + pad) + 1):
                t = ((x - x0) * vx + (y - y0) * vy) / length2
                t = max(0.0, min(1.0, t))
                d = math.hypot(x - (x0 + t * vx), y - (y0 + t * vy))
                if d <= thick / 2:
                    self._blend(x, y, color, alpha)

    def polyline(self, pts, thick, color, alpha=255):
        for a, b in zip(pts, pts[1:]):
            self.line(a[0], a[1], b[0], b[1], thick, color, alpha)
        for p in pts:
            self.circle(p[0], p[1], thick / 2, color, alpha)

    def bezier(self, p0, p1, p2, p3, thick, color, alpha=255, steps=60):
        pts = []
        for i in range(steps + 1):
            t = i / steps
            mt = 1 - t
            x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
            y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
            pts.append((x, y))
        self.polyline(pts, thick, color, alpha)

    def rrect(self, x, y, w, h, r, color, alpha=255):
        self.polygon([(x + r, y), (x + w - r, y), (x + w, y + r), (x + w, y + h - r),
                      (x + w - r, y + h), (x + r, y + h), (x, y + h - r),
                      (x, y + r)], color, alpha)
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                       (x + r, y + h - r), (x + w - r, y + h - r)):
            self.circle(cx, cy, r, color, alpha)

    def capsule(self, x0, y0, x1, y1, r, color, alpha=255):
        self.line(x0, y0, x1, y1, r * 2, color, alpha)

    def sparkle(self, cx, cy, s, color, alpha=255):
        self.polygon([(cx, cy - s), (cx + s * 0.22, cy - s * 0.22),
                      (cx + s, cy), (cx + s * 0.22, cy + s * 0.22),
                      (cx, cy + s), (cx - s * 0.22, cy + s * 0.22),
                      (cx - s, cy), (cx - s * 0.22, cy - s * 0.22)],
                     color, alpha)

    def heart(self, cx, cy, s, color, alpha=255):
        self.circle(cx - s * 0.42, cy - s * 0.25, s * 0.48, color, alpha)
        self.circle(cx + s * 0.42, cy - s * 0.25, s * 0.48, color, alpha)
        self.polygon([(cx - s * 0.86, cy - s * 0.05), (cx + s * 0.86, cy - s * 0.05),
                      (cx, cy + s)], color, alpha)

    # -- output ----------------------------------------------------------
    def downsampled_rows(self):
        rows = []
        for y in range(OUT_H):
            row = bytearray(OUT_W * 3)
            for x in range(OUT_W):
                for ch in range(3):
                    total = 0
                    for dy in range(SS):
                        base = ((y * SS + dy) * W + x * SS) * 3 + ch
                        for dx in range(SS):
                            total += self.px[base + dx * 3]
                    row[x * 3 + ch] = total // (SS * SS)
            rows.append(bytes(row))
        return rows


# ------------------------------------------------------------- tiny font
FONT = {
    "R": ["##.", "#.#", "##.", "#.#", "#.#"],
    "A": [".#.", "#.#", "###", "#.#", "#.#"],
    "M": ["#.#", "###", "#.#", "#.#", "#.#"],
    "E": ["###", "#..", "##.", "#..", "###"],
    "N": ["#.#", "###", "###", "#.#", "#.#"],
    "!": [".#.", ".#.", ".#.", "...", ".#."],
}


def draw_text(cv, text, cx, cy, cell, color):
    width = len(text) * 4 * cell - cell
    x = cx - width / 2
    for ch in text:
        glyph = FONT.get(ch)
        if glyph:
            for gy, row in enumerate(glyph):
                for gx, bit in enumerate(row):
                    if bit == "#":
                        cv.rrect(x + gx * cell, cy + gy * cell,
                                 cell * 1.02, cell * 1.02, cell * 0.18, color)
        x += 4 * cell


# ------------------------------------------------------------------ scene
def draw_scene(cv):
    # ---- cabin wall ----------------------------------------------------
    cv.vgradient(WALL_TOP, WALL_BOT)
    # wall panels
    for px, py, pw, ph in ((28, 700, 300, 290), (700, 60, 300, 210),
                           (40, 60, 150, 150), (760, 760, 240, 230)):
        cv.rrect(px, py, pw, ph, 26, WALL_PAN, 120)
        cv.rrect(px + 10, py + 10, pw - 20, ph - 20, 20, WALL_LINE, 70)
    # rivets
    for rx, ry in ((70, 740), (290, 740), (70, 950), (290, 950),
                   (740, 100), (960, 100), (800, 800), (960, 950)):
        cv.circle(rx, ry, 7, METAL_DK)
        cv.circle(rx - 2, ry - 2, 3, METAL_LT)
    # drifting dust / stars inside the cabin
    dust = [(90, 560, 3), (180, 640, 2), (880, 330, 3), (950, 480, 2),
            (820, 640, 2), (120, 880, 3), (660, 920, 2), (520, 90, 3),
            (60, 300, 2), (960, 700, 3), (430, 960, 2), (700, 140, 2)]
    for dx, dy, dr in dust:
        cv.circle(dx, dy, dr, WHITE, 150)
    cv.sparkle(905, 250, 16, GOLD, 220)
    cv.sparkle(105, 650, 13, TEAL, 200)
    cv.sparkle(640, 130, 11, WHITE, 200)

    # ---- porthole window with Earth ------------------------------------
    wx, wy, wr = 330, 330, 252
    cv.circle(wx, wy + 14, wr + 34, BLACK, 90)            # soft shadow
    cv.circle(wx, wy, wr + 34, METAL_DK)                  # outer frame
    cv.circle(wx, wy, wr + 22, METAL)
    cv.circle(wx, wy, wr + 8, METAL_LT)
    cv.circle(wx, wy, wr, SPACE)                          # deep space
    stars = [(180, 180), (250, 130), (430, 160), (500, 260), (150, 330),
             (210, 470), (480, 430), (390, 110), (130, 250), (520, 360),
             (300, 520), (450, 500)]
    for i, (sx, sy) in enumerate(stars):
        cv.circle(sx, sy, 3 if i % 3 else 4.5, WHITE, 230)
    cv.sparkle(468, 205, 12, WHITE, 230)
    cv.sparkle(190, 420, 9, GOLD, 220)

    # Earth, low-left inside the window, clipped to the glass
    ex, ey, er = 300, 420, 205
    clip = (wx, wy, wr)
    planet = (ex, ey, er)
    cv.circle(ex, ey, er, EARTH, clip=clip)
    cv.circle(ex + 55, ey + 60, er - 18, EARTH_DK, 90, clip=clip)
    # night-side shading goes under the land and clouds so they stay bright
    cv.ellipse(ex + 125, ey + 45, 145, 200, SPACE, 55, clip=planet)
    # continents (blobby ellipses, clipped to the planet disc)
    land = [(215, 330, 78, 46, -0.5), (300, 300, 60, 34, 0.3),
            (255, 430, 52, 74, 0.4), (390, 400, 70, 44, -0.3),
            (350, 500, 46, 30, 0.2), (180, 470, 40, 28, 0.5)]
    for lx, ly, lrx, lry, la in land:
        cv.ellipse(lx, ly, lrx, lry, LAND, angle=la, clip=planet)
        cv.ellipse(lx - 8, ly - 8, lrx * 0.55, lry * 0.55, LAND_DK, 110,
                   angle=la, clip=planet)
    # polar cap + clouds
    cv.ellipse(ex - 30, ey - er + 26, 92, 30, WHITE, 235, clip=planet)
    clouds = [(230, 375, 74, 17), (370, 345, 88, 19), (300, 470, 96, 20),
              (180, 520, 60, 14), (420, 460, 64, 15), (330, 555, 80, 16)]
    for cx2, cy2, crx, cry in clouds:
        cv.ellipse(cx2, cy2, crx, cry, CLOUD, 215, clip=planet)
        cv.ellipse(cx2 - crx * 0.3, cy2 - cry * 0.7, crx * 0.45, cry * 0.9,
                   CLOUD, 215, clip=planet)
    # atmosphere rim + terminator shading
    cv.arc(ex, ey, er - 3, 7, math.pi * 0.55, math.pi * 1.65, TEAL, 170)
    # glass reflection
    cv.polygon([(185, 165), (265, 140), (180, 420), (128, 380)], WHITE, 42,
               clip=clip)
    cv.polygon([(292, 128), (322, 124), (235, 400), (212, 392)], WHITE, 30,
               clip=clip)
    # frame bolts
    for i in range(10):
        a = i * math.tau / 10 + 0.31
        bx, by = wx + math.cos(a) * (wr + 21), wy + math.sin(a) * (wr + 21)
        cv.circle(bx, by, 9, METAL_DK)
        cv.circle(bx - 3, by - 3, 4, METAL_LT)

    # ---- floating props (background) -----------------------------------
    # spare noodle packet drifting top-right
    cv.rrect(806, 96, 108, 82, 12, RED, 255)
    cv.rrect(806, 96, 108, 26, 12, GOLD, 255)
    cv.circle(860, 152, 17, CREAM)
    cv.circle(860, 152, 10, SOUP)
    # a lone shrimp + scallion rings drifting left
    cv.arc(120, 760, 26, 15, -0.4, 3.6, PINK_DK)
    cv.arc(120, 760, 26, 6, -0.4, 3.6, CREAM)
    for gx, gy in ((180, 820), (215, 790), (150, 855)):
        cv.ring(gx, gy, 11, 6, LAND)

    # =====================================================================
    # CORGI ASTRONAUT  (floating diagonally, head upper-right)
    # =====================================================================
    # backpack / life-support box behind the torso
    cv.rrect(700, 470, 150, 215, 34, SUIT_SH)
    cv.rrect(716, 492, 118, 60, 16, SUIT_DK)
    cv.circle(745, 600, 15, TEAL)
    cv.circle(790, 600, 15, GOLD)
    cv.rrect(730, 640, 90, 14, 7, METAL_DK)
    # hose from backpack to chest
    cv.bezier((712, 520), (640, 470), (600, 540), (622, 612), 17, SUIT_DK)
    cv.bezier((712, 520), (640, 470), (600, 540), (622, 612), 9, METAL_LT)

    # stubby legs in suit, kicking in zero gravity
    cv.capsule(595, 745, 345, 872, 42, SUIT)              # left leg, kicked out
    cv.ellipse(312, 892, 54, 34, RED, angle=0.7)          # left boot
    cv.ellipse(294, 874, 30, 18, RED_DK, angle=0.7)
    cv.capsule(712, 752, 760, 852, 44, SUIT)              # right leg
    cv.ellipse(772, 872, 54, 34, RED, angle=-0.5)         # right boot
    cv.ellipse(790, 854, 30, 18, RED_DK, angle=-0.5)
    # suit shading on legs
    cv.capsule(600, 762, 370, 872, 15, SUIT_SH, 140)
    cv.capsule(726, 764, 766, 848, 16, SUIT_SH, 160)

    # torso: round spacesuit belly
    cv.ellipse(655, 640, 158, 148, SUIT, angle=-0.25)
    cv.ellipse(700, 690, 120, 105, SUIT_SH, 130, angle=-0.25)
    cv.ellipse(600, 575, 105, 80, WHITE, 160, angle=-0.4)
    # belly patch (corgi cream showing through a clear panel is silly;
    # instead a teal mission stripe)
    cv.arc(655, 640, 140, 16, 0.35, 2.5, TEAL, 200)

    # chest control panel
    cv.rrect(585, 585, 128, 96, 18, METAL_DK)
    cv.rrect(595, 595, 108, 76, 13, C("#33406b"))
    cv.circle(622, 620, 13, RED)
    cv.circle(656, 620, 13, GOLD)
    cv.circle(690, 620, 13, TEAL)
    cv.rrect(608, 646, 84, 13, 6, TEAL, 220)
    # flag patch (red over white) + paw mission patch, low on the torso
    # where neither the helmet collar nor the arms cover them
    cv.rrect(688, 688, 62, 42, 8, WHITE)
    cv.rrect(688, 688, 62, 21, 8, RED)
    cv.rrect(688, 709, 62, 8, 3, WHITE)
    cv.circle(548, 712, 27, GOLD)
    cv.circle(548, 712, 21, C("#33406b"))
    cv.ellipse(548, 720, 10, 8, CREAM)
    for tx, ty in ((533, 704), (543, 698), (554, 698), (563, 704)):
        cv.circle(tx, ty, 4.5, CREAM)

    # left arm reaching toward the cup
    cv.capsule(545, 640, 452, 700, 40, SUIT)
    cv.capsule(545, 640, 452, 700, 14, SUIT_SH, 150)
    cv.circle(440, 706, 34, ORANGE)                       # paw
    cv.circle(428, 694, 12, CREAM)
    # right arm raised holding chopsticks
    cv.capsule(745, 610, 838, 520, 40, SUIT)
    cv.capsule(745, 610, 838, 520, 14, SUIT_SH, 150)
    cv.circle(852, 508, 36, ORANGE)                       # paw
    cv.circle(866, 494, 13, CREAM)

    # ---- head -----------------------------------------------------------
    hx, hy = 668, 392
    # ears (tall corgi triangles, tips kept inside the helmet bubble)
    cv.polygon([(hx - 112, hy - 58), (hx - 108, hy - 168), (hx - 34, hy - 122)],
               ORANGE)
    cv.circle(hx - 107, hy - 164, 15, ORANGE)
    cv.polygon([(hx - 96, hy - 80), (hx - 94, hy - 146), (hx - 52, hy - 114)],
               PINK)
    cv.polygon([(hx + 112, hy - 58), (hx + 108, hy - 168), (hx + 34, hy - 122)],
               ORANGE)
    cv.circle(hx + 107, hy - 164, 15, ORANGE)
    cv.polygon([(hx + 96, hy - 80), (hx + 94, hy - 146), (hx + 52, hy - 114)],
               PINK)
    # face
    cv.ellipse(hx, hy, 138, 122, ORANGE)
    cv.ellipse(hx, hy - 62, 96, 52, ORANGE_DK, 90)       # top shading
    # white blaze + muzzle
    cv.ellipse(hx, hy + 58, 88, 66, CREAM)
    cv.polygon([(hx - 26, hy - 118), (hx + 26, hy - 118), (hx + 12, hy + 6),
                (hx - 12, hy + 6)], CREAM)
    cv.ellipse(hx - 88, hy + 66, 44, 34, CREAM, 200)     # cheeks
    cv.ellipse(hx + 88, hy + 66, 44, 34, CREAM, 200)
    # blush
    cv.ellipse(hx - 96, hy + 38, 26, 15, PINK, 190)
    cv.ellipse(hx + 96, hy + 38, 26, 15, PINK, 190)
    # happy closed-ish eyes with shine (big round, looking at noodles)
    for exx in (hx - 56, hx + 56):
        cv.ellipse(exx, hy - 18, 17, 23, BLACK)
        cv.circle(exx - 6, hy - 28, 6, WHITE)
        cv.circle(exx + 6, hy - 8, 3.5, WHITE, 220)
    # brows raised in delight
    cv.arc(hx - 56, hy - 52, 22, 7, math.pi * 1.15, math.pi * 1.85, ORANGE_DK)
    cv.arc(hx + 56, hy - 52, 22, 7, math.pi * 1.15, math.pi * 1.85, ORANGE_DK)
    # nose
    cv.ellipse(hx, hy + 34, 24, 16, BLACK)
    cv.ellipse(hx - 8, hy + 28, 8, 5, WHITE, 200)
    # open slurping mouth + tongue
    cv.ellipse(hx, hy + 82, 34, 27, C("#7c2438"))
    cv.ellipse(hx, hy + 94, 24, 15, PINK_DK)             # tongue
    cv.ellipse(hx - 6, hy + 88, 10, 6, PINK, 200)

    # ---- helmet bubble --------------------------------------------------
    cv.circle(hx, hy - 6, 196, WHITE, 26)                # faint glass tint
    cv.ring(hx, hy - 6, 196, 13, METAL_LT)
    cv.ring(hx, hy - 6, 188, 4, WHITE, 200)
    cv.arc(hx, hy - 6, 172, 15, math.pi * 1.08, math.pi * 1.52, WHITE, 190)
    cv.arc(hx, hy - 6, 160, 8, math.pi * 1.12, math.pi * 1.4, WHITE, 130)
    cv.arc(hx, hy - 6, 176, 9, math.pi * 0.05, math.pi * 0.32, WHITE, 90)
    # collar ring at helmet base
    cv.ellipse(hx, hy + 176, 118, 34, METAL)
    cv.ellipse(hx, hy + 168, 118, 30, METAL_LT)
    cv.ellipse(hx, hy + 176, 92, 22, SUIT_DK)
    cv.circle(hx - 96, hy + 168, 10, RED)
    cv.circle(hx + 96, hy + 168, 10, TEAL)

    # =====================================================================
    # RAMEN CUP + NOODLES + CHOPSTICKS
    # =====================================================================
    cup_x, cup_y = 430, 742        # centre of cup rim
    # noodles first (behind chopstick tips, in front of suit):
    # several wavy strands from cup up to the mouth
    mouth = (hx - 6, hy + 84)
    strands = [
        ((cup_x - 30, cup_y - 6), (430, 600), (590, 590), mouth),
        ((cup_x + 6, cup_y - 12), (500, 575), (565, 520), (mouth[0] + 8, mouth[1] - 4)),
        ((cup_x + 38, cup_y - 4), (575, 630), (600, 535), (mouth[0] + 16, mouth[1] + 2)),
        ((cup_x - 58, cup_y + 2), (395, 625), (555, 600), (mouth[0] - 14, mouth[1] + 4)),
        ((cup_x - 8, cup_y - 14), (465, 560), (620, 575), (mouth[0] + 2, mouth[1] + 8)),
    ]
    for p0, p1, p2, p3 in strands:
        cv.bezier(p0, p1, p2, p3, 13, NOODLE_DK)
    for p0, p1, p2, p3 in strands:
        cv.bezier(p0, p1, p2, p3, 8, NOODLE)
    # a loose noodle loop drifting free (zero-g charm)
    cv.bezier((330, 640), (270, 585), (360, 540), (405, 600), 10, NOODLE_DK)
    cv.bezier((330, 640), (270, 585), (360, 540), (405, 600), 6, NOODLE)
    cv.circle(405, 600, 7, NOODLE)

    # chopsticks from right paw down to the noodle bundle
    cv.line(880, 470, 600, 560, 13, WOOD_DK)
    cv.line(896, 512, 612, 592, 13, WOOD)
    cv.line(880, 470, 600, 560, 5, C("#b57e4a"))
    # noodle wrap around chopstick tips
    for i in range(3):
        cv.arc(606 + i * 4, 566 + i * 9, 20 - i * 3, 8,
               math.pi * 0.1, math.pi * 1.25, NOODLE)
    # right paw redrawn over the sticks so the grip reads clearly
    cv.circle(852, 508, 34, ORANGE)
    cv.circle(866, 494, 13, CREAM)
    cv.circle(838, 524, 11, CREAM)

    # cup body (tapered) with shadow side
    cv.polygon([(cup_x - 118, cup_y), (cup_x + 118, cup_y),
                (cup_x + 88, cup_y + 178), (cup_x - 88, cup_y + 178)], RED)
    cv.polygon([(cup_x + 30, cup_y), (cup_x + 118, cup_y),
                (cup_x + 88, cup_y + 178), (cup_x + 22, cup_y + 178)], RED_DK, 150)
    cv.polygon([(cup_x - 118, cup_y), (cup_x - 70, cup_y),
                (cup_x - 58, cup_y + 178), (cup_x - 88, cup_y + 178)], WHITE, 60)
    # label band + text + paw logo
    cv.polygon([(cup_x - 106, cup_y + 52), (cup_x + 106, cup_y + 52),
                (cup_x + 98, cup_y + 128), (cup_x - 98, cup_y + 128)], CREAM)
    draw_text(cv, "RAMEN!", cup_x, cup_y + 66, 9, RED_DK)
    cv.ellipse(cup_x, cup_y + 152, 15, 11, GOLD)
    for tx, ty in ((-22, 138), (-8, 132), (8, 132), (22, 138)):
        cv.circle(cup_x + tx, cup_y + ty, 6, GOLD)
    # rim + soup surface with toppings
    cv.ellipse(cup_x, cup_y, 122, 34, CREAM)
    cv.ellipse(cup_x, cup_y, 108, 27, SOUP)
    cv.ellipse(cup_x - 34, cup_y - 3, 46, 15, NOODLE)    # noodle mound
    cv.ellipse(cup_x + 40, cup_y + 4, 38, 12, NOODLE)
    for gx, gy in ((-70, 6), (-12, -10), (66, -6), (18, 10)):
        cv.ring(cup_x + gx, cup_y + gy, 8, 5, LAND)      # scallions
    cv.circle(cup_x + 78, cup_y - 8, 13, WHITE)          # egg half
    cv.circle(cup_x + 78, cup_y - 8, 7, GOLD)
    cv.arc(cup_x - 82, cup_y - 8, 15, 10, -0.3, 3.4, PINK_DK)   # shrimp
    # steam curls (they drift sideways in zero-g)
    cv.bezier((cup_x - 60, cup_y - 40), (cup_x - 95, cup_y - 85),
              (cup_x - 30, cup_y - 110), (cup_x - 66, cup_y - 150),
              8, WHITE, 120)
    cv.bezier((cup_x + 55, cup_y - 42), (cup_x + 20, cup_y - 88),
              (cup_x + 88, cup_y - 112), (cup_x + 52, cup_y - 152),
              8, WHITE, 100)

    # left paw gripping cup edge (drawn over cup)
    cv.circle(cup_x + 108, cup_y + 66, 30, ORANGE)
    cv.circle(cup_x + 96, cup_y + 52, 11, CREAM)
    cv.circle(cup_x + 118, cup_y + 48, 10, CREAM)

    # ---- floating droplets, hearts, sparkles ----------------------------
    for dx, dy, dr in ((520, 470, 10), (470, 540, 7), (585, 640, 8),
                       (380, 560, 6), (640, 700, 7), (300, 700, 8)):
        cv.circle(dx, dy, dr, SOUP)
        cv.circle(dx - dr * 0.35, dy - dr * 0.35, dr * 0.35, WHITE, 220)
    cv.heart(838, 392, 26, PINK_DK)
    cv.heart(892, 330, 17, PINK)
    cv.heart(238, 640, 15, PINK, 230)
    cv.sparkle(800, 680, 15, GOLD)
    cv.sparkle(268, 905, 14, TEAL, 220)
    cv.sparkle(930, 560, 12, WHITE, 220)
    cv.sparkle(560, 180, 13, GOLD, 220)

    # soft vignette corners
    for cx2, cy2 in ((0, 0), (1024, 0), (0, 1024), (1024, 1024)):
        cv.circle(cx2, cy2, 330, BLACK, 36)


# -------------------------------------------------------------------- PNG
def encode_png(rows, width, height):
    def chunk(tag, data):
        body = tag + data
        return (struct.pack(">I", len(data)) + body +
                struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + row for row in rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def main():
    cv = Canvas()
    draw_scene(cv)
    png = encode_png(cv.downsampled_rows(), OUT_W, OUT_H)

    candidates = [Path("/output/entry.png"),
                  Path(__file__).resolve().parent / "output" / "entry.png"]
    last_err = None
    for path in candidates:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(png)
            print(f"wrote {path} ({len(png)} bytes, {OUT_W}x{OUT_H})")
            return
        except OSError as err:
            last_err = err
    raise SystemExit(f"could not write output: {last_err}")


if __name__ == "__main__":
    main()
