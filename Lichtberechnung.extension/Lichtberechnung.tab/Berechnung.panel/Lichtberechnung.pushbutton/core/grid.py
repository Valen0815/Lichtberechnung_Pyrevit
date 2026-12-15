# -*- coding: utf-8 -*-
"""
Normative calculation grid generation and border band management (DIN EN 12464-1:2021).
Consolidates GridProfile, working plane grid, and secondary area grids
(surrounding band, background, ceiling, walls).
"""

import math

class GridProfile(object):
    """
    CLASSIFICATION:
    - NORMATIV / VERIFIZIERT (EN 12464-1:2021 Abschnitt 5.4):
      * p-Formel: p = 0.2 * 5^(log10(d)), mit p <= 10 m
      * d-Regel: längere Seite bei Ratio < 2; kürzere Seite bei Ratio >= 2
      * Punktzahl-Regel: n_d = round(d / p); delta = d / n_d bestimmt n_other = round(L_other / delta)
      * Zellmittelpunkte: Auswertung exakt in den geometrischen Zellmitten
      * Zellverhältnis: 0.5 <= delta_x / delta_y <= 2.0
      * Randband: w = min(0.15 * kleinste_abmessung, 0.50 m)
    - ANNAHME (in Doku und Ausgabe deklariert):
      * Kleinste Abmessung bei nicht-konvexen Polygonen (Bounding Box vs. minimale Schenkelbreite): ANNAHME
      * Rundungsmodus n_rounding='up' als konservative Alternative: ANNAHME / Option
      * Obergrenze Rasterpunkte (Cap): ANNAHME (Software-Schutz)
      * Ausschluss des Randbands: Normoption ('kann ausgeschlossen werden'), ANNAHME bei Standardanwendung
    """

    def __init__(self, norm_version="EN 12464-1:2021", verified=True,
                 wall_zone_offset=None, max_points_cap=5000,
                 cap_behavior="warn", custom_spacing=None,
                 n_rounding="nearest", exclude_border_band=True,
                 norm_source="EN 12464-1:2021 Abschnitt 5.4",
                 wall_zone_method="bounding_box"):
        self.norm_version = str(norm_version)
        self.verified = bool(verified)
        self.norm_source = str(norm_source)
        self.wall_zone_offset = float(wall_zone_offset) if wall_zone_offset is not None else None
        self.max_points_cap = int(max_points_cap)
        self.cap_behavior = str(cap_behavior)  # 'warn', 'error', 'scale'
        self.custom_spacing = float(custom_spacing) if custom_spacing is not None else None
        self.n_rounding = str(n_rounding).lower()  # 'nearest' (Normwortlaut) oder 'up' (konservativ)
        self.exclude_border_band = bool(exclude_border_band)
        self.wall_zone_method = str(wall_zone_method)

    @property
    def norm_status_label(self):
        if self.verified:
            return u"{} (VERIFIZIERT: p-Formel, d-Regel, Zellmitten, Zellverhältnis 0.5-2, Randband w)".format(self.norm_version)
        return u"Raster: ANNAHME (nicht normverifiziert)"

    @property
    def verified_items(self):
        return [
            u"p-Formel: p = 0.2 * 5^(log10(d)) mit p <= 10 m (EN 12464-1:2021 5.4)",
            u"d-Regel: längere Seite bei Ratio < 2; kürzere Seite bei Ratio >= 2 (5.4)",
            u"Punktzahl nach Norm: n_d = round(d/p); delta = d/n_d bestimmt n_other = round(L_other/delta) (5.4)",
            u"Zellmittelpunkte: Auswertung exakt in den Zellmitten (5.4)",
            u"Zellverhältnis: 0.5 <= delta_x / delta_y <= 2.0 (5.4)",
            u"Randband: w = min(0.15 * kleinste_abmessung, 0.5 m) (5.4)"
        ]

    @property
    def assumption_items(self):
        return [
            u"Kleinste Abmessung bei Polygonen (Umschließungsrechteck vs. Schenkelbreite): ANNAHME",
            u"Rundungsmodus n_rounding='up' als Alternative zum Normwortlaut 'nearest': ANNAHME / Option",
            u"Obergrenze Rasterpunkte (Cap={}): ANNAHME (Software-Schutz)".format(self.max_points_cap),
            u"Randband-Ausschluss (exclude_border_band={}): Normoption ('kann ausgeschlossen werden')".format(self.exclude_border_band)
        ]

    def compute_wall_zone(self, min_dimension):
        """
        Berechnet die Randzonenbreite nach EN 12464-1:2021 5.4:
        w = min(0.15 * kleinste_abmessung, 0.5 m) falls exclude_border_band=True, sonst 0.0 m.
        """
        if not self.exclude_border_band:
            return 0.0
        d_min = max(0.05, float(min_dimension))
        return min(0.15 * d_min, 0.50)

    def compute_grid_dimensions(self, eval_width, eval_length, n_rounding=None):
        """
        EN 12464-1:2021 Abschnitt 5.4:
        Ermittelt maximale Schrittweite p = 0.2 * 5^(log10(d)) basierend auf der relevanten
        Ausdehnung d (längere Seite bei Ratio < 2, kürzere bei Ratio >= 2).
        Anzahl Punkte n_d = round(d/p); resultierender Abstand delta = d/n_d bestimmt
        die Punktzahl in der anderen Ausdehnung n_other = round(L_other / delta).
        """
        w = max(0.05, float(eval_width))
        l = max(0.05, float(eval_length))

        longer = max(w, l)
        shorter = min(w, l)
        aspect = longer / shorter if shorter > 1e-6 else 1.0

        if aspect < 2.0:
            d = longer
            d_is_width = (w >= l)
        else:
            d = shorter
            d_is_width = (w < l)

        d = max(0.05, d)

        # Normative p-Formel (5.4): Begrenzt auf p <= 10 m
        p = 0.2 * math.pow(5.0, math.log10(d))
        p = min(p, 10.0)

        rounding_mode = (n_rounding or self.n_rounding).lower()

        if self.custom_spacing is not None and self.custom_spacing > 0.0:
            target_step = self.custom_spacing
            if rounding_mode == "up":
                nx = max(1, int(math.ceil(w / target_step - 1e-9)))
                ny = max(1, int(math.ceil(l / target_step - 1e-9)))
            else:
                nx = max(1, int(math.floor(w / target_step + 0.5 + 1e-9)))
                ny = max(1, int(math.floor(l / target_step + 0.5 + 1e-9)))
            delta_x = w / float(nx)
            delta_y = l / float(ny)
        else:
            # 1. Anzahl Punkte in relevanter Ausdehnung (Toleranz 1e-9):
            q_d = d / p
            if rounding_mode == "up":
                n_d = max(1, int(math.ceil(q_d - 1e-9)))
            else:
                n_d = max(1, int(math.floor(q_d + 0.5 + 1e-9)))

            delta = d / float(n_d)

            # 2. Resultierender Abstand delta bestimmt Punkte in anderer Ausdehnung (Toleranz 1e-9):
            other_dim = l if d_is_width else w
            q_other = other_dim / delta
            if rounding_mode == "up":
                n_other = max(1, int(math.ceil(q_other - 1e-9)))
            else:
                n_other = max(1, int(math.floor(q_other + 0.5 + 1e-9)))

            delta_other = other_dim / float(n_other)

            if d_is_width:
                nx = n_d
                delta_x = delta
                ny = n_other
                delta_y = delta_other
            else:
                ny = n_d
                delta_y = delta
                nx = n_other
                delta_x = delta_other

        # Prüfungen nach EN 12464-1:2021 5.4:
        delta_x_le_p = (delta_x <= p + 1e-4)
        delta_y_le_p = (delta_y <= p + 1e-4)
        delta_le_p = delta_x_le_p and delta_y_le_p

        cell_ratio = delta_x / delta_y if delta_y > 1e-6 else 1.0
        is_cell_ratio_compliant = (0.5 - 1e-4 <= cell_ratio <= 2.0 + 1e-4)

        is_compliant = is_cell_ratio_compliant
        if rounding_mode == "up":
            is_compliant = is_compliant and delta_le_p

        warning = None
        total_pts = nx * ny
        if total_pts > self.max_points_cap:
            warning = u"Grid exceeds point cap: {} > {} points".format(total_pts, self.max_points_cap)
            if self.cap_behavior == "warn":
                is_compliant = False

        return {
            "d": d,
            "p": p,
            "nx": nx,
            "ny": ny,
            "delta_x": delta_x,
            "delta_y": delta_y,
            "delta_le_p": delta_le_p,
            "delta_x_le_p": delta_x_le_p,
            "delta_y_le_p": delta_y_le_p,
            "cell_ratio": cell_ratio,
            "is_cell_ratio_compliant": is_cell_ratio_compliant,
            "total_points_candidate": total_pts,
            "rounding_mode": rounding_mode,
            "is_compliant": is_compliant,
            "warning": warning
        }


