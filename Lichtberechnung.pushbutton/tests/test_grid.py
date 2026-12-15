# -*- coding: utf-8 -*-
"""
tests/test_grid.py
Thematic test suite for:
- Calculation grid generation and spacing formulas (EN 12464-1:2021 5.4, p-formula)
- GridProfile rounding modes ('nearest' vs 'up') and cell aspect ratio compliance
- Wall zone deduction (Randband w = min(0.15*d, 0.5m), bounding_box vs leg_width)
- Geometric boundary handling (convex, concave L-corners, triangles, interior holes)
- Ceiling and wall evaluation points generation and count checks
"""

import os
import sys
import math
import unittest

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from core.models import GridProfile, RoomGeometry
from core.geometry import (
    generate_calculation_grid,
    generate_ceiling_points,
    generate_wall_points,
    compute_room_min_dimension
)
from tests.reference_rooms import get_room_a, get_room_b, POLY_ROOM_A, POLY_ROOM_B


class TestGridAndWallZone(unittest.TestCase):
    """1.5 GridProfile, Bewertungsfläche und Randzonenprüfung."""

    def test_grid_profile_eval_area_deduction(self):
        """Raster-Geometrie n, delta und p aus Bewertungsfläche NACH Abzug der Randzone."""
        profile = GridProfile(wall_zone_offset=0.50, n_rounding="up")
        info = profile.compute_grid_dimensions(5.0, 3.0)
        self.assertAlmostEqual(info["d"], 5.0, places=4)
        self.assertAlmostEqual(info["p"], 0.2 * math.pow(5.0, math.log10(5.0)), places=4)
        self.assertTrue(info["is_compliant"])
        self.assertLessEqual(info["delta_x"], info["p"])
        self.assertLessEqual(info["delta_y"], info["p"])

    def test_convex_rectangular_room_wall_zone(self):
        """Konvexes Rechteck: Alle generierten Punkte müssen Abstand >= Randzone zur Wand haben."""
        room_poly = [(0.0, 0.0), (10.0, 0.0), (10.0, 8.0), (0.0, 8.0)]
        room = RoomGeometry(room_id="R_rect", name="Büro", outer_boundary=room_poly)
        profile = GridProfile(wall_zone_offset=0.50)
        points = generate_calculation_grid(room, grid_profile=profile)

        self.assertGreater(len(points), 10)
        for pt in points:
            dist_left = pt.x - 0.0
            dist_right = 10.0 - pt.x
            dist_bottom = pt.y - 0.0
            dist_top = 8.0 - pt.y
            min_d = min(dist_left, dist_right, dist_bottom, dist_top)
            self.assertGreaterEqual(min_d, 0.50 - 1e-5, "Point at ({}, {}) violated wall zone".format(pt.x, pt.y))
            self.assertGreater(pt.cell_area, 0.0, "Point must have valid cell area")
            self.assertEqual(pt.normal, (0.0, 0.0, 1.0))

    def test_l_shaped_room_concave_corner(self):
        """L-förmiger Raum: Keine Punkte im ausgeschnittenen Quadranten."""
        room_poly = [(0.0, 0.0), (10.0, 0.0), (10.0, 5.0), (5.0, 5.0), (5.0, 10.0), (0.0, 10.0)]
        room = RoomGeometry(room_id="R_L", name="L-Raum", outer_boundary=room_poly)
        profile = GridProfile(wall_zone_offset=0.50)
        points = generate_calculation_grid(room, grid_profile=profile)

        for pt in points:
            self.assertFalse(pt.x > 5.0 and pt.y > 5.0, "Point must not be in L-cutout")
            if pt.x > 5.0:
                self.assertLessEqual(pt.y, 5.0 - 0.50 + 1e-4)
            if pt.y > 5.0:
                self.assertLessEqual(pt.x, 5.0 - 0.50 + 1e-4)

    def test_sharp_acute_triangle_room(self):
        """Spitze Ecke: Randzonenprüfung schließt Punkte in der schmalen Spitze aus."""
        room_poly = [(0.0, 0.0), (10.0, 0.0), (10.0, 2.0)]
        room = RoomGeometry(room_id="R_tri", name="Spitzer Raum", outer_boundary=room_poly)
        profile = GridProfile(wall_zone_offset=0.50)
        points = generate_calculation_grid(room, grid_profile=profile)

        for pt in points:
            self.assertGreaterEqual(pt.y, 0.50 - 1e-5)
            self.assertLessEqual(pt.x, 10.0 - 0.50 + 1e-5)

    def test_room_with_interior_hole_column(self):
        """Raum mit Innenstütze (Hole): Punkte in Stütze und Randzone der Stütze ausgeschlossen."""
        room_poly = [(0.0, 0.0), (8.0, 0.0), (8.0, 8.0), (0.0, 8.0)]
        hole_poly = [(3.0, 3.0), (5.0, 3.0), (5.0, 5.0), (3.0, 5.0)]
        room = RoomGeometry(room_id="R_hole", name="Raum mit Säule", outer_boundary=room_poly, inner_boundaries=[hole_poly])
        profile = GridProfile(wall_zone_offset=0.0, custom_spacing=0.50)
        points = generate_calculation_grid(room, grid_profile=profile)

        for pt in points:
            in_column = (3.0 <= pt.x <= 5.0 and 3.0 <= pt.y <= 5.0)
            self.assertFalse(in_column, "Point inside interior column")

    def test_point_cap_handling(self):
        """Punkte-Cap (5000) darf nicht stillschweigend Konformität vorspiegeln."""
        profile = GridProfile(max_points_cap=5000, cap_behavior="warn", custom_spacing=0.20)
        info = profile.compute_grid_dimensions(100.0, 100.0)
        self.assertFalse(info["is_compliant"])
        self.assertIsNotNone(info["warning"])

    def test_delta_le_p_confirmation(self):
        """Bestätigt Delta_x <= p und Delta_y <= p für verschiedene Raumdimensionen."""
        profile = GridProfile(wall_zone_offset=0.0, n_rounding="up")
        for w, l in [(4.0, 3.0), (10.0, 6.0), (25.0, 8.0), (2.0, 1.5)]:
            info = profile.compute_grid_dimensions(w, l)
            self.assertLessEqual(info["delta_x"], info["p"] + 1e-6)
            self.assertLessEqual(info["delta_y"], info["p"] + 1e-6)
            self.assertTrue(info["is_compliant"])

    def test_first_point_in_cell_center(self):
        """Erster Berechnungspunkt liegt exakt in der Zellmitte: (min_x + w + 0.5*delta_x)."""
        room_poly = [(0.0, 0.0), (6.0, 0.0), (6.0, 4.0), (0.0, 4.0)]
        room = RoomGeometry("R_rect", "Büro", outer_boundary=room_poly)
        profile = GridProfile(wall_zone_offset=0.50)
        points = generate_calculation_grid(room, grid_profile=profile)
        self.assertGreater(len(points), 0)
        info = profile.compute_grid_dimensions(5.0, 3.0)
        expected_first_x = 0.0 + 0.50 + 0.5 * info["delta_x"]
        expected_first_y = 0.0 + 0.50 + 0.5 * info["delta_y"]
        first_pt = points[0]
        self.assertAlmostEqual(first_pt.x, expected_first_x, places=5)
        self.assertAlmostEqual(first_pt.y, expected_first_y, places=5)

    def test_aspect_ratio_ge_2_uses_shorter_side(self):
        """Seitenverhältnis >= 2:1 setzt d auf die kürzere Seite."""
        profile = GridProfile()
        info_long = profile.compute_grid_dimensions(12.0, 4.0)
        self.assertAlmostEqual(info_long["d"], 4.0, places=4)

        info_compact = profile.compute_grid_dimensions(6.0, 4.0)
        self.assertAlmostEqual(info_compact["d"], 6.0, places=4)

    def test_corner_logic_sharp_convex_rounded_concave(self):
        """Geometrischer Beweis der Eckenlogik bei Randzonenberechnung."""
        from core.geometry import distance_point_to_segment, min_distance_to_polygon_boundary
        w = 0.50
        d_w1 = distance_point_to_segment(w, w, 0.0, 0.0, 10.0, 0.0)
        d_w2 = distance_point_to_segment(w, w, 0.0, 0.0, 0.0, 8.0)
        self.assertAlmostEqual(min(d_w1, d_w2), w, places=5)

        room_poly = [(0.0, 0.0), (10.0, 0.0), (10.0, 5.0), (5.0, 5.0), (5.0, 10.0), (0.0, 10.0)]
        dist_to_wall = min_distance_to_polygon_boundary(4.70, 4.70, room_poly)
        self.assertLess(dist_to_wall, w)


