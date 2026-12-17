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


# Verbesserungsvorschläge je nicht erfüllter Anforderung (Schlüssel wie in requirement_checks)
_HINT_EM = (u"Beleuchtungsstärke zu niedrig (es fehlen ca. {pct}): Leuchten mit höherem Lichtstrom "
            u"oder zusätzliche Leuchten einplanen; Wartungsfaktor (Reinigungsintervall) und "
            u"Reflexionsgrade des Raums prüfen.")
_HINT_U0 = (u"Gleichmäßigkeit zu gering: Leuchten gleichmäßiger verteilen (Abstand Leuchte–Wand etwa "
            u"halber Leuchtenabstand), Leuchtenabstand verringern oder breiter strahlende Optik wählen. "
            u"Randzone der Nutzebene prüfen (derzeit {w}; bis 0,50 m zulässig, wenn dort keine "
            u"Sehaufgabe liegt).")
_HINT_SURR = (u"Umgebungsbereich zu dunkel: Leuchten auch außerhalb der Sehaufgabe vorsehen oder "
              u"die Sehaufgabe enger abgrenzen.")
_HINT_WALLS = (u"Wände zu dunkel: Leuchten näher an die Wände setzen, breitstrahlende Leuchten oder "
               u"Wandfluter verwenden, hellere Wandflächen (höherer Reflexionsgrad).")
_HINT_CEILING = (u"Decke zu dunkel: Leuchten mit Lichtanteil nach oben (Pendel- oder Anbauleuchten mit "
                 u"Indirektanteil) wählen, hellere Decke (Reflexionsgrad ≥ 0,7).")
_HINT_VERTICAL = (u"Vertikale/zylindrische Beleuchtungsstärke zu gering: breitstrahlende Leuchten, "
                  u"Leuchten nicht nur über der Raummitte, hellere Wände.")
_HINT_UGR = (u"Blendung zu hoch ({ugr}): Leuchten mit niedrigerem UGR-Wert laut Datenblatt wählen "
             u"(z. B. Mikroprisma- oder Darklight-Optik), mehr Leuchten mit geringerem Lichtstrom statt "
             u"weniger starker, Leuchten längs zur Hauptblickrichtung ausrichten, hellere Wände und Decke. "
             u"Der UGR wird im Neuzustand (ohne Wartungsfaktor) gerechnet.")


def improvement_hints(result):
    """
    Short suggestions what the planner can change to meet the failed requirements,
    in the order of the failed checks, without duplicates. Empty list if all are met.
    """
    hints = []

    def add(text):
        if text not in hints:
            hints.append(text)

    for c in requirement_checks(result):
        if c.get("met"):
            continue
        key = c.get("key") or u""
        if key == "em":
            try:
                pct = max(0.0, 1.0 - float(c["actual"]) / float(c["target"])) * 100.0
                pct_txt = u"{:.0f} %".format(max(1.0, pct))
            except (TypeError, ValueError, ZeroDivisionError):
                pct_txt = u"–"
            add(_HINT_EM.format(pct=pct_txt))
        elif key.endswith("_u0") and key.split("_u0")[0] in ("walls",):
            add(_HINT_WALLS)
        elif key.endswith("_u0") and key.split("_u0")[0] in ("ceiling",):
            add(_HINT_CEILING)
        elif key == "u0" or key.endswith("_u0"):
            grid = getattr(result, "grid_info", None) or {}
            try:
                w_txt = (u"{:.2f} m".format(float(grid.get("wall_zone_offset", 0.0)))).replace(u".", u",")
            except (TypeError, ValueError):
                w_txt = u"–"
            add(_HINT_U0.format(w=w_txt))
        elif key in ("surrounding", "surrounding_room", "background"):
            add(_HINT_SURR)
        elif key == "walls":
            add(_HINT_WALLS)
        elif key == "ceiling":
            add(_HINT_CEILING)
        elif key in ("cylindrical", "ev"):
            add(_HINT_VERTICAL)
        elif key == "ugr":
            add(_HINT_UGR.format(ugr=c.get("text", u"UGR")))
    return hints
