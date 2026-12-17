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
- [x] **1.3 Lichte Raumhöhe / Deckenhöhe**: Die Raumhöhe kommt aus der
  BoundingBox des MEP-Raums (meist bis Rohdecke/Obergrenze), die Leuchten sitzen
  aber in der abgehängten Decke. Das verfälscht Radiosity (Decke zu hoch),
  Aufwärtslicht und Montageart. → Lichte Höhe ermitteln (Parameter, Deckenelement
  oder höchste Deckenleuchte), im UI anzeigen und überschreibbar machen.
  Montageart (Einbau/Anbau/abgehängt) aus dem Abstand zur Decke ableiten,
  bisher ist sie immer „flush_ceiling“.
  ✅ Erledigt (`core/ceiling.py`, `revit_adapter/ceiling_finder.py`,
  `tests/test_ceiling.py`). Reihenfolge: eigener Wert im Tool → Raumparameter
  (`LB_Deckenhoehe`, „Lichte Raumhöhe“, „Deckenhöhe“) → Decke im eigenen oder
  einem verknüpften Modell (Schnitt mit der Deckengeometrie an 9 Stichpunkten)
  → Rohdecke → Montagehöhe der Deckenleuchten → Höhe des MEP-Raums. Quelle steht
  im Raumkopf und im Bericht; Hinweis, wenn Leuchten über der Decke liegen. Die
  Montageart ergibt sich über die Lichtpunkthöhe aus Geometrie bzw. LDT.
  **Bitte in Revit mit verknüpftem Architekturmodell gegenprüfen.**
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

- [x] **2.1 Normtabellenzeile je Raumtyp**: Jeder Raumtyp in
  `config/room_types.json` verweist auf seine EN-Zeile (`en_row`) und
  ASR-Zeile (`asr_row`). Wand, Decke, Ez, U0, UGR und Ra kommen aus dieser
  Zeile; Flure werden nicht mehr gegen die Büro-Zeile 34.2 geprüft.
  Logik in `core/room_types.py`.
- [x] **2.2 Anforderungstabelle erweitert**: 68 EN-Zeilen für alle 69
  Raumtypen, ASR-Zeile „ALLG“ als Rückfall für Räume ohne ASR-Eintrag.
  Die 6 Büro-Zeilen sind geprüft, die 62 neuen sind **Vorschlagswerte**
  (`"verified": false`); Ergebnisse dieser Räume tragen einen Hinweis.
  Zusätzlich behoben: Unter IronPython wurden die JSON-Tabellen nie geladen
  (`open(..., encoding=)` gibt es in Python 2.7 nicht) → `io.open`.
- [x] **2.2a Normwerte abgeglichen**: Alle EN-Zeilen gegen zwei Wiedergaben der
  Normtabellen geprüft (TRILUX Beleuchtungspraxis 09/2022 mit Erlaubnis des DIN,
  AMEV „Beleuchtung 2023“), Ref.-Nr. der Ausgabe 2021 eingetragen, 63 Zeilen
  korrigiert bzw. bestätigt (`"verified": true`, Feld `checked_against`).
  Offen bleiben 6 Zeilen ohne Normwert: Musikübungsräume, Restaurants (Norm
  nennt keine Beleuchtungsstärke), Versand/Verpackung (Quellen widersprechen
  sich bei der Decke), Sportstätten Klasse I–III (DIN EN 12193).
- [ ] **2.2b Fachfreigabe** (Fachplaner): die 6 offenen Zeilen in
  `PRUEFLISTE_NORMWERTE.md` festlegen; bei Zugriff auf den Normtext
  Stichproben gegen die Norm selbst.
- [x] **2.3 Unbekannte Raumnamen**: Passt kein Raumtyp, zeigt die Raumliste
  „Raumtyp fehlt“; der Raum wird bei „Alle berechnen“ übersprungen und
  gemeldet statt still als Unterrichtsraum gerechnet.
- [x] **2.4 Mehrfachberechnung**: Jeder Raum rechnet mit Nutzebene,
  Wartungsfaktor, Reflexionsgraden und Anforderungen seines Raumtyps.
  Eigene Sollwerte bleiben erhalten, solange der Raumtyp gleich bleibt;
  ein Sollwert aus dem Revit-Parameter hat Vorrang. Methodenoptionen
  (Raster, Indirektanteil) gelten für alle Räume. Test:
  `tests/test_script_room_settings.py`.
