# Prüfliste Normwerte (DIN EN 12464-1:2021 / ASR A3.4:2023)

Automatisch erzeugt mit `tools/pruefliste_normwerte.py`. Nicht von Hand bearbeiten.

**Stand:** 6 von 69 EN-Zeilen sind noch Vorschlagswerte (`verified: false`). Räume mit solchen Werten werden berechnet, Ergebnis und Bericht tragen aber den Vermerk „Sollwerte ungeprüft (Vorschlag)“.

**Geprüft gegen** (Spalte „Quelle“), nicht gegen den Normtext selbst:

- AMEV: AMEV „Beleuchtung 2023“ (Stand 03/2025), Anhang 15.1
- TRILUX: TRILUX Beleuchtungspraxis 09/2022, Tabellen nach DIN EN 12464-1:2021 (Wiedergabe mit Erlaubnis des DIN)

## So wird geprüft

1. Zeile mit dem Normtext vergleichen (Ē_m, U_o, R_UGL, R_a; Wand/Decke/Ē_z nach 5.3.3–5.3.6 bzw. Tabellenspalten).
2. In `Lichtberechnung.pushbutton/data/requirements_en_12464_1_2021.json` die Werte korrigieren, bei Bedarf `ref` auf die Tabellennummer der Norm setzen (z. B. `"ref": "44.1"`) und `"verified": true` setzen.
3. Liste neu erzeugen: `python tools/pruefliste_normwerte.py`.

Spalten: Ē_m Wartungswert [lx], U_o Gleichmäßigkeit, UGR-Grenzwert R_UGL, R_a Farbwiedergabe, Ē_m Wand / Decke / zylindrisch [lx] (0 bzw. – = keine Anforderung), Ref.-Nr. der Normtabelle.

## DIN EN 12464-1:2021, Anforderungszeilen

