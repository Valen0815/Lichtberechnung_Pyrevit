# Prüfliste Normwerte (DIN EN 12464-1:2021 / ASR A3.4:2023)

Automatisch erzeugt mit `tools/pruefliste_normwerte.py`. Nicht von Hand bearbeiten.

**Stand:** 62 von 68 EN-Zeilen sind noch Vorschlagswerte (`verified: false`). Räume mit solchen Werten werden berechnet, Ergebnis und Bericht tragen aber den Hinweis „Vorschlagswerte, noch nicht gegen den Normtext geprüft“.

## So wird geprüft

1. Zeile mit dem Normtext vergleichen (Ē_m, U_o, R_UGL, R_a; Wand/Decke/Ē_z nach 5.3.3–5.3.6 bzw. Tabellenspalten).
2. In `Lichtberechnung.pushbutton/data/requirements_en_12464_1_2021.json` die Werte korrigieren, bei Bedarf `ref` auf die Tabellennummer der Norm setzen (z. B. `"ref": "5.36.1"`) und `"verified": true` setzen.
3. Liste neu erzeugen: `python tools/pruefliste_normwerte.py`.

Spalten: Ē_m Wartungswert [lx], U_o Gleichmäßigkeit, UGR-Grenzwert R_UGL, R_a Farbwiedergabe, Ē_m Wand / Decke / zylindrisch [lx] (Werte für Wand/Decke/Ē_z bei Vorschlagszeilen nach der Regel 5.3.6: Ē_m ≥ 500 → 150/100/150, ≥ 300 → 100/50/100, ≥ 200 → 75/50/50, sonst 50/30/50).

## DIN EN 12464-1:2021, Anforderungszeilen

