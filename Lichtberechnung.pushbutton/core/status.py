# -*- coding: utf-8 -*-
"""
core/status.py
Einheitliche Bewertung eines Raumergebnisses (PLAN.md 3.4 / 3.6).

Raumliste, Mehrraum-Tabelle, Bericht und Projektdatei verwenden dieselbe
Definition von "erfüllt":
- Em und U0 der Sehaufgabe (bzw. des ganzen Raums, wenn keine Sehaufgabe definiert ist)
- weitere Bewertungsflächen mit normativer Anforderung (Umgebung, Hintergrund,
  Wand, Decke, zylindrisch), sofern nicht ausgelassen und nicht nur Vorschlag
- UGR, wenn berechnet und ein Grenzwert vorliegt
- Ev nach ASR A3.4, wenn ein Sollwert vorliegt

Keine Revit-Abhängigkeiten, Python 2.7 / IronPython kompatibel.
"""

STATUS_DEACTIVATED = "deactivated"
STATUS_MISSING_TYPE = "missing_type"
STATUS_NOT_CALCULATED = "not_calculated"
STATUS_OUTDATED = "outdated"
STATUS_MET = "met"
STATUS_NOT_MET = "not_met"

# Reihenfolge und Bezeichnung der Bewertungsflächen (außer Sehaufgabe)
_AREA_LABELS = (
    ("surrounding", u"Umgebung"),
    ("surrounding_room", u"Umgebung"),
    ("background", u"Hintergrund"),
    ("walls", u"Wand"),
    ("ceiling", u"Decke"),
    ("cylindrical", u"Ez"),
)


def _fmt(v, digits=0):
    try:
        return (u"{:." + str(digits) + u"f}").format(float(v)).replace(u".", u",")
    except (TypeError, ValueError):
        return u"–"


def _check(key, label, met, actual, target, op, digits=0):
    return {
        "key": key,
        "label": label,
        "met": bool(met),
        "actual": actual,
        "target": target,
        "text": u"{} {} {} {}".format(
            label, _fmt(actual, digits), op if met else {u"≥": u"<", u"≤": u">"}.get(op, op),
            _fmt(target, digits)),
    }


def requirement_checks(result):
    """
    List of requirement checks of a result: dicts with key, label, met, actual, target, text.
    Restored results (from the project file) carry the checks stored at calculation time.
    """
    if result is None:
        return []
    stored = getattr(result, "stored_checks", None)
    if stored is not None:
        return list(stored)

    checks = []
    areas = getattr(result, "evaluation_areas", None) or {}
    task = areas.get("task")
    if task is not None and not getattr(task, "omitted", False):
        em, target_em = task.em, task.target_em
        u0, target_u0 = task.u0, task.target_u0
    else:
        em = getattr(result, "em", 0.0)
        target_em = getattr(getattr(result, "settings", None), "target_illuminance", None)
        if target_em is None:
            target_em = 0.0
        u0 = getattr(result, "u0", 0.0)
        target_u0 = getattr(result, "target_u0", 0.0) or 0.0
    if target_em and target_em > 0:
        checks.append(_check("em", u"Em", em >= target_em - 1e-6, em, target_em, u"≥"))
    if target_u0 and target_u0 > 0:
        checks.append(_check("u0", u"U0", u0 >= target_u0 - 1e-6, u0, target_u0, u"≥", 2))

    for key, label in _AREA_LABELS:
        area = areas.get(key)
        if area is None or getattr(area, "omitted", False) or getattr(area, "is_proposal", False):
            continue
        if getattr(area, "target_em", 0.0) > 0:
            checks.append(_check(key, label, area.em_met, area.em, area.target_em, u"≥"))
        if getattr(area, "target_u0", 0.0) > 0:
            checks.append(_check(key + "_u0", label + u" U0", area.u0_met, area.u0, area.target_u0, u"≥", 2))

    ugr = getattr(result, "ugr", None)
    if isinstance(ugr, dict) and ugr.get("available") and ugr.get("met") is not None \
            and ugr.get("max") is not None and ugr.get("limit") is not None:
        checks.append(_check("ugr", u"UGR", ugr.get("met"), ugr.get("max"), ugr.get("limit"), u"≤", 1))

    ev = getattr(result, "ev_results", None)
    if isinstance(ev, dict) and ev.get("target_ev"):
        checks.append(_check("ev", u"Ev", ev.get("is_compliant", True), ev.get("ev_mean", 0.0),
                             ev.get("target_ev"), u"≥"))
    return checks


def failed_checks(result):
    """Texts of the failed checks, e.g. [u'UGR 21,3 > 19,0']."""
    return [c["text"] for c in requirement_checks(result) if not c["met"]]


def all_requirements_met(result):
    """True if every requirement check is met (and there is at least one)."""
    checks = requirement_checks(result)
    if not checks:
        return bool(getattr(result, "norm_met", getattr(result, "target_met", False)))
    return all(c["met"] for c in checks)


def result_warnings(result):
    if result is None:
        return []
    return [w for w in (getattr(result, "warnings", None) or []) if w]


def ugr_value(result):
    ugr = getattr(result, "ugr", None)
    if isinstance(ugr, dict) and ugr.get("available") and ugr.get("max") is not None:
        return float(ugr["max"])
    stored = getattr(result, "stored_ugr", None)
    return float(stored) if stored is not None else None


def result_summary(result):
    """JSON-serialisable summary stored with a result in the project file."""
    return {
        "checks": requirement_checks(result),
        "all_met": all_requirements_met(result),
        "warnings": result_warnings(result),
        "ugr": ugr_value(result),
        "room_type": getattr(getattr(result, "settings", None), "room_type", None),
        "requirements_verified": bool(getattr(result, "requirements_verified", True)),
        "verification_valid": bool(getattr(result, "verification_valid", True)),
    }


def apply_result_summary(result, summary):
    """Restores the evaluation of a result loaded from the project file."""
    if result is None or not isinstance(summary, dict):
        return result
    if isinstance(summary.get("checks"), list):
        result.stored_checks = summary["checks"]
    if isinstance(summary.get("warnings"), list):
        result.warnings = list(summary["warnings"])
    if summary.get("ugr") is not None:
        result.stored_ugr = summary["ugr"]
    result.requirements_verified = bool(summary.get("requirements_verified", True))
    result.verification_valid = bool(summary.get("verification_valid", True))
    met = all_requirements_met(result)
    result.norm_met = met
    return result


def room_status(result, is_deactivated=False, room_type_missing=False):
    """Status code of a room for list, overview and filters."""
    if is_deactivated:
        return STATUS_DEACTIVATED
    if result is None:
        return STATUS_MISSING_TYPE if room_type_missing else STATUS_NOT_CALCULATED
    if getattr(result, "is_outdated", False):
        return STATUS_OUTDATED
    return STATUS_MET if all_requirements_met(result) else STATUS_NOT_MET


STATUS_LABELS = {
    STATUS_DEACTIVATED: u"Deaktiviert",
    STATUS_MISSING_TYPE: u"Raumtyp fehlt",
    STATUS_NOT_CALCULATED: u"Nicht berechnet",
    STATUS_OUTDATED: u"Veraltet",
    STATUS_MET: u"Erfüllt",
    STATUS_NOT_MET: u"Nicht erfüllt",
}


def status_label(code):
    return STATUS_LABELS.get(code, u"")
