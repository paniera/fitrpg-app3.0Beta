# -*- coding: utf-8 -*-
"""
FitRPG v3.0 - GRAFIKA LOW-POLY 2D (specyfikacja v3.0, rozdz. 20).

Wszystkie ikony przedmiotów i warstwy postaci są generowane w kodzie jako wielokąty - bez plików graficznych z
zewnątrz i bez emotek. Każdy kształt jest dzielony na trójkąty z cieniowaniem od jednego światła (z lewej u góry),
więc cały katalog ma jeden spójny styl „low-poly”. Ten sam opis geometrii rysuje telefon (SVG) i - w przyszłości -
program na komputer (płótno Tk).

Ikona nie zależy od jakości ani poziomu przedmiotu: jakość pokazuje ramka, tło i blask (interfejs).
Wynik: lista [[x1, y1, x2, y2, ...], "#kolor"] w polu 64 x 64 (ikony) albo 160 x 240 (postać).
"""
import math
import random

import fitrpg_rpg_balans as B
import fitrpg_rpg_items as I

LIGHT = (-0.55, -0.83)                                   # kierunek światła


# ------------------------------------------------------------------------------------------------
#  KOLORY I KSZTAŁTY
# ------------------------------------------------------------------------------------------------
def _rgb(c):
    c = c.lstrip("#")
    return [int(c[i:i + 2], 16) for i in (0, 2, 4)]


def shade(c, f):
    r = _rgb(c)
    if f >= 1:
        r = [x + (255 - x) * (f - 1) for x in r]
    else:
        r = [x * f for x in r]
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(x)))) for x in r)


def mix(a, b, t):
    ra, rb = _rgb(a), _rgb(b)
    return "#%02x%02x%02x" % tuple(int(round(x + (y - x) * t)) for x, y in zip(ra, rb))


def circle(cx, cy, rx, ry=None, n=8, a0=0.0):
    ry = rx if ry is None else ry
    return [(cx + rx * math.cos(a0 + 2 * math.pi * i / n), cy + ry * math.sin(a0 + 2 * math.pi * i / n)) for i in range(n)]


def rect(x1, y1, x2, y2):
    return [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]


def rot(pts, ang, cx=32.0, cy=32.0):
    c, s = math.cos(ang), math.sin(ang)
    return [(cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c) for x, y in pts]


def tr(pts, dx, dy, k=1.0, cx=0.0, cy=0.0):
    return [(cx + (x - cx) * k + dx, cy + (y - cy) * k + dy) for x, y in pts]


def facet(pts, color, out, strength=0.24):
    """Wielokąt jako wachlarz trójkątów od środka - każdy z odcieniem wg kierunku do światła (efekt low-poly)."""
    n = len(pts)
    if n < 3:
        return
    cx = sum(p[0] for p in pts) / n
    cy = sum(p[1] for p in pts) / n
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        mx, my = (a[0] + b[0]) / 2 - cx, (a[1] + b[1]) / 2 - cy
        ln = math.hypot(mx, my) or 1.0
        f = 1.0 + strength * (mx / ln * LIGHT[0] + my / ln * LIGHT[1])
        out.append([[round(v, 1) for p in ((cx, cy), a, b) for v in p], shade(color, f)])


def flat(pts, color, out):
    out.append([[round(v, 1) for p in pts for v in p], color])