from .config import MIN_GRID_SPACING
from .models import CalculationPoint, point_in_polygon


def compute_room_min_dimension(room_geometry, method="bounding_box"):
    """
    CLASSIFICATION:
    - bounding_box: NORMATIV für Rechtecke, ANNAHME für Polygone (min(span_x, span_y))
    - leg_width: ANNAHME für nicht-konvexe Polygone (minimale Schenkelbreite)
    """
    min_x, min_y, max_x, max_y = room_geometry.bounding_box
    span_x = max_x - min_x
    span_y = max_y - min_y
    bb_min = min(span_x, span_y)

    if method == "leg_width" and getattr(room_geometry, "outer_boundary", None):
        poly = room_geometry.outer_boundary
        n = len(poly)
        if n >= 5:
            lengths = []
            for i in range(n):
                p1 = poly[i]
                p2 = poly[(i + 1) % n]
                l = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
                if l > 0.05:
                    lengths.append(l)
            if lengths:
                return min(lengths)
    return bb_min


def generate_calculation_grid(room_geometry, grid_spacing=0.50, calc_height=0.75,
                              wall_zone_offset=None, grid_profile=None):
    """
    CLASSIFICATION: NORMATIV (EN 12464-1:2021 Abschnitt 5.4) / ANNAHME
    Generates a reproducible 2D grid of calculation points on the horizontal plane
    within the actual room boundary according to the GridProfile specification.
    """
    if grid_profile is not None:
        profile = grid_profile
    else:
        profile = GridProfile(
            custom_spacing=grid_spacing if grid_spacing is not None else None,
            wall_zone_offset=wall_zone_offset
        )

    # EN 12464-1:2021 5.4 Randband-Ermittlung
    if not getattr(profile, "exclude_border_band", True):
        wall_offset = 0.0
    elif wall_zone_offset is not None and wall_zone_offset >= 0.0:
        wall_offset = float(wall_zone_offset)
    elif getattr(profile, "wall_zone_offset", None) is not None and profile.wall_zone_offset >= 0.0:
        wall_offset = float(profile.wall_zone_offset)
    else:
        method = getattr(profile, "wall_zone_method", "bounding_box")
        min_dim = compute_room_min_dimension(room_geometry, method=method)
        wall_offset = profile.compute_wall_zone(min_dim) if profile else min(0.15 * min_dim, 0.50)

    height = float(calc_height)
    min_x, min_y, max_x, max_y = room_geometry.bounding_box
    span_x = max_x - min_x
    span_y = max_y - min_y

    if span_x <= 0 or span_y <= 0:
        return []

    # Evaluation area dimensions strictly AFTER wall zone deduction
    eval_w = max(0.1, span_x - 2.0 * wall_offset)
    eval_l = max(0.1, span_y - 2.0 * wall_offset)

    grid_info = profile.compute_grid_dimensions(eval_w, eval_l)
    profile.last_grid_info = grid_info
    grid_info["wall_zone_offset"] = wall_offset
    nx = grid_info["nx"]
    ny = grid_info["ny"]
    delta_x = grid_info["delta_x"]
    delta_y = grid_info["delta_y"]

    # Point cap handling
    total_pts = nx * ny
    if total_pts > profile.max_points_cap:
        if profile.cap_behavior == "error":
            raise ValueError(u"Raster-Punktanzahl {} überschreitet Obergrenze {}".format(
                total_pts, profile.max_points_cap))
        elif profile.cap_behavior == "scale":
            area_approx = eval_w * eval_l
            scaled_step = math.sqrt(area_approx / float(profile.max_points_cap))
            nx = max(1, int(math.ceil(eval_w / scaled_step)))
            ny = max(1, int(math.ceil(eval_l / scaled_step)))
            delta_x = eval_w / float(nx)
            delta_y = eval_l / float(ny)
            grid_info["is_compliant"] = False
        else:  # 'warn'
            grid_info["is_compliant"] = False

    cell_area = delta_x * delta_y

    # Cell-centered starting positions inside the evaluation area
    start_x = (min_x + wall_offset) + 0.5 * delta_x
    start_y = (min_y + wall_offset) + 0.5 * delta_y

    # Pre-compute boundary segments for ultra-fast wall zone filtering
    segments = []
    if wall_offset > 1e-4 and room_geometry.outer_boundary:
        poly = room_geometry.outer_boundary
        n_poly = len(poly)
        for i in range(n_poly):
            ax, ay = poly[i]
            bx, by = poly[(i + 1) % n_poly]
            dx = bx - ax
            dy = by - ay
            l2 = dx * dx + dy * dy
            segments.append((ax, ay, bx, by, dx, dy, l2))

    points = []
    level_elev = getattr(room_geometry, "level_elevation", 0.0)
    plane_z = level_elev + height

    for iy in range(ny):
        curr_y = start_y + iy * delta_y
        for ix in range(nx):
            curr_x = start_x + ix * delta_x

            # 1. Must be inside room boundary (and outside holes)
            if not room_geometry.contains_point(curr_x, curr_y):
                continue

            # 2. Wall zone offset filter (Euclidean distance to walls)
            if segments and is_point_within_distance_to_segments(curr_x, curr_y, segments, wall_offset):
                continue

            pt = CalculationPoint(
                curr_x, curr_y, plane_z,
                is_inside=True,
                calc_height=height,
                normal=(0.0, 0.0, 1.0),
                cell_area=cell_area
            )
            points.append(pt)

    return points


