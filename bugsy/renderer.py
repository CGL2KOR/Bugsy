"""Everything Bugsy draws, with QPainter: anti-aliased, gradients, soft shadows.

Bugs are drawn in a 96 x 96 base box (feet at FEET_Y) and scaled by the painter,
so every size setting stays crisp.
"""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QRadialGradient)

from . import skins

BASE_W, BASE_H = 96, 96
FEET_Y = 84            # where the feet touch the ground, in base units
FOOD_W, FOOD_H = 34, 34


def _c(color, alpha=None):
    c = QColor(color)
    if alpha is not None:
        c.setAlpha(int(alpha))
    return c


def _pen(color, width, alpha=None):
    pen = QPen(_c(color, alpha), width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen


def shadow(p, cx, y, rx, ry, strength=80):
    g = QRadialGradient(QPointF(cx, y), rx)
    g.setColorAt(0.0, QColor(0, 0, 0, strength))
    g.setColorAt(0.55, QColor(0, 0, 0, int(strength * 0.45)))
    g.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.save()
    p.translate(cx, y)
    p.scale(1.0, ry / rx)
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.translate(-cx, -y)
    p.drawEllipse(QPointF(cx, y), rx, rx)
    p.restore()


def heart_path(cx, cy, size):
    s = size / 2.0
    path = QPainterPath(QPointF(cx, cy + s * 0.9))
    path.cubicTo(cx - s * 1.6, cy - s * 0.1, cx - s * 0.7, cy - s * 1.25, cx, cy - s * 0.45)
    path.cubicTo(cx + s * 0.7, cy - s * 1.25, cx + s * 1.6, cy - s * 0.1, cx, cy + s * 0.9)
    return path


def draw_hearts(p, hearts, origin_x, origin_y, scale):
    """hearts: [x, y, life] in base units (feet at FEET_Y); life counts down from 40."""
    for hx, hy, life in hearts:
        x = origin_x + (hx - BASE_W / 2) * scale
        y = origin_y + (hy - FEET_Y) * scale
        a = max(0.0, min(1.0, life / 25.0))
        g = QLinearGradient(x, y - 7 * scale, x, y + 7 * scale)
        g.setColorAt(0, _c("#ff7a93", 255 * a))
        g.setColorAt(1, _c("#e8364f", 255 * a))
        p.setPen(QPen(_c("#ffffff", 210 * a), 1.2 * scale))
        p.setBrush(g)
        p.drawPath(heart_path(x, y, 13 * scale))


def draw_zz(p, t, x, y, d, scale):
    f = QFont("Segoe UI")
    f.setBold(True)
    for k in range(3):
        ph = ((t * 0.6 + k * 14) % 42) / 42.0
        f.setPixelSize(max(6, int((8 + k * 3) * scale)))
        p.setFont(f)
        p.setPen(_c("#7c8cff", 255 * (1 - ph)))
        p.drawText(QPointF(x + d * (6 + ph * 16) * scale, y - ph * 30 * scale), "z")


# ---------------------------------------------------------------------------
# Bugs
# ---------------------------------------------------------------------------
def draw_bug(p, v, scale):
    """v: d, t, phase, state, mode, blink, squash, look, skin, hearts, mood."""
    s = skins.get(v["skin"])
    p.setRenderHint(QPainter.Antialiasing)
    state, mode, t, d = v["state"], v["mode"], v["t"], v["d"]
    walking = state == "ground" and mode in ("walk", "chase", "seek")
    sleeping = state == "ground" and mode == "sleep"
    eating = state == "ground" and mode == "eat"
    flying = state in ("air", "drag")
    cx = BASE_W / 2

    p.save()
    p.scale(scale, scale)
    if state == "ground" and v.get("shadow", True):
        shadow(p, cx, FEET_Y + 1, 30, 5.5, 45)

    bob = 0.0
    if walking:
        bob = math.sin(v["phase"] * 2) * 1.3
    elif state == "ground" and mode == "meet":
        bob = -abs(math.sin(t * 0.25)) * 5
    elif eating:
        bob = math.sin(t * 0.6) * 1.4
    elif sleeping:
        bob = math.sin(t * 0.05) * 0.8
    sq = v["squash"] * 0.025 - (0.06 if flying else 0)

    p.save()
    p.translate(cx, FEET_Y)
    p.scale(1 + sq, 1 - sq)
    p.translate(-cx, -FEET_Y + bob)
    if d < 0:
        p.translate(BASE_W, 0)
        p.scale(-1, 1)
    by = FEET_Y - 22            # shell centre
    ink, ink2 = QColor(skins.INK), QColor("#4a3833")

    # legs: far side first (lighter), then near side
    for far in (True, False):
        p.setPen(_pen("#6a544e" if far else skins.INK, 2.6 if far else 3.2))
        p.setBrush(Qt.NoBrush)
        for i, o in enumerate((-15, -3, 9)):
            off = 3 if far else 0
            hx, hy = cx + o + off, by + 9
            if state == "drag":
                w = math.sin(t * 0.9 + i * 2 + far) * 6
                fx, fy = cx + o + w, by + 19
            elif flying:
                fx, fy = cx + o + (i - 1) * 8, by + 16
            elif walking:
                ph = v["phase"] + i * 2.1 + (math.pi if far else 0)
                fx = cx + o + off + math.sin(ph) * 5
                fy = FEET_Y - max(0.0, math.cos(ph)) * 3.5
            else:
                fx, fy = cx + o + off + (i - 1) * 2, FEET_Y
            path = QPainterPath(QPointF(hx, hy))
            path.quadTo(QPointF((hx + fx) / 2 + (i - 1) * 2, min(hy, fy) - 3), QPointF(fx, fy))
            p.drawPath(path)

    # head
    head_dip = 3 if eating and (t // 6) % 2 == 0 else 0
    hc = QPointF(cx + 21, by + 2 + head_dip)
    g = QRadialGradient(QPointF(hc.x() - 4, hc.y() - 5), 15)
    g.setColorAt(0, ink2)
    g.setColorAt(1, ink)
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawEllipse(hc, 12.5, 12)

    # antennae
    wig = math.sin(t * 0.15) * 2
    for base, tip, lift in ((15, 22, 0), (22, 31, 2)):
        a = QPointF(cx + base, by - 8 + head_dip)
        b = QPointF(cx + tip + wig, by - 22 - lift + head_dip)
        path = QPainterPath(a)
        path.quadTo(QPointF(a.x() - 1, b.y() + 4), b)
        p.setPen(_pen(skins.INK, 1.8))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(ink)
        p.drawEllipse(b, 2.4, 2.4)

    # shell with clipped pattern, gloss and rim
    shell = QPainterPath()
    shell.addEllipse(QPointF(cx - 4, by), 26, 17.5)
    g = QRadialGradient(QPointF(cx - 14, by - 10), 40)
    g.setColorAt(0.0, QColor(s["shine"]))
    g.setColorAt(0.35, QColor(s["shell"]))
    g.setColorAt(1.0, QColor(s["edge"]))
    p.setPen(QPen(QColor(s["edge"]).darker(115), 1.3))
    p.setBrush(g)
    p.drawPath(shell)
    p.save()
    p.setClipPath(shell)
    p.setPen(Qt.NoPen)
    mark = QColor(s["mark"])
    if s["pattern"] == "spots":
        p.setBrush(mark)
        for o, oy, r in ((-17, -2, 4.2), (-5, -9, 3.6), (-9, 6, 3.8), (7, 0, 3.4), (-23, 8, 3)):
            p.drawEllipse(QPointF(cx + o, by + oy), r, r)
        p.setPen(_pen(s["edge"], 1.2, 180))
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(cx - 36, by - 22, 52, 44), 20 * 16, 70 * 16)
    elif s["pattern"] == "stripes":
        p.setBrush(mark)
        for o in (-19, -8, 3):
            p.drawRoundedRect(QRectF(cx + o, by - 20, 5.5, 40), 2.5, 2.5)
    elif s["pattern"] == "stars":
        for o, oy, r in ((-18, -4, 1.8), (-7, -10, 1.4), (-11, 5, 1.6), (4, -3, 2.0),
                         (-1, 8, 1.3), (-24, 4, 1.2)):
            tw = r + 0.7 * math.sin(t * 0.2 + o)
            gl = QRadialGradient(QPointF(cx + o, by + oy), tw * 3)
            gl.setColorAt(0, _c(s["mark"], 255))
            gl.setColorAt(0.35, _c(s["mark"], 160))
            gl.setColorAt(1, _c(s["mark"], 0))
            p.setBrush(gl)
            p.drawEllipse(QPointF(cx + o, by + oy), tw * 3, tw * 3)
    else:
        p.setPen(_pen(s["shine"], 1.0, 90))
        p.setBrush(Qt.NoBrush)
        for k in range(3):
            p.drawArc(QRectF(cx - 30 + k * 4, by - 16 + k * 3, 50, 30), 30 * 16, 120 * 16)
    p.restore()
    gl = QLinearGradient(cx - 18, by - 16, cx - 6, by - 4)
    gl.setColorAt(0, QColor(255, 255, 255, 170))
    gl.setColorAt(1, QColor(255, 255, 255, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(gl)
    p.drawEllipse(QPointF(cx - 13, by - 10), 10, 4.5)

    # face
    fy = by + head_dip
    blush = QRadialGradient(QPointF(cx + 25, fy + 6), 4.5)
    blush.setColorAt(0, _c(skins.CHEEK, 200))
    blush.setColorAt(1, _c(skins.CHEEK, 0))
    p.setBrush(blush)
    p.drawEllipse(QPointF(cx + 25, fy + 6), 4.5, 4.5)

    sad = v.get("mood") in ("sad", "hungry")
    eyes = ((cx + 19, 4.3), (cx + 27, 4.8))
    if sleeping or v["blink"] or eating:
        p.setPen(_pen("#fff3ea", 1.6))
        p.setBrush(Qt.NoBrush)
        for ex, r in eyes:
            if eating:
                p.drawArc(QRectF(ex - 3.5, fy - 4, 7, 6), 20 * 16, 140 * 16)
            else:
                p.drawArc(QRectF(ex - 3.5, fy - 5, 7, 6), 200 * 16, 140 * 16)
    else:
        lx, ly = v["look"]
        if d < 0:
            lx = -lx
        if flying:
            lx, ly = 0.0, -1.5
        for ex, r in eyes:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("white"))
            p.drawEllipse(QPointF(ex, fy - 2), r, r * 1.08)
            px, py = ex + lx, fy - 2 + ly
            p.setBrush(QColor("#1b1210"))
            p.drawEllipse(QPointF(px, py), 2.3, 2.5)
            p.setBrush(QColor(255, 255, 255, 230))
            p.drawEllipse(QPointF(px - 0.8, py - 1.0), 0.8, 0.8)
        if sad:
            p.setPen(_pen("#fff3ea", 1.1))
            for ex, inner in ((cx + 19, 1), (cx + 27, -1)):
                p.drawLine(QPointF(ex - 3 * inner, fy - 8), QPointF(ex + 3 * inner, fy - 10))

    mx = cx + 28
    p.setPen(_pen("#ffd2c9", 1.4))
    p.setBrush(Qt.NoBrush)
    if flying or eating:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ffd2c9"))
        h = 2.2 if flying else (2.0 if (t // 6) % 2 else 1.0)
        p.drawEllipse(QPointF(mx, fy + 5.5), 2.2, h)
    elif sad:
        p.drawArc(QRectF(mx - 3, fy + 5, 6, 5), 20 * 16, 140 * 16)
    else:
        p.drawArc(QRectF(mx - 3, fy + 1, 6, 5), 200 * 16, 140 * 16)
    p.restore()

    if sleeping:
        draw_zz(p, t, cx + 14 * d, by - 18, d, 1.0)
    p.restore()
    draw_hearts(p, v["hearts"], cx * scale, FEET_Y * scale, scale)


# ---------------------------------------------------------------------------
# Picture and 3D avatars
# ---------------------------------------------------------------------------
def draw_avatar(p, v, sprite):
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    t, sc = v["t"], sprite.scale
    state, mode = v["state"], v["mode"]
    walking = state == "ground" and mode in ("walk", "chase", "seek")
    sleeping = state == "ground" and mode == "sleep"
    fx, fy = sprite.W / 2, sprite.H - sprite.foot

    bob, sq, tilt, wiggle = 0.0, 0.0, 0.0, 0.0
    if walking:
        hop = abs(math.sin(v["phase"]))
        bob = -hop * 7 * sc
        sq = 0.05 if hop < 0.15 else -0.02 * hop
        tilt = math.sin(v["phase"]) * 3
    elif state == "ground" and mode == "meet":
        bob = -abs(math.sin(t * 0.25)) * 9 * sc
    elif state == "ground" and mode == "eat":
        sq = 0.04 if (t // 6) % 2 else 0.0
    elif sleeping:
        sq = 0.02 * math.sin(t * 0.05)
        tilt = 5
    sq += v["squash"] * 0.02
    if state == "air":
        sq, tilt = -0.08, v["d"] * 8
    elif state == "drag":
        sq, wiggle, tilt = -0.05, math.sin(t * 0.9) * 3 * sc, math.sin(t * 0.5) * 8

    if state == "ground" and v.get("shadow", True):
        w = sprite.iw * 0.42 * (1 + bob / (60 * sc))
        shadow(p, fx, fy + 1, max(8.0, w), max(3.0, 5 * sc), 45)

    pix = sprite.pixmap(yaw=v.get("yaw", 0.0), dim=sleeping, flip=v["d"] < 0)
    p.save()
    p.translate(fx + wiggle, fy + bob)
    p.rotate(tilt)
    p.scale(1 + sq, 1 - sq)
    p.drawPixmap(QRectF(-sprite.iw / 2, -sprite.ih, sprite.iw, sprite.ih), pix,
                 QRectF(0, 0, pix.width(), pix.height()))
    p.restore()

    top = fy - sprite.ih
    if sleeping:
        draw_zz(p, t, fx + v["d"] * sprite.iw * 0.25, top + 16 * sc, v["d"], sc * 1.2)
    draw_hearts(p, v["hearts"], fx, top + 40 * sc, sc * 1.25)


# ---------------------------------------------------------------------------
# Food and icons
# ---------------------------------------------------------------------------
def draw_food(p, kind, scale, on_ground):
    p.setRenderHint(QPainter.Antialiasing)
    p.save()
    p.scale(scale, scale)
    cx, cy = FOOD_W / 2, FOOD_H - 13
    if on_ground:
        shadow(p, cx, FOOD_H - 3, 11, 2.5, 70)
    p.setPen(Qt.NoPen)
    if kind == "apple":
        g = QRadialGradient(QPointF(cx - 3, cy - 4), 13)
        g.setColorAt(0, QColor("#ff8a7a"))
        g.setColorAt(0.5, QColor("#e23b3b"))
        g.setColorAt(1, QColor("#8f1d1d"))
        p.setBrush(g)
        path = QPainterPath()
        path.addEllipse(QPointF(cx - 3, cy), 7, 8.5)
        path.addEllipse(QPointF(cx + 3, cy), 7, 8.5)
        p.drawPath(path.simplified())
        p.setPen(_pen("#5a3a1a", 1.8))
        p.drawLine(QPointF(cx, cy - 7), QPointF(cx + 1, cy - 12))
        p.setPen(Qt.NoPen)
        lg = QLinearGradient(cx + 1, cy - 14, cx + 9, cy - 10)
        lg.setColorAt(0, QColor("#7bd46b"))
        lg.setColorAt(1, QColor("#2e8b3e"))
        p.setBrush(lg)
        p.drawEllipse(QPointF(cx + 5, cy - 12), 4.5, 2.4)
        p.setBrush(QColor(255, 255, 255, 150))
        p.drawEllipse(QPointF(cx - 5, cy - 4), 2.2, 3.2)
    elif kind == "berry":
        for ox, oy in ((-4, 2), (4, 2), (0, -4), (0, 6), (-6, -3), (6, -3)):
            g = QRadialGradient(QPointF(cx + ox - 1.5, cy + oy - 1.5), 6)
            g.setColorAt(0, QColor("#a98bff"))
            g.setColorAt(1, QColor("#3a1f80"))
            p.setBrush(g)
            p.drawEllipse(QPointF(cx + ox, cy + oy), 4.6, 4.6)
            p.setBrush(QColor(255, 255, 255, 140))
            p.drawEllipse(QPointF(cx + ox - 1.5, cy + oy - 1.6), 1.1, 1.1)
    else:
        path = QPainterPath(QPointF(cx - 12, cy + 5))
        path.cubicTo(QPointF(cx - 8, cy - 12), QPointF(cx + 8, cy - 12), QPointF(cx + 12, cy - 5))
        path.cubicTo(QPointF(cx + 6, cy + 8), QPointF(cx - 6, cy + 9), QPointF(cx - 12, cy + 5))
        lg = QLinearGradient(cx - 12, cy, cx + 12, cy)
        lg.setColorAt(0, QColor("#8fe07a"))
        lg.setColorAt(1, QColor("#2e8b3e"))
        p.setBrush(lg)
        p.drawPath(path)
        p.setPen(_pen("#1e6428", 1.1, 200))
        p.drawLine(QPointF(cx - 10, cy + 4), QPointF(cx + 10, cy - 4))
    p.restore()


def bug_icon(size=64, skin="ladybug"):
    """A QPixmap of a smiling bug, for the tray and window icons."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    v = {"d": 1, "t": 0, "phase": 0, "state": "air", "mode": "idle", "blink": 0, "squash": 0,
         "look": (0.6, 0.2), "skin": skin, "hearts": [], "mood": "happy"}
    sc = size / 70.0
    p.translate(-14 * sc, -26 * sc)
    draw_bug(p, v, sc)
    p.end()
    return pm


# ---------------------------------------------------------------------------
# Bug as a sprite-like object, so pets treat every look the same way
# ---------------------------------------------------------------------------
class BugSprite:
    turns = False

    def __init__(self, skin, scale):
        self.skin, self.scale = skin, scale
        self.W, self.H = int(BASE_W * scale), int(BASE_H * scale)
        self.foot = int((BASE_H - FEET_Y) * scale)
        self.iw, self.ih = int(56 * scale), int(48 * scale)


# ---------------------------------------------------------------------------
# Emotion signs, drawn upright next to the head
# ---------------------------------------------------------------------------
def _star(cx, cy, r):
    path = QPainterPath()
    for i in range(10):
        a = math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.45
        pt = QPointF(cx + rr * math.cos(a), cy - rr * math.sin(a))
        path.moveTo(pt) if i == 0 else path.lineTo(pt)
    path.closeSubpath()
    return path


def _sign_text(p, x, y, text, color, size, outline="#ffffff"):
    f = QFont("Segoe UI")
    f.setBold(True)
    f.setPixelSize(max(8, int(size)))
    path = QPainterPath()
    path.addText(QPointF(x, y), f, text)
    p.setPen(_pen(outline, max(2.0, size / 7)))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawPath(path)


def draw_emotion(p, name, x, y, t, s, strength=1.0):
    """Sign for an emotion, centred above (x, y) = top of the head. s = scale."""
    if not name:
        return
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setOpacity(max(0.0, min(1.0, strength)))
    bob = math.sin(t * 0.15) * 2 * s
    if name in ("surprised", "excited"):
        _sign_text(p, x - 5 * s, y - 6 * s + bob, "!", "#ffb703", 26 * s)
        if name == "excited":
            for k, (dx, dy) in enumerate(((-18, -10), (16, -16), (12, 4))):
                tw = 3 + 1.5 * math.sin(t * 0.3 + k)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#ffd166"))
                p.drawPath(_star(x + dx * s, y + dy * s, tw * s))
    elif name == "curious":
        _sign_text(p, x - 7 * s, y - 4 * s + bob, "?", "#4dabf7", 24 * s)
    elif name in ("happy", "love"):
        for k in range(2):
            ph = ((t * 0.02 + k * 0.5) % 1.0)
            xx = x + (-12 + k * 20) * s + math.sin(ph * 6) * 3 * s
            yy = y - ph * 24 * s
            if name == "love":
                g = QLinearGradient(xx, yy - 7 * s, xx, yy + 7 * s)
                g.setColorAt(0, _c("#ff7a93", 255 * (1 - ph)))
                g.setColorAt(1, _c("#e8364f", 255 * (1 - ph)))
                p.setPen(QPen(_c("#ffffff", 200 * (1 - ph)), 1.2 * s))
                p.setBrush(g)
                p.drawPath(heart_path(xx, yy, 14 * s))
            else:
                p.setOpacity(strength * (1 - ph))
                _sign_text(p, xx, yy, "\u266a", "#9b5de5", 18 * s)
                p.setOpacity(strength)
    elif name == "proud":
        for k, (dx, dy) in enumerate(((-20, -6), (0, -18), (20, -6))):
            tw = 4 + 2 * math.sin(t * 0.25 + k * 2)
            g = QRadialGradient(QPointF(x + dx * s, y + dy * s), tw * 2 * s)
            g.setColorAt(0, QColor(255, 236, 150, 255))
            g.setColorAt(1, QColor(255, 200, 60, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(g)
            p.drawEllipse(QPointF(x + dx * s, y + dy * s), tw * 2 * s, tw * 2 * s)
            p.setBrush(QColor("#ffcf3f"))
            p.drawPath(_star(x + dx * s, y + dy * s, tw * s))
    elif name == "scared":
        for k, dx in enumerate((-16, 18)):
            yy = y + 4 * s + ((t * 0.6 + k * 9) % 14) * s
            path = QPainterPath(QPointF(x + dx * s, yy - 6 * s))
            path.cubicTo(QPointF(x + dx * s + 5 * s, yy), QPointF(x + dx * s + 4 * s, yy + 5 * s),
                         QPointF(x + dx * s, yy + 5 * s))
            path.cubicTo(QPointF(x + dx * s - 4 * s, yy + 5 * s), QPointF(x + dx * s - 5 * s, yy),
                         QPointF(x + dx * s, yy - 6 * s))
            p.setPen(QPen(QColor("#ffffff"), 1.2 * s))
            p.setBrush(QColor("#74c0fc"))
            p.drawPath(path)
    elif name == "dizzy":
        for k in range(3):
            a = t * 0.12 + k * 2 * math.pi / 3
            sx, sy = x + math.cos(a) * 20 * s, y - 2 * s + math.sin(a) * 6 * s
            p.setPen(QPen(QColor("#ffffff"), 1.0 * s))
            p.setBrush(QColor("#ffd43b"))
            p.drawPath(_star(sx, sy, 5 * s))
    elif name == "angry":
        cx, cy = x + 14 * s, y - 2 * s + bob
        pen = _pen("#e03131", 2.6 * s)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            path = QPainterPath(QPointF(cx + dx * 2 * s, cy + dy * 7 * s))
            path.quadTo(QPointF(cx + dx * 2 * s, cy + dy * 2 * s), QPointF(cx + dx * 7 * s, cy + dy * 2 * s))
            p.drawPath(path)
    elif name == "sad":
        cx, cy = x, y - 12 * s + bob
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(150, 160, 180, 230))
        for dx, r in ((-8, 6), (0, 8), (9, 6)):
            p.drawEllipse(QPointF(cx + dx * s, cy), r * s, r * 0.8 * s)
        for k in range(3):
            yy = cy + 6 * s + ((t * 0.5 + k * 5) % 12) * s
            p.setPen(_pen("#4dabf7", 1.6 * s))
            p.drawLine(QPointF(cx + (k * 7 - 7) * s, yy), QPointF(cx + (k * 7 - 8) * s, yy + 3 * s))
    elif name in ("bored", "sleepy"):
        if name == "sleepy":
            draw_zz(p, t, x, y + 6 * s, 1, s * 1.1)
        else:
            for k in range(3):
                on = (t // 10) % 4 > k
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(120, 120, 130, 220 if on else 60))
                p.drawEllipse(QPointF(x + (k - 1) * 9 * s, y - 4 * s), 3 * s, 3 * s)
    elif name == "hungry":
        cx, cy = x + 6 * s, y - 14 * s + bob
        p.setPen(QPen(QColor(0, 0, 0, 40), 1))
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QPointF(cx, cy), 13 * s, 11 * s)
        p.drawEllipse(QPointF(cx - 10 * s, cy + 13 * s), 3 * s, 3 * s)
        g = QRadialGradient(QPointF(cx - 2 * s, cy - 2 * s), 8 * s)
        g.setColorAt(0, QColor("#ff8a7a"))
        g.setColorAt(1, QColor("#c92a2a"))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawEllipse(QPointF(cx, cy + 1 * s), 6 * s, 6.5 * s)
        p.setBrush(QColor("#2f9e44"))
        p.drawEllipse(QPointF(cx + 3 * s, cy - 6 * s), 3 * s, 1.6 * s)
    p.restore()


# ---- character props ------------------------------------------------------------------
def draw_hat(p, kind, x, y, s):
    """A small hat sitting on the head tip at (x, y)."""
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QBrush, QColor, QPainterPath, QPen, QPolygonF
    p.save()
    p.setRenderHint(p.RenderHint.Antialiasing)
    w, h = 26 * s, 30 * s
    if kind == "party":
        tri = QPolygonF([QPointF(x - w / 2, y + 2 * s), QPointF(x + w / 2, y + 2 * s), QPointF(x, y - h)])
        p.setPen(QPen(QColor("#5b2a86"), 1.2 * s))
        p.setBrush(QColor("#9b5de5"))
        p.drawPolygon(tri)
        p.setPen(QPen(QColor("#ffd166"), 3 * s))
        for f in (0.3, 0.6):
            yy = y + 2 * s - (h + 2 * s) * f
            half = w / 2 * (1 - f)
            p.drawLine(QPointF(x - half + 2 * s, yy), QPointF(x + half - 2 * s, yy))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ef476f"))
        p.drawEllipse(QPointF(x, y - h), 4 * s, 4 * s)
    elif kind == "santa":
        path = QPainterPath(QPointF(x - w / 2, y + 2 * s))
        path.cubicTo(QPointF(x - w / 3, y - h * 0.9), QPointF(x + w * 0.2, y - h * 1.05), QPointF(x + w * 0.75, y - h * 0.35))
        path.lineTo(QPointF(x + w / 2, y + 2 * s))
        path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#d62828"))
        p.drawPath(path)
        p.setBrush(QColor("#fafafa"))
        p.drawRoundedRect(QRectF(x - w / 2 - 3 * s, y - 2 * s, w + 6 * s, 7 * s), 3.5 * s, 3.5 * s)
        p.drawEllipse(QPointF(x + w * 0.75, y - h * 0.35), 4.5 * s, 4.5 * s)
    p.restore()


def draw_mug(p, x, y, s, t):
    """A coffee mug with a little steam; (x, y) is the bottom centre."""
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QColor, QPainterPath, QPen
    p.save()
    w, h = 16 * s, 15 * s
    p.setPen(QPen(QColor("#6b4f3a"), 2.2 * s))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QRectF(x + w / 2 - 3 * s, y - h * 0.78, 9 * s, 8 * s))
    p.setPen(QPen(QColor("#6b4f3a"), 1.2 * s))
    p.setBrush(QColor("#f4ede4"))
    p.drawRoundedRect(QRectF(x - w / 2, y - h, w, h), 3 * s, 3 * s)
    p.setBrush(QColor("#7a4b2a"))
    p.drawRect(QRectF(x - w / 2 + 2 * s, y - h + 2 * s, w - 4 * s, 3 * s))
    p.setPen(QPen(QColor(180, 180, 180, 160), 1.4 * s))
    for i in (-1, 1):
        ph = t * 0.12 + i
        path = QPainterPath(QPointF(x + i * 3.5 * s, y - h - 2 * s))
        for k in range(1, 5):
            path.lineTo(QPointF(x + i * 3.5 * s + math.sin(ph + k) * 2.2 * s, y - h - 2 * s - k * 3.2 * s))
        p.drawPath(path)
    p.restore()


def draw_diya(p, x, y, s, t):
    """A small oil lamp with a flickering flame; (x, y) is the bottom centre."""
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QColor, QPainterPath, QRadialGradient
    p.save()
    p.setPen(Qt.NoPen)
    glow = QRadialGradient(QPointF(x, y - 14 * s), 16 * s)
    glow.setColorAt(0, QColor(255, 200, 80, 110))
    glow.setColorAt(1, QColor(255, 200, 80, 0))
    p.setBrush(glow)
    p.drawEllipse(QPointF(x, y - 14 * s), 16 * s, 16 * s)
    bowl = QPainterPath(QPointF(x - 11 * s, y - 7 * s))
    bowl.quadTo(QPointF(x, y + 4 * s), QPointF(x + 11 * s, y - 7 * s))
    bowl.lineTo(QPointF(x + 14 * s, y - 9 * s))
    bowl.lineTo(QPointF(x - 14 * s, y - 9 * s))
    bowl.closeSubpath()
    p.setBrush(QColor("#c8553d"))
    p.drawPath(bowl)
    f = 1 + 0.12 * math.sin(t * 0.7) + 0.06 * math.sin(t * 1.9)
    flame = QPainterPath(QPointF(x, y - 9 * s))
    flame.quadTo(QPointF(x - 4 * s, y - 13 * s * f), QPointF(x, y - 21 * s * f))
    flame.quadTo(QPointF(x + 4 * s, y - 13 * s * f), QPointF(x, y - 9 * s))
    p.setBrush(QColor("#ffb703"))
    p.drawPath(flame)
    p.setBrush(QColor("#fff3b0"))
    p.drawEllipse(QRectF(x - 1.5 * s, y - 15 * s * f, 3 * s, 5 * s))
    p.restore()


def draw_headphones(p, x, y, s):
    """Headphones over the head; (x, y) is roughly the middle of the head."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QPen
    p.save()
    r = 19 * s
    p.setPen(QPen(QColor("#2b2d42"), 4 * s, Qt.SolidLine, Qt.RoundCap))
    p.setBrush(Qt.NoBrush)
    p.drawArc(QRectF(x - r, y - r, 2 * r, 2 * r), 10 * 16, 160 * 16)
    p.setPen(Qt.NoPen)
    for side in (-1, 1):
        p.setBrush(QColor("#2b2d42"))
        p.drawRoundedRect(QRectF(x + side * r - 5 * s, y - 4 * s, 10 * s, 14 * s), 4 * s, 4 * s)
        p.setBrush(QColor("#ef476f"))
        p.drawRoundedRect(QRectF(x + side * r - 3 * s, y - 1 * s, 6 * s, 8 * s), 2 * s, 2 * s)
    p.restore()
