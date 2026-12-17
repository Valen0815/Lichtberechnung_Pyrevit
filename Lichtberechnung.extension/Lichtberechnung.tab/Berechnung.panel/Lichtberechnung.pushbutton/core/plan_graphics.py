# -*- coding: utf-8 -*-
"""
core/plan_graphics.py
Grundrissgrafiken der Nutzebene als SVG, wie in Lichtplanungsprogrammen üblich:

- "falsecolor": Falschfarben in gestuften Bändern, Isolinien mit Beschriftung, Soll-Isolinie
- "isolines":   nur Isolinien (farbig) auf weißem Grund
- "values":     Wertegrafik - Beleuchtungsstärke an jedem Rechenpunkt im Grundriss

Die Werte zwischen den Rechenpunkten werden bilinear interpoliert (nur zur Darstellung;
alle Kennwerte stammen aus den Rechenpunkten). Keine Revit-Abhängigkeiten,
Python 2.7 / IronPython kompatibel. Port: Report/PlanGraphics.cs (gleiche Ausgabe).
"""

import math

MODE_FALSECOLOR = "falsecolor"
MODE_ISOLINES = "isolines"
MODE_VALUES = "values"
MODES = (MODE_FALSECOLOR, MODE_ISOLINES, MODE_VALUES)

MODE_TITLES = {
    MODE_FALSECOLOR: u"Falschfarben mit Isolinien",
    MODE_ISOLINES: u"Isolinien",
    MODE_VALUES: u"Wertegrafik (Werte in lx)",
}

# Farbskala: dunkelblau (wenig) -> blau -> cyan -> grün -> gelb -> orange -> rot (viel)
COLOR_STOPS = (
    (0.00, (44, 31, 107)),
    (0.15, (43, 76, 201)),
    (0.32, (26, 163, 232)),
    (0.48, (46, 196, 160)),
    (0.62, (139, 211, 74)),
    (0.76, (244, 208, 63)),
    (0.88, (243, 156, 51)),
    (1.00, (215, 48, 31)),
)

MAX_FINE_CELLS = 40000      # Obergrenze der Darstellungszellen (Laufzeit unter IronPython)
COLOR_MIN = "#1d4ed8"       # Markierung Emin
COLOR_MAX = "#b91c1c"       # Markierung Emax
FONT = "Segoe UI, Arial, sans-serif"


# --------------------------------------------------------------------------------------------
# Hilfsfunktionen
# --------------------------------------------------------------------------------------------

def _f1(v):
    return u"{:.1f}".format(v)


def de(v, digits=0):
    """Zahl mit deutschem Dezimalkomma."""
    return (u"{:." + str(int(digits)) + u"f}").format(float(v)).replace(u".", u",")


def esc(v):
    s = u"" if v is None else (v if isinstance(v, type(u"")) else u"{}".format(v))
    return (s.replace(u"&", u"&amp;").replace(u"<", u"&lt;").replace(u">", u"&gt;")
            .replace(u'"', u"&quot;"))


def colormap(t):
    """Farbe der Skala an der Stelle t in [0, 1] als #rrggbb."""
    t = max(0.0, min(1.0, float(t)))
    for i in range(len(COLOR_STOPS) - 1):
        t1, c1 = COLOR_STOPS[i]
        t2, c2 = COLOR_STOPS[i + 1]
        if t <= t2 or i == len(COLOR_STOPS) - 2:
            frac = 0.0 if t2 <= t1 else (t - t1) / (t2 - t1)
            frac = max(0.0, min(1.0, frac))
            rgb = [int(math.floor(c1[k] + frac * (c2[k] - c1[k]) + 0.5)) for k in range(3)]
            return u"#{:02x}{:02x}{:02x}".format(rgb[0], rgb[1], rgb[2])
    return u"#d7301f"


def nice_step(span, max_steps=10):
    """Runde Schrittweite (1, 2, 2,5, 5 x 10^n), so dass span in höchstens max_steps Schritte zerfällt."""
    span = float(span)
    if span <= 1e-9:
        return 1.0
    raw = span / float(max_steps)
    mag = math.pow(10.0, math.floor(math.log10(raw)))
    for m in (1.0, 2.0, 2.5, 5.0, 10.0):
        if m * mag >= raw * (1.0 - 1e-9):
            return m * mag
    return 10.0 * mag


def band_levels(vmin, vmax, max_bands=10):
    """Grenzen der Farbbänder: runde Werte von <= vmin bis >= vmax."""
    vmin = float(vmin)
    vmax = float(vmax)
    if vmax < vmin:
        vmin, vmax = vmax, vmin
    step = nice_step(max(vmax - vmin, 1e-6), max_bands)
    if vmax - vmin < 1e-6:
        step = nice_step(max(abs(vmax) * 0.1, 1.0), 2)
    start = math.floor(vmin / step + 1e-9) * step
    n = int(math.ceil((vmax - start) / step - 1e-9))
    n = max(1, n)
    return [round(start + k * step, 6) for k in range(n + 1)]


def level_label(v, step):
    if step >= 1.0 - 1e-9:
        return u"{:.0f}".format(v)
    if step >= 0.1 - 1e-9:
        return de(v, 1)
    return de(v, 2)


def band_index(v, levels):
    nb = len(levels) - 1
    for k in range(nb):
        if v < levels[k + 1]:
            return k
    return nb - 1


def band_color(k, nb):
    return colormap((k + 0.5) / float(max(1, nb)))


# --------------------------------------------------------------------------------------------
# Rechenpunkte als regelmäßiges Raster
# --------------------------------------------------------------------------------------------