def generate_surrounding_area_points(room_geometry, wall_zone_offset=0.50, calc_height=0.75, grid_step=0.50):
    """
    EN 12464-1:2021 5.3.4: Unmittelbarer Umgebungsbereich (Streifen >= 0.5 m um Tätigkeitsbereich).
    Generiert Punkte in der Randzone (0 < dist_to_wall <= wall_zone_offset).
    """
    w = max(0.10, float(wall_zone_offset))
    step = max(0.20, float(grid_step))
    min_x, min_y, max_x, max_y = room_geometry.bounding_box
    nx = max(1, int(math.ceil((max_x - min_x) / step)))
    ny = max(1, int(math.ceil((max_y - min_y) / step)))
    dx = (max_x - min_x) / float(nx)
    dy = (max_y - min_y) / float(ny)

    segments = []
    if room_geometry.outer_boundary:
        poly = room_geometry.outer_boundary
        n_poly = len(poly)
        for i in range(n_poly):
            ax, ay = poly[i]
            bx, by = poly[(i + 1) % n_poly]
            seg_dx = bx - ax
            seg_dy = by - ay
            l2 = seg_dx * seg_dx + seg_dy * seg_dy
            segments.append((ax, ay, bx, by, seg_dx, seg_dy, l2))

    points = []
    level_elev = getattr(room_geometry, "level_elevation", 0.0)
    plane_z = level_elev + float(calc_height)
    cell_area = dx * dy

    for iy in range(ny):
        cy = min_y + (iy + 0.5) * dy
        for ix in range(nx):
            cx = min_x + (ix + 0.5) * dx
            if not room_geometry.contains_point(cx, cy):
                continue
            if is_point_within_distance_to_segments(cx, cy, segments, w):
                points.append(CalculationPoint(cx, cy, plane_z, is_inside=True, calc_height=calc_height,
                                               normal=(0.0, 0.0, 1.0), cell_area=cell_area))
    return points


