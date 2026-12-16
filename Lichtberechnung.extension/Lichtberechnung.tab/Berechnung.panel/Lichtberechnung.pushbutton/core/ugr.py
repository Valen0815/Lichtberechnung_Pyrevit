# -*- coding: utf-8 -*-
"""
core/ugr.py
Blendungsbewertung nach dem UGR-Verfahren (Unified Glare Rating, CIE 117:1995 / CIE 190:2010,
DIN EN 12464-1:2021 Abschnitt 4.6).

Methode (punktweise, nicht Tabellenverfahren):
    UGR = 8 * log10( 0.25 / Lb * SUM( L^2 * omega / p^2 ) )

    L      Leuchtdichte der Leuchte in Richtung Beobachter  [cd/m2]   L = I(C, gamma) / A_p
    A_p    projizierte leuchtende Flaeche                    [m2]      A_p = A_leuchtend * cos(gamma)
    omega  Raumwinkel der Leuchte am Beobachterauge          [sr]      omega = A_p / r^2
    Lb     Hintergrundleuchtdichte                           [cd/m2]   Lb = E_ind,Auge / pi
    p      Guth-Positionsindex nach Einhorn
           ln p = (35.2 - 0.31889*t - 1.22*exp(-2t/9)) * 1e-3 * s
                  + (21 + 0.26667*t - 0.002963*t^2) * 1e-5 * s^2
           s: Winkel zwischen Blickrichtung und Richtung Auge->Leuchte [Grad]
           t: Verdrehwinkel der Ebene (Blickrichtung, Leuchte) gegen die Vertikalebene
              durch die Blickrichtung [Grad]  (Leuchte direkt ueber der Blicklinie: t = 0)

Modellannahmen / Grenzen (werden im Ergebnis als Hinweise ausgegeben):
    - Leuchtende Flaeche = Rechteck bzw. Kreis aus den LDT-Kopfdaten (Laenge/Breite in mm),
      waagerecht liegend, plus leuchtende Seitenflaechen aus den Hoehen je C-Ebene (C0/C90/C180/C270).
      Projizierte Flaeche A_p = A_unten * cos(gamma) + Seitenflaechen * sin(gamma) * Richtungsanteil.
      Fehlen die Flaechenangaben, wird die Leuchte nicht bewertet.
    - Blickrichtung waagerecht; Beobachter auf einem Raster in Augenhoehe, 4 Blickrichtungen
      (+X, +Y, -X, -Y). Massgebend ist der ungünstigste Wert.
    - Nur Leuchten vor dem Beobachter (s <= 90 Grad) werden einbezogen.
    - Hintergrundleuchtdichte aus der indirekten Vertikalbeleuchtungsstaerke am Auge (Radiosity).
      Untergrenze Lb >= LB_MIN, um Divisionen durch sehr kleine Werte zu vermeiden.
    - Streifwinkel: cos(gamma) wird auf COS_GAMMA_MIN begrenzt.
    - Berechnet im Neuzustand (ohne Wartungsfaktor, UGR_INITIAL_STATE), wie das Tabellenverfahren nach
      CIE 117/190 mit dem Bemessungslichtstrom; der Neuzustand ist der ungünstigere Fall. Mit Wartungsfaktor
      läge der Wert um 8*log10(MF) niedriger (MF 0,80: -0,8; MF 0,70: -1,2).
    - Kein Ersatz fuer das Tabellenverfahren mit Standardbeobachterpositionen (4H/8H usw.).
"""

import math

from .models import CalculationPoint
from .radiosity import compute_radiosity_indirect_on_points
from .config import ASR_REFERENCE_PLANES

# UGR im Neuzustand (ohne Wartungsfaktor). False = Betriebszustand mit Wartungsfaktor wie Em.
UGR_INITIAL_STATE = True

LB_MIN = 10.0              # cd/m2, Untergrenze Hintergrundleuchtdichte
COS_GAMMA_MIN = math.cos(math.radians(85.0))
MAX_OBSERVER_POINTS = 36
OBSERVER_WALL_DISTANCE = 0.5   # m