| Status | Ref.-Nr. | Bereich | Sehaufgabe | Ē_m | U_o | R_UGL | R_a | Wand | Decke | Ē_z | Quelle | Bemerkung | verwendet von Raumtyp |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ☐ offen | `EDU.MUSIK` | Ausbildungsstätten | Musikübungsräume | 300 | 0.60 | 19 | 80 | 100 | 75 | 100 | – | DIN EN 12464-1:2021 hat keine eigene Zeile für Musikübungsräume (Ausgabe 2011: 300 lx, UGR 19, Ra 80). Wand/Decke/Ē_z wie Ref.-Nr. 44.11 vorgeschlagen. | Musikübungsräume |
| ☐ offen | `12.2` | Lagerräume | Versand- und Verpackungsbereiche | 300 | 0.60 | 25 | 80 | 50 | 30 | 100 | TRILUX, AMEV | Die Quellen widersprechen sich bei der Decke (TRILUX 50 lx, AMEV 30 lx); 30 lx eingetragen, bitte am Normtext prüfen. | Versand- und Verpackungsbereiche |
| ☐ offen | `37.3` | Restaurants und Hotels | Restaurants, Speiseräume | 200 | 0.40 | – | 80 | 0 | 0 | 0 | TRILUX, AMEV | DIN EN 12464-1 legt für Restaurants und Speisesäle keine Beleuchtungsstärke fest (nur R_a 80, passende Atmosphäre). 200 lx und U_o 0,40 sind ein Planungsvorschlag. | Restaurants & Speiseräume |
| ☐ offen | `SPORT.I` | Sportstätten (DIN EN 12193) | Klasse I | 500 | 0.70 | – | 60 | 0 | 0 | 0 | – | Anforderungen nach DIN EN 12193 (Sportstättenbeleuchtung), nicht Teil der Prüfung gegen DIN EN 12464-1; keine UGR-, Wand-, Decken- oder Ē_z-Anforderung. | Klasse I (Hochleistungswettkämpfe) |
| ☐ offen | `SPORT.II` | Sportstätten (DIN EN 12193) | Klasse II | 300 | 0.60 | – | 60 | 0 | 0 | 0 | – | Anforderungen nach DIN EN 12193 (Sportstättenbeleuchtung), nicht Teil der Prüfung gegen DIN EN 12464-1; keine UGR-, Wand-, Decken- oder Ē_z-Anforderung. | Klasse II (Wettkämpfe mittleres Niveau / Training) |
| ☐ offen | `SPORT.III` | Sportstätten (DIN EN 12193) | Klasse III | 200 | 0.50 | – | 20 | 0 | 0 | 0 | – | Anforderungen nach DIN EN 12193 (Sportstättenbeleuchtung), nicht Teil der Prüfung gegen DIN EN 12464-1; keine UGR-, Wand-, Decken- oder Ē_z-Anforderung. | Klasse III (Schul- und Freizeitsport) |
| geprüft | `44.1` | Ausbildungsstätten | Unterrichtsräume für Abendklassen und Erwachsenenbildung | 500 | 0.60 | 19 | 80 | 150 | 100 | 150 | TRILUX, AMEV | In DIN EN 12464-1:2021 keine eigene Zeile mehr; es gilt Ref.-Nr. 44.1 (Klassenzimmer). | Unterrichtsräume für Abendklassen & Erwachsenenbildung |
| geprüft | `44.24` | Ausbildungsstätten | Bibliotheken: Lesebereiche | 500 | 0.60 | 19 | 80 | 100 | 50 | 100 | TRILUX, AMEV | – | Bibliotheken - Lesebereiche |
| geprüft | `44.23` | Ausbildungsstätten | Bibliotheken: Bücherregale | 200 | 0.60 | 19 | 80 | 0 | 0 | 0 | TRILUX, AMEV | Vertikale Beleuchtungsstärke an den Regalen. Keine Anforderung an Wand, Decke und Ē_z. | Bibliotheken - Bücherregale |
| geprüft | `44.8` | Ausbildungsstätten | Demonstrationstische | 750 | 0.70 | 19 | 80 | 0 | 0 | 0 | TRILUX, AMEV | Keine Anforderung an Wand, Decke und Ē_z. | Demonstrationstisch |
| geprüft | `44.11` | Ausbildungsstätten | Computer-Übungsräume, Sprachlabore | 300 | 0.60 | 19 | 80 | 100 | 75 | 100 | TRILUX, AMEV | Reine Computerarbeiten. | Computer- und Sprachlabore |
| geprüft | `44.2` | Ausbildungsstätten | Hörsäle | 500 | 0.60 | 19 | 80 | 150 | 50 | 150 | TRILUX, AMEV | – | Hörsäle |
| geprüft | `44.1` | Ausbildungsstätten | Unterrichtsräume (Grund- und weiterführende Schulen) | 500 | 0.60 | 19 | 80 | 150 | 100 | 150 | TRILUX, AMEV | – | Unterrichtsräume (Grund- u. weiterführende Schulen) |
| geprüft | `44.13` | Ausbildungsstätten | Zeichensäle | 750 | 0.60 | 19 | 80 | 150 | 100 | 150 | TRILUX | Räume für technisches Zeichnen. | Zeichensäle (allgemein) |
| geprüft | `44.12` | Ausbildungsstätten | Zeichensäle in Kunstschulen | 750 | 0.70 | 19 | 90 | 150 | 100 | 150 | TRILUX, AMEV | 4000 K ≤ T_CP ≤ 6500 K. | Zeichensäle / Kunstschulen |
| geprüft | `44.14` | Ausbildungsstätten | Übungsräume und Laboratorien | 500 | 0.60 | 19 | 80 | 150 | 100 | 150 | TRILUX, AMEV | – | Übungsräume und Laboratorien |
| geprüft | `44.22` | Ausbildungsstätten | Lehrerzimmer | 300 | 0.60 | 19 | 80 | 100 | 50 | 100 | TRILUX, AMEV | – | Lehrerzimmer |
| geprüft | `44.26` | Ausbildungsstätten | Sporthallen, Gymnastikräume | 300 | 0.60 | 22 | 80 | 75 | 30 | 100 | TRILUX, AMEV | Gilt nur für Schulen; Training und Wettkampf nach DIN EN 12193. | Sporthallen & Gymnastikräume |
| geprüft | `44.4` | Ausbildungsstätten | Wandtafeln, Whiteboards | 500 | 0.70 | 19 | 80 | 0 | 0 | 0 | TRILUX, AMEV | Vertikale Beleuchtungsstärke an der Tafel. Keine Anforderung an Wand, Decke und Ē_z. Das UGR-Tabellenverfahren gilt nicht für asymmetrische Tafelleuchten. | Wandtafel / Tafelbereich |
| geprüft | `44.16` | Ausbildungsstätten | Handarbeitsräume, Lehrwerkstätten | 500 | 0.60 | 19 | 80 | 150 | 100 | 150 | TRILUX, AMEV | Lehrwerkstatt (44.16); Bastelräume (44.15) haben Wand 100 lx. | Handarbeitsräume & Lehrwerkstätten |
| geprüft | `34.1` | Büros | Ablage, Kopieren usw. | 300 | 0.40 | 19 | 80 | 100 | 75 | 100 | TRILUX, AMEV | – | Ablegen, Kopieren, Büro-Verkehrszonen |
| geprüft | `34.2` | Büros | Schreiben, Tippen, Lesen, Datenverarbeitung | 500 | 0.60 | 19 | 80 | 150 | 100 | 150 | TRILUX, AMEV | – | Schreiben, Lesen, Datenverarbeitung (Standard-Büro) |
| geprüft | `34.3` | Büros | Technisches Zeichnen | 750 | 0.70 | 16 | 80 | 150 | 100 | 150 | TRILUX, AMEV | – | Technisches Zeichnen |
| geprüft | `34.5.1` | Büros | Konferenz- und Besprechungsräume | 500 | 0.60 | 19 | 80 | 150 | 100 | 150 | TRILUX, AMEV | – | Konferenz- und Besprechungsräume |
| geprüft | `34.6` | Büros | Empfangstheke | 300 | 0.60 | 22 | 80 | 100 | 75 | 100 | TRILUX | – | Empfangstheke |
| geprüft | `34.7` | Büros | Archive | 200 | 0.40 | 25 | 80 | 75 | 50 | 75 | TRILUX, AMEV | – | Archive |
| geprüft | `34.4` | Büros | CAD-Arbeitsplätze | 500 | 0.60 | 19 | 80 | 150 | 100 | 150 | TRILUX, AMEV | – | CAD-Arbeitsplätze |
| geprüft | `48.2` | Gesundheitseinrichtungen | Untersuchung und Behandlung | 1000 | 0.70 | 19 | 90 | 150 | 100 | 150 | TRILUX, AMEV | 4000 K ≤ T_CP ≤ 5000 K. | Untersuchung & Behandlung (speziell) |
| geprüft | `47.1` | Gesundheitseinrichtungen | Bettenzimmer: Allgemeinbeleuchtung | 100 | 0.40 | 19 | 80 | 50 | 30 | 50 | TRILUX | Beleuchtungsstärke auf dem Boden. | Bettenzimmer - Allgemeinbeleuchtung |
| geprüft | `47.2` | Gesundheitseinrichtungen | Bettenzimmer: Lesebeleuchtung | 300 | 0.70 | 19 | 80 | 100 | 75 | 100 | TRILUX | – | Bettenzimmer - Lesebeleuchtung |
| geprüft | `47.4` | Gesundheitseinrichtungen | Bettenzimmer: Untersuchung und Behandlung | 1000 | 0.70 | 19 | 90 | 150 | 100 | 150 | TRILUX | – | Bettenzimmer - Untersuchung & Behandlung |
| geprüft | `53.2` | Gesundheitseinrichtungen | Dialyse, Dermatologie, Bäder | 500 | 0.60 | 19 | 90 | 150 | 100 | 150 | TRILUX | Werte der Dermatologie (53.2); für Dialyse und medizinische Bäder gelten eigene Zeilen. | Dialyse, Dermatologie & Bäder |
| geprüft | `45.4` | Gesundheitseinrichtungen | Flure: nachts | 50 | 0.40 | 22 | 80 | 0 | 0 | 0 | TRILUX, AMEV | Keine Anforderung an Wand, Decke und Ē_z. | Flure (Nacht) |
| geprüft | `45.2` | Gesundheitseinrichtungen | Flure: tagsüber | 100 | 0.40 | 22 | 80 | 50 | 30 | 50 | TRILUX, AMEV | Beleuchtungsstärke auf Bodenhöhe. | Flure (Tag) |
| geprüft | `55.1` | Gesundheitseinrichtungen | Intensivstation: Allgemeinbeleuchtung | 300 | 0.60 | 19 | 90 | 50 | 30 | 50 | TRILUX | Beleuchtungsstärke auf dem Boden. | Intensivstation - Allgemeinbeleuchtung |
| geprüft | `55.3` | Gesundheitseinrichtungen | Intensivstation: Untersuchung und Behandlung | 1000 | 0.70 | 19 | 90 | 150 | 100 | 150 | TRILUX | – | Intensivstation - Untersuchung |
| geprüft | `57.1` | Gesundheitseinrichtungen | Laboratorien und Apotheken | 500 | 0.60 | 19 | 80 | 150 | 100 | 150 | TRILUX | – | Laboratorien und Apotheken |
| geprüft | `54.2` | Gesundheitseinrichtungen | Operationsräume (Allgemeinbeleuchtung) | 1000 | 0.60 | 19 | 90 | 150 | 100 | 150 | TRILUX, AMEV | Umgebung des Operationsfelds. Für den Operationssaal (54.3) nennt die Norm keine Werte für Wand, Decke und Ē_z. | Operationsräume (Umfeld) |
| geprüft | `54.1` | Gesundheitseinrichtungen | OP-Vorbereitungs- und Aufwachräume | 500 | 0.60 | 19 | 90 | 150 | 100 | 150 | TRILUX, AMEV | – | OP-Vorbereitungs- und Aufwachräume |
| geprüft | `48.1` | Gesundheitseinrichtungen | Untersuchungsräume: Allgemeinbeleuchtung | 500 | 0.60 | 19 | 90 | 150 | 100 | 150 | TRILUX, AMEV | 4000 K ≤ T_CP ≤ 5000 K. | Untersuchungsräume allgemein |
| geprüft | `45.1` | Gesundheitseinrichtungen | Warteräume | 200 | 0.40 | 22 | 80 | 75 | 30 | 75 | TRILUX, AMEV | – | Warteräume |
| geprüft | `56.2` | Gesundheitseinrichtungen | Zahnärztliche Behandlung (Patientenbereich) | 1000 | 0.70 | – | 90 | 150 | 100 | 150 | TRILUX | Keine UGR-Anforderung im Patientenbereich; Lichtfarbe tageslichtweiß. | Zahnärztliche Behandlung (Patientenbereich) |
| geprüft | `15.1` | Industrie und Handwerk | Bäckereien: Vorbereitungs- und Backräume | 300 | 0.60 | 22 | 80 | 100 | 50 | 100 | TRILUX | – | Bäckereien - Back- und Vorbereitungsräume |
| geprüft | `26.5` | Industrie und Handwerk | Metallbearbeitung: Feine Maschinenarbeit, Schleifen | 500 | 0.70 | 19 | 80 | 150 | 75 | 150 | TRILUX | Präzisionsbearbeitung, Schleifen < 0,1 mm. | Werkstatt - Feine Maschinenarbeit & Schleifen |
| geprüft | `33.4` | Industrie und Handwerk | Holzbearbeitung: Hobelbank, Leimen, Zusammenbau | 300 | 0.60 | 25 | 80 | 100 | 50 | 100 | TRILUX | – | Holzbearbeitung - Hobelbank & Zusammenbau |
| geprüft | `26.14` | Industrie und Handwerk | Präzisions- und Mikromechanik, Elektronik | 1000 | 0.70 | 19 | 80 | 150 | 100 | 150 | TRILUX | – | Präzisions- und Mikromechanik / Elektronik |
| geprüft | `26.3/26.4` | Industrie und Handwerk | Metallbearbeitung: Schweißen, Grobbearbeitung | 300 | 0.60 | 22 | 80 | 75 | 30 | 75 | TRILUX | R_UGL 25 für Schweißen (26.3) und 22 für grobe und mittlere Maschinenarbeiten (26.4); der strengere Wert ist eingetragen. | Werkstatt - Schweißen & Grobbearbeitung |
| geprüft | `43.3` | Kindergärten | Bastelräume | 300 | 0.60 | 19 | 80 | 100 | 75 | 100 | TRILUX, AMEV | – | Bastelräume (Handarbeitsräume) |
| geprüft | `43.2` | Kindergärten | Krippenräume | 300 | 0.40 | 22 | 80 | 100 | 75 | 100 | TRILUX, AMEV | – | Krippenräume |
| geprüft | `43.1` | Kindergärten | Spielzimmer | 300 | 0.40 | 22 | 80 | 100 | 75 | 100 | TRILUX, AMEV | – | Spielzimmer |
| geprüft | `11.1` | Kontrollräume | Haustechnische Anlagen, Schaltgeräteräume | 200 | 0.40 | 25 | 80 | 50 | 30 | 50 | TRILUX, AMEV | – | Technikräume / Schaltgeräteräume |
| geprüft | `11.3` | Kontrollräume | Leitwarten, Kontrollräume | 300 | 0.60 | 19 | 80 | 100 | 75 | 100 | TRILUX, AMEV | Überwachungsraum; modifizierter Wert 500 lx. ASR A3.4 und DGUV 215-210 nennen 500 lx. | Schaltwarten / Leitstände |
| geprüft | `12.1` | Lagerräume | Vorrats- und Lagerräume | 100 | 0.40 | 25 | 80 | 50 | 30 | 50 | TRILUX, AMEV | 200 lx, wenn dauernd besetzt. | Vorrats- und Lagerräume |
| geprüft | `13.5` | Lagerräume | Regallager: Fahrwege mit Personenverkehr | 150 | 0.50 | 25 | 80 | 0 | 30 | 0 | TRILUX | Regallager, Boden; R_UGL nur in Blickrichtung zur Leuchte. Keine Anforderung an Wand und Ē_z. | Regallager - Fahrwege mit Personenverkehr |
| geprüft | `42.1` | Parkhäuser | Ein- und Ausfahrten (tagsüber) | 300 | 0.40 | 25 | 40 | 75 | 50 | 75 | TRILUX | Beleuchtungsstärke am Boden. | Ein- und Ausfahrtwege (Tag) |
| geprüft | `42.3` | Parkhäuser | Fahrwege, Parkflächen | 75 | 0.40 | 25 | 40 | 50 | 30 | 50 | TRILUX | Interne Verkehrsspuren. Für reine Park- und Abstellflächen gilt 42.4 (U_o 0,25, Wand 30 lx, Decke 15 lx). | Fahrwege & Parkflächen |
| geprüft | `10.7` | Pausen-, Sanitär- und Erste-Hilfe-Räume | Räume für medizinische Betreuung | 500 | 0.60 | 19 | 90 | 150 | 100 | 150 | TRILUX, AMEV | 4000 K ≤ T_CP ≤ 5000 K. | Sanitätsräume & Med. Betreuung |
| geprüft | `10.1` | Pausen-, Sanitär- und Erste-Hilfe-Räume | Kantinen, Teeküchen | 200 | 0.40 | 22 | 80 | 75 | 50 | 75 | TRILUX, AMEV | – | Kantinen & Teeküchen |
| geprüft | `10.2` | Pausen-, Sanitär- und Erste-Hilfe-Räume | Pausenräume | 100 | 0.40 | 22 | 80 | 50 | 30 | 50 | TRILUX, AMEV | ASR A3.4 fordert 200 lx. | Pausenräume |
| geprüft | `10.4` | Pausen-, Sanitär- und Erste-Hilfe-Räume | Garderoben, Waschräume, Bäder, Toiletten | 200 | 0.40 | 25 | 80 | 75 | 50 | 75 | TRILUX, AMEV | – | Garderoben, Waschräume & Toiletten/WC |
| geprüft | `37.5` | Restaurants und Hotels | Selbstbedienungsbuffet | 300 | 0.60 | 22 | 80 | 75 | 50 | 75 | TRILUX | – | Buffet |
| geprüft | `37.1` | Restaurants und Hotels | Empfangs-, Kassen- und Portiertheke | 300 | 0.60 | 22 | 80 | 100 | 75 | 100 | TRILUX | – | Empfangs- und Portiertheke |
| geprüft | `37.2` | Restaurants und Hotels | Küchen | 500 | 0.60 | 22 | 80 | 100 | 75 | 100 | TRILUX, AMEV | – | Großküchen & Gastronomieküchen |
| geprüft | `35.2` | Verkaufsräume | Kassenbereich, Packtisch | 500 | 0.60 | 19 | 80 | 75 | 30 | 100 | TRILUX | – | Kassenbereich & Packtisch |
| geprüft | `35.1` | Verkaufsräume | Verkaufsbereich | 300 | 0.40 | 22 | 80 | 75 | 30 | 75 | TRILUX | – | Verkaufsbereich / Ladenfläche |
| geprüft | `36.1` | Verkehrszonen | Eingangshallen | 100 | 0.40 | 22 | 80 | 50 | 30 | 50 | TRILUX, AMEV | R_UGL nur wenn anwendbar. | Eingangshallen |
| geprüft | `9.1` | Verkehrszonen | Verkehrsflächen und Flure | 100 | 0.40 | 28 | 40 | 50 | 30 | 50 | TRILUX, AMEV | Beleuchtungsstärke auf dem Boden. | Verkehrsflächen und Flure |
| geprüft | `9.5` | Verkehrszonen | Laderampen, Ladebereiche | 150 | 0.40 | 25 | 40 | 50 | 0 | 50 | TRILUX | Keine Anforderung an die Decke. | Laderampen und Ladebereiche |
| geprüft | `9.2` | Verkehrszonen | Treppen, Rolltreppen, Fahrbänder | 100 | 0.40 | 25 | 40 | 50 | 30 | 50 | TRILUX, AMEV | Beleuchtungsstärke auf Bodenhöhe; modifizierter Wert 150 lx. | Treppen, Rolltreppen, Fahrbänder |

