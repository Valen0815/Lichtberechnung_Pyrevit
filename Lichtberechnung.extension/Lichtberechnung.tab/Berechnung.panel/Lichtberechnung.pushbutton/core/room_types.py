# -*- coding: utf-8 -*-
"""
core/room_types.py
Raumtyp-Katalog (config/room_types.json):
- automatische Zuordnung Raumname -> Raumtyp über Schlagwörter
- Übertragung der Normanforderungen eines Raumtyps (EN 12464-1 bzw. ASR A3.4)
  auf die Berechnungseinstellungen

Revit-unabhängig. Läuft unter IronPython 2.7 und CPython 3.
"""

import io
import json
import re

from .config import NORM_REQUIREMENTS_EN, NORM_REQUIREMENTS_ASR

ASR_PROFILE = "ASR_A3.4"
ASR_FALLBACK_ROW = "ALLG"

_UMLAUTS = ((u"ä", u"ae"), (u"ö", u"oe"), (u"ü", u"ue"), (u"ß", u"ss"))
_NON_ALNUM = re.compile(u"[^a-z0-9]+")


def normalize_name(text):
    """
    Normalizes a room name or keyword for matching:
    lower case, umlauts -> ae/oe/ue/ss, all separators -> single blank,
    padded with one blank on each side (' herren wc 1 01 ').
    """
    t = (text or u"").lower()
    for a, b in _UMLAUTS:
        t = t.replace(a, b)
    t = _NON_ALNUM.sub(u" ", t).strip()
    return u" " + t + u" "


def load_catalog(path):
    """Loads the room type categories from room_types.json. Returns a list of category dicts."""
    with io.open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("categories", [])


def _keyword_matches(norm_name, keyword):
    kw = normalize_name(keyword).strip()
    if not kw:
        return 0
    if len(kw) <= 3:
        # Short abbreviations (WC, TH, ELT) only as separate word
        hit = (u" " + kw + u" ") in norm_name
    else:
        hit = kw in norm_name
    return len(kw) if hit else 0


def find_room_type(room_name, categories):
    """
    Finds the best matching room type for a room name.
    The longest matching keyword wins; on equal length the first type in the catalog.

    :return: (cat_idx, type_idx) or None if no keyword matches
    """
    norm = normalize_name(room_name)
    if not norm.strip():
        return None
    best = None
    best_score = 0
    for c_idx, cat in enumerate(categories or []):
        for t_idx, rt in enumerate(cat.get("types", [])):
            for kw in rt.get("keywords", []) or []:
                score = _keyword_matches(norm, kw)
                if score > best_score:
                    best_score = score
                    best = (c_idx, t_idx)
    return best


def find_type_by_name(categories, category_name, type_name):
    """Returns (cat_idx, type_idx) for stored names, or None."""
    if not type_name:
        return None
    for c_idx, cat in enumerate(categories or []):
        if category_name and cat.get("name") != category_name:
            continue
        for t_idx, rt in enumerate(cat.get("types", [])):
            if rt.get("name") == type_name:
                return (c_idx, t_idx)
    return None


def en_row_for(room_type):
    key = (room_type or {}).get("en_row")
    return key, (NORM_REQUIREMENTS_EN.get(key) if key else None)


def asr_row_for(room_type):
    key = (room_type or {}).get("asr_row") or ASR_FALLBACK_ROW
    row = NORM_REQUIREMENTS_ASR.get(key)
    if row is None:
        key = ASR_FALLBACK_ROW
        row = NORM_REQUIREMENTS_ASR.get(key, {})
    return key, row


def norm_row_label(key, normative_profile=None):
    """
    Human readable reference of a requirement row for reports:
    'Tab. 34.2' for numbered rows, otherwise 'Verkehrszonen: Verkehrsflächen und Flure'.
    """
    if not key:
        return u"-"
    if normative_profile == ASR_PROFILE:
        row = NORM_REQUIREMENTS_ASR.get(key, {})
        if row.get("ref") and row.get("ref") != u"–":
            return u"Anhang 3 Nr. {}".format(row.get("ref"))
        return row.get("name", key)
    row = NORM_REQUIREMENTS_EN.get(key, {})
    if row.get("ref"):
        return u"Tab. {}".format(row.get("ref"))
    if row.get("area") and row.get("name"):
        return u"{}: {}".format(row.get("area"), row.get("name"))
    return row.get("name", key)


