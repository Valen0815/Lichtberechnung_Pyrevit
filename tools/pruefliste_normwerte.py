# -*- coding: utf-8 -*-
"""
Erzeugt PRUEFLISTE_NORMWERTE.md aus den Anforderungstabellen und dem Raumtyp-Katalog.

Aufruf (aus dem Repository-Stamm, CPython 3):
    python tools/pruefliste_normwerte.py

Nach der Prüfung gegen den Normtext in
Lichtberechnung.pushbutton/data/requirements_en_12464_1_2021.json bei der
geprüften Zeile "verified": true setzen (oder die Zeile korrigieren) und die
Liste neu erzeugen.
"""

import io
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "Lichtberechnung.extension", "Lichtberechnung.tab", "Berechnung.panel",
                    "Lichtberechnung.pushbutton")
EN_PATH = os.path.join(TOOL, "data", "requirements_en_12464_1_2021.json")
ASR_PATH = os.path.join(TOOL, "data", "requirements_asr_a3_4_2023.json")
TYPES_PATH = os.path.join(TOOL, "config", "room_types.json")
OUT_PATH = os.path.join(ROOT, "PRUEFLISTE_NORMWERTE.md")


def _load(path):
    with io.open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _num(v, fmt="{:.0f}"):
    if v is None:
        return u"–"
    try:
        return fmt.format(float(v))
    except (TypeError, ValueError):
        return u"{}".format(v)


def _ref(key, row):
    return row.get("ref") or key


def main():
    en = _load(EN_PATH)["rows"]
    asr = _load(ASR_PATH)["rows"]
    cats = _load(TYPES_PATH)["categories"]

    used_by = {}
    for cat in cats:
        for rt in cat["types"]:
            used_by.setdefault(rt.get("en_row"), []).append(rt["name"])

    open_rows = [k for k, r in en.items() if r.get("verified", True) is False]
    lines = []
    w = lines.append
    w(u"# Prüfliste Normwerte (DIN EN 12464-1:2021 / ASR A3.4:2023)")
    w(u"")
    w(u"Automatisch erzeugt mit `tools/pruefliste_normwerte.py`. Nicht von Hand bearbeiten.")
    w(u"")
    w(u"**Stand:** {} von {} EN-Zeilen sind noch Vorschlagswerte (`verified: false`). "
      u"Räume mit solchen Werten werden berechnet, Ergebnis und Bericht tragen aber den Vermerk "
      u"„Sollwerte ungeprüft (Vorschlag)“.".format(len(open_rows), len(en)))
    w(u"")
    sources = _load(EN_PATH).get("sources") or {}
    if sources:
        w(u"**Geprüft gegen** (Spalte „Quelle“), nicht gegen den Normtext selbst:")
        w(u"")
        for short, full in sorted(sources.items()):
            w(u"- {}: {}".format(short, full))
        w(u"")
    w(u"## So wird geprüft")
    w(u"")
    w(u"1. Zeile mit dem Normtext vergleichen (Ē_m, U_o, R_UGL, R_a; Wand/Decke/Ē_z nach 5.3.3–5.3.6 bzw. Tabellenspalten).")
    w(u"2. In `Lichtberechnung.pushbutton/data/requirements_en_12464_1_2021.json` die Werte korrigieren, "
      u"bei Bedarf `ref` auf die Tabellennummer der Norm setzen (z. B. `\"ref\": \"44.1\"`) "
      u"und `\"verified\": true` setzen.")
    w(u"3. Liste neu erzeugen: `python tools/pruefliste_normwerte.py`.")
    w(u"")
    w(u"Spalten: Ē_m Wartungswert [lx], U_o Gleichmäßigkeit, UGR-Grenzwert R_UGL, R_a Farbwiedergabe, "
      u"Ē_m Wand / Decke / zylindrisch [lx] (0 bzw. – = keine Anforderung), Ref.-Nr. der Normtabelle.")
    w(u"")

    w(u"## DIN EN 12464-1:2021, Anforderungszeilen")
    w(u"")
    w(u"| Status | Ref.-Nr. | Bereich | Sehaufgabe | Ē_m | U_o | R_UGL | R_a | Wand | Decke | Ē_z | Quelle | Bemerkung | verwendet von Raumtyp |")
    w(u"|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for key, r in sorted(en.items(), key=lambda kv: (kv[1].get("verified", True), kv[1].get("area", u""), kv[0])):
        status = u"geprüft" if r.get("verified", True) else u"☐ offen"
        w(u"| {} | `{}` | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            status, _ref(key, r) if r.get("ref") else key, r.get("area", u""), r.get("name", u""),
            _num(r.get("target_em")), _num(r.get("target_u0"), "{:.2f}"), _num(r.get("rug_l")),
            _num(r.get("ra")), _num(r.get("target_em_wall")), _num(r.get("target_em_ceiling")),
            _num(r.get("target_em_cylindrical")), r.get("checked_against") or u"–",
            (r.get("remarks") or u"").replace(u"|", u"/") or u"–", u"; ".join(used_by.get(key, [])) or u"–"))
    w(u"")

    w(u"## Raumtypen und zugeordnete Zeilen")
    w(u"")
    w(u"Sollwert im Fenster = Ē_m des Raumtyps (`target_lux` in `config/room_types.json`). "
      u"Bei Profil ASR A3.4 gilt der Wert der ASR-Zeile.")
    w(u"")
    for cat in cats:
        w(u"### {}".format(cat["name"]))
        w(u"")
        w(u"| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |")
        w(u"|---|---|---|---|---|---|---|---|---|")
        for rt in cat["types"]:
            er = en.get(rt.get("en_row"), {})
            ar = asr.get(rt.get("asr_row") or u"", {})
            notes = []
            if er and abs(float(er.get("target_em") or 0) - float(rt.get("target_lux") or 0)) > 0.5:
                notes.append(u"Soll ≠ EN-Zeile")
            if er.get("verified", True) is False:
                notes.append(u"EN-Zeile offen")
            if not rt.get("asr_row"):
                notes.append(u"keine ASR-Zeile")
            w(u"| {} | {} | {} | {} | `{}` | {} | {} | {} | {} |".format(
                rt["name"], _num(rt.get("target_lux")), _num(rt.get("calc_height"), "{:.2f}"),
                _num(rt.get("maintenance_factor"), "{:.2f}"), rt.get("en_row") or u"–",
                _num(er.get("target_em")), rt.get("asr_row") or u"–", _num(ar.get("target_em")),
                u", ".join(notes)))
        w(u"")

    with io.open(OUT_PATH, "w", encoding="utf-8", newline="\n") as f:
        f.write(u"\n".join(lines))
    print(u"{} geschrieben ({} offene EN-Zeilen)".format(OUT_PATH, len(open_rows)))


if __name__ == "__main__":
    main()