def _spacing(values, fallback):
    vals = sorted(set(round(v, 6) for v in values))
    best = None
    for i in range(1, len(vals)):
        d = vals[i] - vals[i - 1]
        if d > 1e-4 and (best is None or d < best):
            best = d
    return best if best is not None else fallback


class PointLattice(object):
    """
    Rechenpunkte der Nutzebene als Gitter (ix, iy) -> Wert. Die Punkte liegen in Zellmitten
    eines regelmäßigen Rasters (core/grid.py); fehlende Zellen (Randzone, außerhalb) bleiben leer.
    """

    def __init__(self, points, grid_info=None):
        pts = [p for p in (points or []) if getattr(p, "is_inside", True)]
        self.points = pts
        self.cells = {}
        self.order = []
        if not pts:
            self.nx = self.ny = 0
            self.x0 = self.y0 = 0.0
            self.dx = self.dy = 1.0
            return
        gi = grid_info or {}
        gdx = float(gi.get("delta_x", 0.0) or 0.0)
        gdy = float(gi.get("delta_y", 0.0) or 0.0)
        xs = [p.x for p in pts]
        ys = [p.y for p in pts]
        dx = gdx if gdx > 1e-6 else _spacing(xs, None)
        dy = gdy if gdy > 1e-6 else _spacing(ys, None)
        if dx is None and dy is None:
            dx = dy = 0.5
        elif dx is None:
            dx = dy
        elif dy is None:
            dy = dx
        self.dx = float(dx)
        self.dy = float(dy)
        self.x0 = min(xs)
        self.y0 = min(ys)
        nx = ny = 0
        for p in pts:
            ix = int(math.floor((p.x - self.x0) / self.dx + 0.5))
            iy = int(math.floor((p.y - self.y0) / self.dy + 0.5))
            key = (ix, iy)
            if key not in self.cells:
                self.order.append(key)
            self.cells[key] = float(p.illuminance)
            nx = max(nx, ix + 1)
            ny = max(ny, iy + 1)
        self.nx = nx
        self.ny = ny
        self._pad = {}

    def has(self, ix, iy):
        return (ix, iy) in self.cells

    def padded(self, ix, iy):
        """Wert der Zelle; für leere Nachbarzellen der Mittelwert der vorhandenen Nachbarn (Rand)."""
        key = (ix, iy)
        v = self.cells.get(key)
        if v is not None:
            return v
        if key in self._pad:
            return self._pad[key]
        acc = 0.0
        n = 0
        for jy in (iy - 1, iy, iy + 1):
            for jx in (ix - 1, ix, ix + 1):
                w = self.cells.get((jx, jy))
                if w is not None:
                    acc += w
                    n += 1
        r = acc / n if n else None
        self._pad[key] = r
        return r

    def interp(self, fx, fy):
        """Bilinear interpolierter Wert an der Gitterkoordinate (fx, fy); Zellmitten liegen auf ganzen Zahlen."""
        i0 = int(math.floor(fx))
        j0 = int(math.floor(fy))
        tx = fx - i0
        ty = fy - j0
        c = [self.padded(i0, j0), self.padded(i0 + 1, j0), self.padded(i0, j0 + 1), self.padded(i0 + 1, j0 + 1)]
        avail = [v for v in c if v is not None]
        if not avail:
            return None
        m = sum(avail) / float(len(avail))
        c = [m if v is None else v for v in c]
        return (c[0] * (1.0 - tx) * (1.0 - ty) + c[1] * tx * (1.0 - ty)
                + c[2] * (1.0 - tx) * ty + c[3] * tx * ty)

    def world(self, fx, fy):
        return self.x0 + fx * self.dx, self.y0 + fy * self.dy