## Raumtypen und zugeordnete Zeilen

Sollwert im Fenster = Ē_m des Raumtyps (`target_lux` in `config/room_types.json`). Bei Profil ASR A3.4 gilt der Wert der ASR-Zeile.

### Ausbildungsstätten (Schulen & Hochschulen)

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Unterrichtsräume (Grund- u. weiterführende Schulen) | 500 | 0.75 | 0.80 | `EDU.KLASSE` | 500 | – | – | keine ASR-Zeile |
| Unterrichtsräume für Abendklassen & Erwachsenenbildung | 500 | 0.75 | 0.80 | `EDU.ABEND` | 500 | – | – | keine ASR-Zeile |
| Hörsäle | 500 | 0.75 | 0.80 | `EDU.HOERSAAL` | 500 | – | – | keine ASR-Zeile |
| Wandtafel / Tafelbereich | 500 | 0.75 | 0.80 | `EDU.TAFEL` | 500 | – | – | keine ASR-Zeile |
| Demonstrationstisch | 750 | 0.75 | 0.80 | `EDU.DEMO` | 750 | – | – | keine ASR-Zeile |
| Zeichensäle / Kunstschulen | 750 | 0.75 | 0.80 | `EDU.KUNSTSCHULE` | 750 | – | – | keine ASR-Zeile |
| Zeichensäle (allgemein) | 750 | 0.75 | 0.80 | `EDU.KUNST` | 750 | – | – | keine ASR-Zeile |
| Übungsräume und Laboratorien | 500 | 0.75 | 0.80 | `EDU.LABOR` | 500 | 3.9 | 500 |  |
| Handarbeitsräume & Lehrwerkstätten | 500 | 0.75 | 0.80 | `EDU.WERK` | 500 | – | – | keine ASR-Zeile |
| Computer- und Sprachlabore | 300 | 0.75 | 0.80 | `EDU.EDV` | 300 | – | – | keine ASR-Zeile |
| Musikübungsräume | 300 | 0.75 | 0.80 | `EDU.MUSIK` | 300 | – | – | EN-Zeile offen, keine ASR-Zeile |
| Lehrerzimmer | 300 | 0.75 | 0.80 | `EDU.LEHRER` | 300 | – | – | keine ASR-Zeile |
| Bibliotheken - Lesebereiche | 500 | 0.75 | 0.80 | `EDU.BIB_LESEN` | 500 | – | – | keine ASR-Zeile |
| Bibliotheken - Bücherregale | 200 | 0.75 | 0.80 | `EDU.BIB_REGAL` | 200 | – | – | keine ASR-Zeile |
| Sporthallen & Gymnastikräume | 300 | 0.00 | 0.80 | `EDU.SPORT` | 300 | 3.3 | 300 |  |