def room_type_requirements(room_type, normative_profile):
    """
    Settings values that follow from a room type and the normative profile:
    norm_table_row, target_illuminance, target_u0, wall/ceiling/cylindrical targets,
    target_ev (ASR) and whether the EN values have been verified.

    :param room_type: room type dict from room_types.json
    :param normative_profile: 'EN12464-1:2021' or 'ASR_A3.4'
    :return: dict of CalculationSettings keyword values
    """
    rt = room_type or {}
    req = {"room_type": rt.get("name", u"")}
    type_lux = float(rt.get("target_lux", 500.0))

    en_key, en_row = en_row_for(rt)
    if en_row:
        req["target_u0"] = float(en_row.get("target_u0") or rt.get("target_u0") or 0.40)
        req["target_em_wall"] = float(en_row.get("target_em_wall") or 0.0)
        req["target_em_ceiling"] = float(en_row.get("target_em_ceiling") or 0.0)
        req["target_em_cylindrical"] = float(en_row.get("target_em_cylindrical") or 0.0)
        req["requirements_verified"] = bool(en_row.get("verified", True))
    else:
        req["target_u0"] = float(rt.get("target_u0") or 0.40)
        req["requirements_verified"] = False

    if normative_profile == ASR_PROFILE:
        asr_key, asr_row = asr_row_for(rt)
        req["norm_table_row"] = asr_key
        req["target_ev"] = float(asr_row.get("target_ev") or 0.0)
        req["target_illuminance"] = float(asr_row.get("target_em") or type_lux)
    else:
        req["norm_table_row"] = en_key
        req["target_ev"] = 0.0
        req["target_illuminance"] = type_lux
    return req


def apply_room_type(settings, room_type, keep_user_targets=False):
    """
    Returns a copy of the settings with the requirements of the room type.

    :param keep_user_targets: keep target_illuminance and target_u0 of the settings
        (values the user can edit in the UI); all other requirement values always
        come from the room type, so outdated stored values are replaced.
    """
    req = room_type_requirements(room_type, getattr(settings, "normative_profile", None))
    if keep_user_targets:
        req.pop("target_illuminance", None)
        req.pop("target_u0", None)
    return settings.clone(**req)


def settings_for_room_type(base_settings, room_type):
    """
    Settings for a room that has no stored settings of its own: calculation method
    options from base_settings, planning values (working plane, maintenance factor,
    reflectances, border zone) and requirements from the room type.
    """
    rt = room_type or {}
    # Raumbezogene Angaben des Ausgangsraums (Teilflächen, Teilflächenbeleuchtung)
    # dürfen nicht auf andere Räume übertragen werden
    overrides = {
        "task_area_geometry": None,
        "surrounding_area_geometry": None,
        "background_area_geometry": None,
        "is_partial_area_lighting": False,
        # eigene Deckenhöhe gilt nur für den Raum, in dem sie eingegeben wurde
        "ceiling_height": None,
        "target_source": u"Raumtyp '{}'".format(rt.get("name", u"")),
    }
    for src, dst in (("calc_height", "calc_height"), ("maintenance_factor", "maintenance_factor"),
                     ("rho_ceiling", "rho_ceiling"), ("rho_walls", "rho_walls"),
                     ("rho_floor", "rho_floor"), ("wall_zone", "wall_zone_offset")):
        if rt.get(src) is not None:
            overrides[dst] = float(rt[src])
    if rt.get("calc_height") is not None:
        overrides["work_posture"] = work_posture_for_height(float(rt["calc_height"]))
    base = base_settings.clone(**overrides)
    return apply_room_type(base, rt, keep_user_targets=False)


def work_posture_for_height(calc_height):
    """Work posture matching a working plane height (same rule as the UI preset)."""
    if abs(calc_height - 0.85) < 0.05:
        return "standing"
    if calc_height <= 0.25:
        return "traffic"
    return "sitting"
