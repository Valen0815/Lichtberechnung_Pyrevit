# Arbeitsplan Lichtberechnung → Planungsbetrieb

Stand der Durchsicht: 15.12.2026 (Import aus `Lichtberechnung.pushbutton.zip`)

## Rahmenbedingungen

- Revit 2025, pyRevit 6.4.0, Engine **IronPython 2.7.12**: Der Code muss
  Python-2.7-kompatibel bleiben (keine f-Strings, kein `nonlocal`, keine
  Typannotationen). Prüfung per 2.7-Grammatik-Check, siehe unten.
- Gebäudetypen: alle (Büro, Schule, Werkstatt, Gesundheit, …).
- Arbeit im **Zentralmodell** mit mehreren Nutzern → Phase 4.2 ist Pflicht.
- DIALux-/Relux-Vergleichsrechnungen (1.6) erfolgen durch den Fachplaner.

## Ausgangslage

- Umfangreicher, sauber modularisierter Kern (`core/`, ~13.000 Zeilen):
  Punktverfahren mit LDT/IES, Radiosity (Interreflexion), UGR, Wand-/Decken-/
  Zylinderbeleuchtungsstärke, EN 12464-1 und ASR A3.4, HTML/PDF-Bericht, Cache.
- **Alle 196 Unit-Tests laufen grün** (CPython 3.13, ohne Revit).
- Die Tests rechnen aber fast ausschließlich Räume auf Höhe ±0,00 und Büro-
  Anforderungen, deshalb fallen die Fehler unten dort nicht auf.

Laufzeit (CPython, ohne Revit; IronPython in Revit vermutlich 2–5× langsamer):

| Raum | Leuchten | Punkte | Patches | Zeit |
|---|---|---|---|---|
| 5 × 4 m | 2 | 48 | 148 | 0,4 s |
| 10 × 8 m | 12 | 80 | 416 | 2,4 s |
| 20 × 12 m | 32 | 104 | 1070 | 8,7 s |

---

## Phase 1 – Rechenkern korrekt machen (kritisch)

- [x] **1.1 Höhenbezug in Radiosity/UGR/Wand/Decke/Zylinder**
  Radiosity-Patches und UGR rechnen mit z = 0 … Raumhöhe, Leuchten und
  Rasterpunkte aber mit absoluter Höhe (Ebene + Höhe). Folge für jeden Raum,
  der nicht auf ±0,00 liegt (nachgerechnet, gleicher Raum, 4 Leuchten):

  | Ebene | Em | Indirekt | UGR | E Decke | E Wände | Ez |
  |---|---|---|---|---|---|---|
  | ±0,00 | 219,7 lx | 45,3 lx | 20,5 | 64 lx | 115 lx | 89 lx |
  | +7,20 | 174,4 lx | **0,0 lx** | **5,7** | 20 lx | 72 lx | **9 lx** |

  Behebung: Engine rechnet intern im Raum-Koordinatensystem
  (z relativ zur Fußbodenoberkante). Dazu ein Regressionstest: Ergebnisse müssen
  unabhängig von der Ebenenhöhe identisch sein.
  ✅ Erledigt (`core/engine.py`, `tests/test_level_elevation.py`). Zusätzlich
  gefunden: Abgehängte Leuchten in OG-Räumen ergaben Em = 0 lx, und die
  Teilflächen (Sehaufgabe/Umgebung) lagen ebenfalls auf der falschen Höhe.
- [x] **1.2 Ebenenhöhe aus Revit**: `Level.Elevation` bezieht sich je nach
  Ebenentyp auf den Projektbasispunkt oder den Vermessungspunkt (NN-Höhen), die
  Leuchtenkoordinaten aber auf den internen Ursprung. Dann fallen Leuchten aus
  dem Höhenfilter („0 Leuchten im Raum“) oder die Lichtpunkthöhe ist falsch.
  → `Level.ProjectElevation` verwenden, Test mit versetztem Basispunkt.
  ✅ Erledigt (`revit_adapter/space_extractor.py`, `script.py`,
  `tests/test_revit_units.py`). **Bitte in Revit an einem Projekt mit
  NN-Höhen gegenprüfen.**