### Kindergärten & Vorschulen

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Spielzimmer | 300 | 0.00 | 0.80 | `KITA.SPIEL` | 300 | – | – | keine ASR-Zeile |
| Krippenräume | 300 | 0.00 | 0.80 | `KITA.KRIPPE` | 300 | – | – | keine ASR-Zeile |
| Bastelräume (Handarbeitsräume) | 300 | 0.50 | 0.80 | `KITA.BASTEL` | 300 | – | – | keine ASR-Zeile |

### Büros & Verwaltung

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Schreiben, Lesen, Datenverarbeitung (Standard-Büro) | 500 | 0.75 | 0.80 | `34.2` | 500 | 4.2 | 500 |  |
| CAD-Arbeitsplätze | 500 | 0.75 | 0.80 | `BUERO.CAD` | 500 | 4.2 | 500 |  |
| Technisches Zeichnen | 750 | 0.75 | 0.80 | `34.3` | 750 | 4.3 | 750 |  |
| Konferenz- und Besprechungsräume | 500 | 0.75 | 0.80 | `34.4` | 500 | 4.2 | 500 |  |
| Ablegen, Kopieren, Büro-Verkehrszonen | 300 | 0.75 | 0.80 | `34.1` | 300 | 4.1 | 300 |  |
| Empfangstheke | 300 | 0.85 | 0.80 | `34.5` | 300 | 3.12 | 300 |  |
| Archive | 200 | 0.75 | 0.80 | `34.6` | 200 | 4.4 | 200 |  |