VIEW_DIRECTIONS = [
    (u"0° (+X)", (1.0, 0.0)),
    (u"90° (+Y)", (0.0, 1.0)),
    (u"180° (-X)", (-1.0, 0.0)),
    (u"270° (-Y)", (0.0, -1.0)),
]


def guth_position_index(sigma_deg, tau_deg):
    """Positionsindex p nach Einhorn (Naeherung der Guth-Tabelle)."""
    s = float(sigma_deg)
    t = float(tau_deg)
    ln_p = ((35.2 - 0.31889 * t - 1.22 * math.exp(-2.0 * t / 9.0)) * 1e-3 * s
            + (21.0 + 0.26667 * t - 0.002963 * t * t) * 1e-5 * s * s)
    return math.exp(ln_p)


def luminous_area_m2(photometric_data):
    """Leuchtende Flaeche in m2 aus den LDT-Kopfdaten (mm). 0.0 wenn nicht angegeben."""
    if photometric_data is None:
        return 0.0
    length = float(getattr(photometric_data, "luminous_length", 0.0) or 0.0) / 1000.0
    width = float(getattr(photometric_data, "luminous_width", 0.0) or 0.0) / 1000.0
    if length <= 0.0:
        return 0.0
    if width <= 0.0:
        return math.pi * (length / 2.0) ** 2   # Breite 0 => kreisfoermig, Laenge = Durchmesser
    return length * width


def projected_luminous_area(photometric_data, c_deg, cos_g):
    """
    Projizierte leuchtende Flaeche [m2] in Richtung (C, gamma) im Leuchtenkoordinatensystem.
    Unterseite (Laenge entlang C90-C270, Breite entlang C0-C180) mal cos(gamma) plus die leuchtenden
    Seitenflaechen nach den LDT-Hoehen je C-Ebene mal sin(gamma) und ihrem Anteil in Blickrichtung.
    """
    pd = photometric_data
    area = luminous_area_m2(pd)
    if area <= 0.0:
        return 0.0
    cos_g = max(-1.0, min(1.0, float(cos_g)))
    sin_g = math.sqrt(max(0.0, 1.0 - cos_g * cos_g))
    a_p = area * max(cos_g, COS_GAMMA_MIN)
    length = float(getattr(pd, "luminous_length", 0.0) or 0.0) / 1000.0
    width = float(getattr(pd, "luminous_width", 0.0) or 0.0) / 1000.0
    h0 = float(getattr(pd, "luminous_height_c0", 0.0) or 0.0) / 1000.0
    h90 = float(getattr(pd, "luminous_height_c90", 0.0) or 0.0) / 1000.0
    h180 = float(getattr(pd, "luminous_height_c180", 0.0) or 0.0) / 1000.0
    h270 = float(getattr(pd, "luminous_height_c270", 0.0) or 0.0) / 1000.0
    if sin_g <= 0.0 or (h0 + h90 + h180 + h270) <= 0.0:
        return a_p
    if width <= 0.0:
        # runde Leuchte: Zylindermantel, projiziert Durchmesser x Hoehe
        return a_p + length * max(h0, h90, h180, h270) * sin_g
    c = math.radians(float(c_deg))
    cc = math.cos(c)
    sc = math.sin(c)
    side = (length * h0 * max(0.0, cc) + length * h180 * max(0.0, -cc)
            + width * h90 * max(0.0, sc) + width * h270 * max(0.0, -sc))
    return a_p + side * sin_g


def _local_angles(luminaire, dx, dy, dz):
    """C/gamma (Grad) der Richtung (dx,dy,dz) = Auge - Leuchte im Leuchtenkoordinatensystem."""
    r = math.sqrt(dx * dx + dy * dy + dz * dz)
    R = luminaire.get_rotation_matrix()
    dl_x = R[0][0] * dx + R[1][0] * dy + R[2][0] * dz
    dl_y = R[0][1] * dx + R[1][1] * dy + R[2][1] * dz
    dl_z = R[0][2] * dx + R[1][2] * dy + R[2][2] * dz
    cos_g = max(-1.0, min(1.0, -dl_z / r))
    gamma = math.degrees(math.acos(cos_g))
    c_deg = math.degrees(math.atan2(dl_y, dl_x)) % 360.0
    return c_deg, gamma, cos_g, r


