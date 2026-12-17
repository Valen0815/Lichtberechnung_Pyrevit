# -*- coding: utf-8 -*-
"""Grundrissgrafiken der Nutzebene (core/plan_graphics.py)."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from core import plan_graphics as pg
from core.models import CalculationPoint


def _pts(values, dx=0.5, dy=0.5, x0=0.25, y0=0.25):
    pts = []
    for iy, row in enumerate(values):
        for ix, v in enumerate(row):
            if v is None:
                continue
            p = CalculationPoint(x0 + ix * dx, y0 + iy * dy, 0.8)
            p.illuminance = float(v)
            pts.append(p)
    return pts


class TestScale(unittest.TestCase):
    def test_nice_step(self):
        self.assertAlmostEqual(pg.nice_step(1300.0, 10), 200.0)
        self.assertAlmostEqual(pg.nice_step(90.0, 10), 10.0)
        self.assertAlmostEqual(pg.nice_step(23.0, 10), 2.5)

    def test_band_levels_cover_range(self):
        lv = pg.band_levels(1012.0, 1813.0)
        self.assertLessEqual(lv[0], 1012.0)
        self.assertGreaterEqual(lv[-1], 1813.0)
        self.assertEqual(lv, [1000.0, 1100.0, 1200.0, 1300.0, 1400.0, 1500.0, 1600.0, 1700.0, 1800.0, 1900.0])

    def test_band_levels_uniform_field(self):
        lv = pg.band_levels(500.0, 500.0)
        self.assertGreaterEqual(len(lv), 2)
        self.assertLessEqual(lv[0], 500.0)
        self.assertGreater(lv[-1], 500.0)

    def test_colormap_ends(self):
        self.assertEqual(pg.colormap(0.0), "#2c1f6b")
        self.assertEqual(pg.colormap(1.0), "#d7301f")


class TestLattice(unittest.TestCase):
    def test_reconstructs_grid_and_interpolates(self):
        lat = pg.PointLattice(_pts([[100, 200], [300, 400]]))
        self.assertEqual((lat.nx, lat.ny), (2, 2))
        self.assertAlmostEqual(lat.dx, 0.5)
        self.assertAlmostEqual(lat.interp(0.5, 0.5), 250.0)
        self.assertAlmostEqual(lat.interp(0.0, 0.0), 100.0)

    def test_missing_cells_are_padded_from_neighbours(self):
        lat = pg.PointLattice(_pts([[100, None], [300, 400]]))
        self.assertFalse(lat.has(1, 0))
        self.assertAlmostEqual(lat.padded(1, 0), (100 + 300 + 400) / 3.0)


class TestIsolines(unittest.TestCase):
    def test_straight_isoline_through_linear_field(self):
        # Wert steigt in x linear von 100 bis 400: Isolinie 250 senkrecht in der Mitte
        lat = pg.PointLattice(_pts([[100, 200, 300, 400]] * 3))
        field = pg.FineField(lat, 2)
        chains = pg.isoline_chains(field, 250.0)
        self.assertEqual(len(chains), 1)
        xs = set(round(field.coord(a, b)[0], 6) for a, b in chains[0])
        self.assertEqual(xs, {1.0})

    def test_closed_isoline_around_peak(self):
        lat = pg.PointLattice(_pts([[100, 100, 100], [100, 900, 100], [100, 100, 100]]))
        field = pg.FineField(lat, 4)
        chains = pg.isoline_chains(field, 500.0)
        self.assertEqual(len(chains), 1)
        self.assertEqual(chains[0][0], chains[0][-1])

    def test_band_rects_cover_all_cells(self):
        lat = pg.PointLattice(_pts([[100, 200, 300], [150, 250, None]]))
        field = pg.FineField(lat, 3)
        rects = pg.band_rects(field, pg.band_levels(100, 300))
        area = sum((a1 - a0) * (b1 - b0) for a0, b0, a1, b1, k in rects)
        self.assertEqual(area, 5 * 9)


class _Res(object):
    pass


def _result(values):
    from core.models import CalculationSettings
    r = _Res()
    r.points = _pts(values)
    r.grid_info = {"delta_x": 0.5, "delta_y": 0.5, "wall_zone_offset": 0.0}
    r.luminaires = []
    r.settings = CalculationSettings(target_illuminance=250.0)
    vals = [v for row in values for v in row if v is not None]
    r.em = sum(vals) / len(vals)
    r.emin = min(vals)
    r.emax = max(vals)
    r.u0 = r.emin / r.em
    r.target_u0 = 0.6
    r.room_id = "R1"
    return r


class TestSvg(unittest.TestCase):
    def setUp(self):
        from core.models import RoomGeometry
        self.room = RoomGeometry("R1", "Test", "1", 3.0, 3.0, [(0, 0), (2, 0), (2, 1.5), (0, 1.5)])
        self.res = _result([[100, 200, 300, 400], [120, 220, 320, 420], [140, 240, 340, 440]])

    def test_all_modes_render(self):
        for mode in pg.MODES:
            svg = pg.generate_plan_svg(self.res, mode=mode, room_geometry=self.room)
            self.assertTrue(svg.startswith("<svg") and svg.endswith("</svg>"), mode)
            self.assertIn(pg.MODE_TITLES[mode], svg)
            self.assertIn("Beleuchtungsstärke [lx]", svg)

    def test_values_mode_shows_every_value_and_marks_extremes(self):
        svg = pg.generate_plan_svg(self.res, mode=pg.MODE_VALUES, room_geometry=self.room)
        for v in (100, 220, 440):
            self.assertIn(">{}</text>".format(v), svg)
        self.assertIn(pg.COLOR_MIN, svg)
        self.assertIn(pg.COLOR_MAX, svg)

    def test_target_isoline_drawn(self):
        svg = pg.generate_plan_svg(self.res, mode=pg.MODE_FALSECOLOR, room_geometry=self.room)
        self.assertIn('stroke-dasharray="7 4"', svg)
        self.assertIn("Soll 250", svg)

    def test_unique_clip_ids(self):
        a = pg.generate_plan_svg(self.res, mode=pg.MODE_FALSECOLOR, room_geometry=self.room, uid="a")
        b = pg.generate_plan_svg(self.res, mode=pg.MODE_VALUES, room_geometry=self.room, uid="a")
        self.assertNotEqual(re.findall(r'clipPath id="([^"]+)"', a), re.findall(r'clipPath id="([^"]+)"', b))

    def test_no_points(self):
        r = _result([[100]])
        r.points = []
        self.assertIn("Keine Rechenpunkte", pg.generate_plan_svg(r))


if __name__ == "__main__":
    unittest.main()