### Gesundheitseinrichtungen

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Bettenzimmer - Allgemeinbeleuchtung | 100 | 0.00 | 0.80 | `GES.BETT_ALLG` | 100 | – | – | keine ASR-Zeile |
| Bettenzimmer - Lesebeleuchtung | 300 | 0.75 | 0.80 | `GES.BETT_LESEN` | 300 | – | – | keine ASR-Zeile |
| Bettenzimmer - Untersuchung & Behandlung | 1000 | 0.75 | 0.80 | `GES.BETT_UNTERS` | 1000 | – | – | keine ASR-Zeile |
| Untersuchungsräume allgemein | 500 | 0.75 | 0.80 | `GES.UNTERS` | 500 | – | – | keine ASR-Zeile |
| Untersuchung & Behandlung (speziell) | 1000 | 0.75 | 0.80 | `GES.BEHANDL` | 1000 | – | – | keine ASR-Zeile |
| OP-Vorbereitungs- und Aufwachräume | 500 | 0.75 | 0.80 | `GES.OP_VOR` | 500 | – | – | keine ASR-Zeile |
| Operationsräume (Umfeld) | 1000 | 0.75 | 0.80 | `GES.OP` | 1000 | – | – | keine ASR-Zeile |
| Intensivstation - Allgemeinbeleuchtung | 300 | 0.00 | 0.80 | `GES.ITS_ALLG` | 300 | – | – | keine ASR-Zeile |
| Intensivstation - Untersuchung | 1000 | 0.75 | 0.80 | `GES.ITS_UNTERS` | 1000 | – | – | keine ASR-Zeile |
| Dialyse, Dermatologie & Bäder | 500 | 0.75 | 0.80 | `GES.DIALYSE` | 500 | – | – | keine ASR-Zeile |
| Zahnärztliche Behandlung (Patientenbereich) | 1000 | 0.75 | 0.80 | `GES.ZAHN` | 1000 | – | – | keine ASR-Zeile |
| Laboratorien und Apotheken | 500 | 0.75 | 0.80 | `GES.LABOR` | 500 | 3.9 | 500 |  |
| Warteräume | 200 | 0.75 | 0.80 | `GES.WARTE` | 200 | 3.2 | 200 |  |
| Flure (Tag) | 100 | 0.00 | 0.80 | `GES.FLUR_TAG` | 100 | – | – | keine ASR-Zeile |
| Flure (Nacht) | 50 | 0.00 | 0.80 | `GES.FLUR_NACHT` | 50 | – | – | keine ASR-Zeile |