# ------------------------------------------------------------------------------------------------
#  IKONY BRONI
# ------------------------------------------------------------------------------------------------
def _weapon(cls, pal, out, T=None, tilt=None):
    """Broń budowana pionowo (ostrze / głowica u góry, środek x = 32), potem obracana: ikona - ukośnie (domyślny kąt
    klasy), postać - prawie pionowo (tilt)."""
    metal, second, accent = pal
    T = T or (lambda p: p)
    grip = "#5b3b25"

    def F(p, c, s=.24):
        facet(T(p), c, out, s)

    def ang(default):
        return default if tilt is None else tilt

    if cls in ("miecz", "krotki_miecz", "rapier", "miecz_dlugi", "wielki_miecz", "katana", "sztylet", "kosa"):
        L = {"sztylet": 22, "krotki_miecz": 28, "miecz": 32, "rapier": 34, "katana": 34, "miecz_dlugi": 36,
             "wielki_miecz": 38, "kosa": 30}[cls]
        W = {"sztylet": 7, "krotki_miecz": 7, "miecz": 7, "rapier": 3.5, "katana": 5, "miecz_dlugi": 7,
             "wielki_miecz": 10, "kosa": 4}[cls]
        a = ang(-math.pi / 4)
        R = lambda p: rot(p, a)   # noqa: E731
        hx, hy = 32, 42                                         # miejsce jelca (pionowo)
        if cls == "kosa":                                       # drzewce + zakrzywione ostrze
            F(R(rect(30, 6, 34, 60)), shade(second, .9))
            F(R([(32, 8), (52, 10), (58, 18), (48, 14), (34, 14)]), metal)
            return
        if cls == "katana":
            pts = [(hx + 3 * math.sin(i / 8.0 * 2.2), hy - i / 8.0 * L) for i in range(9)]
            F(R([(x - W / 2, y) for x, y in pts] + [(x + W / 2, y) for x, y in pts[::-1]]), metal, .3)
        else:
            w = W / 2
            tip = .2 if cls != "rapier" else .12
            F(R([(hx - w, hy), (hx - w, hy - L * (1 - tip)), (hx, hy - L), (hx + w, hy - L * (1 - tip)), (hx + w, hy)]),
              metal, .32)
            F(R([(hx - w * .25, hy), (hx - w * .25, hy - L * .8), (hx, hy - L * .86), (hx + w * .25, hy - L * .8),
                 (hx + w * .25, hy)]), shade(metal, 1.25), .1)    # grań ostrza
        gw = {"rapier": 7, "sztylet": 9, "katana": 7}.get(cls, 14 if cls in ("wielki_miecz", "miecz_dlugi") else 12)
        if cls == "rapier":
            F(R(circle(hx, hy + 1, 5, n=7)), shade(metal, .85))
        F(R(rect(hx - gw / 2, hy - 2, hx + gw / 2, hy + 2)), accent if cls != "katana" else "#2b2b2b")
        gl = 13 if cls in ("wielki_miecz", "miecz_dlugi") else 9
        F(R(rect(hx - 2, hy + 2, hx + 2, hy + 2 + gl)), grip)
        F(R(circle(hx, hy + gl + 4, 3, n=6)), accent)
    elif cls in ("buzdygan", "mlot"):
        a = ang(-math.pi / 4)
        F(rot(rect(30, 18, 34, 60), a), grip)
        if cls == "buzdygan":
            head = circle(32, 16, 9, n=8)
            spikes = []
            for i in range(8):
                ang = 2 * math.pi * i / 8
                spikes.append([(32 + 8 * math.cos(ang - .3), 16 + 8 * math.sin(ang - .3)),
                               (32 + 14 * math.cos(ang), 16 + 14 * math.sin(ang)),
                               (32 + 8 * math.cos(ang + .3), 16 + 8 * math.sin(ang + .3))])
            for s in spikes:
                F(rot(s, a), shade(metal, .8), .1)
            F(rot(head, a), metal, .35)
            F(rot(circle(32, 16, 3, n=6), a), accent)
        else:
            F(rot([(16, 8), (48, 8), (50, 22), (14, 22)], a), metal, .32)
            F(rot(rect(26, 10, 38, 20), a), shade(metal, .8))
            F(rot(circle(32, 15, 3, n=6), a), accent)
    elif cls in ("topor", "topor_bojowy", "halabarda", "wlocznia"):
        a = ang(-math.pi / 5)
        top = 4 if cls in ("halabarda", "wlocznia") else 12
        F(rot(rect(30, top, 34, 61), a), shade(second, .95) if second != metal else grip)
        if cls == "wlocznia":
            F(rot([(32, 0), (38, 10), (32, 20), (26, 10)], a), metal, .35)
            F(rot(rect(28, 19, 36, 22), a), accent)
        else:
            blade = [(34, 12), (50, 6), (56, 18), (50, 30), (34, 24)]
            F(rot(blade, a), metal, .32)
            if cls in ("topor_bojowy",):
                F(rot([(30, 12), (14, 6), (8, 18), (14, 30), (30, 24)], a), shade(metal, .92), .32)
            if cls == "halabarda":
                F(rot([(30, 14), (22, 18), (30, 22)], a), shade(metal, .85))
                F(rot([(32, 0), (35, 8), (29, 8)], a), metal)
            F(rot(circle(32, 18, 2.6, n=6), a), accent)
    elif cls.startswith("luk"):
        a = ang(-math.pi / 4)
        arc = []
        for i in range(11):
            t = -1 + 2 * i / 10
            arc.append((28 + 12 * (1 - t * t), 32 + 26 * t))
        inner = [(x - 4, y) for x, y in arc[::-1]]
        F(rot(arc + inner, a), second if second != metal else "#8a5a32", .3)
        F(rot(rect(36.2, 6, 37.4, 58), a), "#e8e2d0", .05)              # cięciwa
        F(rot(rect(36, 29, 41, 35), a), grip)
        F(rot([(38, 30), (56, 22), (54, 26), (38, 34)], a), shade(metal, 1.1))  # strzała
        F(rot([(56, 20), (61, 22), (57, 27)], a), accent)
    elif cls.startswith("kusza"):
        a = ang(-math.pi / 6)
        F(rot(rect(29, 18, 35, 60), a), shade(second, .9) if second != metal else "#7a4e2c")
        F(rot([(10, 20), (32, 14), (54, 20), (54, 24), (32, 19), (10, 24)], a), metal, .3)
        F(rot(rect(31, 10, 33, 20), a), accent)
        F(rot(rect(14, 22.6, 50, 23.4), a), "#e8e2d0", .05)
    else:                                                               # laska / różdżka
        a = ang(-math.pi / 6)
        F(rot(rect(30, 16, 34, 62), a), "#6e5a3a")
        F(rot(circle(32, 12, 8, n=7), a), accent, .4)


