#!/usr/bin/env python3
"""Deny Everything: a cat caught on the keyboard, rendered from scratch.

Stdlib-only deterministic PNG renderer. Draws at 2x and box-downsamples
to 1024x1024 for clean edges. Writes entry.png into $MAKEFUN_OUTPUT_DIR
(or /output when present, else the current directory).
"""
import math
import os
import struct
import zlib

S = 2            # supersample factor
W = 1024         # design / output size
IW = W * S       # internal size


class Canvas:
    def __init__(self):
        self.px = bytearray(IW * IW * 3)

    def _span(self, y, x0, x1, col):
        if y < 0 or y >= IW:
            return
        x0 = max(0, x0)
        x1 = min(IW - 1, x1)
        if x1 < x0:
            return
        i = (y * IW + x0) * 3
        n = x1 - x0 + 1
        self.px[i:i + n * 3] = bytes(col) * n

    def vgrad(self, top, bottom):
        for y in range(IW):
            t = y / (IW - 1)
            col = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
            self._span(y, 0, IW - 1, col)

    def rect(self, x, y, w, h, col):
        x0, y0 = int(x * S), int(y * S)
        x1, y1 = int((x + w) * S) - 1, int((y + h) * S) - 1
        for yy in range(y0, y1 + 1):
            self._span(yy, x0, x1, col)

    def ellipse(self, cx, cy, rx, ry, col):
        cx, cy, rx, ry = cx * S, cy * S, rx * S, ry * S
        y0, y1 = int(cy - ry), int(cy + ry)
        for y in range(y0, y1 + 1):
            t = (y - cy) / ry
            if abs(t) >= 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self._span(y, int(cx - dx), int(cx + dx), col)

    def ellipse_ring(self, cx, cy, rx, ry, width, col, tilt=0.0):
        # ring drawn by sampling the rim with discs (supports tilt)
        steps = 220
        for i in range(steps):
            a = 2 * math.pi * i / steps
            ex, ey = rx * math.cos(a), ry * math.sin(a)
            x = cx + ex * math.cos(tilt) - ey * math.sin(tilt)
            y = cy + ex * math.sin(tilt) + ey * math.cos(tilt)
            self.ellipse(x, y, width, width, col)

    def polygon(self, pts, col):
        pts = [(x * S, y * S) for x, y in pts]
        ys = [p[1] for p in pts]
        for y in range(int(min(ys)), int(max(ys)) + 1):
            nodes = []
            n = len(pts)
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= y < y2) or (y2 <= y < y1):
                    nodes.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._span(y, int(nodes[i]), int(nodes[i + 1]), col)

    def rrect(self, x, y, w, h, r, col):
        pts = []
        for cx, cy, a0 in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0),
                           (x + r, y + h - r, 90), (x + r, y + r, 180)):
            for k in range(7):
                a = math.radians(a0 + 15 * k)
                pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        self.polygon(pts, col)

    def line(self, x1, y1, x2, y2, width, col):
        dx, dy = x2 - x1, y2 - y1
        d = math.hypot(dx, dy) or 1
        nx, ny = -dy / d * width / 2, dx / d * width / 2
        self.polygon([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
                      (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], col)
        self.ellipse(x1, y1, width / 2, width / 2, col)
        self.ellipse(x2, y2, width / 2, width / 2, col)

    def curve(self, p0, p1, p2, width, col, steps=36):
        prev = None
        for i in range(steps + 1):
            t = i / steps
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
            self.ellipse(x, y, width / 2, width / 2, col)
            if prev:
                self.line(prev[0], prev[1], x, y, width, col)
            prev = (x, y)

    def star(self, cx, cy, r, col):
        pts = []
        for i in range(8):
            a = math.pi / 4 * i - math.pi / 2
            rr = r if i % 2 == 0 else r * 0.32
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        self.polygon(pts, col)


# 5x7 bitmap font (rows top to bottom)
FONT = {
    'A': ".###./#...#/#...#/#####/#...#/#...#/#...#",
    'B': "####./#...#/#...#/####./#...#/#...#/####.",
    'C': ".####/#..../#..../#..../#..../#..../.####",
    'D': "####./#...#/#...#/#...#/#...#/#...#/####.",
    'E': "#####/#..../#..../####./#..../#..../#####",
    'F': "#####/#..../#..../####./#..../#..../#....",
    'G': ".####/#..../#..../#.###/#...#/#...#/.###.",
    'H': "#...#/#...#/#...#/#####/#...#/#...#/#...#",
    'I': "#####/..#../..#../..#../..#../..#../#####",
    'J': "..###/...#./...#./...#./...#./#..#./.##..",
    'K': "#...#/#..#./#.#../##.../#.#../#..#./#...#",
    'L': "#..../#..../#..../#..../#..../#..../#####",
    'M': "#...#/##.##/#.#.#/#.#.#/#...#/#...#/#...#",
    'N': "#...#/##..#/#.#.#/#..##/#...#/#...#/#...#",
    'O': ".###./#...#/#...#/#...#/#...#/#...#/.###.",
    'P': "####./#...#/#...#/####./#..../#..../#....",
    'Q': ".###./#...#/#...#/#...#/#.#.#/#..#./.##.#",
    'R': "####./#...#/#...#/####./#.#../#..#./#...#",
    'S': ".####/#..../#..../.###./....#/....#/####.",
    'T': "#####/..#../..#../..#../..#../..#../..#..",
    'U': "#...#/#...#/#...#/#...#/#...#/#...#/.###.",
    'V': "#...#/#...#/#...#/#...#/#...#/.#.#./..#..",
    'W': "#...#/#...#/#...#/#.#.#/#.#.#/##.##/#...#",
    'X': "#...#/.#.#./..#../..#../..#../.#.#./#...#",
    'Y': "#...#/#...#/.#.#./..#../..#../..#../..#..",
    'Z': "#####/....#/...#./..#../.#.../#..../#####",
    '0': ".###./#..##/#.#.#/##..#/#...#/#...#/.###.",
    '1': "..#../.##../..#../..#../..#../..#../#####",
    '2': ".###./#...#/....#/...#./..#../.#.../#####",
    '3': "#####/...#./..#../...#./....#/#...#/.###.",
    '4': "...#./..##./.#.#./#..#/#####/...#./...#.",
    '5': "#####/#..../####./....#/....#/#...#/.###.",
    '6': ".###./#..../#..../####./#...#/#...#/.###.",
    '7': "#####/....#/...#./..#../..#../..#../..#..",
    '8': ".###./#...#/#...#/.###./#...#/#...#/.###.",
    '9': ".###./#...#/#...#/.####/....#/....#/.###.",
    '!': "..#../..#../..#../..#../..#../...../..#..",
    '?': ".###./#...#/....#/...#./..#../...../..#..",
    ';': "...../..#../..#../...../..#../..#../.#...",
    ':': "...../..#../..#../...../..#../..#../.....",
    ',': "...../...../...../...../..#../..#../.#...",
    '.': "...../...../...../...../...../...../..#..",
    "'": "..#../..#../.#.../...../...../...../.....",
    '-': "...../...../...../#####/...../...../.....",
    ' ': "...../...../...../...../...../...../.....",
    '/': "....#/....#/...#./..#../.#.../#..../#....",
}


def text(c, x, y, s, scale, col, bold=False):
    cx = x
    for ch in s.upper():
        glyph = FONT.get(ch, FONT[' ']).split('/')
        for row, line in enumerate(glyph):
            for k, bit in enumerate(line):
                if bit == '#':
                    c.rect(cx + k * scale, y + row * scale, scale, scale, col)
                    if bold:
                        c.rect(cx + k * scale + scale * 0.55, y + row * scale,
                               scale, scale, col)
        cx += 6 * scale + (scale * 0.55 if bold else 0)
    return cx - x


def text_w(s, scale, bold=False):
    return len(s) * (6 * scale + (scale * 0.55 if bold else 0))


# palette
INK = (43, 30, 34)
FUR = (244, 141, 55)
FUR_D = (214, 104, 36)
FUR_DD = (176, 76, 28)
CREAM = (255, 231, 196)
PINK = (244, 130, 146)
PINK_D = (219, 92, 112)


def draw(c):
    # ---- room: warm night gradient + lamp glow ----
    c.vgrad((38, 44, 66), (84, 52, 44))
    for r, col in ((560, (74, 62, 66)), (450, (96, 72, 66)),
                   (340, (118, 84, 68)), (240, (138, 98, 72))):
        c.ellipse(760, 250, r, r * 0.8, col)
    # string lights
    c.curve((-10, 60), (300, 150), (620, 40), 3, (30, 28, 40))
    c.curve((620, 40), (820, 120), (1030, 30), 3, (30, 28, 40))
    for i, (x, y) in enumerate([(90, 92), (200, 112), (315, 108), (430, 86),
                                (540, 58), (700, 70), (815, 88), (925, 66)]):
        col = [(255, 205, 110), (255, 150, 130), (150, 220, 200),
               (255, 220, 150)][i % 4]
        c.ellipse(x, y + 8, 15, 15, tuple(v // 2 for v in col))
        c.ellipse(x, y + 8, 8, 10, col)
        c.rect(x - 3, y - 4, 6, 8, INK)

    # ---- monitor with the gibberish ----
    c.rrect(528, 58, 468, 392, 26, (24, 26, 36))
    c.rrect(528, 58, 468, 392, 26, (24, 26, 36))
    c.rrect(550, 80, 424, 330, 14, (196, 236, 238))
    c.rrect(550, 80, 424, 330, 14, (196, 236, 238))
    # screen inner glow gradient bands
    for i in range(8):
        shade = (196 - i * 4, 236 - i * 3, 238 - i * 2)
        c.rect(550, 80 + i * 41, 424, 41, shade)
    c.rrect(550, 80, 424, 46, 14, (70, 110, 150))
    c.rect(550, 108, 424, 18, (70, 110, 150))
    for i, col in enumerate([(255, 110, 100), (255, 205, 90), (120, 220, 140)]):
        c.ellipse(578 + i * 34, 103, 10, 10, col)
    text(c, 700, 92, "MAIL - DRAFT", 3.2, (240, 248, 255), bold=True)
    gib = ["ASDFGHJKL;;", "QWERTYUIOP!", "ZXCVBNM,,,,",
           "ASDFASDFASD", ";;;KKKJJJJJ"]
    for i, line in enumerate(gib):
        text(c, 650, 148 + i * 40, line, 3.9, (40, 60, 90), bold=True)
    # sent banner = the twist
    c.rrect(656, 352, 306, 46, 10, (46, 160, 90))
    c.line(670, 376, 682, 388, 7, (255, 255, 255))
    c.line(682, 388, 704, 362, 7, (255, 255, 255))
    text(c, 714, 366, "SENT: BOSS", 3.4, (255, 255, 255), bold=True)
    # monitor stand
    c.polygon([(720, 450), (810, 450), (845, 520), (685, 520)], (24, 26, 36))
    c.rrect(640, 512, 250, 22, 10, (24, 26, 36))
    # sticky note
    c.polygon([(880, 452), (972, 438), (984, 528), (892, 542)], (255, 224, 92))
    text(c, 894, 464, "DO NOT", 2.6, (120, 80, 20), bold=True)
    text(c, 902, 490, "SIT!", 3.0, (120, 80, 20), bold=True)

    # ---- desk ----
    c.polygon([(0, 690), (1024, 690), (1024, 1024), (0, 1024)], (122, 78, 52))
    c.polygon([(0, 690), (1024, 690), (1024, 716), (0, 716)], (146, 96, 62))
    for y in (760, 850, 945):
        c.line(0, y, 1024, y - 12, 3, (104, 64, 42))

    # ---- keyboard in perspective ----
    c.polygon([(88, 1024), (952, 1024), (872, 706), (168, 706)], (38, 40, 54))
    c.polygon([(108, 1006), (932, 1006), (858, 722), (182, 722)], (58, 62, 80))
    rows = ["1234567890", "QWERTYUIOP", "ASDFGHJKL;", "ZXCVBNM,./"]
    for ri, row in enumerate(rows):
        t0 = ri / 4.6
        y = 736 + ri * 62
        x_left = 196 - ri * 22
        x_right = 844 + ri * 22
        kw = (x_right - x_left) / len(row)
        for ki, ch in enumerate(row):
            x = x_left + ki * kw
            pressed = (ri == 2 and ki in (6, 7)) or (ri == 3 and ki == 6)
            base = (255, 196, 80) if pressed else (228, 230, 238)
            top = (255, 224, 140) if pressed else (248, 249, 252)
            c.rrect(x + 3, y + (6 if pressed else 0), kw - 6, 50, 8, (30, 32, 44))
            c.rrect(x + 3, y + (6 if pressed else 0), kw - 6, 44, 8, base)
            c.rrect(x + 7, y + 4 + (6 if pressed else 0), kw - 14, 34, 6, top)
            tw = text_w(ch, 3.4, bold=True)
            text(c, x + (kw - tw) / 2, y + 12 + (6 if pressed else 0), ch,
                 3.4, (52, 56, 74), bold=True)
    # space bar
    c.rrect(330, 968, 380, 44, 10, (30, 32, 44))
    c.rrect(330, 962, 380, 44, 10, (214, 218, 230))

    # ---- tail curling over the keys, right side ----
    c.curve((600, 860), (800, 920), (905, 800), 54, INK)
    c.curve((600, 860), (800, 920), (905, 800), 44, FUR)
    for t in (0.55, 0.72, 0.88):
        x = (1 - t) ** 2 * 600 + 2 * (1 - t) * t * 800 + t * t * 905
        y = (1 - t) ** 2 * 860 + 2 * (1 - t) * t * 920 + t * t * 800
        c.ellipse(x, y, 15, 24, FUR_DD)
    c.ellipse(905, 798, 30, 30, CREAM)

    # ---- cat body sitting on the keyboard ----
    c.ellipse(408, 742, 268, 252, INK)
    c.ellipse(408, 736, 258, 242, FUR)
    c.ellipse(408, 790, 168, 176, CREAM)          # belly
    for x, y, rx, ry in ((196, 660, 20, 52), (222, 760, 18, 48),
                          (616, 668, 20, 52), (596, 772, 18, 46)):
        c.ellipse(x, y, rx, ry, FUR_D)
    # haunch feet peeking at the base
    for cx in (228, 592):
        c.ellipse(cx, 952, 86, 46, INK)
        c.ellipse(cx, 948, 78, 40, FUR)
        for dx in (-38, 0, 38):
            c.line(cx + dx, 922, cx + dx, 946, 5, FUR_DD)

    # ---- raised paw: the universal "wasn't me" shrug ----
    c.line(238, 700, 150, 520, 92, INK)
    c.line(238, 700, 150, 520, 78, FUR)
    c.line(196, 612, 168, 574, 16, FUR_D)
    c.ellipse(142, 478, 66, 76, INK)
    c.ellipse(142, 474, 58, 68, FUR)
    for dx, dy in ((-40, -52), (-14, -66), (14, -66), (40, -50)):
        c.ellipse(142 + dx, 474 + dy, 17, 20, INK)
        c.ellipse(142 + dx, 472 + dy, 14, 17, FUR)
        c.ellipse(142 + dx, 474 + dy, 7, 9, PINK)
    c.ellipse(142, 492, 26, 22, PINK)             # main pad facing viewer
    c.ellipse(142, 488, 18, 14, (255, 170, 180))

    # ---- head ----
    # ears (one flattened in guilt)
    c.polygon([(196, 330), (218, 118), (368, 226)], INK)
    c.polygon([(212, 314), (232, 152), (344, 234)], FUR)
    c.polygon([(238, 292), (250, 196), (316, 244)], PINK)
    c.polygon([(560, 226), (668, 150), (648, 348)], INK)
    c.polygon([(566, 240), (646, 182), (630, 326)], FUR)
    c.polygon([(584, 252), (628, 214), (616, 300)], PINK)
    c.ellipse(412, 408, 262, 228, INK)
    c.ellipse(412, 402, 252, 218, FUR)
    # cheek fluff
    for cx, cy in ((176, 470), (648, 470)):
        c.polygon([(cx, cy - 60), (cx + (70 if cx < 412 else -70), cy),
                   (cx, cy + 70)], FUR)
    # muzzle
    c.ellipse(412, 512, 148, 96, CREAM)
    c.ellipse(340, 500, 74, 60, CREAM)
    c.ellipse(484, 500, 74, 60, CREAM)
    # forehead + cheek stripes
    for x, tilt in ((330, -14), (412, 0), (494, 14)):
        c.line(x, 206, x + tilt, 282, 20, FUR_D)
    for x, y, x2, y2 in ((196, 420, 268, 438), (204, 478, 272, 482),
                          (628, 420, 556, 438), (620, 478, 552, 482)):
        c.line(x, y, x2, y2, 15, FUR_D)
    # blush
    c.ellipse(258, 516, 44, 24, (250, 160, 140))
    c.ellipse(566, 516, 44, 24, (250, 160, 140))

    # ---- the innocent denying face ----
    # raised worried brows
    c.curve((238, 330), (300, 296), (362, 326), 13, FUR_DD)
    c.curve((462, 326), (524, 296), (586, 330), 13, FUR_DD)
    # huge wide eyes, pupils slid sideways toward the viewer
    for cx in (300, 524):
        c.ellipse(cx, 404, 66, 78, INK)
        c.ellipse(cx, 402, 59, 71, (255, 255, 255))
        c.ellipse(cx + 16, 410, 38, 50, (64, 168, 96))
        c.ellipse(cx + 18, 412, 21, 34, (24, 26, 30))
        c.ellipse(cx + 4, 382, 13, 16, (255, 255, 255))
        c.ellipse(cx + 30, 438, 7, 9, (255, 255, 255))
    # nose + tiny "o" mouth of denial, one fang
    c.polygon([(386, 486), (438, 486), (412, 518)], PINK_D)
    c.polygon([(392, 490), (432, 490), (412, 512)], PINK)
    c.ellipse(412, 552, 30, 34, INK)
    c.ellipse(412, 552, 23, 27, (120, 44, 52))
    c.ellipse(412, 566, 14, 12, PINK)
    c.polygon([(392, 528), (404, 528), (398, 546)], (255, 255, 255))
    # whiskers
    for x1, y1, x2, y2 in ((300, 500, 150, 470), (302, 528, 156, 536),
                           (306, 554, 176, 596), (524, 500, 674, 470),
                           (522, 528, 668, 536), (518, 554, 648, 596)):
        c.line(x1, y1, x2, y2, 5, (255, 244, 226))
    # guilty sweat drop
    c.polygon([(676, 300), (700, 352), (652, 352)], (140, 210, 245))
    c.ellipse(676, 352, 24, 22, (140, 210, 245))
    c.ellipse(666, 344, 7, 10, (220, 245, 255))

    # ---- planted paw on the keys (the smoking gun) ----
    c.line(560, 700, 668, 842, 96, INK)
    c.line(560, 700, 668, 842, 82, FUR)
    c.line(600, 760, 640, 806, 16, FUR_D)
    c.ellipse(692, 884, 92, 62, INK)
    c.ellipse(692, 878, 84, 55, FUR)
    for dx in (-56, -19, 19, 56):
        c.ellipse(692 + dx, 838, 21, 26, INK)
        c.ellipse(692 + dx, 836, 17, 22, FUR)
        c.line(692 + dx, 822, 692 + dx, 840, 4, FUR_DD)
    c.ellipse(692, 892, 40, 24, CREAM)
    # impact sparkles where the paw lands
    for x, y, r in ((584, 812, 26), (806, 822, 30), (760, 752, 20)):
        c.star(x, y, r, (255, 214, 90))
        c.star(x, y, r * 0.55, (255, 240, 180))

    # ---- crooked halo: innocence, allegedly ----
    c.ellipse_ring(430, 138, 118, 34, 13, (196, 140, 40), tilt=-0.16)
    c.ellipse_ring(430, 134, 118, 34, 10, (255, 205, 80), tilt=-0.16)
    c.star(322, 108, 18, (255, 230, 150))
    c.star(548, 96, 14, (255, 230, 150))

    # ---- speech bubble ----
    c.polygon([(238, 128), (300, 196), (168, 140)], (255, 255, 255))
    c.rrect(26, 30, 330, 108, 34, INK)
    c.rrect(32, 36, 318, 96, 30, (255, 255, 255))
    tw = text_w("WASN'T ME!", 4.4, bold=True)
    text(c, 32 + (318 - tw) / 2, 66, "WASN'T ME!", 4.4, INK, bold=True)



def to_png(c):
    # box downsample 2x -> 1024
    out = bytearray(W * W * 3)
    px = c.px
    for y in range(W):
        r0 = (2 * y) * IW * 3
        r1 = (2 * y + 1) * IW * 3
        o = y * W * 3
        for x in range(W):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            j = o + 3 * x
            out[j] = (px[i0] + px[i0 + 3] + px[i1] + px[i1 + 3]) >> 2
            out[j + 1] = (px[i0 + 1] + px[i0 + 4] + px[i1 + 1] + px[i1 + 4]) >> 2
            out[j + 2] = (px[i0 + 2] + px[i0 + 5] + px[i1 + 2] + px[i1 + 5]) >> 2
    raw = bytearray()
    stride = W * 3
    for y in range(W):
        raw.append(0)
        raw += out[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", W, W, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
            chunk(b"IEND", b""))


def main():
    c = Canvas()
    draw(c)
    png = to_png(c)
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or (
        "/output" if os.path.isdir("/output") else ".")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    with open(path, "wb") as f:
        f.write(png)
    print(f"wrote {path} ({len(png)} bytes, {W}x{W})")


if __name__ == "__main__":
    main()