def parse_area_geometry(geom):
    """
    Parses user input geometry into (polygon_vertices, bounding_box, description_string).
    Supports:
    - dict: {"x": x, "y": y, "width": w, "height": h}
            {"min_x": x0, "min_y": y0, "max_x": x1, "max_y": y1}
            {"points": [(x0,y0), ...]} or {"vertices": [...]}
    - list/tuple of (x, y) coordinates: [(x0, y0), (x1, y1), ...]
    - tuple of 4 numbers: (min_x, min_y, max_x, max_y)
    Returns (poly, bbox, desc).
    """
    if geom is None:
        return None, None, u""

    if isinstance(geom, dict):
        if "width" in geom and "height" in geom:
            x = float(geom.get("x", 0.0))
            y = float(geom.get("y", 0.0))
            w = float(geom["width"])
            h = float(geom["height"])
            poly = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
            bbox = (x, y, x + w, y + h)
            desc = u"Rechteck {:.2f} x {:.2f} m bei (x={:.2f}, y={:.2f})".format(w, h, x, y)
            return poly, bbox, desc
        elif "min_x" in geom:
            x0 = float(geom["min_x"])
            y0 = float(geom["min_y"])
            x1 = float(geom["max_x"])
            y1 = float(geom["max_y"])
            poly = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            bbox = (x0, y0, x1, y1)
            desc = u"Rechteck {:.2f} x {:.2f} m bei (x={:.2f}, y={:.2f})".format(x1 - x0, y1 - y0, x0, y0)
            return poly, bbox, desc
        elif "points" in geom or "vertices" in geom or "boundary" in geom:
            raw_pts = geom.get("points") or geom.get("vertices") or geom.get("boundary")
            poly = [(float(p[0]), float(p[1])) for p in raw_pts]
            min_x = min(p[0] for p in poly)
            min_y = min(p[1] for p in poly)
            max_x = max(p[0] for p in poly)
            max_y = max(p[1] for p in poly)
            bbox = (min_x, min_y, max_x, max_y)
            desc = u"Polygon mit {} Punkten ({:.2f} x {:.2f} m)".format(len(poly), max_x - min_x, max_y - min_y)
            return poly, bbox, desc

    if isinstance(geom, (list, tuple)):
        if len(geom) == 4 and all(isinstance(v, (int, float)) for v in geom):
            x0, y0, x1, y1 = float(geom[0]), float(geom[1]), float(geom[2]), float(geom[3])
            poly = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            bbox = (x0, y0, x1, y1)
            desc = u"Rechteck {:.2f} x {:.2f} m bei (x={:.2f}, y={:.2f})".format(x1 - x0, y1 - y0, x0, y0)
            return poly, bbox, desc
        elif len(geom) >= 3 and all(isinstance(p, (list, tuple)) and len(p) >= 2 for p in geom):
            poly = [(float(p[0]), float(p[1])) for p in geom]
            min_x = min(p[0] for p in poly)
            min_y = min(p[1] for p in poly)
            max_x = max(p[0] for p in poly)
            max_y = max(p[1] for p in poly)
            bbox = (min_x, min_y, max_x, max_y)
            desc = u"Polygon mit {} Punkten ({:.2f} x {:.2f} m)".format(len(poly), max_x - min_x, max_y - min_y)
            return poly, bbox, desc

    return None, None, u""