| Status | Schlüssel | Bereich | Sehaufgabe | Ē_m | U_o | R_UGL | R_a | Wand | Decke | Ē_z | verwendet von Raumtyp |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ☐ offen | `EDU.ABEND` | Ausbildungsstätten | Unterrichtsräume für Abendklassen und Erwachsenenbildung | 500 | 0.60 | 19 | 80 | 150 | 100 | 150 | Unterrichtsräume für Abendklassen & Erwachsenenbildung |
| ☐ offen | `EDU.BIB_LESEN` | Ausbildungsstätten | Bibliotheken: Lesebereiche | 500 | 0.60 | 19 | 80 | 150 | 100 | 150 | Bibliotheken - Lesebereiche |
| ☐ offen | `EDU.BIB_REGAL` | Ausbildungsstätten | Bibliotheken: Bücherregale | 200 | 0.60 | 19 | 80 | 75 | 50 | 50 | Bibliotheken - Bücherregale |
| ☐ offen | `EDU.DEMO` | Ausbildungsstätten | Demonstrationstische | 500 | 0.70 | 19 | 80 | 150 | 100 | 150 | Demonstrationstisch |
| ☐ offen | `EDU.EDV` | Ausbildungsstätten | Computer-Übungsräume, Sprachlabore | 300 | 0.60 | 19 | 80 | 100 | 50 | 100 | Computer- und Sprachlabore |
| ☐ offen | `EDU.HOERSAAL` | Ausbildungsstätten | Hörsäle | 500 | 0.60 | 19 | 80 | 150 | 100 | 150 | Hörsäle |
| ☐ offen | `EDU.KLASSE` | Ausbildungsstätten | Unterrichtsräume (Grund- und weiterführende Schulen) | 300 | 0.60 | 19 | 80 | 100 | 50 | 100 | Unterrichtsräume (Grund- u. weiterführende Schulen) |
| ☐ offen | `EDU.KUNST` | Ausbildungsstätten | Zeichensäle | 500 | 0.60 | 19 | 80 | 150 | 100 | 150 | Zeichensäle (allgemein) |
| ☐ offen | `EDU.KUNSTSCHULE` | Ausbildungsstätten | Zeichensäle in Kunstschulen | 750 | 0.70 | 19 | 90 | 150 | 100 | 150 | Zeichensäle / Kunstschulen |
| ☐ offen | `EDU.LABOR` | Ausbildungsstätten | Übungsräume und Laboratorien | 500 | 0.60 | 19 | 80 | 150 | 100 | 150 | Übungsräume und Laboratorien |
| ☐ offen | `EDU.LEHRER` | Ausbildungsstätten | Lehrerzimmer | 300 | 0.60 | 19 | 80 | 100 | 50 | 100 | Lehrerzimmer |
| ☐ offen | `EDU.MUSIK` | Ausbildungsstätten | Musikübungsräume | 300 | 0.60 | 19 | 80 | 100 | 50 | 100 | Musikübungsräume |
| ☐ offen | `EDU.SPORT` | Ausbildungsstätten | Sporthallen, Gymnastikräume | 300 | 0.60 | 22 | 80 | 100 | 50 | 100 | Sporthallen & Gymnastikräume |
| ☐ offen | `EDU.TAFEL` | Ausbildungsstätten | Wandtafeln, Whiteboards | 500 | 0.70 | 19 | 80 | 150 | 100 | 150 | Wandtafel / Tafelbereich |
| ☐ offen | `EDU.WERK` | Ausbildungsstätten | Handarbeitsräume, Lehrwerkstätten | 500 | 0.60 | 19 | 80 | 150 | 100 | 150 | Handarbeitsräume & Lehrwerkstätten |
| ☐ offen | `GES.BEHANDL` | Gesundheitseinrichtungen | Untersuchung und Behandlung | 1000 | 0.70 | 19 | 90 | 150 | 100 | 150 | Untersuchung & Behandlung (speziell) |
| ☐ offen | `GES.BETT_ALLG` | Gesundheitseinrichtungen | Bettenzimmer: Allgemeinbeleuchtung | 100 | 0.40 | 19 | 80 | 50 | 30 | 50 | Bettenzimmer - Allgemeinbeleuchtung |
| ☐ offen | `GES.BETT_LESEN` | Gesundheitseinrichtungen | Bettenzimmer: Lesebeleuchtung | 300 | 0.70 | 19 | 80 | 100 | 50 | 100 | Bettenzimmer - Lesebeleuchtung |
| ☐ offen | `GES.BETT_UNTERS` | Gesundheitseinrichtungen | Bettenzimmer: Untersuchung und Behandlung | 1000 | 0.70 | 19 | 90 | 150 | 100 | 150 | Bettenzimmer - Untersuchung & Behandlung |
| ☐ offen | `GES.DIALYSE` | Gesundheitseinrichtungen | Dialyse, Dermatologie, Bäder | 500 | 0.60 | 19 | 90 | 150 | 100 | 150 | Dialyse, Dermatologie & Bäder |
| ☐ offen | `GES.FLUR_NACHT` | Gesundheitseinrichtungen | Flure: nachts | 50 | 0.40 | 22 | 80 | 50 | 30 | 50 | Flure (Nacht) |
| ☐ offen | `GES.FLUR_TAG` | Gesundheitseinrichtungen | Flure: tagsüber | 200 | 0.40 | 22 | 80 | 75 | 50 | 50 | Flure (Tag) |
| ☐ offen | `GES.ITS_ALLG` | Gesundheitseinrichtungen | Intensivstation: Allgemeinbeleuchtung | 100 | 0.40 | 19 | 90 | 50 | 30 | 50 | Intensivstation - Allgemeinbeleuchtung |
| ☐ offen | `GES.ITS_UNTERS` | Gesundheitseinrichtungen | Intensivstation: Untersuchung und Behandlung | 1000 | 0.70 | 19 | 90 | 150 | 100 | 150 | Intensivstation - Untersuchung |
| ☐ offen | `GES.LABOR` | Gesundheitseinrichtungen | Laboratorien und Apotheken | 500 | 0.60 | 19 | 80 | 150 | 100 | 150 | Laboratorien und Apotheken |
| ☐ offen | `GES.OP` | Gesundheitseinrichtungen | Operationsräume (Allgemeinbeleuchtung) | 1000 | 0.60 | 19 | 90 | 150 | 100 | 150 | Operationsräume (Umfeld) |
| ☐ offen | `GES.OP_VOR` | Gesundheitseinrichtungen | OP-Vorbereitungs- und Aufwachräume | 500 | 0.60 | 19 | 90 | 150 | 100 | 150 | OP-Vorbereitungs- und Aufwachräume |
| ☐ offen | `GES.UNTERS` | Gesundheitseinrichtungen | Untersuchungsräume: Allgemeinbeleuchtung | 500 | 0.60 | 19 | 90 | 150 | 100 | 150 | Untersuchungsräume allgemein |
| ☐ offen | `GES.WARTE` | Gesundheitseinrichtungen | Warteräume | 200 | 0.40 | 22 | 80 | 75 | 50 | 50 | Warteräume |
| ☐ offen | `GES.ZAHN` | Gesundheitseinrichtungen | Zahnärztliche Behandlung (Patientenbereich) | 1000 | 0.70 | 19 | 90 | 150 | 100 | 150 | Zahnärztliche Behandlung (Patientenbereich) |
| ☐ offen | `IND.BAECKEREI` | Industrie und Handwerk | Bäckereien: Vorbereitungs- und Backräume | 300 | 0.60 | 22 | 80 | 100 | 50 | 100 | Bäckereien - Back- und Vorbereitungsräume |
| ☐ offen | `IND.FEIN` | Industrie und Handwerk | Metallbearbeitung: Feine Maschinenarbeit, Schleifen | 500 | 0.70 | 19 | 60 | 150 | 100 | 150 | Werkstatt - Feine Maschinenarbeit & Schleifen |
| ☐ offen | `IND.HOLZ` | Industrie und Handwerk | Holzbearbeitung: Hobelbank, Leimen, Zusammenbau | 300 | 0.60 | 25 | 80 | 100 | 50 | 100 | Holzbearbeitung - Hobelbank & Zusammenbau |
| ☐ offen | `IND.PRAEZ` | Industrie und Handwerk | Präzisions- und Mikromechanik, Elektronik | 1000 | 0.70 | 19 | 80 | 150 | 100 | 150 | Präzisions- und Mikromechanik / Elektronik |
| ☐ offen | `IND.SCHWEISS` | Industrie und Handwerk | Metallbearbeitung: Schweißen, Grobbearbeitung | 300 | 0.60 | 25 | 60 | 100 | 50 | 100 | Werkstatt - Schweißen & Grobbearbeitung |
| ☐ offen | `KITA.BASTEL` | Kindergärten | Bastelräume | 300 | 0.60 | 19 | 80 | 100 | 50 | 100 | Bastelräume (Handarbeitsräume) |
| ☐ offen | `KITA.KRIPPE` | Kindergärten | Krippenräume | 300 | 0.40 | 22 | 80 | 100 | 50 | 100 | Krippenräume |
| ☐ offen | `KITA.SPIEL` | Kindergärten | Spielzimmer | 300 | 0.40 | 22 | 80 | 100 | 50 | 100 | Spielzimmer |
| ☐ offen | `TECH.HAUSTECHNIK` | Kontrollräume | Haustechnische Anlagen, Schaltgeräteräume | 200 | 0.40 | 25 | 60 | 75 | 50 | 50 | Technikräume / Schaltgeräteräume |
| ☐ offen | `TECH.LEITWARTE` | Kontrollräume | Leitwarten, Kontrollräume | 500 | 0.60 | 16 | 80 | 150 | 100 | 150 | Schaltwarten / Leitstände |
| ☐ offen | `LAGER.LAGER` | Lagerräume | Vorrats- und Lagerräume | 100 | 0.40 | 25 | 60 | 50 | 30 | 50 | Vorrats- und Lagerräume |
| ☐ offen | `LAGER.REGAL` | Lagerräume | Regallager: Fahrwege mit Personenverkehr | 150 | 0.60 | 22 | 60 | 50 | 30 | 50 | Regallager - Fahrwege mit Personenverkehr |
| ☐ offen | `LAGER.VERSAND` | Lagerräume | Versand- und Verpackungsbereiche | 300 | 0.60 | 25 | 60 | 100 | 50 | 100 | Versand- und Verpackungsbereiche |
| ☐ offen | `PARK.EINFAHRT` | Parkhäuser | Ein- und Ausfahrten (tagsüber) | 300 | 0.40 | 25 | 40 | 100 | 50 | 100 | Ein- und Ausfahrtwege (Tag) |
| ☐ offen | `PARK.FAHRWEG` | Parkhäuser | Fahrwege, Parkflächen | 75 | 0.40 | 25 | 40 | 50 | 30 | 50 | Fahrwege & Parkflächen |
| ☐ offen | `PAUSE.ERSTEHILFE` | Pausen-, Sanitär- und Erste-Hilfe-Räume | Räume für medizinische Betreuung | 500 | 0.60 | 16 | 90 | 150 | 100 | 150 | Sanitätsräume & Med. Betreuung |
| ☐ offen | `PAUSE.KANTINE` | Pausen-, Sanitär- und Erste-Hilfe-Räume | Kantinen, Teeküchen | 200 | 0.40 | 22 | 80 | 75 | 50 | 50 | Kantinen & Teeküchen |
| ☐ offen | `PAUSE.PAUSE` | Pausen-, Sanitär- und Erste-Hilfe-Räume | Pausenräume | 100 | 0.40 | 22 | 80 | 50 | 30 | 50 | Pausenräume |
| ☐ offen | `PAUSE.SANITAER` | Pausen-, Sanitär- und Erste-Hilfe-Räume | Garderoben, Waschräume, Bäder, Toiletten | 200 | 0.40 | 25 | 80 | 75 | 50 | 50 | Garderoben, Waschräume & Toiletten/WC |
| ☐ offen | `GASTRO.BUFFET` | Restaurants und Hotels | Selbstbedienungsbuffet | 300 | 0.60 | 22 | 80 | 100 | 50 | 100 | Buffet |
| ☐ offen | `GASTRO.EMPFANG` | Restaurants und Hotels | Empfangs-, Kassen- und Portiertheke | 300 | 0.60 | 22 | 80 | 100 | 50 | 100 | Empfangs- und Portiertheke |
| ☐ offen | `GASTRO.RESTAURANT` | Restaurants und Hotels | Restaurants, Speiseräume | 200 | 0.40 | 22 | 80 | 75 | 50 | 50 | Restaurants & Speiseräume |
| ☐ offen | `IND.KUECHE` | Restaurants und Hotels | Küchen | 500 | 0.60 | 22 | 80 | 150 | 100 | 150 | Großküchen & Gastronomieküchen |
| ☐ offen | `SPORT.I` | Sportstätten (DIN EN 12193) | Klasse I | 500 | 0.70 | – | 60 | 0 | 0 | 0 | Klasse I (Hochleistungswettkämpfe) |
| ☐ offen | `SPORT.II` | Sportstätten (DIN EN 12193) | Klasse II | 300 | 0.60 | – | 60 | 0 | 0 | 0 | Klasse II (Wettkämpfe mittleres Niveau / Training) |
| ☐ offen | `SPORT.III` | Sportstätten (DIN EN 12193) | Klasse III | 200 | 0.50 | – | 20 | 0 | 0 | 0 | Klasse III (Schul- und Freizeitsport) |
| ☐ offen | `HANDEL.KASSE` | Verkaufsräume | Kassenbereich, Packtisch | 500 | 0.60 | 19 | 80 | 150 | 100 | 150 | Kassenbereich & Packtisch |
| ☐ offen | `HANDEL.VERKAUF` | Verkaufsräume | Verkaufsbereich | 300 | 0.40 | 22 | 80 | 100 | 50 | 100 | Verkaufsbereich / Ladenfläche |
| ☐ offen | `VERK.EINGANG` | Verkehrszonen | Eingangshallen | 100 | 0.40 | 22 | 80 | 50 | 30 | 50 | Eingangshallen |
| ☐ offen | `VERK.FLUR` | Verkehrszonen | Verkehrsflächen und Flure | 100 | 0.40 | 28 | 40 | 50 | 30 | 50 | Verkehrsflächen und Flure |
| ☐ offen | `VERK.RAMPE` | Verkehrszonen | Laderampen, Ladebereiche | 150 | 0.40 | 25 | 40 | 50 | 30 | 50 | Laderampen und Ladebereiche |
| ☐ offen | `VERK.TREPPE` | Verkehrszonen | Treppen, Rolltreppen, Fahrbänder | 150 | 0.40 | 25 | 40 | 50 | 30 | 50 | Treppen, Rolltreppen, Fahrbänder |
| geprüft | `34.1` | Büros | Ablage, Kopieren usw. | 300 | 0.40 | 19 | 80 | 100 | 50 | 100 | Ablegen, Kopieren, Büro-Verkehrszonen |
| geprüft | `34.2` | Büros | Schreiben, Tippen, Lesen, Datenverarbeitung | 500 | 0.60 | 19 | 80 | 150 | 100 | 150 | Schreiben, Lesen, Datenverarbeitung (Standard-Büro); CAD-Arbeitsplätze |
| geprüft | `34.3` | Büros | Technisches Zeichnen | 750 | 0.70 | 16 | 80 | 150 | 100 | 150 | Technisches Zeichnen |
| geprüft | `34.4` | Büros | Konferenz- und Besprechungsräume | 500 | 0.60 | 19 | 80 | 150 | 100 | 150 | Konferenz- und Besprechungsräume |
| geprüft | `34.5` | Büros | Empfangstheke | 300 | 0.50 | 22 | 80 | 100 | 50 | 100 | Empfangstheke |
| geprüft | `34.6` | Büros | Archive | 200 | 0.40 | 25 | 80 | 75 | 50 | 50 | Archive |