- [ ] **1.3 Lichte Raumhöhe / Deckenhöhe**: Die Raumhöhe kommt aus der
  BoundingBox des MEP-Raums (meist bis Rohdecke/Obergrenze), die Leuchten sitzen
  aber in der abgehängten Decke. Das verfälscht Radiosity (Decke zu hoch),
  Aufwärtslicht und Montageart. → Lichte Höhe ermitteln (Parameter, Deckenelement
  oder höchste Deckenleuchte), im UI anzeigen und überschreibbar machen.
  Montageart (Einbau/Anbau/abgehängt) aus dem Abstand zur Decke ableiten,
  bisher ist sie immer „flush_ceiling“.
- [x] **1.4 Soll-Beleuchtungsstärke aus Revit-Parameter**: `AsDouble()` liefert
  die interne Einheit (lm/ft²), nicht lx: 500 lx kommen als ~46 an. → Umrechnung
  über `UnitUtils`, Text- und Zahlparameter unterstützen.
  ✅ Erledigt (`read_illuminance_lux`, Test mit nachgebildeter Revit-API).
- [x] **1.5 Seiteneffekte der Engine**: Die Berechnung verändert die
  Leuchtenobjekte dauerhaft (Ersatzphotometrie, z bei abgehängten Leuchten).
  → Mit Kopien rechnen. ✅ Erledigt (mit 1.1).
- [ ] **1.6 Validierung gegen DIALux/Relux** (Fachplaner): 4 Referenzräume (Büro
  rechteckig, Flur lang/schmal, L-Raum mit Stütze, Raum im OG) mit echten LDTs.
  Toleranz Em ±5 %, U0 ±0,05, UGR ±1. Als Golden-Master-Test ablegen.

## Phase 2 – Normanforderungen pro Raum korrekt

- [ ] **2.1 Normtabellenzeile wird nie gesetzt**: `norm_table_row` wird vom UI
  nicht befüllt, deshalb wird **jeder Raum gegen EN 12464-1 „Büro –
  Schreiben/Lesen“ geprüft** (Wände 150 lx, Decke 100 lx, Ez 150 lx, UGR 19,
  U0 0,60, Ra 80), auch Flure, WCs und Lager. Nur Em kommt aus dem Raumtyp.
- [ ] **2.2 Anforderungstabelle erweitern**: In
  `data/requirements_en_12464_1_2021.json` stehen nur die 6 Büro-Zeilen. Für
  alle 69 Raumtypen in `config/room_types.json` die Zeile mit Em, U0, UGR_L, Ra
  (und, wo gefordert, Wand/Decke/Ez) ergänzen und mit dem Raumtyp verknüpfen.
  Die Werte gegen den Normtext prüfen (Fachfreigabe durch dich).
- [ ] **2.3 Unbekannte Raumnamen**: Passt kein Raumtyp, wird still
  „Unterrichtsraum 300 lx“ angenommen. → Raum als „Raumtyp fehlt“ markieren,
  nicht stillschweigend rechnen.
- [ ] **2.4 Mehrfachberechnung**: Räume ohne eigene Einstellungen übernehmen
  Nutzebene, Wartungsfaktor, U0 und Reflexionsgrade des gerade geöffneten Raums
  (nur das Em-Soll wird ersetzt). → Jeder Raum rechnet mit den Vorgaben seines
  Raumtyps.
- [ ] **2.5 Raumtyp-Zuordnung vereinheitlichen**: Heute gibt es zwei
  Mechanismen (flache Liste in `room_types` beim Laden, `categories` bei der
  Auswahl) mit unterschiedlichen Ergebnissen. → Ein Mechanismus mit
  Schlüsselwort-Tabelle; optional einen Revit-Parameter „Raumtyp Licht“ lesen
  und zurückschreiben.

## Phase 3 – Bedienung schnell und einfach