class TestNormativeGridProfile(unittest.TestCase):
    """GridProfile & Normative Formula Tests (EN 12464-1:2021 5.4)."""

    def test_grid_profile_norm_metadata_and_assumptions(self):
        profile = GridProfile()
        self.assertEqual(profile.norm_version, "EN 12464-1:2021")
        self.assertTrue(profile.verified)
        self.assertIn("5.4", profile.norm_source)

        v_items = profile.verified_items
        self.assertEqual(len(v_items), 6)
        self.assertTrue(any("p-Formel" in item for item in v_items))
        self.assertTrue(any("d-Regel" in item for item in v_items))
        self.assertTrue(any("Punktzahl nach Norm" in item for item in v_items))
        self.assertTrue(any("Zellmittelpunkte" in item for item in v_items))
        self.assertTrue(any("Zellverhältnis" in item for item in v_items))
        self.assertTrue(any("Randband" in item for item in v_items))

        a_items = profile.assumption_items
        self.assertEqual(len(a_items), 4)
        self.assertTrue(any("Polygonen" in item for item in a_items))
        self.assertTrue(any("n_rounding" in item for item in a_items))

    def test_testcase_4x3_nearest(self):
        """Testfall 4.0 x 3.0 m -> 8 x 6 (Delta = 0.50 m)."""
        profile = GridProfile(n_rounding="nearest")
        info = profile.compute_grid_dimensions(4.0, 3.0)
        self.assertEqual(info["nx"], 8)
        self.assertAlmostEqual(info["delta_x"], 0.50, places=3)
        self.assertEqual(info["ny"], 6)
        self.assertAlmostEqual(info["delta_y"], 0.50, places=3)
        self.assertTrue(info["delta_le_p"])
        self.assertTrue(info["is_cell_ratio_compliant"])
        self.assertAlmostEqual(info["cell_ratio"], 1.0, places=3)

    def test_testcase_7x5_not_9x7(self):
        """Testfall 7.0 x 5.0 m -> 9 x 6 (NICHT 9 x 7!)."""
        profile = GridProfile(n_rounding="nearest")
        info = profile.compute_grid_dimensions(7.0, 5.0)
        self.assertEqual(info["nx"], 9)
        self.assertAlmostEqual(info["delta_x"], 7.0 / 9.0, places=4)
        self.assertEqual(info["ny"], 6)
        self.assertAlmostEqual(info["delta_y"], 5.0 / 6.0, places=4)
        self.assertFalse(info["delta_le_p"])
        self.assertTrue(info["delta_x_le_p"])
        self.assertFalse(info["delta_y_le_p"])
        self.assertTrue(info["is_cell_ratio_compliant"])
        self.assertAlmostEqual(info["cell_ratio"], (7.0 / 9.0) / (5.0 / 6.0), places=3)

    def test_testcase_5x5_nearest_vs_up(self):
        """Testfall 5.0 x 5.0 m -> 8 x 8 (nearest) bzw. 9 x 9 (up)."""
        prof_nearest = GridProfile(n_rounding="nearest")
        info_n = prof_nearest.compute_grid_dimensions(5.0, 5.0)
        self.assertEqual(info_n["nx"], 8)
        self.assertEqual(info_n["ny"], 8)
        self.assertAlmostEqual(info_n["delta_x"], 0.625, places=4)
        self.assertFalse(info_n["delta_le_p"])

        prof_up = GridProfile(n_rounding="up")
        info_u = prof_up.compute_grid_dimensions(5.0, 5.0)
        self.assertEqual(info_u["nx"], 9)
        self.assertEqual(info_u["ny"], 9)
        self.assertAlmostEqual(info_u["delta_x"], 5.0 / 9.0, places=4)
        self.assertTrue(info_u["delta_le_p"])

    def test_aspect_ratio_ge_2_uses_shorter_side(self):
        """d-Regel bei Seitenverhältnis >= 2: kürzere Seite wird relevant."""
        profile = GridProfile()
        info = profile.compute_grid_dimensions(10.0, 4.0)
        self.assertAlmostEqual(info["d"], 4.0, places=3)


