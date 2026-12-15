# -*- coding: utf-8 -*-
import unittest
import sys
import os

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from core.models import RoomGeometry, Luminaire, CalculationPoint, CalculationSettings
from core.ldt_parser import LDTParser
from core.engine import LightingEngine, calculate_single_contribution


class TestLightingEngine(unittest.TestCase):

    def setUp(self):
        # Create a standard isotropic/Lambertian downlight for testing:
        # Intensity I = 1000 cd at nadir (gamma = 0)
        self.photo = LDTParser.create_synthetic_downlight(flux=3000.0)

    def test_inverse_square_law_distance_falloff(self):
        # Luminaire at (0, 0, 3.0). Point 1 at (0, 0, 1.0) -> delta_h = 2.0 m
        # Point 2 at (0, 0, -1.0) -> delta_h = 4.0 m (double distance!)
        # Illuminance at point 2 should be exactly 1/4 of point 1 (since gamma = 0, cos(theta) = 1)
        lum = Luminaire("L1", "TestFam", "TypeA", x=0.0, y=0.0, z=3.0, photometric_data=self.photo)

        p1 = CalculationPoint(0.0, 0.0, z=1.0)  # r = 2.0 m
        p2 = CalculationPoint(0.0, 0.0, z=-1.0) # r = 4.0 m

        e1 = calculate_single_contribution(p1, lum, maintenance_factor=1.0)
        e2 = calculate_single_contribution(p2, lum, maintenance_factor=1.0)

        self.assertGreater(e1, 0.0)
        self.assertGreater(e2, 0.0)
        # Ratio should be 4.0 (r^2 ratio)
        ratio = e1 / e2
        self.assertAlmostEqual(ratio, 4.0, places=3)

    def test_flux_proportionality(self):
        # Doubling flux must double illuminance
        lum1 = Luminaire("L1", "TestFam", "TypeA", x=0.0, y=0.0, z=3.0,
                         luminous_flux=2000.0, photometric_data=self.photo)
        lum2 = Luminaire("L2", "TestFam", "TypeA", x=0.0, y=0.0, z=3.0,
                         luminous_flux=4000.0, photometric_data=self.photo)

        p = CalculationPoint(0.5, 0.5, z=0.75)
        e1 = calculate_single_contribution(p, lum1, maintenance_factor=1.0)
        e2 = calculate_single_contribution(p, lum2, maintenance_factor=1.0)

        self.assertAlmostEqual(e2 / e1, 2.0, places=4)

    def test_maintenance_factor_linearity(self):
        lum = Luminaire("L1", "TestFam", "TypeA", x=0.0, y=0.0, z=3.0, photometric_data=self.photo)
        p = CalculationPoint(1.0, 1.0, z=0.75)

        e_full = calculate_single_contribution(p, lum, maintenance_factor=1.0)
        e_half = calculate_single_contribution(p, lum, maintenance_factor=0.5)

        self.assertAlmostEqual(e_half / e_full, 0.5, places=5)

    def test_superposition_multiple_luminaires(self):
        # Two luminaires contribution must equal sum of individual contributions
        lum1 = Luminaire("L1", "TestFam", "TypeA", x=1.0, y=1.0, z=3.0, photometric_data=self.photo)
        lum2 = Luminaire("L2", "TestFam", "TypeA", x=3.0, y=3.0, z=3.0, photometric_data=self.photo)

        p = CalculationPoint(2.0, 2.0, z=0.75)
        e1 = calculate_single_contribution(p, lum1, maintenance_factor=0.8)
        e2 = calculate_single_contribution(p, lum2, maintenance_factor=0.8)

        p_total = CalculationPoint(2.0, 2.0, z=0.75)
        p_total.add_contribution(lum1.id, e1)
        p_total.add_contribution(lum2.id, e2)

        self.assertAlmostEqual(p_total.illuminance, e1 + e2, places=5)

    def test_non_negative_illuminance(self):
        lum = Luminaire("L1", "TestFam", "TypeA", x=2.0, y=2.0, z=3.0, photometric_data=self.photo)
        # Point far away
        p_far = CalculationPoint(50.0, 50.0, z=0.75)
        e_far = calculate_single_contribution(p_far, lum)
        self.assertGreaterEqual(e_far, 0.0)

        # Point above luminaire -> must be 0.0
        p_above = CalculationPoint(2.0, 2.0, z=4.0)
        e_above = calculate_single_contribution(p_above, lum)
        self.assertEqual(e_above, 0.0)

    def _room_4x4(self):
        outer = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)]
        return RoomGeometry("101", "Buero", "101", 16.0, 3.0, outer)

    def test_synthetic_photometry_marks_result_not_verifiable(self):
        """Ersatzphotometrie darf nicht stillschweigend als Nachweis durchgehen."""
        lums = [Luminaire("L1", "Fam", "Typ", x=2.0, y=2.0, z=2.8)]  # keine Photometrie, kein Lichtstrom
        result = LightingEngine.calculate(self._room_4x4(), lums, CalculationSettings())
        self.assertTrue(result.has_synthetic_fallback)
        self.assertFalse(result.verification_valid)
        self.assertIn("NICHT NACHWEISF", result.warnings[0])
        self.assertIn("3000 lm", result.warnings[0])

    def test_synthetic_photometry_assigned_in_ui_is_detected(self):
        """Auch eine vorab zugewiesene Ersatz-Photometrie (UI-Fallback) wird erkannt."""
        lums = [Luminaire("L1", "Fam", "Typ", x=2.0, y=2.0, z=2.8, photometric_data=self.photo)]
        result = LightingEngine.calculate(self._room_4x4(), lums, CalculationSettings())
        self.assertFalse(result.verification_valid)

    def test_real_photometry_is_verifiable(self):
        demo = os.path.join(parent_dir, "Demo", "35470.ldt")
        photo = LDTParser.parse_file(demo)
        lums = [Luminaire("L1", "Fam", "Typ", x=2.0, y=2.0, z=2.8, photometric_data=photo)]
        result = LightingEngine.calculate(self._room_4x4(), lums, CalculationSettings())
        self.assertFalse(result.has_synthetic_fallback)
        self.assertTrue(result.verification_valid)

    def test_full_room_calculation(self):
        # 4m x 4m room, height 3.0m
        outer = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)]
        room = RoomGeometry("101", "Büro 1", "101", 16.0, 3.0, outer)

        # 4 luminaires symmetrically arranged at (1,1), (1,3), (3,1), (3,3)
        lums = [
            Luminaire("L1", "Fam", "Typ", x=1.0, y=1.0, z=2.8, photometric_data=self.photo),
            Luminaire("L2", "Fam", "Typ", x=1.0, y=3.0, z=2.8, photometric_data=self.photo),
            Luminaire("L3", "Fam", "Typ", x=3.0, y=1.0, z=2.8, photometric_data=self.photo),
            Luminaire("L4", "Fam", "Typ", x=3.0, y=3.0, z=2.8, photometric_data=self.photo)
        ]

        settings = CalculationSettings(
            calc_height=0.75,
            grid_spacing=0.50,
            maintenance_factor=0.80,
            target_illuminance=500.0,
            room_type="Büro"
        )

        result = LightingEngine.calculate(room, lums, settings)

        self.assertGreater(result.points_count, 0)
        self.assertGreater(result.em, 200.0)  # Sane illuminance range
        self.assertGreater(result.emin, 0.0)
        self.assertGreaterEqual(result.emax, result.em)
        self.assertGreaterEqual(result.em, result.emin)
        self.assertGreater(result.u0, 0.0)
        self.assertLessEqual(result.u0, 1.0)


if __name__ == "__main__":
    unittest.main()