### Verkehrszonen & Erschließung

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Verkehrsflächen und Flure | 100 | 0.00 | 0.80 | `VERK.FLUR` | 100 | 1.1 | 50 |  |
| Treppen, Rolltreppen, Fahrbänder | 100 | 0.00 | 0.80 | `VERK.TREPPE` | 100 | 1.3 | 100 |  |
| Laderampen und Ladebereiche | 150 | 0.00 | 0.80 | `VERK.RAMPE` | 150 | 1.4 | 150 |  |
| Eingangshallen | 100 | 0.00 | 0.80 | `VERK.EINGANG` | 100 | 3.11 | 200 |  |

### Pausen-, Sanitär- und Erste-Hilfe-Räume

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Kantinen & Teeküchen | 200 | 0.75 | 0.80 | `PAUSE.KANTINE` | 200 | 3.1 | 200 |  |
| Pausenräume | 100 | 0.75 | 0.80 | `PAUSE.PAUSE` | 100 | 3.2 | 200 |  |
| Garderoben, Waschräume & Toiletten/WC | 200 | 0.75 | 0.80 | `PAUSE.SANITAER` | 200 | 3.4 | 200 |  |
| Sanitätsräume & Med. Betreuung | 500 | 0.75 | 0.80 | `PAUSE.ERSTEHILFE` | 500 | 3.5 | 500 |  |