# ------------------------------------------------------------------------------------------------
#  IKONY ZBROI, TARCZ, KATALIZATORÓW, BIŻUTERII
# ------------------------------------------------------------------------------------------------
def _armor(slot, arch, pal, out, T=None):
    main, second, accent = pal
    T = T or (lambda p: p)

    def F(p, c, s=.24):
        facet(T(p), c, out, s)
    if slot == "helm":
        if arch == "light":                                             # kaptur
            F([(32, 6), (50, 18), (54, 40), (46, 56), (40, 44), (24, 44), (18, 56), (10, 40), (14, 18)], main, .3)
            F([(24, 26), (40, 26), (42, 42), (22, 42)], "#1a1612", .05)
            F([(24, 42), (40, 42), (38, 46), (26, 46)], accent)
        elif arch == "medium":
            F([(14, 30), (18, 14), (32, 6), (46, 14), (50, 30), (50, 46), (14, 46)], main, .32)
            F(rect(30, 26, 34, 50), shade(main, .75))
            F([(14, 30), (50, 30), (50, 34), (14, 34)], accent)
        else:
            F([(12, 28), (16, 12), (32, 4), (48, 12), (52, 28), (50, 56), (14, 56)], main, .34)
            F(rect(18, 28, 46, 32), "#161616", .05)
            F([(31, 4), (33, 4), (34, 56), (30, 56)], shade(main, .7), .1)
            F(circle(46, 44, 2.5, n=6), accent)
    elif slot == "chest":
        if arch == "light":
            F([(16, 10), (26, 6), (38, 6), (48, 10), (52, 30), (46, 30), (46, 58), (18, 58), (18, 30), (12, 30)], main, .26)
            F([(26, 6), (32, 18), (38, 6)], shade(main, .7))
            F(rect(18, 40, 46, 45), accent)
        elif arch == "medium":
            F([(14, 10), (26, 6), (38, 6), (50, 10), (54, 28), (46, 30), (46, 58), (18, 58), (18, 30), (10, 28)], main, .3)
            for yy in (18, 28, 38, 48):
                F([(20, yy), (44, yy), (44, yy + 4), (20, yy + 4)], shade(main, .82), .08)
            F(circle(14, 14, 7, n=6), second, .3)
            F(circle(50, 14, 7, n=6), second, .3)
            F(rect(20, 50, 44, 54), accent)
        else:
            F([(16, 12), (48, 12), (50, 36), (42, 58), (22, 58), (14, 36)], main, .38)
            F([(32, 12), (34, 12), (33, 56), (31, 56)], shade(main, .75), .05)
            F([(6, 10), (20, 6), (22, 22), (8, 24)], second, .35)
            F([(58, 10), (44, 6), (42, 22), (56, 24)], second, .35)
            F(circle(32, 30, 4, n=6), accent)
    elif slot == "gloves":
        k = 1.0 if arch != "heavy" else 1.1
        F(tr([(22, 30), (42, 30), (44, 46), (40, 58), (24, 58), (20, 46)], 0, 0, k, 32, 44), main, .3)
        for i, x in enumerate((24, 29, 34, 39)):
            F(tr(rect(x, 16 + (2 if i in (0, 3) else 0), x + 4.5, 32), 0, 0, k, 32, 44), shade(main, .95 + .03 * i), .25)
        F(tr([(42, 34), (50, 28), (52, 32), (44, 40)], 0, 0, k, 32, 44), shade(main, .9))
        F(tr(rect(21, 46, 43, 50), 0, 0, k, 32, 44), accent if arch != "light" else second)
    elif slot == "legs":
        F([(16, 6), (48, 6), (50, 16), (46, 60), (36, 60), (33, 22), (31, 22), (28, 60), (18, 60), (14, 16)], main, .28)
        F(rect(16, 6, 48, 12), accent if arch != "heavy" else second)
        if arch != "light":
            F(circle(23, 36, 5, n=6), second, .3)
            F(circle(41, 36, 5, n=6), second, .3)
    elif slot == "boots":
        for dx in (-11, 11):
            F([(26 + dx, 8), (38 + dx, 8), (38 + dx, 40), (46 + dx, 50), (46 + dx, 56), (22 + dx, 56), (24 + dx, 40)], main, .3)
            F(rect(24 + dx, 50, 46 + dx, 56), shade(main, .6))
            F(rect(25 + dx, 12, 38 + dx, 16), accent if arch != "light" else second)


_SHIELD_SHAPE = {"OH01": "round", "OH02": "round", "OH03": "heater", "OH04": "tower", "OH05": "heater",
                 "OH06": "round", "OH07": "kite", "OH08": "star"}
_CAT_SHAPE = {"OH09": "orb", "OH10": "book", "OH11": "talisman", "OH12": "stone", "OH13": "reliquary",
              "OH14": "rod", "OH15": "crystal", "OH16": "eye"}