class FineField(object):
    """Feines Darstellungsraster: S Unterteilungen je Rechenzelle, Werte an den Knoten."""

    def __init__(self, lattice, sub):
        self.lat = lattice
        self.sub = max(1, int(sub))
        S = self.sub
        self.na = lattice.nx * S
        self.nb = lattice.ny * S
        self.nodes = []
        for b in range(self.nb + 1):
            fy = -0.5 + b / float(S)
            row = []
            for a in range(self.na + 1):
                fx = -0.5 + a / float(S)
                row.append(lattice.interp(fx, fy))
            self.nodes.append(row)

    def drawn(self, a, b):
        S = self.sub
        return self.lat.has(a // S, b // S)

    def node(self, a, b):
        v = self.nodes[b][a]
        return 0.0 if v is None else v

    def center(self, a, b):
        return 0.25 * (self.node(a, b) + self.node(a + 1, b) + self.node(a, b + 1) + self.node(a + 1, b + 1))

    def coord(self, a, b):
        S = float(self.sub)
        return self.lat.world(-0.5 + a / S, -0.5 + b / S)


def band_rects(field, levels):
    """
    Zusammengefasste Rechtecke gleicher Farbe: (a0, b0, a1, b1, band) in Feinraster-Indizes,
    a1/b1 exklusiv. Erst waagerechte Läufe je Zeile, dann gleiche Läufe senkrecht verbunden.
    """
    rects = []
    open_runs = []          # [(a0, a1, band, b_start)]
    for b in range(field.nb):
        runs = []
        a = 0
        while a < field.na:
            if not field.drawn(a, b):
                a += 1
                continue
            k = band_index(field.center(a, b), levels)
            a1 = a + 1
            while a1 < field.na and field.drawn(a1, b) and band_index(field.center(a1, b), levels) == k:
                a1 += 1
            runs.append((a, a1, k))
            a = a1
        run_keys = set(runs)
        new_open = []
        kept = set()
        for (a0, a1, k, bs) in open_runs:
            if (a0, a1, k) in run_keys:
                new_open.append((a0, a1, k, bs))
                kept.add((a0, a1, k))
            else:
                rects.append((a0, bs, a1, b, k))
        for r in runs:
            if r not in kept:
                new_open.append((r[0], r[1], r[2], b))
        new_open.sort()
        open_runs = new_open
    for (a0, a1, k, bs) in open_runs:
        rects.append((a0, bs, a1, field.nb, k))
    rects.sort(key=lambda r: (r[1], r[0], r[3], r[2], r[4]))
    return rects


# --------------------------------------------------------------------------------------------
# Isolinien (Marching Squares auf dem Feinraster)
# --------------------------------------------------------------------------------------------

def _edge_point(field, key, level):
    kind, a, b = key
    if kind == 0:   # waagerechte Kante (a, b) - (a+1, b)
        va = field.node(a, b)
        vb = field.node(a + 1, b)
        t = 0.5 if abs(vb - va) < 1e-12 else (level - va) / (vb - va)
        return a + max(0.0, min(1.0, t)), float(b)
    va = field.node(a, b)    # senkrechte Kante (a, b) - (a, b+1)
    vb = field.node(a, b + 1)
    t = 0.5 if abs(vb - va) < 1e-12 else (level - va) / (vb - va)
    return float(a), b + max(0.0, min(1.0, t))


def isoline_chains(field, level):
    """Isolinie eines Werts als Liste von Punktfolgen in Feinraster-Koordinaten (a, b)."""
    segs = []
    for b in range(field.nb):
        for a in range(field.na):
            if not field.drawn(a, b):
                continue
            v00 = field.node(a, b)
            v10 = field.node(a + 1, b)
            v11 = field.node(a + 1, b + 1)
            v01 = field.node(a, b + 1)
            case = ((1 if v00 >= level else 0) | (2 if v10 >= level else 0)
                    | (4 if v11 >= level else 0) | (8 if v01 >= level else 0))
            if case == 0 or case == 15:
                continue
            bottom = (0, a, b)
            right = (1, a + 1, b)
            top = (0, a, b + 1)
            left = (1, a, b)
            if case in (1, 14):
                pairs = [(left, bottom)]
            elif case in (2, 13):
                pairs = [(bottom, right)]
            elif case in (3, 12):
                pairs = [(left, right)]
            elif case in (4, 11):
                pairs = [(right, top)]
            elif case in (6, 9):
                pairs = [(bottom, top)]
            elif case in (7, 8):
                pairs = [(left, top)]
            else:
                center_hi = 0.25 * (v00 + v10 + v11 + v01) >= level
                if case == 5:
                    pairs = [(left, top), (bottom, right)] if center_hi else [(left, bottom), (right, top)]
                else:   # 10
                    pairs = [(left, bottom), (right, top)] if center_hi else [(left, top), (bottom, right)]
            for p in pairs:
                segs.append(p)
    if not segs:
        return []
    by_key = {}
    for i, (k1, k2) in enumerate(segs):
        by_key.setdefault(k1, []).append(i)
        by_key.setdefault(k2, []).append(i)
    used = [False] * len(segs)
    chains = []
    for i in range(len(segs)):
        if used[i]:
            continue
        used[i] = True
        chain = [segs[i][0], segs[i][1]]
        for direction in (1, 0):
            while True:
                end = chain[-1] if direction == 1 else chain[0]
                nxt = None
                for j in by_key.get(end, ()):
                    if not used[j]:
                        nxt = j
                        break
                if nxt is None:
                    break
                used[nxt] = True
                k1, k2 = segs[nxt]
                other = k2 if k1 == end else k1
                if direction == 1:
                    chain.append(other)
                else:
                    chain.insert(0, other)
                if other == (chain[0] if direction == 1 else chain[-1]):
                    break
        chains.append([_edge_point(field, k, level) for k in chain])
    return chains


# --------------------------------------------------------------------------------------------
# Ansicht: Drehung/Spiegelung und Einpassen in die Zeichenfläche
# --------------------------------------------------------------------------------------------

class PlanView(object):
    def __init__(self, extent_pts, rotation_deg, flip_x, flip_y, area):
        self.rot = int(rotation_deg or 0) % 360
        self.flip_x = bool(flip_x)
        self.flip_y = bool(flip_y)
        xs = [p[0] for p in extent_pts] or [0.0, 1.0]
        ys = [p[1] for p in extent_pts] or [0.0, 1.0]
        self.cx = 0.5 * (min(xs) + max(xs))
        self.cy = 0.5 * (min(ys) + max(ys))
        a = math.radians(float(self.rot))
        self.cos_a = math.cos(a)
        self.sin_a = math.sin(a)
        tp = [self.view(x, y) for x, y in zip(xs, ys)]
        vx = [p[0] for p in tp]
        vy = [p[1] for p in tp]
        self.min_x = min(vx)
        self.max_x = max(vx)
        self.min_y = min(vy)
        self.max_y = max(vy)
        span_x = max(0.5, self.max_x - self.min_x)
        span_y = max(0.5, self.max_y - self.min_y)
        ax, ay, aw, ah = area
        self.scale = min(aw / span_x, ah / span_y)
        self.ox = ax + 0.5 * aw - 0.5 * (self.min_x + self.max_x) * self.scale
        self.oy = ay + 0.5 * ah + 0.5 * (self.min_y + self.max_y) * self.scale
        self.axis_aligned = self.rot % 90 == 0

    def view(self, x, y):
        dx = x - self.cx
        dy = y - self.cy
        if self.flip_x:
            dx = -dx
        if self.flip_y:
            dy = -dy
        if self.rot:
            dx, dy = dx * self.cos_a - dy * self.sin_a, dx * self.sin_a + dy * self.cos_a
        return self.cx + dx, self.cy + dy

    def px(self, x, y):
        vx, vy = self.view(x, y)
        return self.ox + vx * self.scale, self.oy - vy * self.scale

    def direction(self, ux, uy):
        """Richtungsvektor in Bildkoordinaten (y nach unten)."""
        if self.flip_x:
            ux = -ux
        if self.flip_y:
            uy = -uy
        if self.rot:
            ux, uy = ux * self.cos_a - uy * self.sin_a, ux * self.sin_a + uy * self.cos_a
        return ux, -uy

    def rect_svg(self, x0, y0, x1, y1, attrs, pad=0.0):
        """Rechteck in Bildkoordinaten; pad vergrößert Breite/Höhe (verhindert Haarlinien zwischen Flächen)."""
        p = [self.px(x0, y0), self.px(x1, y0), self.px(x1, y1), self.px(x0, y1)]
        if self.axis_aligned:
            xs = [q[0] for q in p]
            ys = [q[1] for q in p]
            return u'<rect x="{}" y="{}" width="{}" height="{}" {}/>'.format(
                _f1(min(xs)), _f1(min(ys)), _f1(max(xs) - min(xs) + pad), _f1(max(ys) - min(ys) + pad), attrs)
        return u'<polygon points="{}" {}/>'.format(u" ".join(u"{},{}".format(_f1(a), _f1(b)) for a, b in p), attrs)


def _loop_path(view, loop):
    if not loop:
        return u""
    pts = [view.px(x, y) for x, y in loop]
    return u"M" + u" L".join(u"{},{}".format(_f1(a), _f1(b)) for a, b in pts) + u" Z"


def _polyline_d(pts, min_px=0.6):
    out = []
    last = None
    for i, (x, y) in enumerate(pts):
        if last is not None and i < len(pts) - 1 and abs(x - last[0]) + abs(y - last[1]) < min_px:
            continue
        out.append((x, y))
        last = (x, y)
    if len(out) < 2:
        return u""
    return u"M" + u" L".join(u"{},{}".format(_f1(a), _f1(b)) for a, b in out)


def _path_length(pts):
    return sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))