## Raumtypen und zugeordnete Zeilen

Sollwert im Fenster = Ē_m des Raumtyps (`target_lux` in `config/room_types.json`). Bei Profil ASR A3.4 gilt der Wert der ASR-Zeile.

### Ausbildungsstätten (Schulen & Hochschulen)

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Unterrichtsräume (Grund- u. weiterführende Schulen) | 300 | 0.75 | 0.80 | `EDU.KLASSE` | 300 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Unterrichtsräume für Abendklassen & Erwachsenenbildung | 500 | 0.75 | 0.80 | `EDU.ABEND` | 500 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Hörsäle | 500 | 0.75 | 0.80 | `EDU.HOERSAAL` | 500 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Wandtafel / Tafelbereich | 500 | 0.75 | 0.80 | `EDU.TAFEL` | 500 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Demonstrationstisch | 500 | 0.75 | 0.80 | `EDU.DEMO` | 500 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Zeichensäle / Kunstschulen | 750 | 0.75 | 0.80 | `EDU.KUNSTSCHULE` | 750 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Zeichensäle (allgemein) | 500 | 0.75 | 0.80 | `EDU.KUNST` | 500 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Übungsräume und Laboratorien | 500 | 0.75 | 0.80 | `EDU.LABOR` | 500 | 3.9 | 500 | EN-Zeile offen |
| Handarbeitsräume & Lehrwerkstätten | 500 | 0.75 | 0.80 | `EDU.WERK` | 500 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Computer- und Sprachlabore | 300 | 0.75 | 0.80 | `EDU.EDV` | 300 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Musikübungsräume | 300 | 0.75 | 0.80 | `EDU.MUSIK` | 300 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Lehrerzimmer | 300 | 0.75 | 0.80 | `EDU.LEHRER` | 300 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Bibliotheken - Lesebereiche | 500 | 0.75 | 0.80 | `EDU.BIB_LESEN` | 500 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Bibliotheken - Bücherregale | 200 | 0.75 | 0.80 | `EDU.BIB_REGAL` | 200 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Sporthallen & Gymnastikräume | 300 | 0.00 | 0.80 | `EDU.SPORT` | 300 | 3.3 | 300 | EN-Zeile offen |

