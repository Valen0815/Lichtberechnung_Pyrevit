# -*- coding: utf-8 -*-
"""
core/ies_parser.py
Parser fuer IES-Photometriedateien (IESNA LM-63-1991/1995/2002, Photometrie-Typ C).

Die Datei wird in dasselbe PhotometricData-Modell wie EULUMDAT ueberfuehrt:
    - Candela-Werte werden auf cd/klm normiert (cd * Multiplikator / (Lichtstrom/1000)),
      sodass die Skalierung ueber den Revit-/UI-Lichtstrom wie bei LDT funktioniert.
    - Absolute Photometrie (Lampenlichtstrom = -1): Lichtstrom wird aus der Verteilung integriert.
    - Teilsymmetrien der horizontalen Winkel (0 / 0-90 / 0-180 / 90-270) werden auf den
      vollen Umfang 0..360 Grad gespiegelt (symmetry=0 bzw. 1 bei Rotationssymmetrie).
    - Nur Photometrie-Typ C (1) wird unterstuetzt. Typ A/B (Aussenbeleuchtung) -> IESParseError.
    - Abmessungen der leuchtenden Oeffnung werden in mm uebernommen; negative Werte (rund)
      werden als Durchmesser interpretiert (Laenge = Durchmesser, Breite = 0).
"""

import os
import re
import math

from .photometry import PhotometricData


class IESParseError(Exception):
    pass