### Kontroll- & Technikräume

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Technikräume / Schaltgeräteräume | 200 | 0.00 | 0.80 | `TECH.HAUSTECHNIK` | 200 | 3.6 | 200 |  |
| Schaltwarten / Leitstände | 300 | 0.75 | 0.80 | `TECH.LEITWARTE` | 300 | 3.7 | 500 |  |

### Lager- und Kühlräume

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Vorrats- und Lagerräume | 100 | 0.00 | 0.80 | `LAGER.LAGER` | 100 | 2.3 | 100 |  |
| Versand- und Verpackungsbereiche | 300 | 0.75 | 0.80 | `LAGER.VERSAND` | 300 | 2.1 | 300 | EN-Zeile offen |
| Regallager - Fahrwege mit Personenverkehr | 150 | 0.00 | 0.80 | `LAGER.REGAL` | 150 | 1.2 | 150 |  |

### Industrie & Werkstätten

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Werkstatt - Schweißen & Grobbearbeitung | 300 | 0.75 | 0.80 | `IND.SCHWEISS` | 300 | – | – | keine ASR-Zeile |
| Werkstatt - Feine Maschinenarbeit & Schleifen | 500 | 0.75 | 0.80 | `IND.FEIN` | 500 | – | – | keine ASR-Zeile |
| Präzisions- und Mikromechanik / Elektronik | 1000 | 0.75 | 0.80 | `IND.PRAEZ` | 1000 | – | – | keine ASR-Zeile |
| Holzbearbeitung - Hobelbank & Zusammenbau | 300 | 0.75 | 0.80 | `IND.HOLZ` | 300 | – | – | keine ASR-Zeile |
| Bäckereien - Back- und Vorbereitungsräume | 300 | 0.75 | 0.80 | `IND.BAECKEREI` | 300 | – | – | keine ASR-Zeile |
| Großküchen & Gastronomieküchen | 500 | 0.85 | 0.80 | `IND.KUECHE` | 500 | 3.10 | 500 |  |