def _point_at(pts, dist):
    """Punkt und Richtungswinkel (Grad) in der Entfernung dist entlang der Linie."""
    run = 0.0
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        seg = math.hypot(x1 - x0, y1 - y0)
        if seg <= 1e-9:
            continue
        # Toleranz: liegt dist genau auf einem Knick, gilt immer das ankommende Teilstück (unabhängig von Rundung)
        if run + seg >= dist - 1e-6 or i == len(pts) - 2:
            t = max(0.0, min(1.0, (dist - run) / seg))
            ang = math.degrees(math.atan2(y1 - y0, x1 - x0))
            if ang > 90.0:
                ang -= 180.0
            elif ang <= -90.0:
                ang += 180.0
            return x0 + t * (x1 - x0), y0 + t * (y1 - y0), ang
        run += seg
    return pts[0][0], pts[0][1], 0.0


def _halo_text(x, y, text, size, color, weight=u"600", angle=None, anchor=u"middle"):
    rot = u' transform="rotate({} {} {})"'.format(_f1(angle), _f1(x), _f1(y)) if angle is not None else u""
    base = u'x="{}" y="{}" font-size="{}" text-anchor="{}" font-weight="{}" dy=".35em"{}'.format(
        _f1(x), _f1(y), _f1(size), anchor, weight, rot)
    return (u'<text {} fill="none" stroke="#ffffff" stroke-width="3" stroke-linejoin="round">{}</text>'
            u'<text {} fill="{}">{}</text>').format(base, esc(text), base, color, esc(text))


# --------------------------------------------------------------------------------------------
# Hauptfunktion
# --------------------------------------------------------------------------------------------

def _luminaire_label(lum, idx):
    try:
        from .report import format_luminaire_label
        return format_luminaire_label(lum, idx)
    except Exception:
        return u"L{}".format(idx + 1)


def _luminaire_shape(view, lum, style, inner=u""):
    """Umriss der leuchtenden Fläche in wahrer Größe und gerechneter Ausrichtung."""
    sx, sy = view.px(lum.x, lum.y)
    try:
        from .direct import luminous_dimensions
        length, width = luminous_dimensions(lum)
        R = lum.get_rotation_matrix()
        ux = float(R[0][1])
        uy = float(R[1][1])
    except Exception:
        length = width = 0.0
        ux, uy = 0.0, 1.0
    n = math.hypot(ux, uy)
    if length <= 0.0 or n < 1e-6:
        return (u'<circle cx="{}" cy="{}" r="4" {}>{}</circle>'.format(_f1(sx), _f1(sy), style, inner),
                (sx - 4.0, sy - 4.0, sx + 4.0, sy + 4.0))
    dx, dy = view.direction(ux / n, uy / n)
    px_, py_ = -dy, dx
    hl = max(3.0, length * view.scale * 0.5)
    hw = max(1.5, width * view.scale * 0.5)
    pts = [(sx + dx * hl + px_ * hw, sy + dy * hl + py_ * hw),
           (sx + dx * hl - px_ * hw, sy + dy * hl - py_ * hw),
           (sx - dx * hl - px_ * hw, sy - dy * hl - py_ * hw),
           (sx - dx * hl + px_ * hw, sy - dy * hl + py_ * hw)]
    box = (min(q[0] for q in pts), min(q[1] for q in pts), max(q[0] for q in pts), max(q[1] for q in pts))
    return (u'<polygon points="{}" {}>{}</polygon>'.format(
        u" ".join(u"{},{}".format(_f1(a), _f1(b)) for a, b in pts), style, inner), box)