### Kindergärten & Vorschulen

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Spielzimmer | 300 | 0.00 | 0.80 | `KITA.SPIEL` | 300 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Krippenräume | 300 | 0.00 | 0.80 | `KITA.KRIPPE` | 300 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Bastelräume (Handarbeitsräume) | 300 | 0.50 | 0.80 | `KITA.BASTEL` | 300 | – | – | EN-Zeile offen, keine ASR-Zeile |

### Büros & Verwaltung

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Schreiben, Lesen, Datenverarbeitung (Standard-Büro) | 500 | 0.75 | 0.80 | `34.2` | 500 | 4.2 | 500 |  |
| CAD-Arbeitsplätze | 500 | 0.75 | 0.80 | `34.2` | 500 | 4.2 | 500 |  |
| Technisches Zeichnen | 750 | 0.75 | 0.80 | `34.3` | 750 | 4.3 | 750 |  |
| Konferenz- und Besprechungsräume | 500 | 0.75 | 0.80 | `34.4` | 500 | 4.2 | 500 |  |
| Ablegen, Kopieren, Büro-Verkehrszonen | 300 | 0.75 | 0.80 | `34.1` | 300 | 4.1 | 300 |  |
| Empfangstheke | 300 | 0.85 | 0.80 | `34.5` | 300 | 3.12 | 300 |  |
| Archive | 200 | 0.75 | 0.80 | `34.6` | 200 | 4.4 | 200 |  |