class TestWallZoneAndBorderBand(unittest.TestCase):
    """Randband w & Polygone (EN 12464-1:2021 5.4)."""

    def test_exclude_border_band_parameter(self):
        """exclude_border_band schaltet Randband an/aus."""
        prof_on = GridProfile(exclude_border_band=True)
        self.assertAlmostEqual(prof_on.compute_wall_zone(4.0), min(0.15 * 4.0, 0.50), places=3)

        prof_off = GridProfile(exclude_border_band=False)
        self.assertEqual(prof_off.compute_wall_zone(4.0), 0.0)

    def test_room_b_wall_zone_variants(self):
        """Raum B: w = 0.50 m (bbox) und w = 0.45 m (leg)."""
        room_b = get_room_b()
        dim_bbox = compute_room_min_dimension(room_b, method="bounding_box")
        self.assertEqual(dim_bbox, 6.0)
        w_bbox = min(0.15 * dim_bbox, 0.50)
        self.assertAlmostEqual(w_bbox, 0.50, places=3)

        dim_leg = compute_room_min_dimension(room_b, method="leg_width")
        self.assertEqual(dim_leg, 3.0)
        w_leg = min(0.15 * dim_leg, 0.50)
        self.assertAlmostEqual(w_leg, 0.45, places=3)


