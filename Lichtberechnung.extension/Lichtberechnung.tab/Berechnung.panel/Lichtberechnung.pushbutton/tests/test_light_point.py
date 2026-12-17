# -*- coding: utf-8 -*-
"""Lichtpunkthöhe aus der Leuchtengeometrie (Unterkante statt Einfügepunkt)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.models import compute_light_point_z, long_axis_from_extents, effective_light_point_z, Luminaire
from core.photometry import PhotometricData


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


def _lum(z, insertion, top, ldt_height_mm, down=True, pendant=None):
    lum = Luminaire("L", "F", "T", 0.0, 0.0, z, emit_downwards=down,
                    photometric_data=PhotometricData(luminaire_height=ldt_height_mm))
    lum.insertion_z = insertion
    lum.body_top_z = top
    lum.pendant_length = pendant
    return lum


class TestLdtLightPoint(unittest.TestCase):
    def test_surface_mounted_uses_ldt_height(self):
        # Familie 13 cm hoch (3,47-3,60), LDT-Leuchte 71 mm -> Lichtpunkt 3,529 wie DIALux
        self.assertAlmostEqual(effective_light_point_z(_lum(3.47, 3.60, 3.60, 71.0)), 3.529)

    def test_recessed_keeps_geometry(self):
        # Einbauleuchte: Gehäuse über dem Einfügepunkt (Deckenunterseite)
        self.assertAlmostEqual(effective_light_point_z(_lum(3.00, 3.00, 3.12, 90.0)), 3.00)

    def test_surface_family_with_part_above_insertion(self):
        # Platzhalterfamilie 13 cm hoch, Bauteil bis zur Decke (3,70) über dem Einfügepunkt 3,60
        self.assertAlmostEqual(effective_light_point_z(_lum(3.47, 3.60, 3.70, 71.0)), 3.529)

    def test_pendant_keeps_geometry(self):
        self.assertAlmostEqual(effective_light_point_z(_lum(2.63, 3.70, 3.70, 71.0)), 2.63)

    def test_pendant_with_length_parameter(self):
        # Einfügepunkt an der Decke, 1 m Pendel, Familie 13 cm hoch -> 3,70 - 1,00 - 0,071
        self.assertAlmostEqual(effective_light_point_z(_lum(2.57, 3.70, 3.70, 71.0, pendant=1.0)), 2.629)

    def test_family_moving_insertion_with_pendant(self):
        # Einfügepunkt wandert mit dem Pendel (2,60), Körper direkt darunter: Anbau-Regel
        self.assertAlmostEqual(effective_light_point_z(_lum(2.47, 2.60, 3.70, 71.0, pendant=1.0)), 2.529)

    def test_pendant_parameter_implausible_keeps_geometry(self):
        # Pendellänge passt nicht zur Geometrie (> 25 cm Abweichung) -> Unterkante aus Revit
        self.assertAlmostEqual(effective_light_point_z(_lum(2.00, 3.70, 3.70, 71.0, pendant=0.5)), 2.00)

    def test_recessed_with_pendant_parameter_zero(self):
        self.assertAlmostEqual(effective_light_point_z(_lum(3.00, 3.00, 3.12, 90.0, pendant=0.0)), 3.00)

    def test_without_ldt_height_or_body(self):
        self.assertAlmostEqual(effective_light_point_z(_lum(3.47, 3.60, 3.60, 0.0)), 3.47)
        self.assertAlmostEqual(effective_light_point_z(_lum(3.47, 3.60, None, 71.0)), 3.47)
        self.assertAlmostEqual(effective_light_point_z(_lum(3.47, None, 3.60, 71.0)), 3.47)

    def test_uplight_keeps_geometry(self):
        self.assertAlmostEqual(effective_light_point_z(_lum(2.10, 2.10, 2.10, 71.0, down=False)), 2.10)

    def test_ldt_parser_reads_luminaire_height(self):
        from core.ldt_parser import LDTParser
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Demo")
        files = []
        for root, _dirs, names in os.walk(base):
            files.extend(os.path.join(root, n) for n in names if n.lower().endswith(".ldt"))
        if not files:
            self.skipTest("keine Demo-LDT")
        for f in files:
            with open(f, "rb") as fh:
                lines = fh.read().decode("latin-1").splitlines()
            pd = LDTParser.parse_file(f)
            self.assertAlmostEqual(pd.luminaire_height, float(lines[14].strip().replace(",", ".") or 0.0))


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



class _P(object):
    def __init__(self, x, y, z):
        self.X, self.Y, self.Z = x, y, z


class _Edge(object):
    def __init__(self, a, b):
        self._pts = [a, b]

    def Tessellate(self):
        return self._pts


class _Solid(object):
    def __init__(self, zmin, zmax, size=2.0, volume=1.0, light_source=False):
        a, b = _P(0, 0, zmin), _P(size, size, zmax)
        self.Edges = [_Edge(a, b)]
        self.Volume = volume
        self.light_source = light_source


class _Line(object):
    def __init__(self, z):
        self.z = z


class _Instance(object):
    def __init__(self, items):
        self._items = items

    def GetInstanceGeometry(self):
        return self._items


class TestBodyGeometry(unittest.TestCase):
    """Körperhöhe aus der Familiengeometrie ohne integrierte Lichtquelle (Lichtkegel)."""

    def test_light_source_and_lines_are_ignored(self):
        from revit_adapter.fixture_extractor import geometry_extents
        # Einbaurasterleuchte: Körper 9,2 ft .. 9,5 ft, Lichtquelle reicht 2 ft tiefer
        body = _Solid(9.2, 9.5)
        cone = _Solid(7.2, 9.2, light_source=True)
        geo = [_Instance([body, cone, _Line(5.0), _Solid(1.0, 1.0, volume=0.0)])]
        ext = geometry_extents(geo, lambda o: getattr(o, "light_source", False))
        self.assertAlmostEqual(ext[2], 9.2)
        self.assertAlmostEqual(ext[5], 9.5)

    def test_without_solids_returns_none(self):
        from revit_adapter.fixture_extractor import geometry_extents
        self.assertIsNone(geometry_extents([_Line(1.0)]))
        self.assertIsNone(geometry_extents(None))


if __name__ == "__main__":
    unittest.main()
