# -*- coding: utf-8 -*-
"""
tests/test_photometry.py
Thematic test suite for:
- LDT file parsing (syntax, symmetry, absolute/relative mode, multiple lamp sets)
- PhotometricData models and 2D bilinear interpolation
- Symmetry classes (Isym 0, 1, 2, 3, 4) and angle folding
- Spherical luminous flux integration (Lambertian, Isotropic, project LDTs)
- Luminaire 3D rotation matrices and coordinate conventions
"""

import os
import sys
import math
import unittest

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from core.models import (
    PhotometricData, Luminaire, CalculationPoint
)
from core.direct import calculate_direct_contribution
from core.ldt_parser import LDTParser, LDTParseError
from tests.reference_rooms import DEMO_DIR, LDT_OLEVEONF_PATH, LDT_DOWNLIGHT_PATH


SAMPLE_LDT_CONTENT = """IPROPLAN TEST
1
1
1
0
7
0
TEST_REPORT
LED Panel 600x600 4000K
ART-1002
panel.ldt
2026-10-01
600
600
40
580
580
0
0
0
0
100
100
1,00
0
1
1
LED
3600
4000
80
30
0.0
0.0 15.0 30.0 45.0 60.0 75.0 90.0
350,5 340,0 300,2 220,0 120,5 30,0 0,0
"""


