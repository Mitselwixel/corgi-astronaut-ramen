#!/usr/bin/env python3
"""Corgi Astronaut Slurping Ramen in Zero Gravity.

A tiny stdlib-only rasterizer draws one original cartoon scene at 2x and
box-downsamples it to a 1024x1024 PNG: a cheerful corgi in a puffy white
spacesuit and glass helmet floats beside a round station window over Earth,
slurping a noodle strand that has escaped its instant-ramen cup and looped
through zero gravity, while an egg, a narutomaki slice and broth droplets
orbit like little planets.
"""
import math
import os
import random
import struct
import zlib

S = 2                 # supersample factor
W = 1024              # final size
CW = W * S            # canvas size
buf = bytearray(CW * CW * 3)


def blend_row(y, x0, x1, color, alpha):
    if y < 0 or y >= CW:
        return
    x0 = max(0, x0)
    x1 = min(CW - 1, x1)
    if x1 < x0:
        return
    r, g, b = color
    base = (y * CW + x0) * 3
    n = x1 - x0 + 1
    if alpha >= 255:
        buf[base:base + n * 3] = bytes((r, g, b)) * n
    else:
        ia = 255 - alpha
        for i in range(base, base + n * 3, 3):
            buf[i] = (r * alpha + buf[i] * ia) // 255
            buf[i + 1] = (g * alpha + buf[i + 1] * ia) // 255
            buf[i + 2] = (b * alpha + buf[i + 2] * ia) // 255


def clip_span(y, clip):
    """Allowed x-span (canvas px) for row y under an ellipse clip, or None."""
    if clip is None:
        return (0, CW - 1)
    cx, cy, rx, ry = [v * S for v in clip]
    dy = (y - cy) / ry
    if abs(dy) >= 1:
        return None
    dx = rx * math.sqrt(1 - dy * dy)
    return (int(cx - dx), int(cx + dx))


def poly(points, color, alpha=255, clip=None):
    pts = [(x * S, y * S) for x, y in points]
    ys = [p[1] for p in pts]
    y0, y1 = max(0, int(min(ys))), min(CW - 1, int(max(ys)))
    n = len(pts)
    for y in range(y0, y1 + 1):
        xs = []
        for i in range(n):
            x1, yy1 = pts[i]
            x2, yy2 = pts[(i + 1) % n]
            if yy1 == yy2:
                continue
            if min(yy1, yy2) <= y < max(yy1, yy2):
                xs.append(x1 + (y - yy1) * (x2 - x1) / (yy2 - yy1))
        xs.sort()
        span = clip_span(y, clip)
        if span is None:
            continue
        for i in range(0, len(xs) - 1, 2):
            a = max(int(xs[i]), span[0])
            b = min(int(xs[i + 1]), span[1])
            blend_row(y, a, b, color, alpha)


def ellipse(cx, cy, rx, ry, color, alpha=255, rot=0.0, clip=None, seg=72):
    if rot == 0.0:
        y0 = max(0, int((cy - ry) * S))
        y1 = min(CW - 1, int((cy + ry) * S))
        for y in range(y0, y1 + 1):
            dy = (y / S - cy) / ry
            if abs(dy) >= 1:
                continue
            dx = rx * math.sqrt(1 - dy * dy) * S
            span = clip_span(y, clip)
            if span is None:
                continue
            blend_row(y, max(int(cx * S - dx), span[0]),
                      min(int(cx * S + dx), span[1]), color, alpha)
        return
    pts = []
    cr, sr = math.cos(rot), math.sin(rot)
    for i in range(seg):
        t = 2 * math.pi * i / seg
        x, y = rx * math.cos(t), ry * math.sin(t)
        pts.append((cx + x * cr - y * sr, cy + x * sr + y * cr))
    poly(pts, color, alpha, clip)


def circle(cx, cy, r, color, alpha=255, clip=None):
    ellipse(cx, cy, r, r, color, alpha, 0.0, clip, 64)