def _offhand(oid, pal, out, T=None):
    main, second, accent = pal
    T = T or (lambda p: p)

    def F(p, c, s=.24):
        facet(T(p), c, out, s)
    sh = _SHIELD_SHAPE.get(oid)
    if sh:
        if sh == "round":
            F(circle(32, 32, 26, n=10), main, .3)
            F(circle(32, 32, 20, n=10), second if oid != "OH01" else shade(main, .85), .2)
            F(circle(32, 32, 7, n=6), accent, .4)
        elif sh == "heater":
            F([(8, 8), (56, 8), (54, 34), (32, 60), (10, 34)], main, .3)
            F([(14, 13), (50, 13), (48, 33), (32, 52), (16, 33)], second, .2)
            F([(30, 13), (34, 13), (34, 50), (30, 50)], accent)
        elif sh == "tower":
            F(rect(12, 4, 52, 60), main, .3)
            F(rect(17, 9, 47, 55), second, .2)
            F([(32, 18), (40, 32), (32, 46), (24, 32)], accent)
        elif sh == "kite":
            F([(32, 2), (54, 14), (48, 40), (32, 62), (16, 40), (10, 14)], main, .3)
            for i in range(3):
                F(circle(32, 18 + 12 * i, 6, n=6), shade(second, 1 - .07 * i), .3)
        else:
            F(circle(32, 32, 27, n=12), main, .3)
            star = []
            for i in range(10):
                rr = 18 if i % 2 == 0 else 8
                star.append((32 + rr * math.cos(-math.pi / 2 + i * math.pi / 5), 32 + rr * math.sin(-math.pi / 2 + i * math.pi / 5)))
            F(star, accent, .3)
        return
    cs = _CAT_SHAPE.get(oid, "orb")
    if cs == "orb":
        F(rect(26, 46, 38, 58), shade(main, .8))
        F(circle(32, 28, 18, n=10), accent, .45)
        F(circle(26, 22, 5, n=6), shade(accent, 1.5), .1)
    elif cs == "book":
        F([(10, 10), (32, 14), (54, 10), (54, 54), (32, 58), (10, 54)], second, .25)
        F([(14, 14), (32, 18), (32, 54), (14, 50)], "#e9f6ff", .1)
        F([(32, 18), (50, 14), (50, 50), (32, 54)], "#d3ecfa", .1)
        F([(22, 26), (28, 32), (22, 38), (16, 32)], accent)
    elif cs == "talisman":
        F([(26, 4), (38, 4), (36, 14), (28, 14)], shade(main, .8))
        F([(32, 12), (52, 32), (32, 60), (12, 32)], main, .35)
        F(circle(32, 34, 9, n=7), accent, .45)
    elif cs == "stone":
        F([(12, 26), (24, 10), (44, 10), (56, 28), (46, 54), (20, 54)], main, .38)
        F([(30, 20), (38, 30), (28, 38), (36, 48)], accent, .05)
    elif cs == "reliquary":
        F(rect(16, 18, 48, 56), main, .3)
        F([(16, 18), (32, 4), (48, 18)], second, .3)
        F(rect(24, 26, 40, 46), accent, .2)
    elif cs == "rod":
        F(rot(rect(30, 18, 34, 62), -math.pi / 6), shade(main, .85))
        F(rot([(32, 2), (40, 14), (32, 24), (24, 14)], -math.pi / 6), accent, .4)
    elif cs == "crystal":
        F([(32, 2), (44, 18), (40, 56), (24, 56), (20, 18)], accent, .45)
        F([(20, 30), (12, 24), (14, 50), (22, 52)], shade(accent, .85), .3)
    else:                                                               # oko
        F([(4, 32), (18, 16), (46, 16), (60, 32), (46, 48), (18, 48)], "#f3e6cf", .2)
        F(circle(32, 32, 13, n=10), accent, .4)
        F([(30, 20), (34, 20), (35, 44), (29, 44)], "#1b0d05", .05)


def _jewel(jid, kind, pal, out, T=None):
    metal, gem, _ = pal
    T = T or (lambda p: p)

    def F(p, c, s=.24):
        facet(T(p), c, out, s)
    n = int(jid[1:])
    if kind == "neck":
        pts = []
        for i in range(13):
            t = math.pi * i / 12
            pts.append((32 + 22 * math.cos(t), 6 + 22 * math.sin(t) * .7))
        chain = pts + [(x, y + 3) for x, y in pts[::-1]]
        F(chain, metal, .15)
        shape = n % 4
        if shape == 0:
            F(circle(32, 42, 11, n=8), metal, .3)
            F(circle(32, 42, 7, n=6), gem, .45)
        elif shape == 1:
            F([(32, 28), (44, 42), (32, 60), (20, 42)], metal, .3)
            F([(32, 33), (39, 42), (32, 53), (25, 42)], gem, .45)
        elif shape == 2:
            F(circle(32, 44, 12, n=10), gem, .45)
            F(circle(36, 41, 9, n=10), "#141823", .05)
        else:
            star = [(32 + (12 if i % 2 == 0 else 5) * math.cos(-math.pi / 2 + i * math.pi / 4),
                     44 + (12 if i % 2 == 0 else 5) * math.sin(-math.pi / 2 + i * math.pi / 4)) for i in range(8)]
            F(star, gem, .45)
    else:
        F(circle(32, 38, 20, n=12), metal, .35)
        F(circle(32, 38, 13, n=12), "#141823", .05)
        cut = n % 3
        if cut == 0:
            F(circle(32, 16, 9, n=6), gem, .5)
        elif cut == 1:
            F([(32, 4), (42, 16), (32, 26), (22, 16)], gem, .5)
        else:
            F(rect(24, 9, 40, 23), gem, .5)


