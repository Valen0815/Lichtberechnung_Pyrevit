# -*- coding: utf-8 -*-
import json
import math
import os
import sys
import unittest

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from core.models import RoomGeometry, Luminaire, CalculationSettings
from core.ldt_parser import LDTParser
from core.engine import LightingEngine
from core.ugr import guth_position_index, luminous_area_m2, ugr_at_observer, calculate_ugr
from core.serialization import calculation_result_to_dict

PANEL_LDT = os.path.join(parent_dir, "Demo", "FIDESCASD_G4_M84_PW19_55-965_ETDD_TOC_8889751.ldt")


class TestUGR(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.photo = LDTParser.parse_file(PANEL_LDT)

    def _lum(self, x, y, z=2.8, flux=None):
        return Luminaire("L", "F", "T", x=x, y=y, z=z, photometric_data=self.photo,
                         luminous_flux=flux or self.photo.luminous_flux)

    def test_guth_position_index_reference_values(self):
        # Einhorn-Naeherung: Leuchte 30 Grad ueber Blicklinie ~3.3, seitlich deutlich kleiner
        self.assertAlmostEqual(guth_position_index(30, 0), 3.35, delta=0.05)
        self.assertLess(guth_position_index(30, 90), guth_position_index(30, 0))
        self.assertGreater(guth_position_index(60, 0), guth_position_index(30, 0))
        self.assertAlmostEqual(guth_position_index(0, 45), 1.0, places=6)

    def test_luminous_area_rect_circle_missing(self):
        class P(object):
            pass
        p = P(); p.luminous_length = 600.0; p.luminous_width = 600.0
        self.assertAlmostEqual(luminous_area_m2(p), 0.36, places=6)
        p.luminous_width = 0.0   # Kreis, Laenge = Durchmesser
        self.assertAlmostEqual(luminous_area_m2(p), math.pi * 0.3 ** 2, places=6)
        p.luminous_length = 0.0
        self.assertEqual(luminous_area_m2(p), 0.0)
        self.assertEqual(luminous_area_m2(None), 0.0)

    def test_single_luminaire_matches_hand_calculation(self):
        lum = self._lum(0.0, 0.0)
        eye = (3.0, 0.0, 1.2)
        lb = 40.0
        ugr, used = ugr_at_observer(eye, (-1.0, 0.0), [lum], lb, mf=1.0)
        self.assertEqual(used, 1)
        # unabhaengige Handrechnung
        dx, dz = 3.0, 1.6
        r = math.hypot(dx, dz)
        gamma = math.degrees(math.acos(dz / r))
        intensity = self.photo.get_intensity(0.0, gamma, target_flux=lum.luminous_flux)
        a_p = luminous_area_m2(self.photo) * (dz / r)
        sigma = math.degrees(math.atan2(dz, dx))
        p = guth_position_index(sigma, 0.0)
        expected = 8.0 * math.log10(0.25 / lb * (intensity / a_p) ** 2 * (a_p / r ** 2) / p ** 2)
        self.assertAlmostEqual(ugr, expected, places=2)

    def test_double_flux_adds_4_82(self):
        eye = (3.0, 0.0, 1.2)
        u1, _ = ugr_at_observer(eye, (-1.0, 0.0), [self._lum(0.0, 0.0, flux=3000.0)], 40.0)
        u2, _ = ugr_at_observer(eye, (-1.0, 0.0), [self._lum(0.0, 0.0, flux=6000.0)], 40.0)
        self.assertAlmostEqual(u2 - u1, 8.0 * math.log10(4.0), places=3)

    def test_luminaire_behind_observer_ignored(self):
        lum = self._lum(0.0, 0.0)
        ugr, used = ugr_at_observer((3.0, 0.0, 1.2), (1.0, 0.0), [lum], 40.0)   # Blick weg von Leuchte
        self.assertEqual(used, 0)
        self.assertEqual(ugr, 0.0)

    def test_brighter_background_lowers_ugr(self):
        lum = self._lum(0.0, 0.0)
        u_dark, _ = ugr_at_observer((3.0, 0.0, 1.2), (-1.0, 0.0), [lum], 20.0)
        u_bright, _ = ugr_at_observer((3.0, 0.0, 1.2), (-1.0, 0.0), [lum], 80.0)
        self.assertGreater(u_dark, u_bright)

    def test_no_luminous_area_not_available(self):
        synth = LDTParser.create_synthetic_downlight(flux=3000.0)   # ohne Flaechenangabe
        lum = Luminaire("S", "F", "T", x=2.0, y=2.0, z=2.8, photometric_data=synth)
        room = RoomGeometry("1", "R", "1", 16.0, 3.0, [(0, 0), (4, 0), (4, 4), (0, 4)])
        res = calculate_ugr(room, [lum], CalculationSettings(), 0.8, [], False, "none", 0.0, limit=19.0)
        self.assertFalse(res["available"])
        self.assertTrue(res["notes"])

    def test_initial_state_ignores_maintenance_factor(self):
        import core.ugr as U
        room = RoomGeometry("1", "Buero", "1", 30.0, 2.8, [(0, 0), (6, 0), (6, 5), (0, 5)])
        lums = [Luminaire("L%d%d" % (i, j), "F", "T", x=1.5 + 3 * i, y=1.25 + 2.5 * j, z=2.8,
                          photometric_data=self.photo, luminous_flux=self.photo.luminous_flux)
                for i in range(2) for j in range(2)]
        # Hintergrund aus indirekter Beleuchtungsstaerke mit Wartungsfaktor (wie Radiosity)
        r1 = calculate_ugr(room, lums, CalculationSettings(), 1.0, [], True, "flux", 100.0)
        r07 = calculate_ugr(room, lums, CalculationSettings(), 0.7, [], True, "flux", 70.0)
        self.assertTrue(r07["initial_state"])
        self.assertAlmostEqual(r07["max"], r1["max"], places=1)
        old = U.UGR_INITIAL_STATE
        try:
            U.UGR_INITIAL_STATE = False
            r07m = calculate_ugr(room, lums, CalculationSettings(), 0.7, [], True, "flux", 70.0)
        finally:
            U.UGR_INITIAL_STATE = old
        self.assertAlmostEqual(r1["max"] - r07m["max"], -8.0 * math.log10(0.7), delta=0.11)

    def test_engine_integration_report_and_serialization(self):
        room = RoomGeometry("1", "Buero", "1", 30.0, 2.8, [(0, 0), (6, 0), (6, 5), (0, 5)])
        lums = [Luminaire("L%d%d" % (i, j), "F", "T", x=1.5 + 3 * i, y=1.25 + 2.5 * j, z=2.8,
                          photometric_data=self.photo, luminous_flux=self.photo.luminous_flux)
                for i in range(2) for j in range(2)]
        result = LightingEngine.calculate(room, lums, CalculationSettings())
        ugr = result.ugr
        self.assertTrue(ugr["available"])
        self.assertEqual(ugr["limit"], 19.0)
        self.assertGreater(ugr["max"], 5.0)
        self.assertLess(ugr["max"], 35.0)
        self.assertIsInstance(ugr["met"], bool)
        json.dumps(calculation_result_to_dict(result))   # serialisierbar
        from core.report import generate_html_report
        html = generate_html_report(result, project_name="T", room_geometry=room)
        self.assertIn("Blendungsbewertung (UGR)", html)


if __name__ == "__main__":
    unittest.main()