def _read_text(file_path):
    with open(file_path, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("latin-1", errors="replace")


class IESParser(object):

    @classmethod
    def parse_file(cls, file_path):
        if not os.path.exists(file_path):
            raise IESParseError(u"IES-Datei nicht gefunden: {}".format(file_path))
        return cls.parse_string(_read_text(file_path), file_path=file_path)

    @classmethod
    def parse_string(cls, content, file_path=u""):
        lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")

        # Kopf / Schluesselwoerter bis TILT=
        tilt_idx = None
        keywords = {}
        for i, ln in enumerate(lines):
            s = ln.strip()
            if s.upper().startswith("TILT="):
                tilt_idx = i
                break
            m = re.match(r"^\[([^\]]+)\]\s*(.*)$", s)
            if m:
                key = m.group(1).upper()
                keywords[key] = (keywords.get(key, u"") + u" " + m.group(2)).strip()
        if tilt_idx is None:
            raise IESParseError(u"Ungueltige IES-Datei: Zeile 'TILT=' nicht gefunden.")

        tilt_mode = lines[tilt_idx].strip()[5:].strip().upper()
        body = u" ".join(lines[tilt_idx + 1:]).replace(u",", u" ").split()
        pos = 0

        def take(n):
            return body[pos:pos + n]

        try:
            if tilt_mode == "INCLUDE":
                # Lampengeometrie, Anzahl Winkel, Winkel, Faktoren
                n_tilt = int(float(body[1]))
                pos = 2 + 2 * n_tilt
            nums = [float(v) for v in take(13)]
            pos += 13
            (n_lamps, lumens_per_lamp, multiplier, n_vert, n_horiz, ph_type,
             units, width, length, height, ballast, _future, watts) = nums
            n_lamps = int(n_lamps)
            n_vert = int(n_vert)
            n_horiz = int(n_horiz)
            ph_type = int(ph_type)
            units = int(units)
            if n_vert < 1 or n_horiz < 1:
                raise ValueError("Winkelanzahl")
            v_angles = [float(v) for v in body[pos:pos + n_vert]]
            pos += n_vert
            h_angles = [float(v) for v in body[pos:pos + n_horiz]]
            pos += n_horiz
            values = [float(v) for v in body[pos:pos + n_vert * n_horiz]]
        except (ValueError, IndexError) as ex:
            raise IESParseError(u"Ungueltige IES-Datei (Zahlenformat/Umfang): {}".format(ex))

        if len(v_angles) != n_vert or len(h_angles) != n_horiz or len(values) != n_vert * n_horiz:
            raise IESParseError(u"IES-Datei unvollstaendig: Candela-Tabelle hat nicht {} x {} Werte.".format(n_horiz, n_vert))
        if ph_type != 1:
            raise IESParseError(u"Nur IES-Photometrie Typ C wird unterstuetzt (Datei: Typ {}).".format(
                {2: u"B", 3: u"A"}.get(ph_type, ph_type)))

        mult = multiplier if multiplier > 0 else 1.0

        # ---- Vertikalwinkel (gamma) auf 0.. erweitern, falls Tabelle erst spaeter beginnt
        # Matrix: rows[h_index] = {gamma: cd}
        rows = []
        for hi in range(n_horiz):
            rows.append(values[hi * n_vert:(hi + 1) * n_vert])
        gammas = list(v_angles)
        if gammas[0] > 1e-6:
            pre = [0.0]
            if gammas[0] > 0.02:
                pre.append(gammas[0] - 0.01)
            gammas = pre + gammas
            rows = [[0.0] * len(pre) + r for r in rows]

        # ---- Horizontalwinkel auf 0..360 spiegeln
        h_first, h_last = h_angles[0], h_angles[-1]
        planes = {}   # c -> Liste cd je gamma

        def put(c, r):
            c = round(c % 360.0, 6)
            if c not in planes:
                planes[c] = r

        if n_horiz == 1:
            symmetry = 1
            planes[0.0] = rows[0]
        else:
            symmetry = 0
            for h, r in zip(h_angles, rows):
                put(h, r)
                if abs(h_first) < 1e-9 and abs(h_last - 90.0) < 1e-9:       # Quadrantensymmetrie
                    put(180.0 - h, r); put(180.0 + h, r); put(360.0 - h, r)
                elif abs(h_first) < 1e-9 and abs(h_last - 180.0) < 1e-9:    # Ebene C0-C180
                    put(360.0 - h, r)
                elif abs(h_first - 90.0) < 1e-9 and abs(h_last - 270.0) < 1e-9:  # Ebene C90-C270
                    put(180.0 - h, r)
                elif abs(h_first) < 1e-9 and abs(h_last - 360.0) < 1e-9:    # voll
                    pass
                else:
                    pass
            if len(planes) < 2:
                raise IESParseError(u"Nicht unterstuetzter Horizontalwinkel-Bereich {}..{} Grad.".format(h_first, h_last))
            # bei vollem Umfang ist 360 == 0 (bereits ueber Modulo zusammengefuehrt)

        c_planes = sorted(planes.keys())
        # Fuer symmetry=0 muss der Umfang lueckenlos (ohne grosse Luecken) sein
        if symmetry == 0:
            gaps = [(b - a) for a, b in zip(c_planes, c_planes[1:] + [c_planes[0] + 360.0])]
            if max(gaps) > 180.0 + 1e-6:
                raise IESParseError(u"Nicht unterstuetzter Horizontalwinkel-Bereich {}..{} Grad.".format(h_first, h_last))

        # ---- Lichtstrom und Normierung auf cd/klm
        def cd(c, gi):
            return planes[c][gi] * mult

        total_flux = float(lumens_per_lamp) * max(1, n_lamps) if lumens_per_lamp > 0 else 0.0
        if total_flux <= 0.0:
            total_flux = cls._integrate_flux(c_planes, gammas, planes, mult, symmetry)
            if total_flux <= 0.0:
                raise IESParseError(u"Lichtstrom konnte nicht ermittelt werden (leere Verteilung).")
        scale = 1000.0 / total_flux

        matrix = {}
        for c in c_planes:
            for gi, g in enumerate(gammas):
                matrix[(c, g)] = cd(c, gi) * scale

        # ---- Abmessungen (mm)
        f_to_mm = 304.8 if units == 1 else 1000.0
        w, l = abs(width) * f_to_mm, abs(length) * f_to_mm
        if width < 0 or length < 0:           # rund: Durchmesser
            diameter = max(w, l)
            lum_length, lum_width = diameter, 0.0
        else:
            lum_length, lum_width = max(w, l), min(w, l)
        lum_height = abs(height) * f_to_mm

        name = keywords.get("LUMINAIRE") or keywords.get("LUMCAT") or keywords.get("TEST") \
            or os.path.splitext(os.path.basename(file_path))[0] or u"IES-Leuchte"
        ityp = 2 if (lum_width > 0.0 and lum_length > 3.0 * lum_width) else 1

        pd = PhotometricData(
            file_path=file_path,
            luminaire_name=name,
            luminaire_number=keywords.get("LUMCAT", u""),
            ityp=ityp,
            symmetry=symmetry,
            mc=len(c_planes),
            dc=0.0,
            ng=len(gammas),
            dg=0.0,
            c_planes=c_planes,
            gamma_angles=gammas,
            intensity_matrix=matrix,
            luminous_flux=total_flux,
            lorl=100.0,
            conversion_factor=1.0,
            is_cd_per_klm=True,
            dff=100.0,
            luminous_length=lum_length,
            luminous_width=lum_width,
            luminous_height=lum_height,
            wattage=float(watts) if watts else 0.0,
            c_all=c_planes,
        )
        try:
            total = pd.integrate_luminous_flux()
            down = pd.integrate_luminous_flux(gamma_max=90.0)
            if total > 1e-6:
                pd.dff = max(0.0, min(100.0, 100.0 * down / total))
        except Exception:
            pass
        return pd

    @staticmethod
    def _integrate_flux(c_planes, gammas, planes, mult, symmetry):
        """Lichtstrom [lm] aus absoluten Candela-Werten (Zonenintegration)."""
        total = 0.0
        n_c = len(c_planes)
        for gi in range(len(gammas) - 1):
            g1, g2 = math.radians(gammas[gi]), math.radians(gammas[gi + 1])
            if symmetry == 1:
                i_mean = 0.5 * (planes[c_planes[0]][gi] + planes[c_planes[0]][gi + 1]) * mult
                total += i_mean * 2.0 * math.pi * (math.cos(g1) - math.cos(g2))
            else:
                acc = 0.0
                for ci in range(n_c):
                    c = c_planes[ci]
                    c_next = c_planes[(ci + 1) % n_c] + (360.0 if ci + 1 == n_c else 0.0)
                    dc = math.radians(c_next - c)
                    i_mean = 0.25 * mult * (planes[c][gi] + planes[c][gi + 1] +
                                            planes[c_planes[(ci + 1) % n_c]][gi] +
                                            planes[c_planes[(ci + 1) % n_c]][gi + 1])
                    acc += i_mean * dc
                total += acc * (math.cos(g1) - math.cos(g2))
        return max(0.0, total)