# ------------------------------------------------------------------------------------------------
#  IKONY SUROWCÓW, SKARBÓW I PRZEDMIOTÓW SPECJALNYCH
# ------------------------------------------------------------------------------------------------
def _material(d, out):
    c, name, grp = d["color"], d["name"].lower(), d.get("group", "")

    def F(p, col=c, s=.28):
        facet(p, col, out, s)
    if d["id"] == "mat_URANIT":
        for (x, y, h, a) in ((32, 50, 40, 0), (20, 52, 26, -.4), (44, 52, 28, .45)):
            F(rot([(x - 5, y), (x - 5, y - h + 8), (x, y - h), (x + 5, y - h + 8), (x + 5, y)], a, x, y), c, .45)
        return
    if grp == "metal":
        F([(8, 40), (16, 26), (56, 26), (48, 40)], shade(c, 1.15), .15)
        F([(8, 40), (48, 40), (48, 52), (8, 52)], c, .2)
        F([(48, 40), (56, 26), (56, 38), (48, 52)], shade(c, .7), .1)
    elif grp == "gem":
        F([(14, 24), (22, 12), (42, 12), (50, 24), (32, 56)], c, .5)
        F([(14, 24), (50, 24), (42, 12), (22, 12)], shade(c, 1.25), .2)
    elif grp == "bio":
        if "pióro" in name:
            F([(16, 56), (40, 14), (50, 8), (46, 22), (22, 54)], c, .3)
            F(rect(17, 46, 20, 60), shade(c, .6))
        elif "łusk" in name or "pancerz" in name:
            for i, (x, y) in enumerate(((22, 22), (42, 22), (32, 38), (20, 46), (44, 46))):
                F(circle(x, y, 10, n=6, a0=.5), shade(c, 1 - .06 * i), .35)
        elif "róg" in name:
            F([(14, 56), (20, 30), (34, 12), (50, 6), (40, 18), (30, 36), (24, 58)], c, .3)
        elif "kieł" in name or "ząb" in name:
            F([(24, 8), (40, 8), (44, 20), (36, 58), (28, 20)], c, .35)
        else:                                                           # skóra
            F([(10, 16), (22, 8), (32, 14), (42, 8), (54, 16), (50, 32), (56, 48), (42, 56), (32, 50), (22, 56), (8, 48),
               (14, 32)], c, .25)
    elif grp == "bone":
        F([(14, 40), (40, 14), (46, 20), (20, 46)], c, .2)
        for x, y in ((12, 42), (18, 48), (42, 12), (48, 18)):
            F(circle(x, y, 6, n=6), shade(c, .95), .3)
    elif grp == "textile":
        if "nić" in name:
            F(rect(18, 10, 46, 16), "#8a6a4a")
            F(rect(18, 48, 46, 54), "#8a6a4a")
            F([(20, 16), (44, 16), (40, 32), (44, 48), (20, 48), (24, 32)], c, .3)
        else:
            F([(8, 22), (40, 22), (40, 46), (8, 46)], c, .2)
            F(circle(44, 34, 12, n=8), shade(c, .9), .35)
            F(circle(44, 34, 4, n=6), shade(c, .6), .1)
    elif grp == "wood":
        if "liść" in name:
            F([(10, 54), (18, 26), (40, 10), (54, 8), (50, 30), (30, 48)], c, .35)
        elif "żywica" in name:
            F([(32, 8), (46, 34), (40, 52), (24, 52), (18, 34)], c, .45)
        elif "korzeń" in name:
            F([(28, 6), (36, 6), (38, 26), (50, 52), (40, 44), (34, 58), (28, 44), (16, 54), (26, 26)], c, .3)
        else:
            F([(8, 24), (46, 24), (46, 44), (8, 44)], c, .2)
            F(circle(48, 34, 10, n=8), shade(c, 1.2), .3)
            F(circle(48, 34, 4, n=6), shade(c, .8), .1)
    elif grp == "stone":
        if "cegła" in name:
            F([(8, 26), (48, 26), (56, 18), (16, 18)], shade(c, 1.2), .1)
            F(rect(8, 26, 48, 46), c, .2)
            F([(48, 26), (56, 18), (56, 38), (48, 46)], shade(c, .7), .1)
        else:
            F([(10, 40), (16, 20), (34, 10), (52, 22), (56, 42), (40, 54), (20, 54)], c, .4)
    else:                                                               # alchemia
        if "rdzeń" in name or "esencja" in name:
            F(circle(32, 32, 20, n=10), c, .5)
            F(circle(26, 26, 6, n=6), shade(c, 1.5), .1)
        elif "łza" in name:
            F([(32, 6), (44, 34), (40, 52), (24, 52), (20, 34)], c, .5)
        elif "odłamek" in name:
            F([(28, 4), (44, 20), (38, 60), (22, 40), (20, 16)], c, .5)
        else:                                                           # pył w fiolce
            F(rect(26, 8, 38, 16), "#8a6a4a")
            F([(24, 16), (40, 16), (46, 30), (46, 52), (18, 52), (18, 30)], "#cfe4ef", .15)
            F([(19, 36), (45, 36), (45, 51), (19, 51)], c, .3)


_TREASURE = {"TR01": "coin", "TR02": "ring", "TR03": "crown", "TR04": "talisman", "TR05": "spoon", "TR06": "cup",
             "TR07": "skull", "TR08": "compass", "TR09": "map", "TR10": "seal", "TR11": "bird", "TR12": "statue",
             "TR13": "glass", "TR14": "fang", "TR15": "medal", "TR16": "ring0", "TR17": "chest", "TR18": "amber",
             "TR19": "finger", "TR20": "scroll", "TR21": "watch", "TR22": "flask", "TR23": "mask", "TR24": "chart",
             "TR25": "heart", "TR26": "moon", "TR27": "wing", "TR28": "amulet", "TR29": "reliquary", "TR30": "shell"}