def stroke(points, width, color, alpha=255, clip=None, closed=False):
    pts = list(points) + ([points[0]] if closed else [])
    r = width / 2
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        d = math.hypot(x2 - x1, y2 - y1)
        steps = max(1, int(d / max(1.0, r * 0.55)))
        for i in range(steps + 1):
            t = i / steps
            circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, color, alpha, clip)


def bez(p0, p1, p2, p3, n=48):
    out = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        out.append((
            u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
            u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1],
        ))
    return out


def arc(cx, cy, rx, ry, a0, a1, n=48, rot=0.0):
    cr, sr = math.cos(rot), math.sin(rot)
    out = []
    for i in range(n + 1):
        t = a0 + (a1 - a0) * i / n
        x, y = rx * math.cos(t), ry * math.sin(t)
        out.append((cx + x * cr - y * sr, cy + x * sr + y * cr))
    return out


def rrect(x0, y0, x1, y1, r, color, alpha=255, clip=None):
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -math.pi / 2), (x1 - r, y1 - r, 0),
                       (x0 + r, y1 - r, math.pi / 2), (x0 + r, y0 + r, math.pi)):
        pts += arc(cx, cy, r, r, a0, a0 + math.pi / 2, 10)
    poly(pts, color, alpha, clip)


def sparkle(cx, cy, r, color, alpha=255):
    pts = []
    for i in range(8):
        t = math.pi / 2 + i * math.pi / 4
        rad = r if i % 2 == 0 else r * 0.32
        pts.append((cx + rad * math.cos(t), cy - rad * math.sin(t)))
    poly(pts, color, alpha)