class TestNormativeGridWallCeilingCounts(unittest.TestCase):
    """Wand- und Deckenraster nach EN 12464-1:2021 5.4."""

    def test_room_a_ceiling_and_wall_point_counts(self):
        """Raum A: Decke 54 Punkte, Wände 396 (nearest) / 408 (up) Punkte."""
        room_a = get_room_a(height=2.80)
        prof_nearest = GridProfile(n_rounding="nearest")
        prof_up = GridProfile(n_rounding="up")

        ceil_pts_nearest = generate_ceiling_points(room_a, 2.80, wall_zone=0.50, grid_profile=prof_nearest)
        ceil_pts_up = generate_ceiling_points(room_a, 2.80, wall_zone=0.50, grid_profile=prof_up)
        self.assertEqual(len(ceil_pts_nearest), 54)
        self.assertEqual(len(ceil_pts_up), 54)

        wall_pts_nearest = generate_wall_points(room_a, 2.80, wall_zone=0.50, grid_profile=prof_nearest)
        wall_pts_up = generate_wall_points(room_a, 2.80, wall_zone=0.50, grid_profile=prof_up)
        self.assertEqual(len(wall_pts_nearest), 396)
        self.assertEqual(len(wall_pts_up), 408)

    def test_room_b_ceiling_and_wall_point_counts(self):
        """Raum B: Decke 38 (nearest) / 47 (up) Punkte, Wände 396 Punkte."""
        room_b = get_room_b(height=3.00)
        prof_nearest = GridProfile(n_rounding="nearest")
        prof_up = GridProfile(n_rounding="up")

        ceil_pts_nearest = generate_ceiling_points(room_b, 3.00, wall_zone=0.50, grid_profile=prof_nearest)
        ceil_pts_up = generate_ceiling_points(room_b, 3.00, wall_zone=0.50, grid_profile=prof_up)
        self.assertEqual(len(ceil_pts_nearest), 38)
        self.assertEqual(len(ceil_pts_up), 47)

        wall_pts_nearest = generate_wall_points(room_b, 3.00, wall_zone=0.50, grid_profile=prof_nearest)
        self.assertEqual(len(wall_pts_nearest), 396)


if __name__ == "__main__":
    unittest.main()