### Gesundheitseinrichtungen

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Bettenzimmer - Allgemeinbeleuchtung | 100 | 0.75 | 0.80 | `GES.BETT_ALLG` | 100 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Bettenzimmer - Lesebeleuchtung | 300 | 0.75 | 0.80 | `GES.BETT_LESEN` | 300 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Bettenzimmer - Untersuchung & Behandlung | 1000 | 0.75 | 0.80 | `GES.BETT_UNTERS` | 1000 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Untersuchungsräume allgemein | 500 | 0.75 | 0.80 | `GES.UNTERS` | 500 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Untersuchung & Behandlung (speziell) | 1000 | 0.75 | 0.80 | `GES.BEHANDL` | 1000 | – | – | EN-Zeile offen, keine ASR-Zeile |
| OP-Vorbereitungs- und Aufwachräume | 500 | 0.75 | 0.80 | `GES.OP_VOR` | 500 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Operationsräume (Umfeld) | 1000 | 0.75 | 0.80 | `GES.OP` | 1000 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Intensivstation - Allgemeinbeleuchtung | 100 | 0.75 | 0.80 | `GES.ITS_ALLG` | 100 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Intensivstation - Untersuchung | 1000 | 0.75 | 0.80 | `GES.ITS_UNTERS` | 1000 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Dialyse, Dermatologie & Bäder | 500 | 0.75 | 0.80 | `GES.DIALYSE` | 500 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Zahnärztliche Behandlung (Patientenbereich) | 1000 | 0.75 | 0.80 | `GES.ZAHN` | 1000 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Laboratorien und Apotheken | 500 | 0.75 | 0.80 | `GES.LABOR` | 500 | 3.9 | 500 | EN-Zeile offen |
| Warteräume | 200 | 0.75 | 0.80 | `GES.WARTE` | 200 | 3.2 | 200 | EN-Zeile offen |
| Flure (Tag) | 200 | 0.00 | 0.80 | `GES.FLUR_TAG` | 200 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Flure (Nacht) | 50 | 0.00 | 0.80 | `GES.FLUR_NACHT` | 50 | – | – | EN-Zeile offen, keine ASR-Zeile |

