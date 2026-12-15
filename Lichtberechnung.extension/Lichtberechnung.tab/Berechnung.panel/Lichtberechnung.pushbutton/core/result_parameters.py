# -*- coding: utf-8 -*-
"""
core/result_parameters.py
Welche Ergebniswerte als Parameter in den MEP-Raum geschrieben werden (PLAN.md 3.2).

Die Parameternamen stehen in config/settings.json unter "result_parameters".
Ein leerer Name bedeutet: dieses Feld wird nicht geschrieben. Die mitgelieferte
Datei config/Lichtberechnung_SharedParameters.txt enthält passende gemeinsame
Parameter (Kategorie MEP-Räume als Projektparameter anlegen).

Keine Revit-Abhängigkeiten, Python 2.7 / IronPython kompatibel.
"""

from .status import (
    requirement_checks, all_requirements_met, ugr_value, room_status, status_label,
    STATUS_MET, STATUS_NOT_MET,
)

KIND_LUX = "lux"        # Beleuchtungsstärke (Zahl oder Revit-Typ Beleuchtungsstärke)
KIND_NUMBER = "number"  # einfache Zahl
KIND_TEXT = "text"

# Schlüssel, Art, Beschreibung (für Hinweise und die Parameterdatei)
RESULT_FIELDS = (
    ("em", KIND_LUX, u"Wartungswert der Beleuchtungsstärke Em (Sehaufgabe) in lx"),
    ("em_target", KIND_LUX, u"Sollwert Em in lx"),
    ("u0", KIND_NUMBER, u"Gleichmäßigkeit U0"),
    ("ugr", KIND_NUMBER, u"UGR (Maximalwert der Beobachterpositionen)"),
    ("status", KIND_TEXT, u"Erfüllt / Nicht erfüllt / Veraltet"),
    ("room_type", KIND_TEXT, u"Raumtyp der Berechnung"),
    ("issues", KIND_TEXT, u"Nicht erfüllte Anforderungen"),
    ("calculated_at", KIND_TEXT, u"Zeitpunkt der Berechnung"),
)

DEFAULT_RESULT_PARAMETERS = {
    "em": u"LB_Em",
    "em_target": u"LB_Em_Soll",
    "u0": u"LB_U0",
    "ugr": u"LB_UGR",
    "status": u"LB_Status",
    "room_type": u"LB_Raumtyp",
    "issues": u"LB_Hinweise",
    "calculated_at": u"LB_Berechnet_am",
}

MAX_TEXT_LENGTH = 250


def normalize_parameter_mapping(mapping):
    """Defaults updated with the configured names; unknown keys are ignored."""
    result = dict(DEFAULT_RESULT_PARAMETERS)
    if isinstance(mapping, dict):
        for key, _kind, _desc in RESULT_FIELDS:
            if key in mapping:
                name = mapping.get(key)
                result[key] = (name or u"").strip() if isinstance(name, (str, type(u""))) else u""
    return result


def _float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def has_result(room_vm):
    if getattr(room_vm, "is_deactivated", False):
        return False
    return getattr(room_vm, "result", None) is not None or bool(getattr(room_vm, "cached_summary", None))


def room_result_values(room_vm):
    """
    Values of one room, keyed like RESULT_FIELDS, or None if the room has no result.
    Works with a full result and with a result summary from the project file
    (room not loaded yet).
    """
    if not has_result(room_vm):
        return None
    result = getattr(room_vm, "result", None)
    if result is not None:
        checks = requirement_checks(result)
        code = room_status(result, False, getattr(room_vm, "room_type_missing", False))
        settings = getattr(result, "settings", None)
        target = getattr(settings, "target_illuminance", None)
        values = {
            "em": _float(getattr(result, "em", None)),
            "u0": _float(getattr(result, "u0", None)),
            "ugr": ugr_value(result),
            "room_type": getattr(settings, "room_type", None) or getattr(room_vm, "room_type_name", None),
            "calculated_at": getattr(result, "timestamp", None),
        }
    else:
        cached = room_vm.cached_summary
        summary = cached.get("summary") or {}
        checks = summary.get("checks") or []
        met = summary.get("all_met", cached.get("norm_met", cached.get("target_met", False)))
        code = STATUS_MET if met else STATUS_NOT_MET
        target = None
        values = {
            "em": _float(cached.get("em")),
            "u0": _float(cached.get("u0")),
            "ugr": _float(summary.get("ugr")),
            "room_type": summary.get("room_type") or getattr(room_vm, "room_type_name", None),
            "calculated_at": cached.get("timestamp"),
        }
    if target is None:
        target = _float(getattr(room_vm, "target_lux", None))
    values["em_target"] = _float(target)
    values["status"] = status_label(code)
    failed = [c.get("text", u"") for c in checks if not c.get("met")]
    issues = u"; ".join(t for t in failed if t)
    if len(issues) > MAX_TEXT_LENGTH:
        issues = issues[:MAX_TEXT_LENGTH - 1] + u"…"
    values["issues"] = issues
    return values


def parameter_assignments(room_vm, mapping):
    """
    List of (parameter_name, kind, value) for one room. Fields without a
    configured parameter name are left out. None if the room has no result.
    """
    values = room_result_values(room_vm)
    if values is None:
        return None
    mapping = normalize_parameter_mapping(mapping)
    out = []
    for key, kind, _desc in RESULT_FIELDS:
        name = mapping.get(key)
        if not name:
            continue
        out.append((name, kind, values.get(key)))
    return out


def format_text_value(kind, value):
    """Text for a text parameter (numbers with German decimal comma)."""
    if value is None:
        return u""
    if kind == KIND_TEXT:
        return value if isinstance(value, type(u"")) else u"{}".format(value)
    digits = 0 if kind == KIND_LUX else 2
    return (u"{:." + str(digits) + u"f}").format(float(value)).replace(u".", u",")