### Restaurants und Hotels

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Restaurants & Speiseräume | 200 | 0.75 | 0.80 | `GASTRO.RESTAURANT` | 200 | 3.1 | 200 | EN-Zeile offen |
| Buffet | 300 | 0.85 | 0.80 | `GASTRO.BUFFET` | 300 | 3.1 | 200 |  |
| Empfangs- und Portiertheke | 300 | 0.85 | 0.80 | `GASTRO.EMPFANG` | 300 | 3.12 | 300 |  |

### Verkaufsräume

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Verkaufsbereich / Ladenfläche | 300 | 0.75 | 0.80 | `HANDEL.VERKAUF` | 300 | – | – | keine ASR-Zeile |
| Kassenbereich & Packtisch | 500 | 0.85 | 0.80 | `HANDEL.KASSE` | 500 | – | – | keine ASR-Zeile |

### Parkgaragen

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Ein- und Ausfahrtwege (Tag) | 300 | 0.00 | 0.80 | `PARK.EINFAHRT` | 300 | 1.6 | 400 |  |
| Fahrwege & Parkflächen | 75 | 0.00 | 0.80 | `PARK.FAHRWEG` | 75 | 1.2 | 150 |  |

### Sportstätten (DIN EN 12193)

| Raumtyp | Soll [lx] | Nutzebene [m] | WF | EN-Zeile | EN Ē_m | ASR-Zeile | ASR Ē_m | Hinweis |
|---|---|---|---|---|---|---|---|---|
| Klasse I (Hochleistungswettkämpfe) | 500 | 0.00 | 0.80 | `SPORT.I` | 500 | 3.3 | 300 | EN-Zeile offen |
| Klasse II (Wettkämpfe mittleres Niveau / Training) | 300 | 0.00 | 0.80 | `SPORT.II` | 300 | 3.3 | 300 | EN-Zeile offen |
| Klasse III (Schul- und Freizeitsport) | 200 | 0.00 | 0.80 | `SPORT.III` | 200 | 3.3 | 300 | EN-Zeile offen |