### Verkehrszonen & Erschließung

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Verkehrsflächen und Flure | 100 | 0.00 | 0.80 | `VERK.FLUR` | 100 | 1.1 | 50 | EN-Zeile offen |
| Treppen, Rolltreppen, Fahrbänder | 150 | 0.00 | 0.80 | `VERK.TREPPE` | 150 | 1.3 | 100 | EN-Zeile offen |
| Laderampen und Ladebereiche | 150 | 0.00 | 0.80 | `VERK.RAMPE` | 150 | 1.4 | 150 | EN-Zeile offen |
| Eingangshallen | 100 | 0.00 | 0.80 | `VERK.EINGANG` | 100 | 3.11 | 200 | EN-Zeile offen |

### Pausen-, Sanitär- und Erste-Hilfe-Räume

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Kantinen & Teeküchen | 200 | 0.75 | 0.80 | `PAUSE.KANTINE` | 200 | 3.1 | 200 | EN-Zeile offen |
| Pausenräume | 100 | 0.75 | 0.80 | `PAUSE.PAUSE` | 100 | 3.2 | 200 | EN-Zeile offen |
| Garderoben, Waschräume & Toiletten/WC | 200 | 0.75 | 0.80 | `PAUSE.SANITAER` | 200 | 3.4 | 200 | EN-Zeile offen |
| Sanitätsräume & Med. Betreuung | 500 | 0.75 | 0.80 | `PAUSE.ERSTEHILFE` | 500 | 3.5 | 500 | EN-Zeile offen |

