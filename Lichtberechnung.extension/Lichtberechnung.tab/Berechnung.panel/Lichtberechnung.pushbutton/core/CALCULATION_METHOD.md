[ANTIGRAVITY | CALCULATION METHOD]

METHOD:
Punktweise photometrische Beleuchtungsberechnung (Point-by-Point Inverse Square & Cosine Law nach CIE / DIN EN 12464-1)

INPUTS:
- Raumgeometrie: 2D-Polygon der Raumumgrenzung (Outer Loop) und Aussparungen (Inner Loops)
- Leuchten: Positionen S = (x_s, y_s, z_s) in Metern, Montagehöhe, Ausrichtung / Drehung alpha_lum in Grad, photometrisches Modell
- Photometrische Daten (EULUMDAT / LDT): Lichtstärkeverteilung I(C, gamma) in cd/klm bzw. cd
- Berechnungseinstellungen: Höhe der Nutzebene h_calc (z.B. 0,75 m), Rasterweite d_grid (z.B. 0,50 m), Wartungsfaktor MF (z.B. 0,80), Randzonenabstand

FORMULAS / ALGORITHM:
1. Rasterung der Nutzebene:
   Ein reguläres kartesisches Gitter mit Schrittweite d_grid wird über die Bounding Box des Raumes gelegt:
   P_{i,j} = (x_{min} + i * d_grid, y_{min} + j * d_grid, h_calc).
   Nur Punkte P, für die room.contains_point(x, y) == True gilt, werden als aktive Berechnungspunkte übernommen.

2. Geometrische Vektoren pro Leuchte k zu Punkt P:
   Delta_x = x_p - x_{s,k}
   Delta_y = y_p - y_{s,k}
   Delta_z = z_p - z_{s,k}   (Hinweis: Bei Deckenleuchten ist z_{s,k} > z_p, daher ist die Höhendifferenz Delta_h = z_{s,k} - z_p > 0)
   Abstand r = sqrt(Delta_x^2 + Delta_y^2 + Delta_h^2)

3. Strahlungswinkel (Gamma) und Einfallswinkel (Theta):
   Der vertikale Ausstrahlungswinkel gamma von der Leuchtenvertikalen (Nadir) ist:
   cos(gamma) = Delta_h / r
   gamma = arccos(Delta_h / r) in Grad.
   Für eine horizontale Nutzebene mit Flächennormalen n = (0, 0, 1) entspricht der Einfallswinkel theta exakt dem Ausstrahlungswinkel gamma:
   cos(theta) = cos(gamma) = Delta_h / r.

4. C-Ebene (Azimutwinkel):
   Im Raumkoordinatensystem ergibt sich der Azimutwinkel aus:
   phi = atan2(Delta_y, Delta_x) in Grad (0..360°).
   Unter Berücksichtigung der Leuchtendrehung alpha_lum im Revit-Modell:
   C_local = (phi - alpha_lum) mod 360°.

5. Lichtstärke I(C_local, gamma):
   Ermittlung der Lichtstärke in Candela (cd) durch Symmetriefaltung und bilineare Interpolation der LDT-Winkeltabelle.
   Falls gamma > 90° (Punkt liegt oberhalb der Leuchte oder Leuchte strahlt nur nach unten), ist I = 0 cd.

6. Punktbeleuchtungsstärke der Einzel-Leuchte:
   E_k(P) = ( I(C_local, gamma) * cos(theta) / r^2 ) * MF
          = ( I(C_local, gamma) * Delta_h / r^3 ) * MF

7. Gesamter Direktanteil am Punkt P:
   E(P) = sum_{k=1}^N E_k(P)

8. Statistische Kennwerte:
   E_m = (1 / N_points) * sum_{p=1}^{N_points} E(P)
   E_min = min_{p} E(P)
   E_max = max_{p} E(P)
   Gleichmäßigkeit U_0 = E_min / E_m

COORDINATE SYSTEM:
- Weltkoordinatensystem: Rechtshändiges kartesisches Koordinatensystem (X = Ost/Rechts, Y = Nord/Oben, Z = Höhe) in SI-Einheiten [m].
- Leuchten-Koordinatensystem: C0 verläuft in Richtung der Leuchtenlängsachse (0°-Richtung bei Drehung 0 entspricht +X-Achse). Positive Drehung alpha_lum erfolgt gegen den Uhrzeigersinn (mathematisch positiv um Z). Nadir (gamma = 0°) zeigt senkrecht nach unten (-Z).

PHOTOMETRIC DATA:
- EULUMDAT (.ldt) gemäß europäischem Standard (CIE).
- Candela-Werte angegeben in cd/klm; Skalierung mit Bemessungs-Lichtstrom Phi_total [lm] und Leuchtenbetriebswirkungsgrad LORL [%]:
  I[cd] = I_raw[cd/klm] * (Phi_total / 1000) * (LORL / 100).
- Unterstützung für IES (Erweiterungsschnittstelle).

INTERPOLATION:
- 2D-bilineare Interpolation im Gitternetz (C_1, C_2) x (gamma_1, gamma_2).
- Stetige Übergänge bei C = 0° / 360°.

ASSUMPTIONS:
- Die Leuchte wird im Verhältnis zum Abstand als Punktlichtquelle approximiert (Abstandsgesetz r >= 5 * d_leuchte).
- Die Berechnungsebene ist horizontal plan auf Höhe h_calc.
- Der Wartungsfaktor MF wirkt linear mindernd auf alle Direktanteile.

LIMITATIONS:
- In Version 1 wird der physikalisch exakte Direktlichtanteil berechnet.
- Raumrückwürfe (Mehrfachreflexionen an Wänden/Decke/Boden nach dem Wirkungsgrad- oder Radiosity-Verfahren) sind für v1 vorbereitet (Reflexionsparameter rho_c, rho_w, rho_f werden erfasst und dokumentiert), werden jedoch in v1 als reiner Direktanteil berechnet und im Bericht explizit als "Direktbeleuchtung (ohne Mehrfachreflexion)" deklariert.

VALIDATION:
- Inverse-Square-Law-Konsistenz (Verdopplung des Abstands senkrecht unter Leuchte reduziert E auf 1/4).
- Lichtstrom-Proportionalität (Verdopplung des Lichtstroms verdoppelt E exakt).
- Symmetrievalidierung (Rotationssymmetrische Leuchte liefert identische Werte bei Drehung).
- Nicht-Negativität: E >= 0 Lux an allen Punkten.

STATUS:
VALIDATED (theoretisches Modell formuliert und für Implementierung freigegeben)