def _sigma_tau(view, d):
    """sigma, tau (Grad) fuer horizontale Blickrichtung view=(vx,vy,0) und Vektor Auge->Leuchte d."""
    dlen = math.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2)
    dot = view[0] * d[0] + view[1] * d[1]
    cos_s = max(-1.0, min(1.0, dot / dlen))
    sigma = math.degrees(math.acos(cos_s))
    # Anteil von d senkrecht zur Blickrichtung
    px = d[0] - dot * view[0]
    py = d[1] - dot * view[1]
    pz = d[2]
    plen = math.sqrt(px * px + py * py + pz * pz)
    if plen < 1e-9:
        return sigma, 0.0
    tau = math.degrees(math.acos(max(0.0, min(1.0, abs(pz) / plen))))
    return sigma, tau


def ugr_at_observer(eye, view_xy, luminaires, lb, mf=1.0):
    """
    UGR fuer einen Beobachter.
    :param eye: (x, y, z) Augenposition in m
    :param view_xy: (vx, vy) Einheitsvektor der waagerechten Blickrichtung
    :param luminaires: Leuchten mit Photometrie (Flaechen > 0)
    :param lb: Hintergrundleuchtdichte [cd/m2]
    :return: (ugr, anzahl_beitragender_leuchten)
    """
    lb = max(LB_MIN, float(lb))
    view = (view_xy[0], view_xy[1], 0.0)
    total = 0.0
    used = 0
    for lum in luminaires:
        pd = lum.photometric_data
        area = luminous_area_m2(pd)
        if area <= 0.0:
            continue
        # Vektor Auge -> Leuchte
        d = (lum.x - eye[0], lum.y - eye[1], lum.z - eye[2])
        if d[0] ** 2 + d[1] ** 2 + d[2] ** 2 < 1e-6:
            continue
        sigma, tau = _sigma_tau(view, d)
        if sigma > 90.0:
            continue
        c_deg, gamma, cos_g, r = _local_angles(lum, -d[0], -d[1], -d[2])
        if cos_g <= 0.0:
            continue   # Beobachter oberhalb der Leuchtebene
        intensity = pd.get_intensity(c_deg, gamma, target_flux=lum.luminous_flux) * mf
        if intensity <= 0.0:
            continue
        a_p = projected_luminous_area(pd, c_deg, cos_g)
        l_lum = intensity / a_p
        omega = a_p / (r * r)
        p = guth_position_index(sigma, tau)
        total += (l_lum * l_lum * omega) / (p * p)
        used += 1
    if total <= 0.0:
        return 0.0, 0
    return 8.0 * math.log10(0.25 / lb * total), used


def _observer_positions(room_geometry):
    outer = getattr(room_geometry, "outer_boundary", None) or []
    if not outer:
        return []
    xs = [p[0] for p in outer]
    ys = [p[1] for p in outer]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    m = OBSERVER_WALL_DISTANCE
    w = max(0.0, x1 - x0 - 2 * m)
    h = max(0.0, y1 - y0 - 2 * m)
    step = max(1.0, max(w, h) / 5.0)
    nx = int(w / step) + 1
    ny = int(h / step) + 1
    # zentriert im Innenbereich
    ox = x0 + m + (w - (nx - 1) * step) / 2.0
    oy = y0 + m + (h - (ny - 1) * step) / 2.0
    pts = []
    for i in range(nx):
        for j in range(ny):
            x, y = ox + i * step, oy + j * step
            if room_geometry.contains_point(x, y):
                pts.append((x, y))
    if not pts:
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        if room_geometry.contains_point(cx, cy):
            pts.append((cx, cy))
    return pts[:MAX_OBSERVER_POINTS * 2]