- [x] **2.5 Raumtyp-Zuordnung vereinheitlicht**: Ein Mechanismus mit
  Schlüsselwörtern je Raumtyp (längster Treffer gewinnt). Der Raumtyp wird
  mit Namen gespeichert, nicht nur als Listenindex. Ältere Projektdateien,
  in denen jeder angeklickte Raum auf „Unterrichtsräume“ stand, werden über
  den Raumnamen korrigiert.
- [ ] **2.6 Profilvergleich EN/ASR**: `compare_normative_profiles` in
  `core/evaluator_common.py` vergleicht noch fest gegen EN 34.2 / ASR 4.2
  (Büro). → Zeilen aus dem Raumtyp verwenden.
- [ ] **2.7 Raumtyp als Revit-Parameter** (optional): „Raumtyp Licht“ lesen
  und zurückschreiben, damit die Zuordnung im Modell sichtbar ist.

## Phase 3 – Bedienung schnell und einfach

- [x] **3.1 Standardablauf in 3 Schritten**: Schrittleiste oben (1 Leuchten
  zuordnen · 2 Räume prüfen · 3 Berechnen & Bericht) mit Zählern, Raumfilter
  (nicht erfüllt / veraltet / Raumtyp fehlt / nicht berechnet / mit Hinweisen),
  Raster, Patchgröße, Indirektverfahren und Randzone im Expander „Erweitert“.
  Mehrraum-Tabelle mit Raumtyp, UGR, Status und Hinweisen.
- [x] **3.2 Ergebnisse in Revit zurückschreiben**: Knopf „Ergebnisse in Revit
  schreiben“ (angehakte, sonst alle berechneten Räume) über ein `ExternalEvent`.
  Felder Em, Soll, U0, UGR, Status, Raumtyp, Hinweise, Zeitpunkt; Parameternamen
  in `config/settings.json` (`result_parameters`, leer = nicht schreiben).
  Parameter werden nicht angelegt, fehlende, schreibgeschützte und von anderen
  ausgeliehene Räume werden gemeldet. Gemeinsame Parameter zum Anlegen:
  `config/Lichtberechnung_SharedParameters.txt` (Kategorie MEP-Räume, Exemplar).
  Optional automatisch nach jeder Berechnung (`write_results_after_calculation`).
- [x] **3.3 LDT-Bibliothek**: Projektordner `<Zentraldatei-Ordner>/Lichtberechnung/LDT`,
  Büro-Bibliotheken in `config/settings.json` (`ldt_library_paths`), relative
  Pfade, Suche nach Dateinamen, Typparameter der Familie als Hinweis.
  Reihenfolge: Einzelleuchte → Typzuordnung → Revit-Parameter → Katalog (nur
  Einträge mit `auto_assign: true`). Namensähnlichkeit nur noch über den Knopf
  „Vorschläge suchen“ mit Liste zum Prüfen.
- [x] **3.4 „Nur geänderte & neue berechnen“**: Fingerprint (Geometrie, Leuchten,
  LDT, Einstellungen) erkennt veraltete Räume; Status „Veraltet“ in der Liste.
  Hinweis: Nach dem Update erscheinen alte Ergebnisse einmalig als veraltet.
- [x] **3.5 Performance und Abbrechen**: Abbrechen-Knopf; Verdeckungstest der
  Radiosity in konvexen Räumen übersprungen (2–3× schneller, gleiche Werte);
  Patchgröße „Automatisch“ nach Raumgröße. Offen: Formfaktoren cachen.
- [x] **3.6 Fehler sichtbar machen**: Status und Hinweise je Raum (Liste,
  Tooltip, Tabelle, Bericht) aus einer gemeinsamen Bewertung (`core/status.py`):
  „Erfüllt“ heißt jetzt alle Prüfungen (Em, U0, Teilflächen, Wand, Decke, UGR, Ev),
  im Bericht genauso. Nicht berechnete Räume werden gesammelt gemeldet.