FONT = {
    'R': ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    'A': [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    'M': ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
    'E': ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    'N': ["#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"],
}


def text(s, cx, cy, px, color, rot=0.0):
    w = len(s) * 6 * px - px
    cr, sr = math.cos(rot), math.sin(rot)
    for k, ch in enumerate(s):
        for row, line in enumerate(FONT[ch]):
            for col, cell in enumerate(line):
                if cell != '#':
                    continue
                lx = -w / 2 + (k * 6 + col) * px
                ly = -3.5 * px + row * px
                x = cx + lx * cr - ly * sr
                y = cy + lx * sr + ly * cr
                poly([(x, y), (x + px * cr, y + px * sr),
                      (x + px * cr - px * sr, y + px * sr + px * cr),
                      (x - px * sr, y + px * cr)], color)


# palette
INK = (58, 36, 28)
WALL_T, WALL_B = (38, 62, 92), (16, 28, 48)
METAL, METAL_D, METAL_L = (148, 168, 188), (84, 104, 128), (205, 220, 235)
SPACE_T, SPACE_B = (10, 18, 46), (26, 44, 92)
EARTH, EARTH_D, LAND, CLOUD = (52, 132, 220), (28, 84, 172), (74, 178, 118), (240, 248, 255)
FUR, FUR_D, CREAM, PINK = (232, 138, 60), (196, 104, 40), (255, 244, 224), (250, 160, 160)
SUIT, SUIT_SH, ORANGE = (246, 248, 250), (196, 210, 224), (244, 116, 44)
NOODLE, NOODLE_D, BROTH = (250, 204, 92), (222, 158, 52), (238, 164, 60)
RED, WOOD = (214, 52, 52), (150, 96, 54)

WIN = (688, 372, 296, 296)          # window clip ellipse


def background():
    for y in range(CW):
        t = y / CW
        c = tuple(int(WALL_T[i] + (WALL_B[i] - WALL_T[i]) * t) for i in range(3))
        blend_row(y, 0, CW - 1, c, 255)
    # wall panels + seams
    for x in (64, 300, 952):
        stroke([(x, 0), (x, 1024)], 3, (24, 40, 64), 160)
    stroke([(0, 880), (1024, 880)], 3, (24, 40, 64), 160)
    rrect(36, 690, 196, 848, 18, (30, 52, 80), 200)
    rrect(36, 690, 196, 848, 18, (0, 0, 0), 0)
    for i, c in enumerate((RED, (250, 196, 60), (90, 210, 140))):
        circle(76 + i * 42, 736, 13, c)
        circle(72 + i * 42, 732, 4, (255, 255, 255), 200)
    for i in range(4):
        rrect(58, 776 + i * 18, 174, 784 + i * 18, 4, (70, 104, 140), 220)
    # rivets
    for x in range(40, 1024, 92):
        for y in (34, 990):
            circle(x, y, 6, METAL_D)
            circle(x - 2, y - 2, 2, METAL_L)
    # warm lamp glow, top-left
    for r, a in ((150, 13), (105, 18), (68, 26)):
        circle(120, 92, r, (255, 216, 150), a)
    circle(120, 92, 34, (255, 224, 160))
    stroke(arc(120, 92, 44, 44, math.pi, 2 * math.pi), 12, METAL_D)
    # caution stripe along the floor line
    for i in range(14):
        x = i * 76
        poly([(x, 896), (x + 38, 896), (x + 14, 926), (x - 24, 926)],
             (250, 196, 60) if i % 2 else (30, 44, 68), 210)


def window():
    cx, cy = WIN[0], WIN[1]
    circle(cx + 10, cy + 16, 322, (8, 14, 28), 160)          # drop shadow
    circle(cx, cy, 322, METAL_D)
    circle(cx, cy, 310, METAL)
    circle(cx, cy, 296, SPACE_B)
    # space gradient inside the glass
    for yy in range(int((cy - 296) * S), int((cy + 296) * S)):
        t = (yy / S - (cy - 296)) / 592
        c = tuple(int(SPACE_T[i] + (SPACE_B[i] - SPACE_T[i]) * t) for i in range(3))
        span = clip_span(yy, WIN)
        if span:
            blend_row(yy, span[0], span[1], c, 255)
    rng = random.Random(7)
    for _ in range(150):
        x, y = rng.uniform(cx - 285, cx + 285), rng.uniform(cy - 285, cy + 285)
        if math.hypot(x - cx, y - cy) < 288:
            r = rng.choice((1.6, 2.2, 3.0, 4.2))
            circle(x, y, r, (255, 255, 255), rng.randint(120, 255), clip=WIN)
    sparkle(cx - 190, cy - 170, 17, (255, 255, 255), 230)
    sparkle(cx + 215, cy - 95, 12, (255, 240, 200), 220)
    # Earth: big blue limb filling the lower window
    ex, ey, er = 815, 800, 440
    circle(ex, ey, er + 26, (110, 190, 255), 70, clip=WIN)   # atmosphere glow
    circle(ex, ey, er, EARTH, clip=WIN)
    circle(ex - 130, ey - 60, er - 90, (86, 162, 236), 130, clip=WIN)
    # continents (soft blobs)
    for (x, y, rx, ry, rot) in ((655, 575, 105, 52, -0.4), (720, 545, 62, 38, 0.3),
                                (600, 620, 58, 34, 0.5), (855, 520, 82, 44, 0.25),
                                (915, 560, 52, 32, -0.3), (760, 665, 115, 58, 0.12),
                                (680, 700, 60, 34, -0.35), (945, 655, 66, 38, -0.2)):
        ellipse(x, y, rx, ry, LAND, 235, rot, clip=WIN)
        ellipse(x - rx * 0.25, y - ry * 0.3, rx * 0.55, ry * 0.55,
                (110, 205, 140), 190, rot, clip=WIN)
    # cloud swirls
    for (x, y, rx, ry, rot) in ((610, 500, 130, 26, -0.25), (850, 575, 150, 30, 0.12),
                                (700, 720, 170, 34, -0.08), (940, 470, 90, 20, 0.4),
                                (540, 610, 90, 20, 0.3)):
        ellipse(x, y, rx, ry, CLOUD, 185, rot, clip=WIN)
    stroke(arc(ex, ey, er - 4, er - 4, math.pi * 1.02, math.pi * 1.72),
           10, (170, 224, 255), 220, clip=WIN)                 # sunlit limb
    # glass reflection
    poly([(cx - 250, cy + 210), (cx - 60, cy - 280), (cx + 40, cy - 280),
          (cx - 150, cy + 210)], (255, 255, 255), 26, clip=WIN)
    poly([(cx - 110, cy + 240), (cx + 60, cy - 250), (cx + 105, cy - 250),
          (cx - 65, cy + 240)], (255, 255, 255), 18, clip=WIN)
    # ring bolts
    for i in range(16):
        t = i * math.pi / 8
        x, y = cx + 309 * math.cos(t), cy + 309 * math.sin(t)
        circle(x, y, 9, METAL_D)
        circle(x - 3, y - 3, 3, METAL_L)
    stroke(arc(cx, cy, 296, 296, 0, 2 * math.pi), 5, (220, 235, 250), 200)


def floating_bits_behind():
    # seasoning packet drifting top-left
    pts = [(34, 428), (110, 408), (126, 482), (50, 502)]
    poly([(x + 6, y + 8) for x, y in pts], (8, 14, 28), 120)
    poly(pts, (250, 196, 60))
    poly([(34, 428), (110, 408), (115, 434), (39, 454)], RED)
    circle(80, 468, 17, (255, 255, 255))
    circle(80, 468, 10, ORANGE)
    # a loose green-onion ring and droplets
    stroke(arc(300, 180, 15, 15, 0, 2 * math.pi), 8, (96, 196, 110))
    for (x, y, r) in ((268, 300, 9), (120, 470, 11), (905, 150, 10), (960, 300, 8)):
        circle(x, y, r, BROTH, 235)
        circle(x - r * 0.35, y - r * 0.35, r * 0.32, (255, 255, 255), 220)


def backpack_and_hose():
    rrect(168, 512, 306, 748, 42, (110, 132, 156))
    rrect(186, 532, 288, 728, 34, (140, 162, 186))
    for x in (222, 262):
        rrect(x - 17, 556, x + 17, 700, 17, METAL_L)
        rrect(x - 17, 556, x + 2, 700, 9, (255, 255, 255), 160)
    circle(237, 536, 12, RED)
    stroke(bez((292, 560), (360, 500), (330, 430), (300, 452)), 20, (120, 142, 166))
    stroke(bez((292, 560), (360, 500), (330, 430), (300, 452)), 9, (190, 208, 226))


def corgi_body():
    # stubby tail wagging out of the suit, left side
    ellipse(238, 742, 52, 38, FUR, rot=0.7)
    ellipse(222, 726, 34, 24, CREAM, rot=0.7)
    # legs first (behind body bottom), kicking in zero-g
    for (hx, hy, fx, fy, rot) in ((350, 790, 292, 902, 0.5), (520, 796, 606, 888, -0.45)):
        stroke([(hx, hy), ((hx + fx) / 2, (hy + fy) / 2 + 12), (fx, fy)], 74, SUIT_SH)
        stroke([(hx, hy), ((hx + fx) / 2, (hy + fy) / 2 + 8), (fx, fy)], 62, SUIT)
        ellipse(fx, fy + 8, 56, 34, ORANGE, rot=rot)          # boot
        ellipse(fx - 8, fy - 2, 40, 20, (255, 150, 84), rot=rot)
        stroke(arc(fx, fy + 8, 56, 34, 0.15 * math.pi, 0.85 * math.pi, rot=rot),
               10, (160, 70, 30))
    # puffy suit body
    ellipse(438, 688, 202, 160, SUIT_SH, rot=-0.1)
    ellipse(430, 672, 202, 160, SUIT, rot=-0.1)
    ellipse(372, 600, 120, 74, (255, 255, 255), 200, rot=-0.35)
    body_clip = (430, 672, 200, 158)
    stroke(bez((258, 640), (420, 716), (560, 700), (612, 612)), 30, ORANGE, clip=body_clip)
    stroke(bez((252, 700), (420, 776), (566, 756), (618, 668)), 14, (250, 196, 60), clip=body_clip)
    # chest control pack
    rrect(386, 596, 522, 700, 22, (222, 232, 242))
    rrect(386, 596, 522, 700, 22, (0, 0, 0), 0)
    stroke([(386, 596), (522, 596), (522, 700), (386, 700)], 5, METAL_D, closed=True)
    rrect(402, 612, 470, 646, 8, (38, 74, 96))
    stroke([(410, 638), (428, 622), (444, 634), (462, 620)], 5, (120, 240, 190))
    for i, c in enumerate((RED, (250, 196, 60), (90, 210, 140))):
        circle(492, 622 + i * 26, 10, c)
        circle(489, 619 + i * 26, 3, (255, 255, 255), 220)
    for i in range(3):
        rrect(404, 660 + i * 13, 468, 666 + i * 13, 3, METAL)
    # mission patch: paw print
    circle(318, 612, 34, (38, 74, 120))
    stroke(arc(318, 612, 34, 34, 0, 2 * math.pi), 5, (250, 196, 60))
    ellipse(318, 622, 13, 10, (255, 255, 255))
    for dx, dy in ((-16, -8), (-6, -15), (6, -15), (16, -8)):
        ellipse(318 + dx, 612 + dy, 5.5, 7.5, (255, 255, 255))
    # left arm paddling back
    stroke([(300, 650), (232, 620), (206, 548)], 66, SUIT_SH)
    stroke([(300, 646), (234, 614), (210, 546)], 54, SUIT)
    circle(206, 536, 34, FUR)                                  # paw
    for dx in (-18, 0, 18):
        stroke([(206 + dx, 512), (206 + dx, 528)], 6, FUR_D)
    ellipse(206, 548, 16, 12, PINK, 200)
    # right arm reaching for the noodles
    stroke([(560, 640), (616, 596), (640, 548)], 66, SUIT_SH)
    stroke([(556, 634), (612, 590), (636, 546)], 54, SUIT)
    stroke([(612, 590), (636, 546)], 58, ORANGE)               # cuff
    circle(644, 538, 33, FUR)
    for dx in (-16, 2, 18):
        stroke([(644 + dx, 516), (644 + dx, 532)], 6, FUR_D)


def corgi_head():
    # ears (inside the helmet, floating up)
    for pts, inner in (
            ([(300, 330), (246, 162), (276, 148), (392, 252)], [(304, 294), (280, 196), (360, 246)]),
            ([(452, 248), (534, 142), (566, 158), (548, 322)], [(474, 252), (530, 186), (530, 292)])):
        poly(pts, FUR_D)
        poly([(x + (405 - x) * 0.07, y + (380 - y) * 0.05) for x, y in pts], FUR)
        poly(inner, PINK)
        poly([(x + (405 - x) * 0.18, y + (380 - y) * 0.12) for x, y in inner],
             (252, 196, 196))
    # head
    ellipse(408, 392, 168, 146, FUR_D)
    ellipse(402, 384, 168, 146, FUR)
    ellipse(330, 300, 96, 62, (244, 164, 92), 190, rot=-0.4)
    # white blaze + cheeks
    poly([(378, 252), (440, 252), (486, 420), (452, 512), (368, 512), (332, 420)], CREAM)
    ellipse(300, 452, 62, 52, CREAM, rot=0.3)
    ellipse(512, 446, 56, 50, CREAM, rot=-0.3)
    # blush
    ellipse(296, 438, 34, 20, (250, 130, 130), 150, rot=0.2)
    ellipse(524, 430, 30, 18, (250, 130, 130), 150, rot=-0.2)
    # eyes: wide, looking up-right at the escaping noodle
    for (ex, ey) in ((348, 368), (470, 356)):
        ellipse(ex, ey, 31, 38, (255, 255, 255))
        ellipse(ex + 11, ey - 10, 17, 22, (52, 32, 24))
        circle(ex + 17, ey - 19, 6.5, (255, 255, 255))
        circle(ex + 4, ey + 2, 3.5, (255, 255, 255), 230)
        stroke(arc(ex, ey, 33, 40, math.pi * 1.08, math.pi * 1.92), 8, INK)
    # raised brows
    stroke(bez((312, 312), (340, 292), (372, 292), (388, 308)), 10, FUR_D)
    stroke(bez((438, 298), (466, 278), (500, 280), (514, 296)), 10, FUR_D)
    # muzzle, nose, slurping mouth
    ellipse(452, 468, 96, 66, CREAM)
    ellipse(508, 434, 27, 19, (52, 32, 38), rot=-0.15)
    ellipse(499, 427, 9, 6, (255, 255, 255), 210, rot=-0.3)
    ellipse(482, 492, 36, 29, (120, 40, 44), rot=-0.2)         # open mouth
    ellipse(482, 490, 30, 23, (84, 26, 34), rot=-0.2)
    ellipse(476, 510, 24, 15, (250, 130, 150), rot=-0.15)      # tongue
    stroke([(452, 486), (428, 478)], 7, INK)                   # smile crease
    for (x, y) in ((428, 452), (442, 462), (420, 466)):
        circle(x, y, 2.6, FUR_D)


def helmet():
    cx, cy, r = 405, 366, 244
    circle(cx, cy, r, (170, 220, 255), 34)
    stroke(arc(cx, cy, r, r, 0, 2 * math.pi), 11, (214, 236, 252), 235)
    stroke(arc(cx, cy, r - 14, r - 14, math.pi * 1.12, math.pi * 1.58),
           17, (255, 255, 255), 200)                           # glass highlight
    stroke(arc(cx, cy, r - 30, r - 30, math.pi * 1.2, math.pi * 1.44),
           8, (255, 255, 255), 150)
    sparkle(cx - 168, cy - 158, 20, (255, 255, 255), 235)


def neck_ring():
    ellipse(405, 590, 124, 32, METAL_D)
    ellipse(405, 584, 124, 32, METAL)
    ellipse(405, 570, 112, 26, SUIT)
    stroke(arc(405, 584, 124, 32, math.pi * 0.08, math.pi * 0.92), 6, METAL_L)
    for i in range(5):
        circle(348 + i * 29, 600, 5, METAL_D)


def ramen_and_noodles():
    # escaped noodle: cup -> big loop -> chopsticks -> mouth
    loop = (bez((742, 616), (700, 470), (560, 420), (588, 330)) +
            bez((588, 330), (612, 252), (726, 258), (724, 348)) +
            bez((724, 348), (722, 430), (640, 470), (700, 452)))
    to_mouth = bez((700, 452), (612, 446), (556, 462), (506, 486))
    for pts, w, c in ((loop, 17, NOODLE_D), (to_mouth, 17, NOODLE_D),
                      (loop, 10, NOODLE), (to_mouth, 10, NOODLE)):
        stroke(pts, w, c)
    # a second thinner strand trailing from the cup
    trail = bez((706, 622), (640, 560), (612, 640), (540, 612))
    stroke(trail, 11, NOODLE_D)
    stroke(trail, 6, NOODLE)
    circle(532, 610, 10, BROTH, 240)
    circle(528, 606, 3.5, (255, 255, 255), 220)
    # chopsticks from the paw to the loop
    for (tx, ty) in ((696, 446), (714, 472)):
        stroke([(636, 552), (tx, ty)], 13, WOOD)
        stroke([(636, 552), (tx, ty)], 6, (196, 140, 88))
    # the instant-ramen cup, floating free and tilted
    cx, cy, rot = 756, 712, -0.16
    cr, sr = math.cos(rot), math.sin(rot)

    def tp(x, y):
        return (cx + x * cr - y * sr, cy + x * sr + y * cr)

    poly([tp(-112, -84), tp(112, -84), tp(88, 96), tp(-88, 96)], (160, 40, 40))   # shadow side
    poly([tp(-112, -84), tp(60, -84), tp(46, 96), tp(-88, 96)], (255, 250, 240))
    poly([tp(-104, -30), tp(104, -30), tp(98, 26), tp(-98, 26)], RED)
    poly([tp(-100, 34), tp(100, 34), tp(96, 58), tp(-96, 58)], (250, 196, 60))
    ellipse(*tp(0, -84), 112, 30, (255, 255, 255), rot=rot)   # rim
    ellipse(*tp(0, -84), 100, 24, BROTH, rot=rot)             # broth
    for (dx, dy, rx) in ((-46, -90, 44), (8, -98, 52), (54, -88, 40)):
        x, y = tp(dx, dy)
        ellipse(x, y, rx, 17, NOODLE, rot=rot)
        stroke(arc(x, y, rx - 8, 11, 0, 2 * math.pi, rot=rot), 5, NOODLE_D)
    # peeled foil lid flapping in zero-g
    poly([tp(-112, -84), tp(-168, -150), tp(-96, -168), tp(-40, -96)], METAL_L)
    poly([tp(-112, -84), tp(-168, -150), tp(-140, -92)], METAL)
    stroke([tp(-160, -138), tp(-104, -156)], 10, RED)
    text("RAMEN", *tp(-4, -2), 6.0, (255, 255, 255), rot=rot)
    circle(*tp(-6, 76), 17, RED)
    ellipse(*tp(-6, 80), 8, 6, (255, 255, 255))
    # orbiting toppings, like little planets
    ellipse(878, 452, 46, 38, (255, 252, 246), rot=0.4)       # egg white
    ellipse(878, 452, 46, 38, (0, 0, 0), 0)
    circle(884, 448, 20, (250, 172, 40))                      # yolk
    circle(877, 441, 6, (255, 230, 170))
    circle(612, 238, 34, (255, 252, 246))                     # narutomaki
    spiral = []
    for i in range(60):
        t = i / 59 * 4.6 * math.pi
        r = 3 + i / 59 * 22
        spiral.append((612 + r * math.cos(t), 238 + r * math.sin(t)))
    stroke(spiral, 7, (250, 120, 160))
    circle(905, 845, 14, BROTH, 240)
    circle(900, 840, 5, (255, 255, 255), 225)
    stroke(arc(862, 792, 14, 14, 0, 2 * math.pi), 7, (96, 196, 110))
    # broth droplets + onion rings around the action
    for (x, y, r) in ((660, 330, 12), (782, 392, 10), (828, 560, 13),
                      (640, 540, 9), (872, 640, 9), (560, 380, 8)):
        circle(x, y, r, BROTH, 240)
        circle(x - r * 0.35, y - r * 0.35, r * 0.32, (255, 255, 255), 225)
    for (x, y) in ((700, 560), (806, 300)):
        stroke(arc(x, y, 13, 13, 0, 2 * math.pi), 7, (96, 196, 110))
    stroke(arc(206, 536, 62, 62, math.pi * 0.75, math.pi * 1.25), 7, (255, 255, 255), 130)
    stroke(arc(292, 902, 84, 60, math.pi * 0.15, math.pi * 0.6), 7, (255, 255, 255), 110)
    sparkle(838, 250, 15, (255, 240, 200), 230)
    sparkle(540, 180, 13, (255, 255, 255), 220)
    sparkle(150, 620, 14, (255, 240, 200), 210)


def draw():
    background()
    window()
    floating_bits_behind()
    backpack_and_hose()
    corgi_body()
    neck_ring()
    corgi_head()
    helmet()
    ramen_and_noodles()


def encode_png(path):
    raw = bytearray()
    for y in range(W):
        raw.append(0)
        row0 = (2 * y) * CW * 3
        row1 = (2 * y + 1) * CW * 3
        for x in range(W):
            i0 = row0 + 6 * x
            i1 = row1 + 6 * x
            for c in range(3):
                raw.append((buf[i0 + c] + buf[i0 + 3 + c] +
                            buf[i1 + c] + buf[i1 + 3 + c]) // 4)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n" +
           chunk(b"IHDR", struct.pack(">IIBBBBB", W, W, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
           chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)


def main():
    draw()
    out = os.environ.get("ENTRY_OUT", "/output/entry.png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    encode_png(out)


if __name__ == "__main__":
    main()