- [ ] **3.1 Standardablauf in 3 Schritten**, Expertenoptionen eingeklappt:
  1. Leuchtentypen → LDT zuordnen (Projekt-Leuchten mit Ampel: LDT ok / fehlt / Lichtstrom fehlt)
  2. Raumliste mit Spalten Raumtyp · Soll · Ist · U0 · UGR · Status (✓ / ✗ / veraltet / Raumtyp fehlt)
  3. „Alle berechnen“ → „Bericht“

  Raster, Patchgröße, Indirektverfahren und Randzone kommen in einen Expander
  „Erweitert“ mit normgerechten Standardwerten.
- [ ] **3.2 Ergebnisse in Revit zurückschreiben** (Em, U0, UGR, Status als
  Parameter am MEP-Raum), damit sie über Farbschema und Raumstempel im Plan
  sichtbar sind.
- [ ] **3.3 LDT-Bibliothek**: Konfigurierbarer Büro-/Projektordner,
  projektrelative Pfade (heute absolute Pfade in der JSON), optional Zuordnung
  über einen Typparameter „LDT-Datei“ in der Revit-Familie.
- [ ] **3.4 „Nur veraltete neu berechnen“**: Den vorhandenen Fingerprint nutzen,
  um geänderte Räume und Leuchten in der Liste anzuzeigen.
- [ ] **3.5 Performance und Abbrechen**: Abbrechen-Knopf. Formfaktoren pro
  Raumgeometrie cachen, damit sich die Berechnung nach einer reinen
  Leuchtenänderung schneller wiederholen lässt. Patchgröße an die Raumgröße
  anpassen.
- [ ] **3.6 Fehler sichtbar machen**: Zahlreiche `except: pass` verschlucken
  Probleme. → Warnungen pro Raum sammeln und in Liste und Bericht anzeigen.

## Phase 4 – Stabilität im Teambetrieb

- [ ] **4.1 Revit-API aus dem nicht-modalen Fenster** (Zeigen im Modell,
  Bildexport fürs Deckblatt, Parameter schreiben) über `ExternalEvent`
  ausführen. Heute laufen die Aufrufe außerhalb des API-Kontexts und können
  sporadisch fehlschlagen.
- [ ] **4.2 Projektdatei bei Worksharing**: Die JSON neben der Zentraldatei wird
  beim Speichern komplett überschrieben, gleichzeitiges Arbeiten mehrerer Nutzer
  verliert Daten. → Beim Speichern zusammenführen (pro Raum mit Zeitstempel)
  oder Extensible Storage im Modell.
- [ ] **4.3 Dokumentwechsel**: Das Fenster bleibt am beim Start aktiven Modell
  hängen. → Wechsel erkennen und Fenster schließen oder neu laden.
- [ ] **4.4 Verteilung**: Struktur als `.extension/…tab/…panel/…pushbutton`
  für die Bürobereitstellung, Test unter der eingesetzten pyRevit-Engine
  (IronPython 2.7 bzw. 3.4).
- [ ] **4.5 CI**: GitHub Action führt die Tests bei jedem Push aus.

## Phase 5 – Bericht

- [ ] **5.1 Bericht an einem Echtprojekt prüfen**: Vollständigkeit für die
  Prüfung (Leuchtendaten, Wartungsfaktor-Herleitung, Raumdaten, Normbezug,
  Abweichungen), Layout und Deckblatt.

---

## Reihenfolge

1. **Phase 1.1 + 1.2 + 1.4 + 1.5**: klein, testbar ohne Revit, größter Effekt.
2. **Phase 2.1 – 2.4**: richtige Anforderungen pro Raum.
3. **1.3 + 1.6**: braucht Testmodell bzw. DIALux-Referenzwerte von dir.
4. **Phase 3**: Bedienung.
5. **Phase 4/5**: Teambetrieb, Bericht.

## Offene Fragen

- Sollen die Ergebnisse als Parameter in die MEP-Räume geschrieben werden (3.2)?
  Wenn ja: Gibt es im Büro schon gemeinsame Parameter dafür?

## Prüfen vor jedem Commit

```bash
cd Lichtberechnung.pushbutton && python tests/run_tests.py
```

Python-2.7-Syntax (IronPython): mit `parso==0.7.1` alle Dateien außer
`tests/` und `core/pypdf2/` gegen die Grammatik `2.7` parsen.