def _treasure(d, out):
    c = d["color"]
    kind = _TREASURE.get(d["id"].split("_")[1], "coin")

    def F(p, col=c, s=.3):
        facet(p, col, out, s)
    if kind == "coin":
        F(circle(32, 32, 22, n=10), c, .4)
        F(circle(32, 32, 15, n=10), shade(c, .85), .2)
    elif kind in ("ring", "ring0"):
        F(circle(32, 38, 20, n=12), c, .35)
        F(circle(32, 38, 13, n=12), "#141823", .05)
        if kind == "ring":
            F(rect(24, 10, 40, 22), "#8b1e2b", .4)
    elif kind == "crown":
        F([(8, 50), (8, 18), (20, 32), (32, 12), (44, 32), (56, 18), (56, 50)], c, .3)
        F(rect(8, 44, 56, 52), shade(c, .8))
    elif kind in ("talisman", "amulet"):
        F([(32, 8), (50, 30), (32, 58), (14, 30)], c, .4)
        F(circle(32, 32, 7, n=6), "#d7263d" if kind == "amulet" else "#e9d6b0", .4)
    elif kind == "spoon":
        F(rot(rect(30, 26, 34, 60), -.5), c, .2)
        F(rot(circle(32, 18, 10, 13, n=8), -.5), c, .45)
    elif kind == "cup":
        F([(14, 10), (50, 10), (44, 34), (20, 34)], c, .35)
        F(rect(29, 34, 35, 48), shade(c, .8))
        F(rect(18, 48, 46, 54), c, .2)
    elif kind == "skull":
        F([(14, 30), (18, 12), (32, 6), (46, 12), (50, 30), (44, 42), (40, 54), (24, 54), (20, 42)], c, .3)
        F(circle(25, 30, 5, n=6), "#2a1f1a", .05)
        F(circle(39, 30, 5, n=6), "#2a1f1a", .05)
    elif kind in ("compass", "watch"):
        F(circle(32, 34, 22, n=10), c, .4)
        F(circle(32, 34, 16, n=10), "#efe6cf", .15)
        F([(32, 20), (35, 34), (32, 48), (29, 34)], "#b33a2a", .1)
        F(rect(29, 6, 35, 12), c)
    elif kind in ("map", "chart"):
        F([(6, 14), (22, 10), (40, 14), (58, 10), (58, 50), (40, 54), (22, 50), (6, 54)], c, .2)
        F([(20, 22), (30, 30), (40, 24), (46, 38)], "#7a2f2f" if kind == "map" else "#2e4a8a", .05)
    elif kind == "seal":
        F(circle(32, 32, 20, n=9), c, .4)
        F([(20, 20), (32, 32), (44, 44), (40, 48), (28, 36), (16, 24)], "#141823", .05)
    elif kind in ("bird", "statue", "finger"):
        if kind == "bird":
            F([(12, 44), (24, 24), (36, 28), (52, 12), (46, 34), (34, 48)], c, .45)
        elif kind == "statue":
            F([(22, 56), (24, 30), (18, 20), (32, 8), (46, 20), (40, 30), (42, 56)], c, .3)
        else:
            F([(10, 50), (14, 30), (38, 12), (54, 14), (52, 24), (30, 40), (24, 56)], c, .3)
        F(rect(14, 52, 50, 58), shade(c, .7))
    elif kind == "glass":
        F(rect(16, 8, 48, 58), "#cfe4ef", .15)
        F([(24, 52), (34, 22), (40, 14), (38, 26), (28, 52)], c, .3)
    elif kind == "fang":
        F([(22, 6), (42, 6), (40, 20), (32, 58), (24, 20)], "#f2e6c8", .35)
        F(rect(20, 6, 44, 14), "#e7b53e", .3)
    elif kind == "medal":
        F([(20, 4), (30, 4), (34, 22), (24, 22)], "#2e86de")
        F([(34, 4), (44, 4), (40, 22), (30, 22)], "#c0392b")
        F(circle(32, 40, 16, n=8), c, .45)
    elif kind in ("chest", "reliquary"):
        F([(8, 28), (32, 18), (56, 28)], shade(c, 1.1), .2)
        F(rect(8, 28, 56, 56), c, .25)
        F(rect(28, 30, 36, 40), "#e7b53e")
    elif kind == "amber":
        F([(32, 6), (52, 26), (46, 54), (18, 54), (12, 26)], c, .45)
        F([(28, 30), (36, 30), (34, 38)], "#3a2b24", .05)
    elif kind == "scroll":
        F(rect(14, 14, 50, 50), c, .15)
        F(rect(10, 10, 54, 16), shade(c, .8))
        F(rect(10, 48, 54, 54), shade(c, .8))
    elif kind == "flask":
        F(rect(27, 6, 37, 18), "#8a6a4a")
        F(circle(32, 38, 18, n=9), "#cfe4ef", .2)
        F([(16, 40), (48, 40), (44, 52), (20, 52)], c, .3)
    elif kind == "mask":
        F([(12, 14), (52, 14), (50, 38), (32, 58), (14, 38)], c, .35)
        F([(18, 26), (28, 24), (28, 30), (18, 30)], "#141823", .05)
        F([(36, 24), (46, 26), (46, 30), (36, 30)], "#141823", .05)
    elif kind == "heart":
        F([(32, 56), (8, 30), (12, 14), (24, 10), (32, 20), (40, 10), (52, 14), (56, 30)], c, .5)
    elif kind == "moon":
        F(circle(32, 32, 24, n=12), c, .35)
        F(circle(40, 26, 18, n=12), "#141823", .05)
        F([(14, 20), (30, 44), (24, 46)], "#141823", .05)
    elif kind == "wing":
        F([(8, 54), (16, 22), (34, 6), (56, 8), (46, 24), (52, 36), (30, 44)], c, .45)
    else:                                                               # skorupka jaja
        F([(12, 40), (16, 20), (32, 8), (48, 20), (52, 40), (44, 34), (38, 44), (30, 36), (22, 46)], c, .45)