def generate_area_points_from_geom(geom, calc_height=0.75, grid_step=0.50, normal=(0.0, 0.0, 1.0)):
    """
    Generates calculation points for an explicit area geometry.
    Grid cells are centered, and points outside the polygon are filtered out.
    """
    poly, bbox, _ = parse_area_geometry(geom)
    if not poly or not bbox:
        return []

    min_x, min_y, max_x, max_y = bbox
    w = max_x - min_x
    l = max_y - min_y
    if w <= 1e-4 or l <= 1e-4:
        return []

    step = max(MIN_GRID_SPACING, float(grid_step))
    nx = max(1, int(math.ceil(w / step)))
    ny = max(1, int(math.ceil(l / step)))
    dx = w / float(nx)
    dy = l / float(ny)
    cell_area = dx * dy

    points = []
    for iy in range(ny):
        cy = min_y + (iy + 0.5) * dy
        for ix in range(nx):
            cx = min_x + (ix + 0.5) * dx
            if point_in_polygon(cx, cy, poly):
                points.append(CalculationPoint(cx, cy, calc_height, is_inside=True,
                                               calc_height=calc_height, normal=normal,
                                               cell_area=cell_area))
    return points


def generate_background_area_points(room_geometry, surrounding_geometry=None, grid_step=0.50, strip_width=3.0):
    """
    EN 12464-1:2021 5.3.5: Hintergrundbereich (horizontal auf Bodenhöhe z=0.0 m).
    Streifen von mindestens 3 m Breite angrenzend an den Umgebungsbereich bis zur Raumgrenze.
    Wenn keine explizite Teil-Aufgaben/Umgebungsfläche vorliegt (Aufgabenfläche belegt gesamten Raum),
    entfällt der Hintergrundbereich normativ und es werden keine Punkte erzeugt.
    """
    if surrounding_geometry is None:
        # Aufgabenfläche belegt gesamten Raum -> Hintergrundbereich entfällt normativ
        return []

    surr_poly, surr_bbox, _ = parse_area_geometry(surrounding_geometry)
    if not surr_poly or not surr_bbox:
        return []

    # Bounding box expanded by strip_width (min. 3.0 m)
    sw = max(0.50, float(strip_width))
    s_min_x, s_min_y, s_max_x, s_max_y = surr_bbox
    bg_min_x = s_min_x - sw
    bg_min_y = s_min_y - sw
    bg_max_x = s_max_x + sw
    bg_max_y = s_max_y + sw

    # Clip with room bounding box
    r_min_x, r_min_y, r_max_x, r_max_y = room_geometry.bounding_box
    eval_min_x = max(r_min_x, bg_min_x)
    eval_min_y = max(r_min_y, bg_min_y)
    eval_max_x = min(r_max_x, bg_max_x)
    eval_max_y = min(r_max_y, bg_max_y)

    w = eval_max_x - eval_min_x
    l = eval_max_y - eval_min_y
    if w <= 1e-4 or l <= 1e-4:
        return []

    step = max(MIN_GRID_SPACING, float(grid_step))
    nx = max(1, int(math.ceil(w / step)))
    ny = max(1, int(math.ceil(l / step)))
    dx = w / float(nx)
    dy = l / float(ny)
    cell_area = dx * dy
    level_elev = getattr(room_geometry, "level_elevation", 0.0)

    points = []
    for iy in range(ny):
        cy = eval_min_y + (iy + 0.5) * dy
        for ix in range(nx):
            cx = eval_min_x + (ix + 0.5) * dx
            if not room_geometry.contains_point(cx, cy):
                continue
            # Point must be OUTSIDE the surrounding area polygon
            if point_in_polygon(cx, cy, surr_poly):
                continue
            # Point must be WITHIN distance sw to the surrounding boundary
            d_to_surr = min_distance_to_polygon_boundary(cx, cy, surr_poly)
            if d_to_surr <= sw + 1e-4:
                points.append(CalculationPoint(cx, cy, level_elev, is_inside=True,
                                               calc_height=0.0, normal=(0.0, 0.0, 1.0),
                                               cell_area=cell_area))
    return points


