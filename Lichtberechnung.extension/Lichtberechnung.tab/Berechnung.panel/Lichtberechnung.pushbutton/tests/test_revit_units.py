# -*- coding: utf-8 -*-
"""
tests/test_revit_units.py
Revit-Einheiten und Koordinatenbezug (PLAN.md 1.2 / 1.4):
- Ebenenhöhe über Level.ProjectElevation (interner Ursprung) statt Level.Elevation
  (Projektbasispunkt / Vermessungspunkt, z. B. NN-Höhen).
- Soll-Beleuchtungsstärke aus Revit-Parametern: Text, Ganzzahl, Zahl und
  Parametertyp 'Beleuchtungsstärke' (intern lm/ft²).
"""

import os
import sys
import types
import unittest

try:
    from unittest import mock
except ImportError:  # pragma: no cover
    mock = None

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from revit_adapter.space_extractor import (
    SpaceExtractor, FEET_TO_METERS, get_level_elevation_ft, read_illuminance_lux
)

FC_TO_LUX = 10.763910416709722


class _XYZ(object):
    def __init__(self, x, y, z):
        self.X, self.Y, self.Z = x, y, z


class _BBox(object):
    def __init__(self, mn, mx):
        self.Min, self.Max = mn, mx


class _Id(object):
    def __init__(self, v):
        self.Value = v
        self.IntegerValue = v


class _Level(object):
    def __init__(self, name, elevation_ft, project_elevation_ft=None):
        self.Name = name
        self.Elevation = elevation_ft
        if project_elevation_ft is not None:
            self.ProjectElevation = project_elevation_ft
        self.Id = _Id(311)


class _Param(object):
    def __init__(self, storage=None, double=None, integer=None, text=None, definition=None):
        if storage is not None:
            self.StorageType = storage
        self._d, self._i, self._s = double, integer, text
        self.Definition = definition

    @property
    def HasValue(self):
        return any(v is not None for v in (self._d, self._i, self._s))

    def AsDouble(self):
        return self._d

    def AsInteger(self):
        return self._i

    def AsString(self):
        return self._s


class _Definition(object):
    def __init__(self, data_type):
        self._t = data_type

    def GetDataType(self):
        return self._t


class _Space(object):
    """Minimaler MEP-Raum: 5 x 4 m, Unterkante auf Ebene, 3,5 m hoch (bis Rohdecke)."""

    def __init__(self, level, floor_ft, height_ft=3.5 / FEET_TO_METERS):
        self.Id = _Id(1001)
        self.Area = 20.0 / 0.09290304
        self.Level = level
        self.BaseOffset = 0.0
        self.UnboundedHeight = height_ft
        self._bbox = _BBox(_XYZ(0.0, 0.0, floor_ft),
                           _XYZ(5.0 / FEET_TO_METERS, 4.0 / FEET_TO_METERS, floor_ft + height_ft))
        self._params = {u"Name": _Param(text=u"Büro"), u"Nummer": _Param(text=u"2.01")}

    def get_BoundingBox(self, view):
        return self._bbox

    def LookupParameter(self, name):
        return self._params.get(name)


class TestLevelElevation(unittest.TestCase):

    def test_project_elevation_preferred(self):
        # Ebenentyp mit Basis 'Vermessungspunkt': Elevation = NN-Höhe 112,35 m + 7,20 m
        lvl = _Level(u"2. OG", (112.35 + 7.20) / FEET_TO_METERS, 7.20 / FEET_TO_METERS)
        self.assertAlmostEqual(get_level_elevation_ft(lvl) * FEET_TO_METERS, 7.20, places=9)

    def test_fallback_to_elevation(self):
        lvl = _Level(u"EG", 3.0 / FEET_TO_METERS)
        self.assertAlmostEqual(get_level_elevation_ft(lvl) * FEET_TO_METERS, 3.0, places=9)

    def test_geometry_uses_internal_coordinates_with_survey_base(self):
        floor_ft = 7.20 / FEET_TO_METERS
        lvl = _Level(u"2. OG", (112.35 + 7.20) / FEET_TO_METERS, floor_ft)
        geom = SpaceExtractor.extract_geometry(_Space(lvl, floor_ft))

        self.assertAlmostEqual(geom.level_elevation, 7.20, places=6)
        self.assertAlmostEqual(geom.height, 3.50, places=6)
        self.assertAlmostEqual(geom.area, 20.0, places=6)
        self.assertEqual(geom.level_name, u"2. OG")


class TestIlluminanceParameter(unittest.TestCase):

    def test_text_parameter(self):
        self.assertAlmostEqual(read_illuminance_lux(_Param("String", text=u"500 lx")), 500.0)
        self.assertAlmostEqual(read_illuminance_lux(_Param("String", text=u"1.250,5 lx")), 1250.5)
        self.assertIsNone(read_illuminance_lux(_Param("String", text=u"k. A.")))

    def test_integer_parameter(self):
        self.assertAlmostEqual(read_illuminance_lux(_Param("Integer", integer=300)), 300.0)
        self.assertIsNone(read_illuminance_lux(_Param("Integer", integer=0)))

    def test_number_parameter_without_unit(self):
        self.assertAlmostEqual(read_illuminance_lux(_Param("Double", double=750.0)), 750.0)

    def test_missing_or_empty(self):
        self.assertIsNone(read_illuminance_lux(None))
        self.assertIsNone(read_illuminance_lux(_Param("Double")))

    @unittest.skipIf(mock is None, "unittest.mock nicht verfügbar")
    def test_illuminance_parameter_converted_from_internal_units(self):
        illuminance_spec = object()
        lux_unit = object()

        class _UnitUtils(object):
            @staticmethod
            def ConvertFromInternalUnits(value, unit):
                assert unit is lux_unit
                return value * FC_TO_LUX

        db = types.ModuleType("Autodesk.Revit.DB")
        db.SpecTypeId = types.SimpleNamespace(Illuminance=illuminance_spec)
        db.UnitTypeId = types.SimpleNamespace(Lux=lux_unit)
        db.UnitUtils = _UnitUtils
        autodesk = types.ModuleType("Autodesk")
        revit = types.ModuleType("Autodesk.Revit")
        autodesk.Revit = revit
        revit.DB = db

        internal = 500.0 / FC_TO_LUX  # so speichert Revit 500 lx
        p = _Param("Double", double=internal, definition=_Definition(illuminance_spec))
        with mock.patch.dict(sys.modules, {"Autodesk": autodesk, "Autodesk.Revit": revit,
                                           "Autodesk.Revit.DB": db}):
            self.assertAlmostEqual(read_illuminance_lux(p), 500.0, places=6)

            # Zahl-Parameter ohne Einheit wird nicht umgerechnet
            p_num = _Param("Double", double=500.0, definition=_Definition(object()))
            self.assertAlmostEqual(read_illuminance_lux(p_num), 500.0, places=6)

            # Über extract_target_illuminance
            space = _Space(_Level(u"EG", 0.0, 0.0), 0.0)
            space._params[u"Soll-Beleuchtungsstärke"] = p
            val, src = SpaceExtractor.extract_target_illuminance(space)
            self.assertAlmostEqual(val, 500.0, places=6)
            self.assertIn(u"Soll-Beleuchtungsstärke", src)


if __name__ == "__main__":
    unittest.main()