def calculate_ugr(room_geometry, luminaires, settings, mf, patches, include_inter,
                  indirect_method, default_e_ind, limit=None):
    """
    Berechnet den ungünstigsten UGR-Wert im Raum.
    :return: dict (siehe Schluessel unten); immer JSON-serialisierbar.
    """
    posture = getattr(settings, "work_posture", "sitting") if settings else "sitting"
    plane = ASR_REFERENCE_PLANES.get(posture, ASR_REFERENCE_PLANES["sitting"])
    eye_z = plane.get("ev") or 1.60

    notes = []
    with_area = [l for l in luminaires if luminous_area_m2(l.photometric_data) > 0.0
                 and l.has_photometric_data]
    without_area = [l for l in luminaires if l not in with_area]
    out = {
        "available": False, "max": None, "limit": limit, "met": None,
        "position": None, "direction": None, "eye_height": eye_z,
        "observers": 0, "luminaires_used": len(with_area),
        "luminaires_without_area": len(without_area), "notes": notes,
    }
    if not with_area:
        notes.append(u"UGR nicht ermittelbar: Keine Leuchte mit leuchtender Fläche (LDT-Kopfdaten Länge/Breite) vorhanden.")
        return out
    if without_area:
        types = sorted(set(u"{} : {}".format(l.family_name or u"?", l.type_name or u"?") for l in without_area))
        notes.append(u"{} Leuchte(n) ohne Angabe der leuchtenden Fläche im UGR nicht berücksichtigt "
                     u"(UGR ggf. unterschätzt): {}".format(len(without_area), u"; ".join(types)))
    if any(getattr(l.photometric_data, "is_synthetic", False) for l in with_area):
        notes.append(u"UGR basiert teilweise auf Ersatz-Photometrie und ist nicht nachweisfähig.")

    positions = _observer_positions(room_geometry)
    if not positions:
        notes.append(u"UGR nicht ermittelbar: Kein gültiger Beobachterstandort im Raum.")
        return out

    outer_poly = getattr(room_geometry, "outer_boundary", None)
    # Neuzustand: Leuchtdichten ohne Wartungsfaktor; die Hintergrundleuchtdichte (aus Radiosity mit
    # Wartungsfaktor) wird entsprechend auf den Neuwert zurückgerechnet.
    initial = bool(UGR_INITIAL_STATE) and mf is not None and float(mf) > 0.0
    lum_mf = 1.0 if initial else mf
    lb_scale = (1.0 / float(mf)) if initial else 1.0
    worst = None
    for (px, py) in positions:
        for dir_name, (vx, vy) in VIEW_DIRECTIONS:
            # Hintergrundleuchtdichte aus indirekter Vertikalbeleuchtungsstaerke am Auge
            if not include_inter or indirect_method == "none":
                e_ind = 0.0
            elif patches and indirect_method == "radiosity":
                eye_pt = CalculationPoint(px, py, eye_z, normal=(vx, vy, 0.0))
                e_ind = compute_radiosity_indirect_on_points([eye_pt], patches, outer_poly)[0]
            else:
                e_ind = (default_e_ind or 0.0) * 0.5
            lb = e_ind * lb_scale / math.pi
            ugr, used = ugr_at_observer((px, py, eye_z), (vx, vy), with_area, lb, mf=lum_mf)
            if worst is None or ugr > worst["ugr"]:
                worst = {"ugr": ugr, "x": px, "y": py, "dir": dir_name, "lb": max(LB_MIN, lb)}

    out["available"] = True
    out["observers"] = len(positions) * len(VIEW_DIRECTIONS)
    out["max"] = round(worst["ugr"], 1)
    out["position"] = (round(worst["x"], 2), round(worst["y"], 2))
    out["direction"] = worst["dir"]
    out["lb"] = round(worst["lb"], 1)
    out["initial_state"] = initial
    if limit is not None:
        out["met"] = bool(out["max"] <= float(limit) + 1e-9)
    notes.append(u"Punktweise UGR-Berechnung nach CIE 117/190 (Einhorn-Positionsindex), Beobachterraster in "
                 u"Augenhöhe {:.2f} m, 4 Blickrichtungen, ungünstigster Wert; kein Tabellenverfahren mit "
                 u"Standardbeobachtern; {}.".format(
                     eye_z, u"im Neuzustand ohne Wartungsfaktor" if initial else u"mit Wartungsfaktor"))
    return out