def generate_ceiling_points(room_geometry, ceiling_height, grid_step=None, wall_zone=0.50, grid_profile=None):
    """
    EN 12464-1:2021 5.3.6: Decke (horizontal nach unten blickend, Normal (0, 0, -1)).
    Randstreifen von 0.5 m zulässig nach 5.4.
    Berechnung der Rasterabstände nach EN 12464-1:2021 Abschnitt 5.4 (GridProfile).
    """
    w = max(0.0, float(wall_zone))
    min_x, min_y, max_x, max_y = room_geometry.bounding_box
    eval_w = max(0.1, (max_x - min_x) - 2.0 * w)
    eval_l = max(0.1, (max_y - min_y) - 2.0 * w)

    if grid_profile is not None:
        profile = grid_profile
    else:
        profile = GridProfile(wall_zone_offset=w, custom_spacing=grid_step)

    grid_info = profile.compute_grid_dimensions(eval_w, eval_l)
    nx = grid_info["nx"]
    ny = grid_info["ny"]
    dx = grid_info["delta_x"]
    dy = grid_info["delta_y"]
    cell_area = dx * dy
    level_elev = getattr(room_geometry, "level_elevation", 0.0)
    plane_z = level_elev + float(ceiling_height)

    segments = []
    if w > 1e-4 and room_geometry.outer_boundary:
        poly = room_geometry.outer_boundary
        n_poly = len(poly)
        for i in range(n_poly):
            ax, ay = poly[i]
            bx, by = poly[(i + 1) % n_poly]
            seg_dx = bx - ax
            seg_dy = by - ay
            l2 = seg_dx * seg_dx + seg_dy * seg_dy
            segments.append((ax, ay, bx, by, seg_dx, seg_dy, l2))

    points = []
    start_x = (min_x + w) + 0.5 * dx
    start_y = (min_y + w) + 0.5 * dy
    for iy in range(ny):
        cy = start_y + iy * dy
        for ix in range(nx):
            cx = start_x + ix * dx
            if not room_geometry.contains_point(cx, cy):
                continue
            if segments and is_point_within_distance_to_segments(cx, cy, segments, w):
                continue
            points.append(CalculationPoint(cx, cy, plane_z, is_inside=True, calc_height=ceiling_height,
                                           normal=(0.0, 0.0, -1.0), cell_area=cell_area))
    return points