def _special(d, out):
    sid = d["id"]
    if sid == "special_ESSENCE":
        facet(rect(27, 4, 37, 14), "#8a6a4a", out)
        facet([(24, 14), (40, 14), (48, 34), (42, 58), (22, 58), (16, 34)], "#d9c7ff", out, .2)
        facet(circle(32, 42, 12, n=8), "#a65cff", out, .5)
    elif sid == "special_SCROLL":
        facet(rect(12, 14, 52, 50), "#e8dcc0", out, .15)
        facet(rect(8, 8, 56, 16), "#b89a6a", out)
        facet(rect(8, 48, 56, 56), "#b89a6a", out)
        facet(circle(32, 32, 7, n=6), "#a65cff", out, .4)
    else:
        egg = [(32 + 18 * math.sin(2 * math.pi * i / 12) * (1 - .12 * math.cos(2 * math.pi * i / 12)),
                34 - 24 * math.cos(2 * math.pi * i / 12)) for i in range(12)]
        facet(egg, "#f3ead7", out, .35)
        rng = random.Random(7)
        for _ in range(5):
            x, y = rng.uniform(22, 42), rng.uniform(22, 50)
            facet(circle(x, y, 2.6, n=5), "#c9a27e", out, .1)


_ICON_CACHE = {}


def icon(def_id):
    """Geometria ikony definicji (pole 64 x 64). Wynik zapamiętany."""
    if def_id in _ICON_CACHE:
        return _ICON_CACHE[def_id]
    d = I.DEFS[def_id]
    out = []
    cat = d["category"]
    if cat == "weapon":
        _weapon(d["cls"], d["palette"], out)
    elif cat == "armor":
        _armor(d["slot"], d["arch"], d["palette"], out)
    elif cat == "offhand":
        _offhand(def_id.split("_")[1], d["palette"], out)
    elif cat == "jewelry":
        _jewel(def_id.split("_")[1], d["slot"], d["palette"], out)
    elif cat == "material":
        _material(d, out)
    elif cat == "treasure":
        _treasure(d, out)
    else:
        _special(d, out)
    _ICON_CACHE[def_id] = out
    return out


# ------------------------------------------------------------------------------------------------
#  POSTAĆ (rozdz. 2.2 element 12, 20.3-20.5): warstwy w polu 160 x 240
# ------------------------------------------------------------------------------------------------
_OUTFIT_COLORS = [("#c9b48e", "#7a5a3a"), ("#5a6b4a", "#3a2f25"), ("#8a3b2e", "#3a3a40"), ("#4f6b3a", "#5a4632"),
                  ("#3e5a8a", "#2b2b38"), ("#6b4f3a", "#2f2f2f"), ("#4a4f58", "#2a2e35"), ("#9a8f7a", "#5a4b3a")]


def _hair(style, col, out):
    if style == 9:                                               # łysy
        return
    F = lambda p, s=.3: facet(p, col, out, s)   # noqa: E731
    top = [(62, 30), (66, 18), (80, 12), (94, 18), (98, 30), (92, 24), (80, 21), (68, 24)]
    if style in (0, 2, 3, 10, 11, 4, 5, 6, 7):
        F(top)
    if style == 1:                                               # jeżyk
        F([(62, 28), (64, 18), (70, 20), (72, 12), (78, 18), (82, 10), (86, 18), (92, 12), (94, 20), (98, 28), (80, 22)])
    elif style == 2:                                             # grzywka
        F([(64, 28), (70, 20), (88, 20), (96, 28), (90, 34), (80, 28), (70, 34)])
    elif style == 3:                                             # na bok
        F([(62, 30), (70, 20), (96, 24), (98, 36), (88, 28), (72, 28)])
    elif style == 4:                                             # kucyk
        F([(94, 26), (104, 34), (102, 56), (96, 44)])
    elif style == 5:                                             # długie
        F([(62, 28), (58, 62), (66, 66), (66, 34)])
        F([(98, 28), (102, 62), (94, 66), (94, 34)])
    elif style == 6:                                             # warkocz
        F([(96, 30), (100, 44), (98, 70), (94, 72), (94, 44)])
        for i in range(4):
            F(circle(97, 48 + 6 * i, 3, n=5), .2)
    elif style == 7:                                             # kok
        F(circle(80, 10, 7, n=7))
    elif style == 8:                                             # irokez
        F([(76, 6), (84, 6), (86, 28), (74, 28)])
    elif style == 10:                                            # loki
        for x, y in ((64, 24), (70, 15), (80, 12), (90, 15), (96, 24), (62, 34), (98, 34)):
            F(circle(x, y, 6, n=6), .25)
    elif style == 11:                                            # kitka wojownika
        F([(76, 10), (84, 10), (88, 2), (72, 2)])