### Kontroll- & Technikräume

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Technikräume / Schaltgeräteräume | 200 | 0.00 | 0.80 | `TECH.HAUSTECHNIK` | 200 | 3.6 | 200 | EN-Zeile offen |
| Schaltwarten / Leitstände | 500 | 0.75 | 0.80 | `TECH.LEITWARTE` | 500 | 3.7 | 500 | EN-Zeile offen |

### Lager- und Kühlräume

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Vorrats- und Lagerräume | 100 | 0.00 | 0.80 | `LAGER.LAGER` | 100 | 2.3 | 100 | EN-Zeile offen |
| Versand- und Verpackungsbereiche | 300 | 0.75 | 0.80 | `LAGER.VERSAND` | 300 | 2.1 | 300 | EN-Zeile offen |
| Regallager - Fahrwege mit Personenverkehr | 150 | 0.00 | 0.80 | `LAGER.REGAL` | 150 | 1.2 | 150 | EN-Zeile offen |

### Industrie & Werkstätten

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Werkstatt - Schweißen & Grobbearbeitung | 300 | 0.75 | 0.80 | `IND.SCHWEISS` | 300 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Werkstatt - Feine Maschinenarbeit & Schleifen | 500 | 0.75 | 0.80 | `IND.FEIN` | 500 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Präzisions- und Mikromechanik / Elektronik | 1000 | 0.75 | 0.80 | `IND.PRAEZ` | 1000 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Holzbearbeitung - Hobelbank & Zusammenbau | 300 | 0.75 | 0.80 | `IND.HOLZ` | 300 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Bäckereien - Back- und Vorbereitungsräume | 300 | 0.75 | 0.80 | `IND.BAECKEREI` | 300 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Großküchen & Gastronomieküchen | 500 | 0.85 | 0.80 | `IND.KUECHE` | 500 | 3.10 | 500 | EN-Zeile offen |

### Restaurants und Hotels

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Restaurants & Speiseräume | 200 | 0.75 | 0.80 | `GASTRO.RESTAURANT` | 200 | 3.1 | 200 | EN-Zeile offen |
| Buffet | 300 | 0.85 | 0.80 | `GASTRO.BUFFET` | 300 | 3.1 | 200 | EN-Zeile offen |
| Empfangs- und Portiertheke | 300 | 0.85 | 0.80 | `GASTRO.EMPFANG` | 300 | 3.12 | 300 | EN-Zeile offen |

### Verkaufsräume

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Verkaufsbereich / Ladenfläche | 300 | 0.75 | 0.80 | `HANDEL.VERKAUF` | 300 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Kassenbereich & Packtisch | 500 | 0.85 | 0.80 | `HANDEL.KASSE` | 500 | – | – | EN-Zeile offen, keine ASR-Zeile |

### Parkgaragen

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Ein- und Ausfahrtwege (Tag) | 300 | 0.00 | 0.80 | `PARK.EINFAHRT` | 300 | 1.6 | 400 | EN-Zeile offen |
| Fahrwege & Parkflächen | 75 | 0.00 | 0.80 | `PARK.FAHRWEG` | 75 | 1.2 | 150 | EN-Zeile offen |

### Sportstätten (DIN EN 12193)

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Klasse I (Hochleistungswettkämpfe) | 500 | 0.00 | 0.80 | `SPORT.I` | 500 | 3.3 | 300 | EN-Zeile offen |
| Klasse II (Wettkämpfe mittleres Niveau / Training) | 300 | 0.00 | 0.80 | `SPORT.II` | 300 | 3.3 | 300 | EN-Zeile offen |
| Klasse III (Schul- und Freizeitsport) | 200 | 0.00 | 0.80 | `SPORT.III` | 200 | 3.3 | 300 | EN-Zeile offen |
