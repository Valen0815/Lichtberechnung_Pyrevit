# -*- coding: utf-8 -*-
"""
tests/test_direct.py
Thematic test suite for:
- Point-by-point direct illuminance calculation (inverse square law, cosine rule)
- Arbitrary surface orientations (floor, ceiling, wall normals)
- Linear luminaire subsource discretization (N=1, 4, 8, 16)
- Maintenance factor linearity (E = fm * Ei) and superposition principle
- Area-weighted illuminance statistics vs unweighted mean
- Coordinate transformations and physical mirroring (det = -1)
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
    PhotometricData, Luminaire, CalculationPoint,
    RoomGeometry, CalculationSettings, CalculationResult
)
from core.direct import (
    calculate_direct_contribution,
    point_direct_illuminance,
    calculate_linear_luminaire_subsources
)
from core.engine import LightingEngine
from core.ldt_parser import LDTParser
from tests.reference_rooms import LDT_OLEVEONF_PATH, DEMO_DIR


class TestDirectRoutine(unittest.TestCase):
    """1.2 Verallgemeinerte Direktroutine und Randfälle."""

    def setUp(self):
        i_matrix = {(0.0, g): 1000.0 for g in [0.0, 45.0, 90.0, 135.0, 180.0]}
        self.photo = PhotometricData(
            file_path="iso.ldt", luminaire_name="Iso1000",
            symmetry=1, mc=1, dc=0.0, ng=5, dg=45.0,
            c_planes=[0.0], gamma_angles=[0.0, 45.0, 90.0, 135.0, 180.0],
            intensity_matrix=i_matrix, luminous_flux=1000.0, is_cd_per_klm=False,
            luminous_length=200.0, luminous_width=200.0, luminous_height=50.0
        )
        self.lum = Luminaire(id="L_iso", family_name="F", type_name="T", x=0.0, y=0.0, z=2.0)
        self.lum.set_photometry(self.photo)

    def test_inverse_square_law_normal(self):
        """Photometrisches Grundgesetz E = I * cos(theta) / r^2."""
        pt = CalculationPoint(x=0.0, y=0.0, z=0.0, normal=(0.0, 0.0, 1.0))
        e = calculate_direct_contribution(pt, self.lum)
        self.assertAlmostEqual(e, 250.0, places=4)

    def test_arbitrary_surface_normal(self):
        """Beliebige Flächennormale: Wand vs Decke vs Boden."""
        pt_wall = CalculationPoint(x=2.0, y=0.0, z=0.0, normal=(-1.0, 0.0, 0.0))
        e_wall = calculate_direct_contribution(pt_wall, self.lum)
        expected = 1000.0 * (1.0 / math.sqrt(2.0)) / 8.0
        self.assertAlmostEqual(e_wall, expected, places=4)

    def test_backside_and_grazing_cos_theta_zero(self):
        """cos(theta) <= 0 liefert exakt 0.0 (Rückseite der Empfängerfläche)."""
        pt_back = CalculationPoint(x=0.0, y=0.0, z=0.0, normal=(0.0, 0.0, -1.0))
        e = calculate_direct_contribution(pt_back, self.lum)
        self.assertEqual(e, 0.0)

    def test_uplight_ceiling_plane(self):
        """Uplight auf die Decke: Deckenpunkt n=(0, 0, -1) über der Leuchte."""
        pt_ceiling = CalculationPoint(x=0.0, y=0.0, z=3.0, normal=(0.0, 0.0, -1.0))
        e_ceiling = calculate_direct_contribution(pt_ceiling, self.lum)
        self.assertAlmostEqual(e_ceiling, 1000.0, places=4)

    def test_singularity_at_zero_distance(self):
        """r -> 0 wird definiert und numerisch stabil ohne Division durch 0 abgefangen."""
        pt_zero = CalculationPoint(x=0.0, y=0.0, z=2.0)
        e = calculate_direct_contribution(pt_zero, self.lum)
        self.assertEqual(e, 0.0)

    def test_point_source_validity_warning(self):
        """5x Ausdehnungs-Regel als optionaler Prüfhinweis (ohne Berechnung zu blockieren)."""
        valid, ratio = self.lum.check_point_source_validity(0.5)
        self.assertFalse(valid)
        self.assertAlmostEqual(ratio, 2.5, places=2)

        valid, ratio = self.lum.check_point_source_validity(2.0)
        self.assertTrue(valid)
        self.assertAlmostEqual(ratio, 10.0, places=2)


class TestMaintenanceFactorLinearityPhase1(unittest.TestCase):
    """1.7 Wartungsfaktor als linearer Skalierungsfaktor."""

    def test_maintenance_factor_equivalence(self):
        photo = LDTParser.create_synthetic_downlight(flux=3000.0)
        lum = Luminaire(id="L_mf", family_name="Downlight", type_name="Typ B", x=2.0, y=2.0, z=2.8)
        lum.set_photometry(photo)
        pt = CalculationPoint(x=2.0, y=2.0, z=0.75)

        e_base = calculate_direct_contribution(pt, lum, maintenance_factor=1.0)
        e_mf80 = calculate_direct_contribution(pt, lum, maintenance_factor=0.80)
        e_mf67 = calculate_direct_contribution(pt, lum, maintenance_factor=0.67)

        self.assertAlmostEqual(e_mf80, 0.80 * e_base, places=4)
        self.assertAlmostEqual(e_mf67, 0.67 * e_base, places=4)

    def test_multi_luminaire_superposition_sum(self):
        photo = LDTParser.create_synthetic_downlight(flux=2000.0)
        l1 = Luminaire(id="L1", family_name="Downlight", type_name="Typ A", x=1.0, y=2.0, z=2.8)
        l2 = Luminaire(id="L2", family_name="Downlight", type_name="Typ A", x=3.0, y=2.0, z=2.8)
        l1.set_photometry(photo)
        l2.set_photometry(photo)
        pt = CalculationPoint(x=2.0, y=2.0, z=0.75)

        e1 = calculate_direct_contribution(pt, l1)
        e2 = calculate_direct_contribution(pt, l2)

        room = RoomGeometry("R1", "Raum", outer_boundary=[(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)])
        settings = CalculationSettings(calc_height=0.75, grid_spacing=1.0, wall_zone_offset=0.0, include_interreflections=False)
        eng = LightingEngine()
        res = eng.calculate(room, [l1, l2], settings)
        center_pt = min(res.points, key=lambda p: math.hypot(p.x - 2.0, p.y - 2.0))
        mf = settings.maintenance_factor
        e1_pt = calculate_direct_contribution(center_pt, l1, maintenance_factor=mf)
        e2_pt = calculate_direct_contribution(center_pt, l2, maintenance_factor=mf)
        self.assertAlmostEqual(center_pt.direct_illuminance, e1_pt + e2_pt, places=4)

    def test_luminous_flux_doubling_linearity(self):
        photo1 = LDTParser.create_synthetic_downlight(flux=1500.0)
        photo2 = LDTParser.create_synthetic_downlight(flux=3000.0)
        l1 = Luminaire(id="L1", family_name="Downlight", type_name="Typ A", x=2.0, y=2.0, z=2.8)
        l2 = Luminaire(id="L2", family_name="Downlight", type_name="Typ A", x=2.0, y=2.0, z=2.8)
        l1.set_photometry(photo1)
        l2.set_photometry(photo2)
        pt = CalculationPoint(x=2.0, y=2.0, z=0.75)

        e1 = calculate_direct_contribution(pt, l1)
        e2 = calculate_direct_contribution(pt, l2)
        self.assertAlmostEqual(e2, 2.0 * e1, places=4)

    def test_maintenance_factor_at_source_vs_result_equivalence(self):
        mf = 0.75
        base_flux = 2000.0
        photo_full = LDTParser.create_synthetic_downlight(flux=base_flux)
        photo_scaled = LDTParser.create_synthetic_downlight(flux=base_flux * mf)

        l_base = Luminaire(id="L_base", family_name="Downlight", type_name="Typ A", x=2.0, y=2.0, z=2.8)
        l_base.set_photometry(photo_full)

        l_scaled = Luminaire(id="L_scaled", family_name="Downlight", type_name="Typ A", x=2.0, y=2.0, z=2.8)
        l_scaled.set_photometry(photo_scaled)

        pt = CalculationPoint(x=2.0, y=2.0, z=0.75)
        e_via_result = calculate_direct_contribution(pt, l_base, maintenance_factor=mf)
        e_via_source = calculate_direct_contribution(pt, l_scaled, maintenance_factor=1.0)
        self.assertAlmostEqual(e_via_result, e_via_source, places=4)


class TestStatisticsAreaWeighting(unittest.TestCase):
    """1.6 Flächengewichtung für Mittelwert E_m."""

    def test_area_weighted_vs_unweighted_statistics(self):
        p1 = CalculationPoint(0, 0, cell_area=1.0)
        p1.direct_illuminance = 100.0
        p1.illuminance = 100.0

        p2 = CalculationPoint(1, 0, cell_area=1.0)
        p2.direct_illuminance = 200.0
        p2.illuminance = 200.0

        p3 = CalculationPoint(2, 0, cell_area=4.0)
        p3.direct_illuminance = 600.0
        p3.illuminance = 600.0

        res = CalculationResult("R1", None, [], [p1, p2, p3])
        stats = res.compute_statistics()

        self.assertAlmostEqual(stats["e_mean"], 450.0, places=4, msg="Area-weighted mean must be 450.0 lx")
        self.assertEqual(stats["e_min"], 100.0)
        self.assertEqual(stats["e_max"], 600.0)
        self.assertAlmostEqual(stats["u0"], 100.0 / 450.0, places=4)


class TestNumericalVerification(unittest.TestCase):
    """Verifies that photometric calculation matches exact analytical formulas within <= 0.1% tolerance."""

    def _create_mock_ldt(self, nadir_cd=1000.0, deg45_cd=800.0, c90_factor=1.0):
        c_planes = [0.0, 90.0, 180.0, 270.0]
        gamma_angles = [0.0, 15.0, 30.0, 45.0, 60.0, 75.0, 90.0]

        matrix = {}
        for c in c_planes:
            factor = c90_factor if (c == 90.0 or c == 270.0) else 1.0
            for g in gamma_angles:
                if g == 0.0:
                    val = nadir_cd
                elif g == 45.0:
                    val = deg45_cd * factor
                elif g == 90.0:
                    val = 0.0
                else:
                    val = (nadir_cd + (deg45_cd - nadir_cd) * (g / 45.0)) * factor if g < 45.0 else (deg45_cd * (90.0 - g) / 45.0) * factor
                matrix[(c, g)] = val

        return PhotometricData(
            luminaire_name="Test Ref Luminaire",
            c_planes=c_planes,
            gamma_angles=gamma_angles,
            intensity_matrix=matrix,
            luminous_flux=1000.0,
            symmetry=1 if c90_factor == 1.0 else 0,
            lorl=100.0,
            dff=100.0
        )

    def test_nadir_inverse_square_law(self):
        pdata = self._create_mock_ldt(nadir_cd=1000.0)
        lum = Luminaire(
            luminaire_id="L1", family_name="Test", type_name="Spot",
            x=5.0, y=5.0, z=2.8, luminous_flux=1000.0, photometric_data=pdata, rotation=0.0
        )
        pt = CalculationPoint(x=5.0, y=5.0, z=0.8, is_inside=True)
        e_calc = point_direct_illuminance(pt, lum, maintenance_factor=0.8)
        expected = 200.0
        self.assertAlmostEqual(e_calc, expected, places=3)

    def test_off_axis_cosine_and_distance_law(self):
        pdata = self._create_mock_ldt(deg45_cd=800.0)
        lum = Luminaire(
            luminaire_id="L1", family_name="Test", type_name="Wide",
            x=0.0, y=0.0, z=2.85, luminous_flux=1000.0, photometric_data=pdata, rotation=0.0
        )
        pt = CalculationPoint(x=2.0, y=0.0, z=0.85, is_inside=True)
        e_calc = point_direct_illuminance(pt, lum, maintenance_factor=0.8)
        expected = (800.0 * (1.0 / math.sqrt(2.0)) / 8.0) * 0.8
        self.assertAlmostEqual(e_calc, expected, places=3)

    def test_height_scaling_inverse_square(self):
        pdata = self._create_mock_ldt(nadir_cd=1000.0)
        lum1 = Luminaire("L1", "Test", "Type", 0.0, 0.0, 2.0, luminous_flux=1000.0, photometric_data=pdata)
        lum2 = Luminaire("L2", "Test", "Type", 0.0, 0.0, 4.0, luminous_flux=1000.0, photometric_data=pdata)
        pt = CalculationPoint(0.0, 0.0, 0.0, is_inside=True)

        e1 = point_direct_illuminance(pt, lum1, maintenance_factor=1.0)
        e2 = point_direct_illuminance(pt, lum2, maintenance_factor=1.0)
        self.assertAlmostEqual(e1, 250.0, places=3)
        self.assertAlmostEqual(e2, 62.5, places=3)
        self.assertAlmostEqual(e2 / e1, 0.25, places=5)

    def test_flux_and_maintenance_factor_linearity(self):
        pdata = self._create_mock_ldt(nadir_cd=1000.0)
        lum_base = Luminaire("L1", "T", "T", 0.0, 0.0, 3.0, luminous_flux=1000.0, photometric_data=pdata)
        lum_double_flux = Luminaire("L2", "T", "T", 0.0, 0.0, 3.0, luminous_flux=2000.0, photometric_data=pdata)

        pt = CalculationPoint(0.0, 0.0, 1.0, is_inside=True)
        e_base = point_direct_illuminance(pt, lum_base, maintenance_factor=0.8)
        e_double_mf = point_direct_illuminance(pt, lum_base, maintenance_factor=1.6)
        e_double_flux = point_direct_illuminance(pt, lum_double_flux, maintenance_factor=0.8)

        self.assertAlmostEqual(e_double_mf, 2.0 * e_base, places=4)
        self.assertAlmostEqual(e_double_flux, 2.0 * e_base, places=4)

    def test_luminaire_rotation_photometric_orientation(self):
        pdata = self._create_mock_ldt(nadir_cd=1000.0, deg45_cd=500.0, c90_factor=2.0)
        lum_unrotated = Luminaire("L1", "T", "T", 0.0, 0.0, 2.0, luminous_flux=1000.0, photometric_data=pdata, rotation=0.0)
        pt_x = CalculationPoint(2.0, 0.0, 0.0, is_inside=True)
        pt_y = CalculationPoint(0.0, 2.0, 0.0, is_inside=True)

        e_x_unrot = point_direct_illuminance(pt_x, lum_unrotated, maintenance_factor=1.0)
        e_y_unrot = point_direct_illuminance(pt_y, lum_unrotated, maintenance_factor=1.0)
        self.assertAlmostEqual(e_y_unrot / e_x_unrot, 2.0, places=3)

        lum_rotated = Luminaire("L2", "T", "T", 0.0, 0.0, 2.0, luminous_flux=1000.0, photometric_data=pdata, rotation=90.0)
        e_x_rot = point_direct_illuminance(pt_x, lum_rotated, maintenance_factor=1.0)
        e_y_rot = point_direct_illuminance(pt_y, lum_rotated, maintenance_factor=1.0)

        self.assertAlmostEqual(e_x_rot, e_y_unrot, places=3)
        self.assertAlmostEqual(e_y_rot, e_x_unrot, places=3)

    def test_full_room_engine_matches_sum_of_points(self):
        pdata = self._create_mock_ldt(nadir_cd=1200.0, deg45_cd=900.0)
        room_poly = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)]
        room_geom = RoomGeometry("R1", "Room", "1.01", 16.0, 3.0, room_poly, level_elevation=0.0)

        lum1 = Luminaire("L1", "T", "T", 1.0, 2.0, 2.8, luminous_flux=1000.0, photometric_data=pdata)
        lum2 = Luminaire("L2", "T", "T", 3.0, 2.0, 2.8, luminous_flux=1000.0, photometric_data=pdata)

        settings = CalculationSettings(
            grid_spacing=0.5,
            calc_height=0.8,
            wall_zone_offset=0.2,
            maintenance_factor=0.8,
            target_illuminance=300.0
        )

        result = LightingEngine.calculate(room_geom, [lum1, lum2], settings=settings)
        direct_values = [pt.e_direct for pt in result.points]
        expected_em_direct = sum(direct_values) / float(len(direct_values))

        self.assertAlmostEqual(result.em_direct, expected_em_direct, places=4)
        self.assertAlmostEqual(result.em, result.em_direct + result.em_indirect, places=4)


class TestMaintenanceFactorLinearityPhase2(unittest.TestCase):
    """6. Wartungsfaktor (EN 12464-1:2021 6.3 Gl. 3)."""

    def test_maintenance_factor_linear_at_source(self):
        poly = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)]
        room = RoomGeometry("R_mf", outer_boundary=poly, height=2.80)
        photo = LDTParser.create_synthetic_downlight(flux=2000.0)
        lum = Luminaire("L1", "Fam", "Typ", 2.0, 2.0, 2.80)
        lum.set_photometry(photo)

        s_base = CalculationSettings(maintenance_factor=1.0, indirect_method="radiosity")
        res_base = LightingEngine.calculate(room, [lum], s_base)

        s_mf80 = CalculationSettings(maintenance_factor=0.80, indirect_method="radiosity")
        res_mf80 = LightingEngine.calculate(room, [lum], s_mf80)

        self.assertAlmostEqual(res_mf80.em, 0.80 * res_base.em, places=3)
        self.assertAlmostEqual(res_mf80.em_direct, 0.80 * res_base.em_direct, places=3)
        self.assertAlmostEqual(res_mf80.em_indirect, 0.80 * res_base.em_indirect, places=3)
        self.assertEqual(res_mf80.f_m, 0.80)
        self.assertIn("ISO/CIE TS 22012", res_mf80.f_m_assumptions)


class TestReferenceRegressionAndMirroring(unittest.TestCase):
    """Referenzrechnung (16 Teilquellen) und Spiegelungstest (det = -1)."""

    def test_reference_oleveonf_point_regression_n16(self):
        demo_ldt = os.path.join(DEMO_DIR, "OLEVEONF_12_B_22-68_16_ML-840_STAGE_1__TOC_7663140.ldt")
        self.assertTrue(os.path.exists(demo_ldt), "OleveonF LDT file must exist in Demo/")
        photo = LDTParser.parse_file(demo_ldt)

        ref_targets = {
            (0.0, 0.0): 165.0,
            (1.0, 0.0): 118.5,
            (2.0, 0.0): 52.1,
            (0.0, 1.0): 133.6,
            (0.0, 2.0): 49.5,
            (1.0, 1.0): 103.0,
            (2.0, 1.0): 52.4,
        }

        for (px, py), e_ref in ref_targets.items():
            e_calc = calculate_linear_luminaire_subsources(
                photo, n_subsources=16,
                px=px, py=py, pz=0.75,
                lum_x=0.0, lum_y=0.0, lum_z=3.0,
                target_flux=2500.0, maintenance_factor=1.0,
                axis='World-X'
            )
            rel_err_pct = abs(e_calc - e_ref) / e_ref * 100.0
            self.assertLess(
                rel_err_pct, 1.0,
                "Point ({}, {}): berechnet={:.2f} lx vs Soll={:.2f} lx (diff {:.2f}%, expected <= 1.0%)".format(
                    px, py, e_calc, e_ref, rel_err_pct
                )
            )

    def test_dialux_oleveonf_point_regression_n16(self):
        return self.test_reference_oleveonf_point_regression_n16()

    def test_mirroring_determinant_minus_one_isym2(self):
        c_planes = [0.0, 30.0, 60.0, 90.0, 120.0, 150.0, 180.0]
        gamma_angles = [0.0, 30.0, 60.0]
        imat = {}
        for c in c_planes:
            for g in gamma_angles:
                imat[(c, g)] = (180.0 - c) * 2.0 + 50.0

        photo = PhotometricData(
            symmetry=2, c_planes=c_planes, gamma_angles=gamma_angles,
            intensity_matrix=imat, luminous_flux=1000.0
        )

        lum_normal = Luminaire("L_norm", "Fam", "Typ", 0.0, 0.0, 3.0, rotation=0.0, tilt=0.0)
        lum_normal.set_photometry(photo)

        lum_mirr_quer = Luminaire("L_quer", "Fam", "Typ", 0.0, 0.0, 3.0, rotation=0.0, tilt=0.0)
        lum_mirr_quer.set_photometry(photo)
        lum_mirr_quer.rotation_matrix = ((-1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))

        lum_mirr_laengs = Luminaire("L_laengs", "Fam", "Typ", 0.0, 0.0, 3.0, rotation=0.0, tilt=0.0)
        lum_mirr_laengs.set_photometry(photo)
        lum_mirr_laengs.rotation_matrix = ((1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0))

        pt_x = CalculationPoint(1.0, 0.0, 0.0)
        e_norm = calculate_direct_contribution(pt_x, lum_normal)
        e_quer = calculate_direct_contribution(pt_x, lum_mirr_quer)
        e_laengs = calculate_direct_contribution(pt_x, lum_mirr_laengs)

        self.assertGreater(e_norm, e_quer * 2.0)
        self.assertAlmostEqual(e_norm, 38.896, delta=0.01)
        self.assertAlmostEqual(e_quer, 4.743, delta=0.01)
        self.assertAlmostEqual(e_laengs, 38.896, delta=0.01)


# Backwards compatibility alias
TestDIALuxRegressionAndMirroring = TestReferenceRegressionAndMirroring


if __name__ == "__main__":
    unittest.main()

