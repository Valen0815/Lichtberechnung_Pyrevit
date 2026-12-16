# -*- coding: utf-8 -*-
"""
core/ceiling.py
Deckenhöhe eines Raums (Höhe der Deckenunterseite über dem Fußboden) für die Berechnung.

Die Höhe des Revit-Raums (Raumbegrenzung) ist dafür oft unbrauchbar: MEP-Räume enden auf der
Rohdecke oder auf einer Standardhöhe von 2,44 m. Die Deckenhöhe wird deshalb aus der ersten
verfügbaren Quelle dieser Reihenfolge genommen:

  1. manual      eigener Wert für den Raum (Eingabe im Tool)
  2. parameter   Raumparameter, z. B. "Lichte Raumhöhe" (Name in settings.json)
  3. ceiling     Unterseite einer Decke im Modell oder in einem verknüpften Modell
  4. slab        Unterseite der Rohdecke (Geschossdecke) im Modell oder in einer Verknüpfung
  5. luminaires  Montagehöhe der Deckenleuchten im Raum (ohne Architekturmodell)
  6. room        Höhe des Revit-Raums

Die Quellen 2-4 ermittelt der Revit-Adapter und legt sie am RoomGeometry-Objekt ab
(ceiling_height, ceiling_source, ceiling_label); 1, 5 und 6 löst diese Datei auf.
Reine Python-Logik ohne Revit-Abhängigkeit.
"""

import math
import re

CEILING_MIN = 1.80   # m; niedrigere Werte gelten als unplausibel
CEILING_MAX = 30.0   # m

SOURCE_LABELS = {
    "manual": u"eigener Wert",
    "parameter": u"Raumparameter",
    "ceiling": u"Decke im Modell",
    "slab": u"Rohdecke im Modell",
    "luminaires": u"Montagehöhe der Deckenleuchten",
    "room": u"Höhe des Revit-Raums",
}

# Decke höher als die Rohdecke am selben Punkt (um mehr als das): gehört zum Geschoss darüber
SLAB_TOLERANCE = 0.05

# Leuchte über der Decke: ab dieser Überschreitung gibt es einen Hinweis
LUMINAIRE_ABOVE_CEILING_TOLERANCE = 0.02


def is_plausible(h):
    try:
        h = float(h)
    except (TypeError, ValueError):
        return False
    return CEILING_MIN <= h <= CEILING_MAX


def parse_length_m(value):
    """
    Länge aus einem Text- oder Zahlenwert eines Raumparameters in Metern.
    Akzeptiert "3,00", "3.00 m", "300 cm", "3000 mm", "3000" (ohne Einheit ab 100 als mm).
    Gibt None zurück, wenn nichts Plausibles erkannt wird.
    """
    if value is None:
        return None
    if isinstance(value, (int, float)):
        v = float(value)
        unit = u""
    else:
        text = u"{}".format(value).strip().lower().replace(u" ", u" ")
        m = re.match(r"^([-+]?\d+(?:[.,]\d+)?)\s*(mm|cm|m)?\b", text)
        if not m:
            return None
        v = float(m.group(1).replace(u",", u"."))
        unit = m.group(2) or u""
    if unit == u"mm":
        v /= 1000.0
    elif unit == u"cm":
        v /= 100.0
    elif unit == u"" and v >= 100.0:
        v /= 1000.0
    return v if is_plausible(v) else None


def sample_points(room, n=3):
    """
    Stichpunkte im Grundriss für die Deckensuche: n x n Raster in der Mitte der Rasterzellen des
    umschließenden Rechtecks, nur Punkte im Raum. Bei schmalen oder verwinkelten Räumen ohne Treffer
    wird das Raster verfeinert; als letzte Möglichkeit der Mittelpunkt des Rechtecks.
    """
    min_x, min_y, max_x, max_y = room.bounding_box
    for k in (n, 2 * n + 1, 4 * n + 1):
        pts = []
        for i in range(k):
            for j in range(k):
                x = min_x + (i + 0.5) * (max_x - min_x) / k
                y = min_y + (j + 0.5) * (max_y - min_y) / k
                if room.contains_point(x, y):
                    pts.append((x, y))
        if pts:
            return pts
    return [((min_x + max_x) * 0.5, (min_y + max_y) * 0.5)]