def _target_u0(result):
    tu = getattr(result, "target_u0", None)
    if not tu:
        tu = getattr(getattr(result, "settings", None), "target_u0", None)
    return float(tu or 0.0)


def generate_plan_svg(result, mode=MODE_FALSECOLOR, width=780, height=520, room_geometry=None, uid=None,
                      rotation_deg=None, flip_x=None, flip_y=None):
    """
    Grundrissgrafik der Nutzebene als SVG-Text.
    :param mode: "falsecolor", "isolines" oder "values"
    :param uid: eindeutiger Kennzeichner (mehrere Grafiken in einem HTML-Dokument)
    """
    if mode not in MODES:
        mode = MODE_FALSECOLOR
    if rotation_deg is None:
        rotation_deg = getattr(result, "view_rotation_deg", 0) or 0
    if flip_x is None:
        flip_x = getattr(result, "view_flip_h", False) or False
    if flip_y is None:
        flip_y = getattr(result, "view_flip_v", False) or False
    W = int(width)
    H = int(height)
    if uid is None:
        raw = u"{}".format(getattr(result, "room_id", u"") or getattr(result, "room_number", u"") or u"r")
        uid = u"".join(ch for ch in raw if ch.isalnum()) or u"r"
    uid = u"{}{}".format(uid, mode[0])

    geom = room_geometry or getattr(result, "geometry", None) or getattr(result, "room_geometry", None)
    outer = list(getattr(geom, "outer_boundary", None) or [])
    holes = [list(h) for h in (getattr(geom, "inner_boundaries", None) or []) if h]
    lat = PointLattice(getattr(result, "points", None) or [], getattr(result, "grid_info", None) or {})
    lums = list(getattr(result, "luminaires", None) or [])

    parts = [u'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {} {}" width="100%" '
             u'font-family="{}" style="background:#ffffff">'.format(W, H, FONT)]
    parts.append(u'<rect x="0" y="0" width="{}" height="{}" fill="#ffffff"/>'.format(W, H))

    if not lat.cells:
        parts.append(u'<text x="{}" y="{}" font-size="14" fill="#64748b" text-anchor="middle">'
                     u'Keine Rechenpunkte – Raum berechnen</text></svg>'.format(W // 2, H // 2))
        return u"".join(parts)

    # Layout
    legend_w = 172 if W >= 560 else 132
    header_h = 30
    left_m = 40
    bottom_m = 34
    plan_area = (left_m, header_h + 8, W - legend_w - left_m - 16, H - header_h - 8 - bottom_m)

    extent = list(outer)
    for h in holes:
        extent.extend(h)
    if not extent:
        extent = [lat.world(-0.5, -0.5), lat.world(lat.nx - 0.5, lat.ny - 0.5)]
    for lum in lums:
        extent.append((lum.x, lum.y))
    view = PlanView(extent, rotation_deg, flip_x, flip_y, plan_area)

    vals = [lat.cells[k] for k in lat.order]
    vmin = min(vals)
    vmax = max(vals)
    levels = band_levels(vmin, vmax, 10)
    nb = len(levels) - 1
    step = levels[1] - levels[0]
    settings = getattr(result, "settings", None)
    target = float(getattr(settings, "target_illuminance", 0.0) or 0.0)

    # Kopfzeile
    gi = getattr(result, "grid_info", None) or {}
    calc_h = float(getattr(settings, "calc_height", 0.0) or 0.0)
    w_off = float(gi.get("wall_zone_offset", 0.0) or 0.0)
    header = u"{}  ·  Nutzebene h = {} m  ·  Randzone {} m  ·  Raster {} × {} m  ·  {} Punkte".format(
        MODE_TITLES[mode], de(calc_h, 2), de(w_off, 2), de(lat.dx, 2), de(lat.dy, 2), len(vals))
    parts.append(u'<text x="{}" y="19" font-size="12" font-weight="600" fill="#0f172a">{}</text>'.format(
        left_m, esc(header)))
    parts.append(u'<line x1="{}" y1="{}" x2="{}" y2="{}" stroke="#e2e8f0" stroke-width="1"/>'.format(
        left_m, header_h, W - 12, header_h))

    # Zuschnitt auf den Raum (mit Aussparungen)
    room_d = u" ".join(d for d in [_loop_path(view, outer)] + [_loop_path(view, h) for h in holes] if d)
    clip_attr = u""
    if outer:
        parts.append(u'<defs><clipPath id="room{}"><path d="{}" clip-rule="evenodd"/></clipPath></defs>'.format(
            uid, room_d))
        clip_attr = u' clip-path="url(#room{})"'.format(uid)

    S = max(2, min(12, int(math.ceil(min(lat.dx, lat.dy) * view.scale / 3.0))))
    S = max(1, min(S, int(math.floor(math.sqrt(MAX_FINE_CELLS / float(max(1, lat.nx * lat.ny)))))))

    # Raumfläche
    if outer:
        parts.append(u'<path d="{}" fill="#f8fafc" fill-rule="evenodd" stroke="none"/>'.format(room_d))

    iso_labels = []
    if mode == MODE_FALSECOLOR:
        field = FineField(lat, S)
        parts.append(u'<g{} shape-rendering="crispEdges">'.format(clip_attr))
        for (a0, b0, a1, b1, k) in band_rects(field, levels):
            x0, y0 = field.coord(a0, b0)
            x1, y1 = field.coord(a1, b1)
            parts.append(view.rect_svg(x0, y0, x1, y1, u'fill="{}"'.format(band_color(k, nb)), 0.6))
        parts.append(u'</g>')
        iso_svg, iso_labels = _isolines_svg(field, view, levels, target, clip_attr, colored=False)
        parts.append(iso_svg)
    elif mode == MODE_ISOLINES:
        field = FineField(lat, S)
        iso_svg, iso_labels = _isolines_svg(field, view, levels, target, clip_attr, colored=True)
        parts.append(iso_svg)
    else:
        parts.append(u'<g{}>'.format(clip_attr))
        for key in lat.order:
            ix, iy = key
            x0, y0 = lat.world(ix - 0.5, iy - 0.5)
            x1, y1 = lat.world(ix + 0.5, iy + 0.5)
            k = band_index(lat.cells[key], levels)
            parts.append(view.rect_svg(x0, y0, x1, y1, u'fill="{}" fill-opacity="0.22"'.format(band_color(k, nb))))
        parts.append(u'</g>')

    # Raumumriss
    if outer:
        parts.append(u'<path d="{}" fill="none" fill-rule="evenodd" stroke="#111827" stroke-width="2" '
                     u'stroke-linejoin="round"/>'.format(room_d))

    # Leuchten
    if mode == MODE_VALUES:
        style = u'fill="none" stroke="#94a3b8" stroke-width="1" stroke-dasharray="3 2"'
    else:
        style = u'fill="#ffffff" fill-opacity="0.9" stroke="#111827" stroke-width="1"'
    ref = outer or extent
    rx0 = min(p[0] for p in ref)
    ry0 = min(p[1] for p in ref)
    floor_z = float(getattr(geom, "level_elevation", 0.0) or 0.0)
    lum_boxes = []
    for idx, lum in enumerate(lums):
        label = _luminaire_label(lum, idx)
        title = u"<title>{}: {} | x = {} m, y = {} m, h = {} m</title>".format(
            esc(label), esc(getattr(lum, "type_name", u"")), de(lum.x - rx0, 2), de(lum.y - ry0, 2),
            de(lum.z - floor_z, 2))
        shape, box = _luminaire_shape(view, lum, style, title)
        parts.append(shape)
        lum_boxes.append(box)
        sx, sy = view.px(lum.x, lum.y)
        if mode != MODE_VALUES:
            parts.append(_halo_text(sx + 6, sy - 8, label, 9, u"#111827", anchor=u"start"))
    parts.append(_place_labels(iso_labels, lum_boxes))

    # Werte und Extremwerte
    min_key = min(lat.order, key=lambda k: (lat.cells[k], k[1], k[0]))
    max_key = max(lat.order, key=lambda k: (lat.cells[k], -k[1], -k[0]))
    if mode == MODE_VALUES:
        cell_px = min(lat.dx, lat.dy) * view.scale
        digits = max(len(u"{:.0f}".format(v)) for v in vals)
        font = max(6.5, min(12.0, cell_px * 0.34))
        stride = 1
        while (0.58 * font * digits) > cell_px * stride * 0.92 and stride < 6:
            stride += 1
        for key in lat.order:
            ix, iy = key
            is_ext = key in (min_key, max_key)
            if not is_ext and (ix % stride != 0 or iy % stride != 0):
                continue
            x, y = lat.world(ix, iy)
            sx, sy = view.px(x, y)
            v = lat.cells[key]
            if key == min_key or key == max_key:
                col = COLOR_MIN if key == min_key else COLOR_MAX
                bw = 0.62 * font * digits + 6
                parts.append(u'<rect x="{}" y="{}" width="{}" height="{}" rx="2" fill="#ffffff" stroke="{}" '
                             u'stroke-width="1.4"/>'.format(_f1(sx - bw / 2.0), _f1(sy - font * 0.75),
                                                           _f1(bw), _f1(font * 1.5), col))
                parts.append(u'<text x="{}" y="{}" font-size="{}" text-anchor="middle" dy=".35em" '
                             u'font-weight="700" fill="{}">{:.0f}</text>'.format(_f1(sx), _f1(sy), _f1(font), col, v))
            else:
                parts.append(u'<text x="{}" y="{}" font-size="{}" text-anchor="middle" dy=".35em" '
                             u'fill="#0f172a">{:.0f}</text>'.format(_f1(sx), _f1(sy), _f1(font), v))
        if stride > 1:
            parts.append(u'<text x="{}" y="{}" font-size="10" fill="#64748b">Darstellung: jeder {}. Wert '
                         u'(Raster zu fein für alle Werte)</text>'.format(left_m, H - 6, stride))
    else:
        for key, col, name in ((min_key, COLOR_MIN, u"Emin"), (max_key, COLOR_MAX, u"Emax")):
            x, y = lat.world(key[0], key[1])
            sx, sy = view.px(x, y)
            parts.append(u'<circle cx="{}" cy="{}" r="4.5" fill="{}" stroke="#ffffff" stroke-width="1.5">'
                         u'<title>{} = {} lx</title></circle>'.format(_f1(sx), _f1(sy), col, name,
                                                                     u"{:.0f}".format(lat.cells[key])))

    # Achsen (m, ab Raumecke)
    parts.append(_axes_svg(view, plan_area))

    # Legende
    parts.append(_legend_svg(result, mode, levels, step, target, W - legend_w - 8, header_h + 8, legend_w,
                             H - header_h - 16, vals))
    parts.append(u'</svg>')
    return u"".join(parts)


def _isolines_svg(field, view, levels, target, clip_attr, colored):
    out = [u'<g{} fill="none" stroke-linejoin="round" stroke-linecap="round">'.format(clip_attr)]
    labels = []
    nb = len(levels) - 1
    step = levels[1] - levels[0] if nb >= 1 else 1.0
    lv = [(levels[k], k) for k in range(1, nb)]
    lat = field.lat
    vals = [lat.cells[k] for k in lat.order]
    vmin = min(vals)
    vmax = max(vals)
    has_target_level = False
    for L, k in lv:
        if abs(L - target) < 1e-6:
            has_target_level = True
    items = [(L, k, abs(L - target) < 1e-6) for L, k in lv]
    if target > 0 and not has_target_level and vmin < target < vmax:
        items.append((target, -1, True))
    for L, k, is_target in items:
        chains = isoline_chains(field, L)
        if is_target:
            stroke = u'stroke="#111827" stroke-width="2.2" stroke-dasharray="7 4"'
        elif colored:
            stroke = u'stroke="{}" stroke-width="1.6"'.format(colormap(k / float(max(1, nb))))
        else:
            stroke = u'stroke="#1f2937" stroke-opacity="0.55" stroke-width="0.9"'
        text = (u"Soll {}" if is_target else u"{}").format(level_label(L, step if not is_target else 1.0))
        for ch in chains:
            pts = [view.px(*field.coord(a, b)) for a, b in ch]
            d = _polyline_d(pts)
            if not d:
                continue
            out.append(u'<path d="{}" {}/>'.format(d, stroke))
            if _path_length(pts) >= 70.0:
                labels.append((pts, text, is_target))
    out.append(u'</g>')
    return u"".join(out), labels


def _place_labels(candidates, obstacles):
    """
    Beschriftung der Isolinien: je Linie in der Mitte (lange Linien bei 1/4 und 3/4), bei Überdeckung
    mit Leuchten oder anderen Beschriftungen entlang der Linie verschoben.
    """
    placed = []
    out = []
    for pts, text, is_target in candidates:
        total = _path_length(pts)
        groups = ((0.5, 0.4, 0.6, 0.3, 0.7),) if total < 360.0 else ((0.25, 0.2, 0.3, 0.15, 0.35),
                                                                      (0.75, 0.7, 0.8, 0.65, 0.85))
        half_w = 3.2 * len(text) + 4.0
        for fracs in groups:
            for fr in fracs:
                x, y, ang = _point_at(pts, total * fr)
                if any(abs(x - qx) < 34 and abs(y - qy) < 16 for qx, qy in placed):
                    continue
                if any(b[0] - half_w < x < b[2] + half_w and b[1] - 7 < y < b[3] + 7 for b in obstacles):
                    continue
                placed.append((x, y))
                out.append(_halo_text(x, y, text, 10.5 if is_target else 9.5, u"#111827",
                                      u"700" if is_target else u"600", ang))
                break
    return u"".join(out)


def _axes_svg(view, area):
    span_x = view.max_x - view.min_x
    span_y = view.max_y - view.min_y
    step = nice_step(max(span_x, span_y, 0.5), 8)
    if step < 0.5:
        step = 0.5
    out = [u'<g font-size="9" fill="#64748b">']
    x_left = view.ox + view.min_x * view.scale
    x_right = view.ox + view.max_x * view.scale
    y_top = view.oy - view.max_y * view.scale
    y_bot = view.oy - view.min_y * view.scale
    yb = y_bot + 10
    out.append(u'<line x1="{}" y1="{}" x2="{}" y2="{}" stroke="#cbd5e1" stroke-width="1"/>'.format(
        _f1(x_left), _f1(yb), _f1(x_right), _f1(yb)))
    n = int(math.floor(span_x / step + 1e-9))
    for i in range(n + 1):
        x = x_left + i * step * view.scale
        out.append(u'<line x1="{}" y1="{}" x2="{}" y2="{}" stroke="#94a3b8" stroke-width="1"/>'.format(
            _f1(x), _f1(yb - 3), _f1(x), _f1(yb + 3)))
        out.append(u'<text x="{}" y="{}" text-anchor="middle">{}</text>'.format(
            _f1(x), _f1(yb + 13), esc(level_label(i * step, step))))
    out.append(u'<text x="{}" y="{}" text-anchor="start">m</text>'.format(_f1(x_right + 6), _f1(yb + 13)))
    xl = x_left - 10
    out.append(u'<line x1="{}" y1="{}" x2="{}" y2="{}" stroke="#cbd5e1" stroke-width="1"/>'.format(
        _f1(xl), _f1(y_top), _f1(xl), _f1(y_bot)))
    n = int(math.floor(span_y / step + 1e-9))
    for i in range(n + 1):
        y = y_bot - i * step * view.scale
        out.append(u'<line x1="{}" y1="{}" x2="{}" y2="{}" stroke="#94a3b8" stroke-width="1"/>'.format(
            _f1(xl - 3), _f1(y), _f1(xl + 3), _f1(y)))
        out.append(u'<text x="{}" y="{}" text-anchor="end" dy=".35em">{}</text>'.format(
            _f1(xl - 5), _f1(y), esc(level_label(i * step, step))))
    out.append(u'</g>')
    return u"".join(out)


def _legend_svg(result, mode, levels, step, target, x, y, w, h, vals):
    nb = len(levels) - 1
    out = [u'<g font-size="10.5" fill="#0f172a">']
    out.append(u'<rect x="{}" y="{}" width="{}" height="{}" rx="6" fill="#f8fafc" stroke="#e2e8f0"/>'.format(
        _f1(x), _f1(y), _f1(w), _f1(h)))
    cx = x + 12
    cy = y + 18
    out.append(u'<text x="{}" y="{}" font-size="11" font-weight="700">Beleuchtungsstärke [lx]</text>'.format(
        _f1(cx), _f1(cy)))
    cy += 10
    stats_h = 150
    avail = max(40.0, h - (cy - y) - stats_h)
    sw_h = max(6.0, min(17.0, avail / float(max(1, nb))))
    if mode == MODE_ISOLINES:
        for i in range(1, nb):
            k = nb - i
            yy = cy + (i - 1) * sw_h + sw_h * 0.5
            out.append(u'<line x1="{}" y1="{}" x2="{}" y2="{}" stroke="{}" stroke-width="2"/>'.format(
                _f1(cx), _f1(yy), _f1(cx + 22), _f1(yy), colormap(k / float(max(1, nb)))))
            out.append(u'<text x="{}" y="{}" dy=".35em">{}</text>'.format(
                _f1(cx + 30), _f1(yy), esc(level_label(levels[k], step))))
        cy += max(0, nb - 1) * sw_h + 8
    else:
        for i in range(nb):
            k = nb - 1 - i
            yy = cy + i * sw_h
            op = u' fill-opacity="0.22"' if mode == MODE_VALUES else u""
            out.append(u'<rect x="{}" y="{}" width="22" height="{}" fill="{}"{} stroke="#ffffff" '
                       u'stroke-width="0.5"/>'.format(_f1(cx), _f1(yy), _f1(sw_h), band_color(k, nb), op))
            out.append(u'<text x="{}" y="{}" dy=".35em">{} – {}</text>'.format(
                _f1(cx + 30), _f1(yy + sw_h * 0.5), esc(level_label(levels[k], step)),
                esc(level_label(levels[k + 1], step))))
        cy += nb * sw_h + 8
    if mode != MODE_VALUES and target > 0:
        out.append(u'<line x1="{}" y1="{}" x2="{}" y2="{}" stroke="#111827" stroke-width="2.2" '
                   u'stroke-dasharray="7 4"/>'.format(_f1(cx), _f1(cy + 4), _f1(cx + 22), _f1(cy + 4)))
        if vals and min(vals) >= target:
            note = u"überall erreicht"
        elif vals and max(vals) < target:
            note = u"nirgends erreicht"
        else:
            note = u"Soll-Isolinie"
        out.append(u'<text x="{}" y="{}" dy=".35em">Soll {} lx</text>'.format(
            _f1(cx + 30), _f1(cy + 4), u"{:.0f}".format(target)))
        out.append(u'<text x="{}" y="{}" dy=".35em" font-size="9" fill="#64748b">{}</text>'.format(
            _f1(cx + 30), _f1(cy + 16), note))
        cy += 28
    # Kennwerte
    em = float(getattr(result, "em", 0.0) or 0.0)
    emin = float(getattr(result, "emin", 0.0) or 0.0)
    emax = float(getattr(result, "emax", 0.0) or 0.0)
    u0 = float(getattr(result, "u0", 0.0) or 0.0)
    g2 = emin / emax if emax > 0 else 0.0
    tu0 = _target_u0(result)
    cy += 6
    out.append(u'<line x1="{}" y1="{}" x2="{}" y2="{}" stroke="#e2e8f0"/>'.format(
        _f1(cx), _f1(cy), _f1(x + w - 12), _f1(cy)))
    cy += 15
    rows = [
        (u"Em", u"{:.0f} lx".format(em), u"#16a34a" if target <= 0 or em >= target - 1e-6 else u"#dc2626"),
        (u"Emin", u"{:.0f} lx".format(emin), COLOR_MIN),
        (u"Emax", u"{:.0f} lx".format(emax), COLOR_MAX),
        (u"U0 = Emin/Em", de(u0, 2), u"#16a34a" if tu0 <= 0 or u0 >= tu0 - 1e-6 else u"#dc2626"),
        (u"Emin/Emax", de(g2, 2), u"#0f172a"),
    ]
    for name, value, col in rows:
        out.append(u'<text x="{}" y="{}" fill="#475569">{}</text>'.format(_f1(cx), _f1(cy), esc(name)))
        out.append(u'<text x="{}" y="{}" text-anchor="end" font-weight="700" fill="{}">{}</text>'.format(
            _f1(x + w - 12), _f1(cy), col, esc(value)))
        cy += 15
    if target > 0 or tu0 > 0:
        soll = []
        if target > 0:
            soll.append(u"Em ≥ {:.0f} lx".format(target))
        if tu0 > 0:
            soll.append(u"U0 ≥ {}".format(de(tu0, 2)))
        out.append(u'<text x="{}" y="{}" font-size="9.5" fill="#64748b">Soll: {}</text>'.format(
            _f1(cx), _f1(cy), esc(u", ".join(soll))))
        cy += 14
    marker = u"Kasten" if mode == MODE_VALUES else u"Punkt"
    out.append(u'<text x="{}" y="{}" font-size="9" fill="#64748b">{}: blau Emin, rot Emax</text>'.format(
        _f1(cx), _f1(cy), marker))
    out.append(u'</g>')
    return u"".join(out)