class TestLDTParser(unittest.TestCase):

    def test_parse_sample_ldt_string(self):
        photo = LDTParser.parse_string(SAMPLE_LDT_CONTENT, "test.ldt")
        self.assertEqual(photo.luminaire_name, "LED Panel 600x600 4000K")
        self.assertEqual(photo.symmetry, 1)  # Rotational symmetry
        self.assertEqual(photo.mc, 1)
        self.assertEqual(photo.ng, 7)
        self.assertAlmostEqual(photo.luminous_flux, 3600.0)
        self.assertEqual(len(photo.gamma_angles), 7)
        self.assertIn(0.0, photo.gamma_angles)
        self.assertIn(90.0, photo.gamma_angles)

        # Candela check at nadir (gamma = 0)
        # raw value is 350.5 cd/klm. For 3600 lm -> 350.5 * 3.6 = 1261.8 cd
        intensity_0 = photo.get_intensity(0.0, 0.0)
        self.assertAlmostEqual(intensity_0, 350.5 * 3.6, places=1)

        # At gamma = 90 -> 0.0 cd
        intensity_90 = photo.get_intensity(0.0, 90.0)
        self.assertAlmostEqual(intensity_90, 0.0)

    def test_synthetic_downlight_generation(self):
        downlight = LDTParser.create_synthetic_downlight(flux=3000.0)
        self.assertIsNotNone(downlight)
        self.assertEqual(downlight.symmetry, 1)
        self.assertAlmostEqual(downlight.luminous_flux, 3000.0)
        # Intensity at nadir should be positive
        i0 = downlight.get_intensity(0.0, 0.0)
        self.assertGreater(i0, 500.0)
        # Intensity at 90 deg should be zero or near zero
        i90 = downlight.get_intensity(0.0, 90.0)
        self.assertLess(i90, 10.0)

    def test_invalid_ldt_handling(self):
        # Empty or short string must raise LDTParseError
        with self.assertRaises(LDTParseError):
            LDTParser.parse_string("INVALID\nSHORT", "broken.ldt")

    def test_parse_real_trilux_ldt_demo_file(self):
        demo_path = os.path.join(parent_dir, "Demo", "OLEVEONF_12_B_22-68_16_ML-840_STAGE_3__TOC_7663140.ldt")
        if os.path.exists(demo_path):
            photo = LDTParser.parse_file(demo_path)
            self.assertIn("OleveonF", photo.luminaire_name)
            self.assertEqual(photo.symmetry, 4)
            self.assertAlmostEqual(photo.luminous_flux, 3100.0)
            # Nadir intensity check (354.48 * 3.100 = 1098.888 cd)
            i0 = photo.get_intensity(0.0, 0.0)
            self.assertAlmostEqual(i0, 1098.888, places=2)
            # Symmetry check: C=0 and C=180 must match exactly
            self.assertAlmostEqual(photo.get_intensity(0.0, 30.0), photo.get_intensity(180.0, 30.0), places=3)
            # C=90 and C=270 must match exactly
            self.assertAlmostEqual(photo.get_intensity(90.0, 30.0), photo.get_intensity(270.0, 30.0), places=3)

    def test_oleveonf_stage_1_reference_file(self):
        """
        Referenzdatei OleveonF 12 B 22-68/16 (Trilux, 2500 lm, 17 W):
        a) Parser-Test mit festen Sollwerten:
           Ityp 2, Isym 4, Mc 360, Ng 181, Dc 1, Dg 1;
           C-Liste 360 Einträge, Datenebenen = 91 (Mc/4+1), Datenwerte = 16471;
           Leerzeile 10 bleibt erhalten; Lampenlichtstrom 2500 lm, LORL 99.9971, DFF 93.4228, Leistung 17 W.
        b) Kugelintegral: 999.91 lm/klm (Toleranz 0.05), Abwärtsanteil 93.43 % (Toleranz 0.05 Prozentpunkte).
        c) Intensitäten als Regressionswerte (cd/klm):
           I(C0,0°) = 354.48, I(C0,30°) = 350.64, I(C0,90°) = 119.95,
           I(C90,30°) = 295.24, I(C90,60°) = 141.53, I(C90,90°) = 2.67.
        d) Geometriedaten & Höhen:
           Zeilen 16-17: Leuchtende Länge (1255 mm) / Breite (95 mm),
           Zeilen 18-21: Die vier Höhen (je 26 mm).
        """
        demo_path = os.path.join(parent_dir, "Demo", "OLEVEONF_12_B_22-68_16_ML-840_STAGE_1__TOC_7663140.ldt")
        self.assertTrue(os.path.exists(demo_path), "Demo-Datei OLEVEONF STAGE 1 muss existieren")
        photo = LDTParser.parse_file(demo_path)

        # a) Parser-Test Sollwerte
        self.assertEqual(photo.ityp, 2)
        self.assertEqual(photo.symmetry, 4)
        self.assertEqual(photo.isym, 4)
        self.assertEqual(photo.mc, 360)
        self.assertEqual(photo.ng, 181)
        self.assertAlmostEqual(photo.dc, 1.0, places=4)
        self.assertAlmostEqual(photo.dg, 1.0, places=4)
        self.assertEqual(len(photo.c_all), 360)
        self.assertEqual(photo.datenebenen, 91)
        self.assertEqual(photo.mc // 4 + 1, 91)
        self.assertEqual(photo.datenwerte, 16471)
        self.assertEqual(photo.datenebenen * photo.ng, 16471)
        self.assertEqual(photo.luminaire_number, u"")  # Leerzeile 10 bleibt erhalten!
        self.assertAlmostEqual(photo.luminous_flux, 2500.0, places=2)
        self.assertAlmostEqual(photo.lorl, 99.9971, places=4)
        self.assertAlmostEqual(photo.dff, 93.4228, places=4)
        self.assertAlmostEqual(photo.wattage, 17.0, places=2)

        # b) Kugelintegral & Abwärtsanteil
        kugelintegral = photo.integrate_luminous_flux(target_flux=1000.0)
        downward_flux = photo.integrate_luminous_flux(target_flux=1000.0, gamma_max=90.0)
        abwaertsanteil = (downward_flux / kugelintegral) * 100.0

        self.assertAlmostEqual(kugelintegral, 999.91, delta=0.05,
                               msg="Kugelintegral ({:.2f} lm/klm) muss 999.91 lm/klm +/- 0.05 entsprechen".format(kugelintegral))
        self.assertAlmostEqual(abwaertsanteil, 93.43, delta=0.05,
                               msg="Abwärtsanteil ({:.2f} %) muss 93.43 % +/- 0.05 Prozentpunkten entsprechen".format(abwaertsanteil))

        # c) Intensitäten als Regressionswerte (cd/klm): target_flux ist der Leuchtenlichtstrom,
        #    1000 lm Lampenlichtstrom entsprechen 1000 lm x LOR
        klm = 1000.0 * photo.lorl / 100.0
        self.assertAlmostEqual(photo.get_intensity(0.0, 0.0, target_flux=klm), 354.48, places=2)
        self.assertAlmostEqual(photo.get_intensity(0.0, 30.0, target_flux=klm), 350.64, places=2)
        self.assertAlmostEqual(photo.get_intensity(0.0, 90.0, target_flux=klm), 119.95, places=2)
        self.assertAlmostEqual(photo.get_intensity(90.0, 30.0, target_flux=klm), 295.24, places=2)
        self.assertAlmostEqual(photo.get_intensity(90.0, 60.0, target_flux=klm), 141.53, places=2)
        self.assertAlmostEqual(photo.get_intensity(90.0, 90.0, target_flux=klm), 2.67, places=2)

        # d) Leuchtende Maße & Höhen (Zeilen 16-17: Länge/Breite, Zeilen 18-21: vier Höhen)
        self.assertAlmostEqual(photo.luminous_length, 1255.0, places=1)
        self.assertAlmostEqual(photo.luminous_width, 95.0, places=1)
        self.assertAlmostEqual(photo.luminous_height_c0, 26.0, places=1)
        self.assertAlmostEqual(photo.luminous_height_c90, 26.0, places=1)
        self.assertAlmostEqual(photo.luminous_height_c180, 26.0, places=1)
        self.assertAlmostEqual(photo.luminous_height_c270, 26.0, places=1)

    def test_linear_luminaire_subsources_decomposition(self):
        """
        e) Teilquellenzerlegung entlang der Längsachse C90 (N = 1, 4, 8, 16):
        Prüft Konvergenz und Nahfeldeffekt im Abstand h = 2.25 m unter der Leuchte.
        """
        from core.direct import calculate_linear_luminaire_subsources

        demo_path = os.path.join(parent_dir, "Demo", "OLEVEONF_12_B_22-68_16_ML-840_STAGE_1__TOC_7663140.ldt")
        photo = LDTParser.parse_file(demo_path)

        # Nadir (0, 0, 0.75 m) bei Montagehöhe 3.0 m (h = 2.25 m)
        e1 = calculate_linear_luminaire_subsources(photo, n_subsources=1, px=0.0, py=0.0, pz=0.75, lum_z=3.0)
        e4 = calculate_linear_luminaire_subsources(photo, n_subsources=4, px=0.0, py=0.0, pz=0.75, lum_z=3.0)
        e8 = calculate_linear_luminaire_subsources(photo, n_subsources=8, px=0.0, py=0.0, pz=0.75, lum_z=3.0)
        e16 = calculate_linear_luminaire_subsources(photo, n_subsources=16, px=0.0, py=0.0, pz=0.75, lum_z=3.0)

        # Bei Ausrichtung der Längsachse entlang C90 (Y-Achse):
        # Punktquelle (N=1) überschätzt Nadir um ca. +6.09 % gegenüber N=16 (Konvergenzniveau)
        diff_1_16 = (e1 - e16) / e16 * 100.0
        self.assertAlmostEqual(diff_1_16, 6.09, delta=0.20,
                               msg="N=1 Überschätzung ({:.2f} %) muss bei ca. +6.09 % liegen".format(diff_1_16))

        # N=4 konvergiert auf ca. 0.34 % an N=16 heran (< 0.5 %)
        diff_4_16 = abs(e4 - e16) / e16 * 100.0
        self.assertLess(diff_4_16, 0.50,
                        msg="N=4 Abweichung ({:.4f} %) muss < 0.50 % sein".format(diff_4_16))

    def test_absolute_photometry_row_26a(self):
        """
        Phase 2c Item 1: Absolutphotometrie-Erkennung.
        Regel nach DIALux Support & AGi32:
        - Zeile 26 = 1, Zeile 26a < 0 (negativ) -> Absolutmodus (is_cd_per_klm = False)
        - Negativer Lichtstrom allein darf KEINEN Absolutmodus auslösen!
        - Negative Lampensatzzahl (Zeile 26 < 0) allein darf KEINEN Absolutmodus auslösen!
        """
        base_lines = SAMPLE_LDT_CONTENT.strip().split("\n")

        # Case 1: Zeile 26a = -1 -> Absolutmodus
        lines_abs = list(base_lines)
        lines_abs[25] = "1"     # Zeile 26: 1 Lampensatz
        lines_abs[26] = "-1"    # Zeile 26a: -1 Lampe (Absolutmodus)
        content_abs = "\n".join(lines_abs)
        photo_abs = LDTParser.parse_string(content_abs, "abs_test.ldt")
        self.assertFalse(photo_abs.is_cd_per_klm, "Zeile 26a < 0 muss is_cd_per_klm = False setzen")
        val_default = photo_abs.get_intensity(0.0, 0.0)
        val_scaled = photo_abs.get_intensity(0.0, 0.0, target_flux=10000.0)
        self.assertAlmostEqual(val_default, 350.5, places=1)
        self.assertAlmostEqual(val_scaled, 350.5, places=1)

        # Case 2: Negativer Lichtstrom allein -> KEIN Absolutmodus
        lines_neg_flux = list(base_lines)
        lines_neg_flux[25] = "1"
        lines_neg_flux[26] = "1"
        lines_neg_flux[28] = "-3600"
        content_neg_flux = "\n".join(lines_neg_flux)
        photo_neg_flux = LDTParser.parse_string(content_neg_flux, "neg_flux.ldt")
        self.assertTrue(photo_neg_flux.is_cd_per_klm, "Negativer Lichtstrom allein darf KEINEN Absolutmodus auslösen")
        self.assertAlmostEqual(photo_neg_flux.luminous_flux, 3600.0, places=1)

        # Case 3: Zeile 26 < 0 -> KEIN Absolutmodus
        lines_neg_sets = list(base_lines)
        lines_neg_sets[25] = "-1"
        lines_neg_sets[26] = "1"
        content_neg_sets = "\n".join(lines_neg_sets)
        photo_neg_sets = LDTParser.parse_string(content_neg_sets, "neg_sets.ldt")
        self.assertTrue(photo_neg_sets.is_cd_per_klm, "Zeile 26 < 0 allein darf KEINEN Absolutmodus auslösen")

    def test_isym3_planes_and_angle_folding(self):
        """Phase 2c Item 2: Isym 3 (Symmetrie zur Ebene C90-C270)."""
        c_angles = [float(i * 15) for i in range(24)]
        g_angles = [0.0, 45.0, 90.0]
        stored_planes = [270.0, 285.0, 300.0, 315.0, 330.0, 345.0, 0.0, 15.0, 30.0, 45.0, 60.0, 75.0, 90.0]
        intensities = []
        for c in stored_planes:
            if c == 270.0:
                val = 100.0
            elif c == 90.0:
                val = 400.0
            elif c == 0.0:
                val = 250.0
            elif c >= 180.0:
                t = (c - 270.0) / 90.0
                val = 100.0 + t * 150.0
            else:
                t = c / 90.0
                val = 250.0 + t * 150.0
            intensities.extend([str(val), str(val), str(val)])

        ldt_lines = [
            "ISYM3_TEST",
            "2", "3", "24", "15", "3", "45",
            "REPORT_ISYM3", "Linear Asymmetric Luminaire", "ART-ISYM3",
            "isym3.ldt", "2026-10-06",
            "1200", "100", "80", "1150", "90", "0", "0", "0", "0",
            "100", "100", "1.0", "0",
            "1", "1", "LED", "1000", "4000", "80", "25",
            "0", "0", "0", "0", "0", "0", "0", "0", "0", "0",
            " ".join(str(c) for c in c_angles),
            " ".join(str(g) for g in g_angles),
            " ".join(intensities)
        ]
        ldt_text = "\n".join(ldt_lines)
        photo = LDTParser.parse_string(ldt_text, "test_isym3.ldt")

        self.assertEqual(photo.symmetry, 3)
        self.assertEqual(photo.datenebenen, 13)
        self.assertEqual(photo.c_planes[0], 270.0)
        self.assertEqual(photo.c_planes[-1], 90.0)

        self.assertAlmostEqual(photo.get_intensity(270.0, 90.0, target_flux=1000.0), 100.0, places=1)
        self.assertAlmostEqual(photo.get_intensity(90.0, 90.0, target_flux=1000.0), 400.0, places=1)
        self.assertAlmostEqual(photo.get_intensity(0.0, 90.0, target_flux=1000.0), 250.0, places=1)
        self.assertAlmostEqual(photo.get_intensity(180.0, 90.0, target_flux=1000.0), 250.0, places=1)
        self.assertAlmostEqual(photo.get_intensity(105.0, 90.0, target_flux=1000.0), 375.0, places=1)
        self.assertAlmostEqual(photo.get_intensity(255.0, 90.0, target_flux=1000.0), 125.0, places=1)
        self.assertAlmostEqual(photo.get_intensity(352.5, 90.0, target_flux=1000.0), 237.5, places=1)
        flux_int = photo.integrate_luminous_flux()
        self.assertGreater(flux_int, 0.0)

    def test_non_equidistant_angles_dc0_dg0(self):
        """Phase 2c Item 6: Nicht-äquidistante Winkel bei Dc = 0 und Dg = 0."""
        c_angles = [0.0, 30.0, 60.0, 90.0]
        g_angles = [0.0, 15.0, 45.0, 90.0]
        intensities = [
            "300.0", "280.0", "150.0", "0.0",
            "300.0", "260.0", "130.0", "0.0",
            "300.0", "240.0", "110.0", "0.0",
            "300.0", "220.0", "90.0",  "0.0",
        ]
        ldt_lines = [
            "NON_EQUIDISTANT_TEST",
            "1", "4", "4", "0", "4", "0",
            "REPORT_NONEQUI", "Non-equidistant Fixture", "ART-NONEQUI",
            "nonequi.ldt", "2026-10-06",
            "600", "600", "50", "580", "580", "0", "0", "0", "0",
            "100", "100", "1.0", "0",
            "1", "1", "LED", "1000", "4000", "80", "20",
            "0", "0", "0", "0", "0", "0", "0", "0", "0", "0",
            " ".join(str(c) for c in c_angles),
            " ".join(str(g) for g in g_angles),
            " ".join(intensities)
        ]
        photo = LDTParser.parse_string("\n".join(ldt_lines), "nonequi.ldt")
        self.assertEqual(photo.c_planes, c_angles)
        self.assertEqual(photo.gamma_angles, g_angles)
        val = photo.get_intensity(15.0, 30.0, target_flux=1000.0)
        self.assertAlmostEqual(val, 205.0, places=1)


class TestOrientationAndRotationMatrix(unittest.TestCase):
    """1.1 Konvention für Leuchtenlage und Rotationsmatrix."""

    def test_default_rotation_matrix(self):
        lum = Luminaire(id="L1", family_name="Downlight", type_name="Typ A", x=0.0, y=0.0, z=3.0, rotation=0.0, tilt=0.0)
        R = lum.get_rotation_matrix()
        self.assertAlmostEqual(R[0][0], 1.0, places=6)
        self.assertAlmostEqual(R[0][1], 0.0, places=6)
        self.assertAlmostEqual(R[1][1], 1.0, places=6)
        self.assertAlmostEqual(R[2][2], 1.0, places=6)

    def test_asymmetric_luminaire_convention_lock(self):
        i_matrix = {
            (0.0, 0.0): 0.0, (0.0, 45.0): 0.0, (0.0, 90.0): 0.0,
            (90.0, 0.0): 0.0, (90.0, 45.0): 1000.0, (90.0, 90.0): 0.0,
            (180.0, 0.0): 0.0, (180.0, 45.0): 0.0, (180.0, 90.0): 0.0,
            (270.0, 0.0): 0.0, (270.0, 45.0): 0.0, (270.0, 90.0): 0.0,
        }
        photo = PhotometricData(
            file_path="asym.ldt", luminaire_name="AsymTest",
            symmetry=0, mc=4, dc=90.0, ng=3, dg=45.0,
            c_planes=[0.0, 90.0, 180.0, 270.0], gamma_angles=[0.0, 45.0, 90.0],
            intensity_matrix=i_matrix, luminous_flux=1000.0, is_cd_per_klm=False
        )

        lum0 = Luminaire(id="L0", family_name="F", type_name="T", x=0.0, y=0.0, z=1.0, rotation=0.0, tilt=0.0)
        lum0.set_photometry(photo)

        pt_plus_y = CalculationPoint(x=0.0, y=1.0, z=0.0, normal=(0.0, 0.0, 1.0))
        pt_minus_y = CalculationPoint(x=0.0, y=-1.0, z=0.0, normal=(0.0, 0.0, 1.0))

        e_plus_y = calculate_direct_contribution(pt_plus_y, lum0)
        e_minus_y = calculate_direct_contribution(pt_minus_y, lum0)

        self.assertGreater(e_plus_y, 10.0, "Point at +Y must receive direct light")
        self.assertEqual(e_minus_y, 0.0, "Point at -Y must receive 0 light")

        lum90 = Luminaire(id="L90", family_name="F", type_name="T", x=0.0, y=0.0, z=1.0, rotation=90.0, tilt=0.0)
        lum90.set_photometry(photo)

        pt_minus_x = CalculationPoint(x=-1.0, y=0.0, z=0.0, normal=(0.0, 0.0, 1.0))
        pt_plus_x = CalculationPoint(x=1.0, y=0.0, z=0.0, normal=(0.0, 0.0, 1.0))

        e_minus_x = calculate_direct_contribution(pt_minus_x, lum90)
        e_plus_x = calculate_direct_contribution(pt_plus_x, lum90)

        self.assertGreater(e_minus_x, 10.0, "CCW 90 deg rotation must direct C90 light towards -X")
        self.assertEqual(e_plus_x, 0.0, "Opposite side +X must receive 0 light")


class TestLDTParserAndSphereIntegration(unittest.TestCase):
    """1.3 LDT-Parser, absolute cd vs cd/klm und Kugel-Integration."""

    def test_analytical_lambertian_integration(self):
        gamma_angles = [float(g) for g in range(0, 95, 5)]
        i_matrix = {}
        for g in gamma_angles:
            val = 1000.0 * math.cos(math.radians(g))
            i_matrix[(0.0, g)] = val

        photo = PhotometricData(
            file_path="lambert.ldt", luminaire_name="Lambert",
            symmetry=1, mc=1, dc=0.0, ng=len(gamma_angles), dg=5.0,
            c_planes=[0.0], gamma_angles=gamma_angles,
            intensity_matrix=i_matrix, luminous_flux=1000.0, is_cd_per_klm=False
        )

        phi_int = photo.integrate_luminous_flux()
        expected_phi = math.pi * 1000.0
        err_pct = abs(phi_int - expected_phi) / expected_phi * 100.0
        self.assertLess(err_pct, 0.5)

    def test_analytical_isotropic_integration(self):
        gamma_angles = [float(g) for g in range(0, 185, 5)]
        c_planes = [0.0, 90.0, 180.0, 270.0]
        i_matrix = {}
        for c in c_planes:
            for g in gamma_angles:
                i_matrix[(c, g)] = 100.0

        photo = PhotometricData(
            file_path="iso_full.ldt", luminaire_name="IsotropicFull",
            symmetry=0, mc=4, dc=90.0, ng=len(gamma_angles), dg=5.0,
            c_planes=c_planes, gamma_angles=gamma_angles,
            intensity_matrix=i_matrix, luminous_flux=1000.0, is_cd_per_klm=False
        )

        phi_int = photo.integrate_luminous_flux()
        expected_phi = 4.0 * math.pi * 100.0
        err_pct = abs(phi_int - expected_phi) / expected_phi * 100.0
        self.assertLess(err_pct, 0.5)

    def test_project_ldt_sphere_integration_all_files(self):
        if not os.path.exists(DEMO_DIR):
            return

        ldt_files = [f for f in os.listdir(DEMO_DIR) if f.lower().endswith(".ldt")]
        self.assertGreaterEqual(len(ldt_files), 5)

        for ldt_f in ldt_files:
            path = os.path.join(DEMO_DIR, ldt_f)
            photo = LDTParser.parse_file(path)
            comp = photo.get_flux_comparison()
            phi_lum = comp["luminaire_flux"]
            phi_int = comp["integrated_flux"]

            err_pct = abs(phi_int - phi_lum) / phi_lum * 100.0
            self.assertLess(err_pct, 1.0)

    def test_c_interpolation_exact_planes(self):
        sample_ldt_content = """TestManufacturer
1
1
1
0.0
3
45.0
Report 1
Test Luminaire Absolute
Num 1
file.ldt
2026-10-06
200.0
200.0
50.0
150.0
150.0
40.0
0.0
0.0
0.0
100.0
100.0
1.0
0.0
1
-1
LED
1500.0
4000
80
25.0
0.0
0.0
45.0
90.0
500.0
350.0
0.0
"""
        photo = LDTParser.parse_string(sample_ldt_content, "sample.ldt")
        self.assertFalse(photo.is_cd_per_klm)
        self.assertEqual(photo.luminous_flux, 1500.0)

        sample_rel = sample_ldt_content.replace("\n1\n-1\nLED\n1500.0", "\n1\n1\nLED\n-1500.0")
        photo_rel = LDTParser.parse_string(sample_rel, "sample_rel.ldt")
        self.assertTrue(photo_rel.is_cd_per_klm)
        self.assertEqual(photo_rel.luminous_flux, 1500.0)


class TestSymmetryAndInterpolation(unittest.TestCase):
    """1.4 Symmetrieklassen 0..4 und zyklische Interpolation über 0/360 Grad."""

    def test_symmetry_class_2_plane_c0_c180(self):
        i_matrix = {
            (0.0, 45.0): 200.0,
            (90.0, 45.0): 400.0,
            (180.0, 45.0): 100.0
        }
        photo = PhotometricData(
            file_path="sym2.ldt", luminaire_name="Sym2",
            symmetry=2, mc=3, dc=90.0, ng=1, dg=0.0,
            c_planes=[0.0, 90.0, 180.0], gamma_angles=[45.0],
            intensity_matrix=i_matrix, luminous_flux=1000.0, is_cd_per_klm=False
        )
        val_270 = photo.get_intensity(270.0, 45.0)
        self.assertAlmostEqual(val_270, 400.0, places=4)
        val_315 = photo.get_intensity(315.0, 45.0)
        val_45 = photo.get_intensity(45.0, 45.0)
        self.assertAlmostEqual(val_315, val_45, places=4)

    def test_symmetry_class_4_quadrant_c0_c90(self):
        i_matrix = {
            (0.0, 30.0): 300.0,
            (90.0, 30.0): 600.0
        }
        photo = PhotometricData(
            file_path="sym4.ldt", luminaire_name="Sym4",
            symmetry=4, mc=2, dc=90.0, ng=1, dg=0.0,
            c_planes=[0.0, 90.0], gamma_angles=[30.0],
            intensity_matrix=i_matrix, luminous_flux=1000.0, is_cd_per_klm=False
        )
        self.assertAlmostEqual(photo.get_intensity(180.0, 30.0), 300.0, places=4)
        self.assertAlmostEqual(photo.get_intensity(270.0, 30.0), 600.0, places=4)
        self.assertAlmostEqual(photo.get_intensity(360.0, 30.0), 300.0, places=4)

    def test_cyclic_interpolation_across_zero_360(self):
        i_matrix = {
            (0.0, 10.0): 100.0,
            (180.0, 10.0): 500.0,
            (360.0, 10.0): 100.0
        }
        photo = PhotometricData(
            file_path="cyclic.ldt", luminaire_name="Cyclic",
            symmetry=0, mc=3, dc=180.0, ng=1, dg=0.0,
            c_planes=[0.0, 180.0, 360.0], gamma_angles=[10.0],
            intensity_matrix=i_matrix, luminous_flux=1000.0, is_cd_per_klm=False
        )
        val_359 = photo.get_intensity(359.0, 10.0)
        val_1 = photo.get_intensity(1.0, 10.0)
        self.assertAlmostEqual(val_359, val_1, places=0)

    def test_symmetry_class_3_plane_c90_c270(self):
        i_matrix = {
            (270.0, 45.0): 250.0,
            (0.0, 45.0): 500.0,
            (90.0, 45.0): 250.0
        }
        photo = PhotometricData(
            file_path="sym3.ldt", luminaire_name="Sym3",
            symmetry=3, mc=3, dc=90.0, ng=1, dg=0.0,
            c_planes=[270.0, 0.0, 90.0], gamma_angles=[45.0],
            intensity_matrix=i_matrix, luminous_flux=1000.0, is_cd_per_klm=False
        )
        self.assertAlmostEqual(photo.get_intensity(0.0, 45.0), 500.0, places=4)
        self.assertAlmostEqual(photo.get_intensity(90.0, 45.0), 250.0, places=4)
        self.assertAlmostEqual(photo.get_intensity(270.0, 45.0), 250.0, places=4)
        self.assertAlmostEqual(photo.get_intensity(180.0, 45.0), 500.0, places=4)
        val_30 = photo.get_intensity(30.0, 45.0)
        val_150 = photo.get_intensity(150.0, 45.0)
        self.assertAlmostEqual(val_30, val_150, places=4)
        val_330 = photo.get_intensity(330.0, 45.0)
        val_210 = photo.get_intensity(210.0, 45.0)
        self.assertAlmostEqual(val_330, val_210, places=4)
        self.assertAlmostEqual(photo.get_intensity(360.0, 45.0), 500.0, places=4)


class TestPhase1cBoundaryAndParser(unittest.TestCase):
    """Randfälle bei Symmetrieklassen, Mehrlampensätzen und Parser-Details."""

    def test_isym_3_boundary_interpolation_at_90_and_270(self):
        i_matrix = {
            (270.0, 30.0): 100.0,
            (0.0, 30.0): 500.0,
            (90.0, 30.0): 300.0
        }
        photo = PhotometricData(
            file_path="sym3_edge.ldt", luminaire_name="Sym3Edge",
            symmetry=3, mc=3, dc=90.0, ng=1, dg=0.0,
            c_planes=[270.0, 0.0, 90.0], gamma_angles=[30.0],
            intensity_matrix=i_matrix, luminous_flux=1000.0, is_cd_per_klm=False
        )
        val_89_9 = photo.get_intensity(89.9, 30.0)
        val_90_1 = photo.get_intensity(90.1, 30.0)
        self.assertAlmostEqual(val_89_9, 300.0, delta=1.0)
        self.assertAlmostEqual(val_90_1, 300.0, delta=1.0)

    def test_isym_0_boundary_interpolation_across_zero_360(self):
        i_matrix = {
            (0.0, 20.0): 100.0,
            (90.0, 20.0): 200.0,
            (180.0, 20.0): 300.0,
            (270.0, 20.0): 400.0
        }
        photo = PhotometricData(
            file_path="sym0_cyclic.ldt", luminaire_name="Sym0Cyclic",
            symmetry=0, mc=4, dc=90.0, ng=1, dg=0.0,
            c_planes=[0.0, 90.0, 180.0, 270.0], gamma_angles=[20.0],
            intensity_matrix=i_matrix, luminous_flux=1000.0, is_cd_per_klm=False
        )
        val_315 = photo.get_intensity(315.0, 20.0)
        self.assertAlmostEqual(val_315, 250.0, places=2)

    def test_multi_lamp_sets_parsing(self):
        content = """Hersteller
1
1
1
0.0
2
90.0
Report
ZweiLampenLeuchte
Nr1
file.ldt
2026-10-06
200.0
200.0
50.0
150.0
150.0
40.0
0.0
0.0
0.0
100.0
100.0
1.0
0.0
2
1
LED Set 1
1500.0
3000K
80
15.0
2
LED Set 2
2500.0
4000K
85
25.0
0.35 0.45 0.52 0.61 0.67 0.73 0.79 0.83 0.86 0.89
0.0
0.0
90.0
400.0
0.0
"""
        photo = LDTParser.parse_string(content, "multi_lamp.ldt")
        self.assertEqual(photo.luminous_flux, 4000.0)
        self.assertAlmostEqual(photo.get_intensity(0.0, 0.0), 1600.0, places=1)

    def test_synthetic_lorl_80_percent_flux_comparison(self):
        gamma_angles = [float(g) for g in range(0, 95, 5)]
        i_matrix = {(0.0, g): (800.0 / math.pi) * math.cos(math.radians(g)) for g in gamma_angles}
        photo = PhotometricData(
            file_path="lorl80.ldt", luminaire_name="LORL80",
            symmetry=1, mc=1, dc=0.0, ng=len(gamma_angles), dg=5.0,
            c_planes=[0.0], gamma_angles=gamma_angles,
            intensity_matrix=i_matrix, luminous_flux=1000.0, lorl=80.0,
            is_cd_per_klm=False
        )
        comp = photo.get_flux_comparison()
        self.assertEqual(comp["lamp_flux"], 1000.0)
        self.assertAlmostEqual(comp["luminaire_flux"], 800.0, places=2)
        self.assertAlmostEqual(comp["integrated_flux"], 800.0, delta=5.0)

    def test_revit_adapter_transform_matrix_and_mirroring(self):
        i_matrix = {
            (0.0, 45.0): 0.0,
            (90.0, 45.0): 1000.0,
            (180.0, 45.0): 0.0,
            (270.0, 45.0): 0.0
        }
        photo = PhotometricData(
            file_path="asym_mirror.ldt", luminaire_name="AsymMirror",
            symmetry=0, mc=4, dc=90.0, ng=1, dg=0.0,
            c_planes=[0.0, 90.0, 180.0, 270.0], gamma_angles=[45.0],
            intensity_matrix=i_matrix, luminous_flux=1000.0, is_cd_per_klm=False
        )

        l_reg = Luminaire(
            id="L_reg", family_name="F", type_name="T", x=0.0, y=0.0, z=2.0,
            rotation_matrix=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
        )
        l_reg.set_photometry(photo)

        l_mir = Luminaire(
            id="L_mir", family_name="F", type_name="T", x=0.0, y=0.0, z=2.0,
            rotation_matrix=((1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0))
        )
        l_mir.set_photometry(photo)

        pt_plus_y = CalculationPoint(x=0.0, y=2.0, z=0.0)
        pt_minus_y = CalculationPoint(x=0.0, y=-2.0, z=0.0)

        e_reg_plus = calculate_direct_contribution(pt_plus_y, l_reg)
        e_reg_minus = calculate_direct_contribution(pt_minus_y, l_reg)
        self.assertGreater(e_reg_plus, 10.0)
        self.assertEqual(e_reg_minus, 0.0)

        e_mir_plus = calculate_direct_contribution(pt_plus_y, l_mir)
        e_mir_minus = calculate_direct_contribution(pt_minus_y, l_mir)
        self.assertEqual(e_mir_plus, 0.0, "Mirrored luminaire must NOT radiate towards +Y")
        self.assertGreater(e_mir_minus, 10.0, "Mirrored luminaire must radiate towards -Y")


class TestPhotometryRotationalSymmetry(unittest.TestCase):

    def test_room_b_photometry_ldt_header_and_rotational_symmetry(self):
        """Photometrie 2005.2575.ldt: Ityp 2, Isym 4, Mc 24, Ng 37, Dg 5.0, Dc 15.0."""
        if not os.path.exists(LDT_DOWNLIGHT_PATH):
            self.skipTest("Demo LDT not found: " + LDT_DOWNLIGHT_PATH)

        photo = LDTParser.parse_file(LDT_DOWNLIGHT_PATH)
        self.assertEqual(photo.ityp, 2)
        self.assertEqual(photo.isym, 4)
        self.assertEqual(photo.ng, 37)
        self.assertEqual(photo.dg, 5.0)
        self.assertEqual(photo.dc, 15.0)
        self.assertEqual(photo.mc, 24)
        self.assertEqual(len(photo.c_planes), 7)
        self.assertEqual(photo.dff, 100.0)

        i_c0_g0 = photo.get_intensity(0.0, 0.0)
        i_c90_g0 = photo.get_intensity(90.0, 0.0)
        self.assertAlmostEqual(i_c90_g0 / i_c0_g0, 1.000, delta=0.005)

        i_c0_g60 = photo.get_intensity(0.0, 60.0)
        i_c90_g60 = photo.get_intensity(90.0, 60.0)
        ratio_60 = i_c90_g60 / i_c0_g60
        self.assertAlmostEqual(ratio_60, 1.071, delta=0.005)


if __name__ == "__main__":
    unittest.main()