- [x] **3.7 Oberfläche aufgeräumt**: Reiter in Ablauf-Reihenfolge (Leuchtentypen →
  Raum & Raumtyp → Leuchten im Raum → Ergebnis Raum → Übersicht & Bericht);
  ein „Aus Revit neu einlesen“ im Kopf statt fünf Aktualisieren-Knöpfen; linke
  Spalte nur Raumliste und Berechnen; Raumbericht im Reiter „Ergebnis Raum“,
  Gesamtbericht und „In Revit schreiben“ in „Übersicht & Bericht“; „Raumtyp
  übernehmen“ / „Eingaben speichern“ statt zwei „Werte …“-Knöpfen; Kontextmenü
  der Raumliste (im Modell zeigen, deaktivieren); keine Emoji-Symbole mehr.
  Offen: in Revit ansehen (Screenshots), danach Feinschliff.

## Phase 4 – Stabilität im Teambetrieb

- [x] **4.1 Revit-API aus dem nicht-modalen Fenster**: Parameter schreiben, Zeigen
  im Modell und Deckblatt-Bildexport laufen über ein `ExternalEvent`
  (`revit_adapter/external_event.py`).
- [x] **4.2 Projektdatei bei Worksharing**: Beim Speichern wird die Datei neu
  gelesen und zusammengeführt (Stand beim Laden / eigener Stand / Datei):
  pro Raum gilt die eigene Änderung, sonst der Stand der Datei; Zuordnungen je
  Eintrag. Neue Räume anderer bleiben erhalten. Hinweis auf Räume, die andere
  gespeichert haben; „Aus Revit neu einlesen“ zeigt deren Stand.
  Ändern zwei Personen *denselben* Raum, gewinnt die zuletzt gespeicherte.
- [x] **4.3 Dokumentwechsel**: Fenster gehört fest zu einem Modell (Titel mit
  Modellname). Start in einem anderen Modell speichert und schließt das alte
  Fenster; wird das Modell geschlossen, speichert und schließt sich das Fenster.
- [x] **4.4 Verteilung**: Repository als `Lichtberechnung.extension` (Reiter
  „Lichtberechnung“), Installation über *Custom Extension Directories*, siehe
  README. Eigene Einstellungen in `config/settings.local.json`.
- [x] **4.5 CI**: GitHub Action führt Tests, Python-2.7-Syntaxprüfung und die
  Prüfung der Normwert-Prüfliste bei jedem Push aus.

## Phase 5 – Bericht

- [ ] **5.1 Bericht an einem Echtprojekt prüfen**: Vollständigkeit für die
  Prüfung (Leuchtendaten, Wartungsfaktor-Herleitung, Raumdaten, Normbezug,
  Abweichungen), Layout und Deckblatt.
- [x] **5.2 Grundrissgrafiken der Nutzebene**: Falschfarben mit beschrifteten
  Isolinien und Soll-Isolinie, reine Isoliniendarstellung, Wertegrafik mit den
  Werten an den Rechenpunkten (Emin/Emax markiert). Leuchten in wahrer Größe,
  Achsen in m, Legende mit Em/Emin/Emax/U0. Im Fenster umschaltbar, im
  Einzelbericht beide Grafiken, im Gesamtbericht je Raum eine zusätzliche Seite
  „Wertegrafik“ (abschaltbar über `report_value_plan` in `settings.json`).

---

## Reihenfolge

1. **Phase 1.1 + 1.2 + 1.4 + 1.5**: klein, testbar ohne Revit, größter Effekt.
2. **Phase 2.1 – 2.5**: richtige Anforderungen pro Raum (erledigt, Freigabe 2.2a offen).
3. **1.3 + 1.6**: braucht Testmodell bzw. DIALux-Referenzwerte von dir.
4. **Phase 3**: Bedienung.
5. **Phase 4/5**: Teambetrieb, Bericht.

## Offene Fragen

- 3.2: Gibt es im Büro schon gemeinsame Parameter für Beleuchtungsstärke usw.?
  Dann die Namen in `config/settings.json` eintragen statt die mitgelieferten
  `LB_…`-Parameter anzulegen.

## Prüfen vor jedem Commit

```bash
cd Lichtberechnung.extension/Lichtberechnung.tab/Berechnung.panel/Lichtberechnung.pushbutton
python tests/run_tests.py
```

Python-2.7-Syntax (IronPython):

```bash
pip install parso==0.7.1 && python tools/py27_syntax_check.py
```
