# -*- coding: utf-8 -*-
"""Deckenhöhe: Quellenkette, Stichpunkt-Auswertung, Raumparameter und Wirkung in der Berechnung."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.ceiling import (parse_length_m, ceiling_from_samples, ceiling_from_luminaires, sample_points,
                          resolve_ceiling_height, luminaires_above_ceiling)
from core.models import RoomGeometry, Luminaire, CalculationSettings
from core.engine import LightingEngine
from core.ldt_parser import LDTParser
from core.storage import compute_room_fingerprint

DEMO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Demo")


def _room(height=3.70, floor=0.0):
    return RoomGeometry("1", "ELT", "9012", 20.0, height, [(0, 0), (5, 0), (5, 4), (0, 4)], level_elevation=floor)


def _lum(z, insertion=None, top=None, down=True, x=2.5, y=2.0, pd=None):
    lum = Luminaire("L", "F", "T", x, y, z, emit_downwards=down, photometric_data=pd)
    lum.insertion_z = insertion
    lum.body_top_z = top
    return lum


class TestParseLength(unittest.TestCase):
    def test_formats(self):
        self.assertAlmostEqual(parse_length_m(u"3,00"), 3.0)
        self.assertAlmostEqual(parse_length_m(u"3.25 m"), 3.25)
        self.assertAlmostEqual(parse_length_m(u"300 cm"), 3.0)
        self.assertAlmostEqual(parse_length_m(u"3000 mm"), 3.0)
        self.assertAlmostEqual(parse_length_m(u"2750"), 2.75)
        self.assertAlmostEqual(parse_length_m(3.1), 3.1)

    def test_implausible(self):
        self.assertIsNone(parse_length_m(u""))
        self.assertIsNone(parse_length_m(u"abc"))
        self.assertIsNone(parse_length_m(u"0,5"))
        self.assertIsNone(parse_length_m(u"45"))
        self.assertIsNone(parse_length_m(None))


class TestSamples(unittest.TestCase):
    def test_ceiling_covering_most_points(self):
        h, src, cov = ceiling_from_samples([3.0, 3.0, 3.0, None, 3.0], [3.7] * 5, 5)
        self.assertEqual((h, src), (3.0, "ceiling"))
        self.assertAlmostEqual(cov, 0.8)

    def test_partial_ceiling_falls_back_to_slab(self):
        h, src, _ = ceiling_from_samples([3.0, None, None, None, None], [3.7] * 5, 5)
        self.assertEqual((h, src), (3.7, "slab"))

    def test_ceiling_of_storey_above_ignored(self):
        # Raum ohne abgehängte Decke: die Decke des Obergeschosses (über der Rohdecke) zählt nicht
        h, src, cov = ceiling_from_samples([6.80] * 9, [3.70] * 9, 9)
        self.assertEqual(src, "slab")
        self.assertAlmostEqual(h, 3.70)
        h, src, cov = ceiling_from_samples([3.00] * 9, [3.70] * 9, 9)
        self.assertEqual(src, "ceiling")
        self.assertAlmostEqual(h, 3.00)

    def test_nothing_found(self):
        self.assertEqual(ceiling_from_samples([], [None, None], 2), (None, None, 0.0))

    def test_ignores_implausible_hits(self):
        # Treffer unter 1,80 m (z. B. Einbauten) zählen nicht
        h, src, _ = ceiling_from_samples([1.2, 1.2, 3.0], [], 3)
        self.assertEqual((h, src), (None, None))


class TestSamplePoints(unittest.TestCase):
    def test_rectangle_3x3(self):
        pts = sample_points(_room(), 3)
        self.assertEqual(len(pts), 9)
        self.assertTrue(all(0 < x < 5 and 0 < y < 4 for x, y in pts))

    def test_l_shape_only_inside(self):
        room = RoomGeometry("2", "L", "2", 36.0, 3.0, [(0, 0), (8, 0), (8, 3), (3, 3), (3, 7), (0, 7)])
        pts = sample_points(room, 3)
        self.assertTrue(pts)
        self.assertTrue(all(room.contains_point(x, y) for x, y in pts))


class TestResolve(unittest.TestCase):
    def test_priority_manual_first(self):
        room = _room()
        room.ceiling_height, room.ceiling_source, room.ceiling_label = 3.0, "ceiling", u"Decke in ARC.rvt"
        self.assertEqual(resolve_ceiling_height(room, [], manual=2.9)[:2], (2.9, "manual"))
        self.assertEqual(resolve_ceiling_height(room, [], manual=None), (3.0, "ceiling", u"Decke in ARC.rvt"))

    def test_luminaires_without_model(self):
        room = _room(height=2.44, floor=10.0)        # MEP-Raum mit Standardhöhe
        lums = [_lum(12.95, insertion=13.0, top=13.0), _lum(12.2, insertion=12.2, down=True)]
        h, src, _ = resolve_ceiling_height(room, lums)
        self.assertAlmostEqual(h, 3.0)
        self.assertEqual(src, "luminaires")

    def test_uplights_and_disabled_ignored(self):
        room = _room(height=2.44)
        up = _lum(4.0, insertion=4.0, down=False)
        off = _lum(5.0, insertion=5.0)
        off.is_disabled = True
        self.assertIsNone(ceiling_from_luminaires(room, [up, off]))
        self.assertEqual(resolve_ceiling_height(room, [up, off])[:2], (2.44, "room"))

    def test_invalid_manual_ignored(self):
        self.assertEqual(resolve_ceiling_height(_room(), [], manual=0.5)[1], "room")

    def test_luminaire_above_ceiling(self):
        lums = [_lum(3.2), _lum(2.9)]
        self.assertEqual(len(luminaires_above_ceiling(lums, 3.0)), 1)


class TestEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pd = LDTParser.parse_file(os.path.join(DEMO, "39814.ldt"))

    def _lums(self, z):
        return [Luminaire("L%d" % i, "F", "T", x, 2.0, z, photometric_data=self.pd, photometric_file="x.ldt")
                for i, x in enumerate((1.25, 3.75))]

    def test_model_ceiling_used_and_reported(self):
        room = _room(height=3.70)
        room.ceiling_height, room.ceiling_source, room.ceiling_label = 3.0, "ceiling", u"Decke in ARC.rvt"
        res = LightingEngine.calculate(room, self._lums(2.95), CalculationSettings(maintenance_factor=0.8))
        self.assertAlmostEqual(res.room_height, 3.0)
        self.assertAlmostEqual(res.room_geometry.height, 3.0)
        self.assertEqual(res.ceiling_source, "ceiling")
        self.assertEqual(res.ceiling_label, u"Decke in ARC.rvt")
        self.assertAlmostEqual(room.height, 3.70)   # Eingabe unverändert

    def test_manual_height_changes_result_and_fingerprint(self):
        room = _room(height=3.70)
        lums = self._lums(2.95)
        s_auto = CalculationSettings(maintenance_factor=0.8)
        s_man = CalculationSettings(maintenance_factor=0.8, ceiling_height=3.0)
        r_auto = LightingEngine.calculate(room, lums, s_auto)
        r_man = LightingEngine.calculate(room, lums, s_man)
        self.assertEqual(r_man.ceiling_source, "manual")
        self.assertNotAlmostEqual(r_auto.em, r_man.em, places=1)
        self.assertNotEqual(compute_room_fingerprint(room, lums, s_auto), compute_room_fingerprint(room, lums, s_man))
        self.assertEqual(CalculationSettings.from_dict(s_man.to_dict()).ceiling_height, 3.0)

    def test_warning_for_luminaire_above_ceiling(self):
        room = _room(height=3.70)
        room.ceiling_height, room.ceiling_source = 3.0, "ceiling"
        res = LightingEngine.calculate(room, self._lums(3.5), CalculationSettings(maintenance_factor=0.8))
        self.assertTrue(any(u"über der Deckenhöhe" in w for w in res.warnings))

    def test_report_shows_ceiling_height_and_source(self):
        from core.report import generate_html_report
        room = _room(height=3.70)
        room.ceiling_height, room.ceiling_source, room.ceiling_label = 3.0, "ceiling", u"Decke in „ARC.rvt“"
        res = LightingEngine.calculate(room, self._lums(2.95), CalculationSettings(maintenance_factor=0.8))
        html = generate_html_report(res, "Test")
        self.assertIn(u"Deckenhöhe:", html)
        self.assertIn(u"3.00 m", html)
        self.assertIn(u"(Decke in „ARC.rvt“)", html)


if __name__ == "__main__":
    unittest.main()