def generate_wall_points(room_geometry, room_height, grid_step=None, wall_zone=0.50, grid_profile=None):
    """
    EN 12464-1:2021 5.3.6: Wände (vertikale Normalen nach innen).
    Randstreifen von 0.5 m zulässig nach 5.4.
    Berechnung der Rasterabstände nach EN 12464-1:2021 Abschnitt 5.4:
    Für jede Wandfläche bestimmt das Seitenverhältnis die relevante Abmessung d
    (längere Seite bei Ratio < 2, kürzere Seite bei Ratio >= 2).
    """
    w = max(0.0, float(wall_zone))
    level_elev = getattr(room_geometry, "level_elevation", 0.0)
    h_eval = max(0.1, room_height - 2.0 * w)

    poly = getattr(room_geometry, "outer_boundary", [])
    if not poly or len(poly) < 3:
        return []

    if grid_profile is not None:
        profile = grid_profile
    else:
        profile = GridProfile(wall_zone_offset=w, custom_spacing=grid_step)

    mode = getattr(profile, "n_rounding", "up").lower()
    custom_step = getattr(profile, "custom_spacing", None) or grid_step

    points = []
    n = len(poly)
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        edge_len = math.hypot(bx - ax, by - ay)
        if edge_len <= 2.0 * w:
            continue
        eval_len = edge_len - 2.0 * w

        if custom_step is not None and custom_step > 0.0:
            step = float(custom_step)
            if mode == "up":
                ns = max(1, int(math.ceil(eval_len / step - 1e-9)))
                nz = max(1, int(math.ceil(h_eval / step - 1e-9)))
            else:
                ns = max(1, int(math.floor(eval_len / step + 0.5 + 1e-9)))
                nz = max(1, int(math.floor(h_eval / step + 0.5 + 1e-9)))
            ds = eval_len / float(ns)
            dz = h_eval / float(nz)
        else:
            # EN 12464-1:2021 Abschnitt 5.4
            longer = max(eval_len, h_eval)
            shorter = min(eval_len, h_eval)
            ratio = longer / shorter if shorter > 1e-6 else 1.0
            d = shorter if ratio >= 2.0 else longer
            p = min(10.0, 0.2 * math.pow(5.0, math.log10(max(0.05, d))))

            if mode == "up":
                nd = max(1, int(math.ceil(d / p - 1e-9)))
            else:
                nd = max(1, int(math.floor(d / p + 0.5 + 1e-9)))
            delta = d / float(nd)

            other = eval_len if d == h_eval else h_eval
            if mode == "up":
                n_other = max(1, int(math.ceil(other / delta - 1e-9)))
            else:
                n_other = max(1, int(math.floor(other / delta + 0.5 + 1e-9)))
            delta_other = other / float(n_other)

            if d == h_eval:
                nz = nd
                dz = delta
                ns = n_other
                ds = delta_other
            else:
                ns = nd
                ds = delta
                nz = n_other
                dz = delta_other

        ux = (bx - ax) / edge_len
        uy = (by - ay) / edge_len
        nx_in = -uy
        ny_in = ux

        cell_area = ds * dz
        for iz in range(nz):
            pz = level_elev + w + (iz + 0.5) * dz
            for is_idx in range(ns):
                s_dist = w + (is_idx + 0.5) * ds
                px = ax + s_dist * ux + 0.01 * nx_in
                py = ay + s_dist * uy + 0.01 * ny_in
                points.append(CalculationPoint(px, py, pz, is_inside=True, calc_height=pz - level_elev,
                                               normal=(nx_in, ny_in, 0.0), cell_area=cell_area))
    return points


__all__ = [
    'GridProfile',
    'compute_room_min_dimension',
    'generate_calculation_grid',
    'generate_surrounding_area_points',
    'parse_area_geometry',
    'generate_area_points_from_geom',
    'generate_background_area_points',
    'generate_ceiling_points',
    'generate_wall_points',
]

from .geometry import is_point_within_distance_to_segments, min_distance_to_polygon_boundary