def _median(values):
    vals = sorted(values)
    n = len(vals)
    if n == 0:
        return None
    mid = n // 2
    return vals[mid] if n % 2 else 0.5 * (vals[mid - 1] + vals[mid])


def ceiling_from_samples(ceiling_hits, slab_hits, sample_count):
    """
    Wertet die Treffer an den Stichpunkten eines Raums aus (Höhen relativ zum Fußboden, je Punkt die
    niedrigste Decke bzw. Rohdecke über der Mindesthöhe; None = kein Treffer).
    Eine Decke gilt, wenn sie mindestens die Hälfte der Stichpunkte überdeckt; sonst die Rohdecke.
    Eine Decke über der Rohdecke am selben Stichpunkt gehört zum Geschoss darüber und zählt nicht.
    :return: (höhe, quelle, abdeckung) oder (None, None, 0.0)
    """
    n = max(1, int(sample_count or 0))
    ceiling_hits = list(ceiling_hits or [])
    slab_hits = list(slab_hits or [])
    for i, h in enumerate(ceiling_hits):
        slab = slab_hits[i] if i < len(slab_hits) else None
        if h is not None and slab is not None and float(h) > float(slab) + SLAB_TOLERANCE:
            ceiling_hits[i] = None
    c = [float(h) for h in (ceiling_hits or []) if h is not None and is_plausible(h)]
    s = [float(h) for h in (slab_hits or []) if h is not None and is_plausible(h)]
    if c and len(c) * 2 >= n:
        return _median(c), "ceiling", len(c) / float(n)
    if s and len(s) * 2 >= n:
        return _median(s), "slab", len(s) / float(n)
    return None, None, 0.0


def ceiling_from_luminaires(room, luminaires):
    """
    Deckenhöhe aus der Montagehöhe der nach unten strahlenden Leuchten des Raums (Einfügepunkt bzw.
    Oberkante der Leuchtengeometrie), für Projekte ohne Architekturmodell. Größter plausibler Wert.
    """
    floor = float(getattr(room, "level_elevation", 0.0) or 0.0)
    best = None
    for lum in luminaires or []:
        if getattr(lum, "is_disabled", False) or not getattr(lum, "emit_downwards", True):
            continue
        tops = [getattr(lum, "body_top_z", None), getattr(lum, "insertion_z", None)]
        tops = [t for t in tops if t is not None]
        if not tops:
            continue
        h = max(tops) - floor
        if is_plausible(h) and (best is None or h > best):
            best = h
    return best


def resolve_ceiling_height(room, luminaires=None, manual=None):
    """
    Deckenhöhe für die Berechnung.
    :param room: RoomGeometry (Weltkoordinaten; level_elevation = Fußboden)
    :param luminaires: Leuchten des Raums (für Quelle 'luminaires')
    :param manual: eigener Wert des Raums in m oder None
    :return: (höhe, quelle, beschriftung)
    """
    if manual is not None and is_plausible(manual):
        return float(manual), "manual", SOURCE_LABELS["manual"]
    h = getattr(room, "ceiling_height", None)
    src = getattr(room, "ceiling_source", None)
    if h is not None and is_plausible(h) and src in ("parameter", "ceiling", "slab"):
        label = getattr(room, "ceiling_label", None) or SOURCE_LABELS[src]
        return float(h), src, label
    h = ceiling_from_luminaires(room, luminaires)
    if h is not None:
        return h, "luminaires", SOURCE_LABELS["luminaires"]
    room_h = float(getattr(room, "height", 2.80) or 2.80)
    return room_h, "room", SOURCE_LABELS["room"]


def luminaires_above_ceiling(luminaires, ceiling_z):
    """Leuchten, deren Lichtpunkt über der Deckenunterseite liegt (absolute Höhen)."""
    out = []
    for lum in luminaires or []:
        if getattr(lum, "is_disabled", False):
            continue
        if float(lum.z) > ceiling_z + LUMINAIRE_ABOVE_CEILING_TOLERANCE:
            out.append(lum)
    return out


def format_ceiling_info(height, label):
    """Anzeigetext, z. B. '3,00 m (Decke in ARC.rvt)'."""
    if height is None or (isinstance(height, float) and math.isnan(height)):
        return u"–"
    return u"{:.2f} m ({})".format(float(height), label or u"–")
