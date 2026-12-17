# Lichtberechnung (pyRevit)

pyRevit-Werkzeug für die punktweise photometrische Beleuchtungsberechnung von
MEP-Räumen nach DIN EN 12464-1:2021 und ASR A3.4:2023 (EULUMDAT/IES, Indirektanteil,
UGR, Grundrissgrafiken (Falschfarben, Isolinien, Wertegrafik), Berechnungsbericht, Ergebnisse als Raumparameter).

Getestet für Revit 2025 mit pyRevit 6.4 (IronPython 2.7).

## Installation im Büro

Das Repository ist eine pyRevit-Erweiterung (`Lichtberechnung.extension`), die
in Revit einen eigenen Reiter „Lichtberechnung“ anlegt.

1. Repository an einen gemeinsamen Ort klonen oder kopieren, z. B.
   `\\server\pyRevit\Lichtberechnung_Pyrevit`.
2. In Revit: pyRevit → Einstellungen → *Custom Extension Directories* → den Ordner
   hinzufügen, der `Lichtberechnung.extension` enthält, dann *Reload*.
3. Aktualisieren: neuen Stand in denselben Ordner holen (`git pull`), pyRevit *Reload*.

Soll der Knopf in einem vorhandenen Büro-Reiter erscheinen, kann der Ordner
`Lichtberechnung.pushbutton` auch in ein `*.panel`-Verzeichnis der Büro-Erweiterung
kopiert werden.

## Stand prüfen

Oben rechts im Fenster steht der Stand, z. B. „Stand 1.1 · 17.12.2026 · 1a2b3c4“:
Version, Datum und Kennung des Code-Stands (Git-Commit). Derselbe Text steht beim
Öffnen im Log. Er ermittelt sich aus dem Git-Ordner der Erweiterung oder, bei einem
von GitHub geladenen ZIP, aus dem Archiv. Fehlt beides, erscheint „Kennung unbekannt“.

## Einstellungen

- `config/settings.json`: Büro-Bibliotheken für LDT/IES, Kopieren der Dateien ins
  Projekt, Namen der Ergebnisparameter am MEP-Raum.
- `config/settings.local.json` (nicht im Repository): eigene Anpassungen mit den
  gleichen Schlüsseln; wird bei Updates nicht überschrieben.
- `config/Lichtberechnung_SharedParameters.txt`: gemeinsame Parameter `LB_…` für
  die Ergebnisse (als Projektparameter, Kategorie MEP-Räume, Exemplar anlegen).
- Projektdaten liegen neben der Zentraldatei in `Lichtberechnung/` (Ergebnisse,
  LDT-Dateien, Datenblätter, Berichte). Mehrere Personen können gleichzeitig
  speichern; die Datei wird zusammengeführt.
- Lichtpunkthöhe: Die Revit-Familie bestimmt Lage und Montageart, die Bauhöhe
  der Leuchte kommt aus der LDT (Familien sind oft nur Platzhalter):
  - Einbauleuchte (Unterkante am Einfügepunkt): Einfügepunkt.
  - Anbauleuchte (Körper direkt unter dem Einfügepunkt, auch wenn der
    Einfügepunkt mit der Pendellänge mitwandert): Einfügepunkt − Leuchtenhöhe laut LDT.
  - Pendelleuchte mit Einfügepunkt an der Decke: Einfügepunkt − Pendellänge −
    Leuchtenhöhe laut LDT. Die Pendellänge kommt aus `pendant_length_parameters`
    (Standard: „Abstand zw. Leuchte u. Decke“, „Pendellänge“, „Abhängehöhe“,
    `LB_Pendellaenge`); ohne Parameter gilt die Unterkante der Familie.
  - Gemessen wird nur der Leuchtenkörper (Volumenkörper der Familie); eine in
    der Familie integrierte Lichtquelle (Lichtkegel) und Linien zählen nicht.
  - `light_point_from_geometry: false` rechnet ab dem Einfügepunkt.

  Die Leuchtentabelle zeigt Lichtpunkt und Einfügepunkt; der Tooltip nennt die Regel.
- Deckenhöhe (für Indirektlicht, Decken- und Wandwerte): Das Tool sucht sie in
  dieser Reihenfolge:
  1. eigener Wert im Feld „Deckenhöhe“ des Raums,
  2. Raumparameter (`ceiling_height_parameters`, Standard: `LB_Deckenhoehe`,
     „Lichte Raumhöhe“, „Deckenhöhe“),
  3. Decke im eigenen oder einem geladenen verknüpften Modell
     (`ceiling_from_model`), sonst die Rohdecke,
  4. Montagehöhe der Deckenleuchten (Projekte ohne Architekturmodell),
  5. Höhe des MEP-Raums.

  Die verwendete Quelle steht im Raumkopf und im Bericht.

## Aufbau

- `Lichtberechnung.extension/Lichtberechnung.tab/Berechnung.panel/Lichtberechnung.pushbutton/script.py` – Einstiegspunkt und Fenster
- `…/core/` – Revit-unabhängige Berechnung, Bewertung, Speicherung
- `…/revit_adapter/` – Lesen und Schreiben in Revit (ExternalEvent)
- `…/ui/` + `xaml.xaml` – WPF-Oberfläche
- `…/tests/` – Unit- und Referenztests
- `tools/` – Prüfliste der Normwerte, Python-2.7-Syntaxprüfung
- `PLAN.md` – Arbeitsplan, `PRUEFLISTE_NORMWERTE.md` – zu prüfende Normwerte

## Tests (ohne Revit)

```bash
cd Lichtberechnung.extension/Lichtberechnung.tab/Berechnung.panel/Lichtberechnung.pushbutton && python tests/run_tests.py
```

```bash
pip install parso==0.7.1 && python tools/py27_syntax_check.py
```

Beides läuft bei jedem Push als GitHub Action (`.github/workflows/tests.yml`).
