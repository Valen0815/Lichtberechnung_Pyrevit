# -*- coding: utf-8 -*-
"""Lichtpunkthöhe aus der Leuchtengeometrie (Unterkante statt Einfügepunkt)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.models import compute_light_point_z, long_axis_from_extents


class TestLightPoint(unittest.TestCase):
    def test_surface_mounted_uses_underside(self):
        # Einfügepunkt an der Decke (3,75 m), Leuchte 71 mm hoch
        z, src = compute_light_point_z(3.75, 3.679, 3.75, True)
        self.assertAlmostEqual(z, 3.679)
        self.assertEqual(src, "geometry")

    def test_pendant_uses_underside_of_body(self):
        # Pendel 1 m: Rahmen von Abhängung (3,70) bis Leuchtenunterkante (2,63)
        z, src = compute_light_point_z(3.70, 2.63, 3.70, True)
        self.assertAlmostEqual(z, 2.63)

    def test_uplight_uses_top(self):
        z, _ = compute_light_point_z(2.0, 2.0, 2.1, False)
        self.assertAlmostEqual(z, 2.1)

    def test_implausible_geometry_falls_back(self):
        self.assertEqual(compute_light_point_z(3.0, None, None, True), (3.0, "insertion"))
        # Lichtkegel-Körper bis zum Boden
        self.assertEqual(compute_light_point_z(3.0, 0.0, 3.0, True), (3.0, "insertion"))
        # weit über dem Einfügepunkt
        self.assertEqual(compute_light_point_z(2.0, 2.8, 3.0, True), (2.0, "insertion"))


class TestLongAxis(unittest.TestCase):
    def test_batten_along_x(self):
        self.assertEqual(long_axis_from_extents(1.54, 0.068), "X")

    def test_batten_along_y(self):
        self.assertEqual(long_axis_from_extents(0.068, 1.54), "Y")

    def test_square_panel_has_no_axis(self):
        self.assertIsNone(long_axis_from_extents(0.62, 0.62))
        self.assertIsNone(long_axis_from_extents(0.6, 0.7))

    def test_missing_geometry(self):
        self.assertIsNone(long_axis_from_extents(0.0, 0.0))
        self.assertIsNone(long_axis_from_extents(None, 1.0))


if __name__ == "__main__":
    unittest.main()