def _weapon_on_hand(d, out, hx, hy, mirror=False):
    """Broń trzymana w dłoni (prawie pionowo): rękojeść (ok. 32, 50 w polu ikony) w punkcie dłoni."""
    k = 1.55 if d.get("hands") == 2 else 1.35
    sg = -1 if mirror else 1

    def T(p):
        return [(hx + sg * (x - 32) * k, hy + (y - 50) * k) for x, y in p]
    _weapon(d["cls"], d["palette"], out, T, tilt=-0.12 if d["cls"].startswith(("luk", "kusza")) else -0.05)


def character(cos, equipped):
    """Warstwy postaci: [{"g": grupa, "p": [...], "c": kolor}]. Grupy: body (oddychanie), main, off (lekkie
    kołysanie). cos - wygląd (indeksy z balansu), equipped - {slot: definicja przedmiotu}."""
    layers = {"body": [], "main": [], "off": []}
    skin = B.SKIN_TONES[int(cos.get("skin", 2)) % len(B.SKIN_TONES)]
    hair = B.HAIR_COLORS[int(cos.get("hairColor", 2)) % len(B.HAIR_COLORS)]
    o1, o2 = _OUTFIT_COLORS[int(cos.get("outfit", 0)) % len(_OUTFIT_COLORS)]
    acc = B.ACCENTS[int(cos.get("accent", 0)) % len(B.ACCENTS)]
    out = layers["body"]
    F = lambda p, c, s=.24: facet(p, c, out, s)   # noqa: E731
    # 1. sylwetka bazowa
    F([(72, 50), (88, 50), (88, 60), (72, 60)], shade(skin, .9))                 # szyja
    F([(46, 64), (56, 60), (60, 70), (52, 112), (44, 114), (42, 108)], skin)      # ramię prawe
    F([(114, 64), (104, 60), (100, 70), (108, 112), (116, 114), (118, 108)], skin)
    F(circle(46, 118, 6, n=6), skin)                                             # dłonie
    F(circle(114, 118, 6, n=6), skin)
    F([(64, 118), (79, 118), (78, 200), (66, 200)], skin)                        # nogi
    F([(81, 118), (96, 118), (94, 200), (82, 200)], skin)
    F([(62, 30), (64, 16), (80, 10), (96, 16), (98, 30), (94, 46), (80, 54), (66, 46)], skin, .3)   # głowa
    F(rect(70, 30, 75, 33), "#1d1a19", .02)                                      # oczy
    F(rect(85, 30, 90, 33), "#1d1a19", .02)
    # 2. domyślne ubranie
    F([(56, 58), (104, 58), (100, 112), (60, 112)], o1, .26)                     # tunika
    F([(56, 58), (48, 70), (54, 78), (60, 70)], o1)                              # rękawy
    F([(104, 58), (112, 70), (106, 78), (100, 70)], o1)
    F(rect(60, 104, 100, 110), acc)                                              # pas
    F([(62, 110), (98, 110), (96, 196), (82, 196), (80, 124), (78, 196), (64, 196)], o2, .22)   # spodnie
    F([(62, 196), (79, 196), (80, 210), (60, 210)], "#3a2b22")                   # buty domyślne
    F([(81, 196), (98, 196), (100, 210), (80, 210)], "#3a2b22")
    # 3-7. zbroja (nogawice, buty, napierśnik, rękawice, hełm) - kształt archetypu, kolory zestawu
    def piece(slot, box):
        d = equipped.get(slot)
        if not d:
            return False
        x1, y1, x2, y2 = box
        sx, sy = (x2 - x1) / 64.0, (y2 - y1) / 64.0
        _armor(slot, d["arch"], d["palette"], out, lambda p: [(x1 + x * sx, y1 + y * sy) for x, y in p])
        return True
    piece("legs", (60, 104, 100, 200))
    piece("boots", (56, 172, 104, 214))
    piece("chest", (48, 50, 112, 122))
    if equipped.get("gloves"):
        piece("gloves", (34, 98, 58, 128))
        d = equipped["gloves"]
        _armor("gloves", d["arch"], d["palette"], out, lambda p: [(126 - (x * 24 / 64.0), 98 + y * 30 / 64.0) for x, y in p])
    if not piece("helm", (56, 0, 104, 56)):
        _hair(int(cos.get("hair", 0)) % len(B.HAIR_STYLES), hair, out)
    # 10. naszyjnik
    if equipped.get("neck"):
        d = equipped["neck"]
        facet([(74, 58), (86, 58), (84, 64), (76, 64)], d["palette"][0], out, .1)
        facet(circle(80, 70, 4, n=6), d["palette"][1], out, .4)
    # 8. broń główna, 9. lewa ręka
    mw = equipped.get("mainHand")
    if mw and mw["category"] == "weapon":
        _weapon_on_hand(mw, layers["main"], 46, 118)
    ow = equipped.get("offHand")
    if ow:
        lo = layers["off"]
        if ow["category"] == "weapon":
            _weapon_on_hand(ow, lo, 114, 118, mirror=True)
        elif ow["cls"] == "shield":
            _offhand(ow["id"].split("_")[1], ow["palette"], lo, lambda p: [(98 + x * .62, 88 + y * .62) for x, y in p])
        else:
            _offhand(ow["id"].split("_")[1], ow["palette"], lo, lambda p: [(104 + x * .42, 84 + y * .42) for x, y in p])
    return [dict(g=g, p=p, c=c) for g, items in layers.items() for p, c in items]
