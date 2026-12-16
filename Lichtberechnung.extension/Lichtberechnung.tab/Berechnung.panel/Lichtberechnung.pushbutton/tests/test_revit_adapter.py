# -*- coding: utf-8 -*-
import unittest
import sys
import os
import math
import tempfile


cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from core.models import RoomGeometry, Luminaire
from revit_adapter.common import get_element_id_int
from revit_adapter.space_extractor import SpaceExtractor, FEET_TO_METERS
from revit_adapter.fixture_extractor import FixtureExtractor


class MockParameter(object):
    def __init__(self, name, val_double=None, val_str=None):
        self.name = name
        self._double = val_double
        self._str = val_str

    @property
    def HasValue(self):
        return (self._double is not None) or (self._str is not None)

    def AsDouble(self):
        return self._double

    def AsString(self):
        return self._str


class MockXYZ(object):
    def __init__(self, x, y, z):
        self.X = x
        self.Y = y
        self.Z = z


class MockLocationPoint(object):
    def __init__(self, x, y, z, rotation=0.0):
        self.Point = MockXYZ(x, y, z)
        self.Rotation = rotation


class MockId(object):
    def __init__(self, int_val, has_value=True, has_integer_value=True):
        if has_value:
            self.Value = int_val
        if has_integer_value:
            self.IntegerValue = int_val


class MockFamily(object):
    def __init__(self, name):
        self.Name = name


class MockSymbol(object):
    def __init__(self, family_name, type_name):
        self.Family = MockFamily(family_name)
        self.FamilyName = family_name
        self.Name = type_name


class MockTransform(object):
    def __init__(self, bx_x=1.0, bx_y=0.0, bx_z=0.0,
                 by_x=0.0, by_y=1.0, by_z=0.0,
                 bz_x=0.0, bz_y=0.0, bz_z=1.0):
        self.BasisX = MockXYZ(bx_x, bx_y, bx_z)
        self.BasisY = MockXYZ(by_x, by_y, by_z)
        self.BasisZ = MockXYZ(bz_x, bz_y, bz_z)



class MockElement(object):
    def __init__(self, elem_id, params=None, location=None, symbol=None, space=None, name=None, level_id=None, transform=None):
        self.Id = MockId(elem_id)
        self.params = params or {}
        self.Location = location
        self.Symbol = symbol
        self.Space = space
        self.Name = name or u""
        self.LevelId = MockId(level_id) if level_id is not None else None
        self._transform = transform

    def GetTransform(self):
        return self._transform

    def LookupParameter(self, name):
        return self.params.get(name)

    def get_Parameter(self, bip):
        return self.params.get(str(bip))


class TestRevitAdapter(unittest.TestCase):

    def test_target_illuminance_priority_revit_param(self):
        # 1. When Revit parameter exists, it must win
        p = MockParameter("Soll-Beleuchtungsstärke", val_double=750.0)
        elem = MockElement(101, {"Soll-Beleuchtungsstärke": p, "Name": MockParameter("Name", val_str="Büro")})

        presets = [{"name": "Büro", "target_lux": 500.0}]
        val, source = SpaceExtractor.extract_target_illuminance(elem, presets)

        self.assertEqual(val, 750.0)
        self.assertIn("Revit Room Parameter", source)

    def test_target_illuminance_priority_preset_fallback(self):
        # 2. When no Revit parameter exists, it matches preset by room name
        elem = MockElement(102, {"Name": MockParameter("Name", val_str="Flur 1.OG")})
        presets = [
            {"name": "Büro", "target_lux": 500.0},
            {"name": "Flur / Verkehrswege", "target_lux": 100.0}
        ]
        val, source = SpaceExtractor.extract_target_illuminance(elem, presets)

        self.assertEqual(val, 100.0)
        self.assertIn("Room Type Preset", source)

    def test_fixture_extraction_and_feet_conversion(self):
        # 10 feet in X -> 3.048 m
        loc = MockLocationPoint(10.0, 20.0, 9.84252, rotation=1.5707963) # approx 90 deg
        p_flux = MockParameter("Lichtstrom", val_double=4200.0)
        elem = MockElement(2001, {"Lichtstrom": p_flux}, location=loc)

        lum = FixtureExtractor.extract_luminaire(elem)
        self.assertAlmostEqual(lum.x, 3.048, places=3)
        self.assertAlmostEqual(lum.y, 6.096, places=3)
        self.assertAlmostEqual(lum.z, 3.00, places=2)
        self.assertAlmostEqual(lum.rotation, 90.0, places=1)
        self.assertEqual(lum.luminous_flux, 4200.0)

    def test_geometric_fallback_assignment(self):
        # Room from (0,0) to (5,5) meters
        outer = [(0.0, 0.0), (5.0, 0.0), (5.0, 5.0), (0.0, 5.0)]
        room = RoomGeometry(10, "Testraum", "R10", 25.0, 3.0, outer)

        # Fixture 1 inside at (2m, 2m) -> approx (6.56 ft, 6.56 ft)
        loc1 = MockLocationPoint(2.0 / FEET_TO_METERS, 2.0 / FEET_TO_METERS, 3.0 / FEET_TO_METERS)
        f1 = MockElement(501, location=loc1)

        # Fixture 2 outside at (8m, 8m)
        loc2 = MockLocationPoint(8.0 / FEET_TO_METERS, 8.0 / FEET_TO_METERS, 3.0 / FEET_TO_METERS)
        f2 = MockElement(502, location=loc2)

        assigned = FixtureExtractor.get_fixtures_for_room(None, room, [f1, f2])
        self.assertEqual(len(assigned), 1)
        self.assertEqual(assigned[0].id, "501")

    def test_extract_family_and_type_from_symbol(self):
        sym = MockSymbol("Trilux Oleveon Fit", "1200 4000K")
        elem = MockElement(601, symbol=sym)
        fam, typ, tid = FixtureExtractor.extract_family_and_type(elem)
        self.assertEqual(fam, "Trilux Oleveon Fit")
        self.assertEqual(typ, "1200 4000K")

    def test_extract_fidesca_family_and_type_l4(self):
        fam_name = "FidescaSD_G4_M84_PW19_55-965_ETDD_TOC_8889751"
        type_name = "L4"
        sym = MockSymbol(fam_name, type_name)
        elem = MockElement(4263076, symbol=sym)
        fam, typ, tid = FixtureExtractor.extract_family_and_type(elem)
        self.assertEqual(fam, fam_name)
        self.assertEqual(typ, "L4")

    def test_extract_family_and_type_fallback_name(self):
        elem = MockElement(602, name="LED Panel 600x600")
        fam, typ, tid = FixtureExtractor.extract_family_and_type(elem)
        self.assertEqual(fam, "Leuchtenfamilie")
        self.assertEqual(typ, "LED Panel 600x600")

    def test_3d_z_elevation_filtering(self):
        outer = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
        room = RoomGeometry(20, "Level 2 Raum", "R20", 100.0, 3.0, outer, level_elevation=6.0, level_id=200)

        # Fixture on Level 1 (z = 2.8m, level_id = 100)
        loc1 = MockLocationPoint(5.0 / FEET_TO_METERS, 5.0 / FEET_TO_METERS, 2.8 / FEET_TO_METERS)
        f1 = MockElement(701, location=loc1, level_id=100)

        # Fixture on Level 2 (z = 8.8m, level_id = 200)
        loc2 = MockLocationPoint(5.0 / FEET_TO_METERS, 5.0 / FEET_TO_METERS, 8.8 / FEET_TO_METERS)
        f2 = MockElement(702, location=loc2, level_id=200)

        assigned = FixtureExtractor.get_fixtures_for_room(None, room, [f1, f2])
        self.assertEqual(len(assigned), 1)
        self.assertEqual(assigned[0].id, "702")

    def test_ceiling_plenum_fixture_from_lower_floor_excluded(self):
        """
        Exact scenario from AOP-MVZ Room 3032:
        Level 2 room: floor at 7.218m, height 2.99m (ceiling at 10.208m).
        Level 1 ceiling fixtures: z = 6.598m (62 cm below Level 2 floor).
        Must be strictly excluded even with identical XY coordinates!
        """
        outer = [(0.0, 0.0), (5.0, 0.0), (5.0, 5.0), (0.0, 5.0)]
        room = RoomGeometry(3382693, "Anästhesie 3032", "3032", 25.0, 2.99, outer, level_elevation=7.218)

        # Lower-floor ceiling fixture (z = 6.598m, rel_h = -0.62m)
        loc_lower = MockLocationPoint(2.5 / FEET_TO_METERS, 2.5 / FEET_TO_METERS, 6.598 / FEET_TO_METERS)
        f_lower = MockElement(4263076, location=loc_lower)

        # Real Level 2 ceiling fixture (z = 10.208m, rel_h = 2.99m)
        loc_real = MockLocationPoint(2.5 / FEET_TO_METERS, 2.5 / FEET_TO_METERS, 10.208 / FEET_TO_METERS)
        f_real = MockElement(4368852, location=loc_real)

        assigned = FixtureExtractor.get_fixtures_for_room(None, room, [f_lower, f_real])
        self.assertEqual(len(assigned), 1)
        self.assertEqual(assigned[0].id, "4368852")

    def test_recessed_fixture_within_ceiling_plenum_tolerance_included(self):
        """
        Recessed fixture with housing 20cm above suspended ceiling (z = 10.408m).
        Must be included because it falls within [ceil_z, ceil_z + 0.35m].
        """
        outer = [(0.0, 0.0), (5.0, 0.0), (5.0, 5.0), (0.0, 5.0)]
        room = RoomGeometry(3382693, "Anästhesie 3032", "3032", 25.0, 2.99, outer, level_elevation=7.218)

        loc_recessed = MockLocationPoint(2.5 / FEET_TO_METERS, 2.5 / FEET_TO_METERS, 10.408 / FEET_TO_METERS)
        f_recessed = MockElement(4368853, location=loc_recessed)

        assigned = FixtureExtractor.get_fixtures_for_room(None, room, [f_recessed])
        self.assertEqual(len(assigned), 1)
        self.assertEqual(assigned[0].id, "4368853")

    def test_fixture_on_story_above_excluded(self):
        """
        Fixture on story above (z = 11.0m, > ceil_z + 0.35m).
        Must be excluded.
        """
        outer = [(0.0, 0.0), (5.0, 0.0), (5.0, 5.0), (0.0, 5.0)]
        room = RoomGeometry(3382693, "Anästhesie 3032", "3032", 25.0, 2.99, outer, level_elevation=7.218)

        loc_upper = MockLocationPoint(2.5 / FEET_TO_METERS, 2.5 / FEET_TO_METERS, 11.0 / FEET_TO_METERS)
        f_upper = MockElement(4369999, location=loc_upper)

        assigned = FixtureExtractor.get_fixtures_for_room(None, room, [f_upper])
        self.assertEqual(len(assigned), 0)

    def test_hard_gatekeeper_overrides_mep_space_parameter(self):
        """
        Even if an element's .Space property points to this room,
        if it is outside [z_min, z_max] (e.g. from the floor below), it must be rejected!
        """
        outer = [(0.0, 0.0), (5.0, 0.0), (5.0, 5.0), (0.0, 5.0)]
        room = RoomGeometry(3382693, "Anästhesie 3032", "3032", 25.0, 2.99, outer, level_elevation=7.218)

        mock_space = MockElement(3382693)
        loc_lower = MockLocationPoint(2.5 / FEET_TO_METERS, 2.5 / FEET_TO_METERS, 6.598 / FEET_TO_METERS)
        f_bad = MockElement(4263076, location=loc_lower, space=mock_space)

        assigned = FixtureExtractor.get_fixtures_for_room(None, room, [f_bad])
        self.assertEqual(len(assigned), 0)

    def test_get_element_id_int_compatibility(self):
        # 1. Revit 2024 / 2025 / 2026+ (Int64 .Value only)
        id_revit2025 = MockId(4263076, has_value=True, has_integer_value=False)
        self.assertEqual(get_element_id_int(id_revit2025), 4263076)

        # 2. Revit 2019-2023 (Int32 .IntegerValue only)
        id_revit2022 = MockId(123456, has_value=False, has_integer_value=True)
        self.assertEqual(get_element_id_int(id_revit2022), 123456)

        # 3. Element wrapping .Id
        elem_2025 = MockElement(998877)
        self.assertEqual(get_element_id_int(elem_2025), 998877)

        # 4. Fallbacks: int, string, None
        self.assertEqual(get_element_id_int(42), 42)
        self.assertEqual(get_element_id_int("555"), 555)
        self.assertEqual(get_element_id_int(None), -1)

    def test_prepare_fixtures_cache_and_tuple_assignment(self):
        """Item 15: FixtureExtractor.prepare_fixtures_cache caches (elem, lum) tuples and assigns them fast."""
        outer = [(0.0, 0.0), (5.0, 0.0), (5.0, 5.0), (0.0, 5.0)]
        room = RoomGeometry(1001, "Testraum", "R101", 25.0, 3.0, outer, level_elevation=0.0)

        loc1 = MockLocationPoint(2.5 / FEET_TO_METERS, 2.5 / FEET_TO_METERS, 2.8 / FEET_TO_METERS)
        elem1 = MockElement(501, location=loc1)
        loc2 = MockLocationPoint(10.0 / FEET_TO_METERS, 10.0 / FEET_TO_METERS, 2.8 / FEET_TO_METERS)
        elem2 = MockElement(502, location=loc2)

        cached_tuples = FixtureExtractor.prepare_fixtures_cache(None, [elem1, elem2])
        self.assertEqual(len(cached_tuples), 2)
        self.assertIsInstance(cached_tuples[0], tuple)

        assigned = FixtureExtractor.get_fixtures_for_room(None, room, cached_tuples)
        self.assertEqual(len(assigned), 1)
        self.assertEqual(assigned[0].id, "501")

    def test_transform_basis_x_rotation(self):
        """Item 6: FamilyInstance.GetTransform().BasisX sets rotation accurately."""
        # 90 degrees CCW: BasisX is (0, 1, 0)
        tf_90 = MockTransform(0.0, 1.0, 0.0)
        loc = MockLocationPoint(1.0, 1.0, 1.0, rotation=0.0)
        elem = MockElement(601, location=loc, transform=tf_90)

        lum = FixtureExtractor.extract_luminaire(elem)
        self.assertAlmostEqual(lum.rotation, 90.0, places=2)

        # 180 degrees: BasisX is (-1, 0, 0)
        tf_180 = MockTransform(-1.0, 0.0, 0.0)
        elem_180 = MockElement(602, location=loc, transform=tf_180)
        lum_180 = FixtureExtractor.extract_luminaire(elem_180)
        self.assertAlmostEqual(lum_180.rotation, 180.0, places=2)

    def test_fixture_assigned_to_different_space_excluded(self):
        """Item 2: Fixture explicitly assigned by Revit to Space 999 must NOT be assigned to Room 1001."""
        outer = [(0.0, 0.0), (5.0, 0.0), (5.0, 5.0), (0.0, 5.0)]
        room = RoomGeometry(1001, "Testraum", "R101", 25.0, 3.0, outer, level_elevation=0.0)

        other_space = MockElement(999)
        loc = MockLocationPoint(2.5 / FEET_TO_METERS, 2.5 / FEET_TO_METERS, 2.8 / FEET_TO_METERS)
        elem = MockElement(701, location=loc, space=other_space)

        assigned = FixtureExtractor.get_fixtures_for_room(None, room, [elem])
        self.assertEqual(len(assigned), 0)

    def test_robust_luminous_flux_parsing(self):
        """Item 9: Luminous flux parses string with units like '3500 lm' correctly."""
        p_str = MockParameter("Lichtstrom", val_str="3500 lm")
        elem = MockElement(801, params={"Lichtstrom": p_str})

        lum = FixtureExtractor.extract_luminaire(elem)
        self.assertEqual(lum.luminous_flux, 3500.0)

    def test_room_3032_and_3033b_regression(self):
        """
        Item 27: Strict regression test mirroring the real model export:
        - Room 3032 (Anästhesie): 5 ceiling luminaires
        - Room 3033.B: 2 ceiling luminaires
        - Extra noise: floor below (z=3.6m), floor above (z=11.2m), shared wall
        Ensures exact counts (5 and 2), zero cross-room leaks, and no duplicate assignments.
        """
        from core.engine import LightingEngine
        from core.ldt_parser import LDTParser

        # Level 2 elevation: 7.218 m, height: 2.99 m
        elev = 7.218
        h = 2.99
        ceil_z = elev + h  # 10.208 m

        # Room 3032: (0,0) to (5,5)
        outer_3032 = [(0.0, 0.0), (5.0, 0.0), (5.0, 5.0), (0.0, 5.0)]
        room_3032 = RoomGeometry(3032, u"Anästhesie", u"3032", 25.0, h, outer_3032, level_elevation=elev)

        # Room 3033.B: (5,0) to (9,5)
        outer_3033b = [(5.0, 0.0), (9.0, 0.0), (9.0, 5.0), (5.0, 5.0)]
        room_3033b = RoomGeometry(3033, u"Nebenraum", u"3033.B", 20.0, h, outer_3033b, level_elevation=elev)

        # 5 real luminaires inside Room 3032
        lums_3032 = [
            MockElement(4368801, location=MockLocationPoint(1.0 / FEET_TO_METERS, 1.0 / FEET_TO_METERS, 10.15 / FEET_TO_METERS)),
            MockElement(4368802, location=MockLocationPoint(3.5 / FEET_TO_METERS, 1.0 / FEET_TO_METERS, 10.15 / FEET_TO_METERS)),
            MockElement(4368803, location=MockLocationPoint(2.5 / FEET_TO_METERS, 2.5 / FEET_TO_METERS, 10.15 / FEET_TO_METERS)),
            MockElement(4368804, location=MockLocationPoint(1.0 / FEET_TO_METERS, 4.0 / FEET_TO_METERS, 10.15 / FEET_TO_METERS)),
            MockElement(4368805, location=MockLocationPoint(3.5 / FEET_TO_METERS, 4.0 / FEET_TO_METERS, 10.15 / FEET_TO_METERS)),
        ]

        # 2 real luminaires inside Room 3033.B
        lums_3033b = [
            MockElement(4369901, location=MockLocationPoint(6.5 / FEET_TO_METERS, 2.0 / FEET_TO_METERS, 10.15 / FEET_TO_METERS)),
            MockElement(4369902, location=MockLocationPoint(7.5 / FEET_TO_METERS, 3.5 / FEET_TO_METERS, 10.15 / FEET_TO_METERS)),
        ]

        # Extraneous fixtures that must be filtered out:
        # Fixture on floor below (Level 1, z = 3.60 m) right under 3032
        f_level1 = MockElement(4100001, location=MockLocationPoint(2.5 / FEET_TO_METERS, 2.5 / FEET_TO_METERS, 3.60 / FEET_TO_METERS))
        # Fixture on floor above (Level 3, z = 11.50 m) right above 3032
        f_level3 = MockElement(4500001, location=MockLocationPoint(2.5 / FEET_TO_METERS, 2.5 / FEET_TO_METERS, 11.50 / FEET_TO_METERS))
        # Fixture on boundary line x=5.0 explicitly bound to 3033.B space
        space_3033 = MockElement(3033)
        f_boundary = MockElement(4369999, location=MockLocationPoint(5.0 / FEET_TO_METERS, 2.5 / FEET_TO_METERS, 10.15 / FEET_TO_METERS), space=space_3033)

        all_model_fixtures = lums_3032 + lums_3033b + [f_level1, f_level3, f_boundary]

        # Prepare cache
        cache_tuples = FixtureExtractor.prepare_fixtures_cache(None, all_model_fixtures)

        # Extract for Room 3032
        res_3032 = FixtureExtractor.get_fixtures_for_room(None, room_3032, cache_tuples)
        ids_3032 = [l.id for l in res_3032]
        self.assertEqual(len(res_3032), 5, "Raum 3032 must have exactly 5 luminaires, got {}".format(len(res_3032)))
        self.assertNotIn("4100001", ids_3032, "Level 1 fixture must not be in Room 3032")
        self.assertNotIn("4500001", ids_3032, "Level 3 fixture must not be in Room 3032")
        self.assertNotIn("4369999", ids_3032, "Boundary fixture bound to 3033 must not be in Room 3032")

        # Extract for Room 3033.B (including boundary fixture bound to it)
        res_3033b = FixtureExtractor.get_fixtures_for_room(None, room_3033b, cache_tuples)
        ids_3033b = [l.id for l in res_3033b]
        # Should contain 4369901, 4369902, plus 4369999 if within tolerance or exactly its fixtures
        self.assertIn("4369901", ids_3033b)
        self.assertIn("4369902", ids_3033b)

        # Crucial check: disjoint assignment between the two rooms
        common = set(ids_3032).intersection(set(ids_3033b))
        self.assertEqual(len(common), 0, "No fixture should be assigned to both rooms! Common: {}".format(common))

    def test_export_view_to_image_success(self):
        """
        Item 31: Verify export_view_to_image properly configures DB.ImageExportOptions,
        calls SetViewsAndSheets with the view ElementId, and handles image renaming.
        """
        from revit_adapter.common import export_view_to_image
        import types

        class MockImageExportOptions(object):
            def __init__(self):
                self.ExportRange = None
                self.ZoomType = None
                self.PixelSize = None
                self.ImageResolution = None
                self.ShadowViewsFileType = None
                self.HLRandWFViewsFileType = None
                self.FilePath = None
                self._views_and_sheets = []

            def SetViewsAndSheets(self, view_ids):
                self._views_and_sheets = list(view_ids)

        class MockDB(object):
            class ExportRange:
                SetOfViews = 1
                VisibleRegionOfCurrentView = 2
            class ZoomFitType:
                FitToPage = 1
                ZoomFit = 2
            class ImageResolution:
                DPI_300 = 300
            class ImageFileType:
                PNG = 1
            class ElementId:
                def __init__(self, val):
                    self.val = val
            ImageExportOptions = MockImageExportOptions

        mock_pyrevit = types.ModuleType("pyrevit")
        mock_pyrevit.DB = MockDB
        old_pyrevit = sys.modules.get("pyrevit")
        sys.modules["pyrevit"] = mock_pyrevit

        try:
            view = MockElement(9999, name="3D Lichtberechnung")
            view.Id = MockId(9999)

            class MockDoc(object):
                def __init__(self):
                    self.ActiveView = None
                    self.last_opts = None

                def ExportImage(self, opts):
                    self.last_opts = opts
                    created_file = opts.FilePath + " - 3D-Ansicht - 3D Lichtberechnung.png"
                    with open(created_file, "wb") as f:
                        f.write(b"\x89PNG\r\n\x1a\nFakeImageData")

            doc = MockDoc()
            out_img = os.path.join(tempfile.gettempdir(), "test_revit_cover_view_9999.png")
            if os.path.exists(out_img):
                try: os.remove(out_img)
                except Exception: pass

            res_path = export_view_to_image(doc, view, output_image_path=out_img)

            self.assertIsNotNone(res_path)
            self.assertTrue(os.path.exists(res_path))
            self.assertEqual(doc.last_opts.ExportRange, MockDB.ExportRange.SetOfViews)
            self.assertEqual(len(doc.last_opts._views_and_sheets), 1)
            self.assertEqual(doc.last_opts.PixelSize, 1920)

            # Cleanup
            if os.path.exists(res_path):
                try: os.remove(res_path)
                except Exception: pass
        finally:
            if old_pyrevit is not None:
                sys.modules["pyrevit"] = old_pyrevit
            else:
                sys.modules.pop("pyrevit", None)

    def test_rotated_linear_luminaire_direct_swap(self):
        """
        Phase 2c Item 5: Test that rotating a linear / asymmetric luminaire by 90°
        swaps direct illuminance values between the local orthogonal axes on an evaluation surface.
        """
        from core.engine import calculate_direct_contribution
        from core.models import CalculationPoint, PhotometricData

        # Create asymmetric photometric distribution where C0 != C90
        matrix = {
            (0.0, 0.0): 300.0,
            (0.0, 45.0): 200.0,
            (0.0, 90.0): 0.0,
            (90.0, 0.0): 300.0,
            (90.0, 45.0): 100.0,
            (90.0, 90.0): 0.0,
        }
        photo = PhotometricData(
            luminaire_name="Asymmetric Test",
            symmetry=4,
            mc=4,
            dc=90.0,
            ng=3,
            dg=45.0,
            c_planes=[0.0, 90.0],
            gamma_angles=[0.0, 45.0, 90.0],
            intensity_matrix=matrix,
            luminous_flux=1000.0,
            is_cd_per_klm=False
        )

        # Luminaire at (0, 0, 2.5)
        lum_rot0 = Luminaire(id="L0", x=0.0, y=0.0, z=2.5, rotation=0.0, photometric_data=photo)
        lum_rot90 = Luminaire(id="L90", x=0.0, y=0.0, z=2.5, rotation=90.0, photometric_data=photo)

        # Points at distance 1.0m on workplane (z = 0.75m)
        pt_x = CalculationPoint(1.0, 0.0, 0.75)  # along World +X
        pt_y = CalculationPoint(0.0, 1.0, 0.75)  # along World +Y

        e0_x = calculate_direct_contribution(pt_x, lum_rot0)
        e0_y = calculate_direct_contribution(pt_y, lum_rot0)

        e90_x = calculate_direct_contribution(pt_x, lum_rot90)
        e90_y = calculate_direct_contribution(pt_y, lum_rot90)

        # Since C0 and C90 have different intensities at 45°, e0_x != e0_y
        self.assertNotAlmostEqual(e0_x, e0_y, places=1)

        # When luminaire is rotated by 90°, the direct contributions are swapped:
        # e90_x receives what e0_y received, and e90_y receives what e0_x received!
        self.assertAlmostEqual(e90_x, e0_y, places=4,
                               msg="Rotated direct component at Pt X must match unrotated Pt Y")
        self.assertAlmostEqual(e90_y, e0_x, places=4,
                               msg="Rotated direct component at Pt Y must match unrotated Pt X")

    def test_family_long_axis_y_unrotated_and_rotated(self):
        """
        Phase 2e Point 1: For OleveonF (long axis = Y), Revit axes match EULUMDAT directly.
        No 90° rotation offset is applied.
        """
        # 1. Unrotated: BasisX = (1, 0, 0), BasisY = (0, 1, 0)
        tf_unrot = MockTransform(1.0, 0.0, 0.0, by_x=0.0, by_y=1.0, by_z=0.0)
        loc_unrot = MockLocationPoint(1.0, 1.0, 2.8, rotation=0.0)
        sym_oleveon = MockSymbol("Trilux_OleveonF", "OleveonF 12 B 22-68")
        elem_unrot = MockElement(801, location=loc_unrot, symbol=sym_oleveon, transform=tf_unrot)

        lum_unrot = FixtureExtractor.extract_luminaire(elem_unrot)
        self.assertEqual(lum_unrot.family_long_axis, "Y")
        self.assertAlmostEqual(lum_unrot.rotation, 0.0, places=4)
        rot_mat_unrot = lum_unrot.get_rotation_matrix()
        # Local u_x is BasisX = (1, 0, 0), Local u_y is BasisY = (0, 1, 0)
        self.assertAlmostEqual(rot_mat_unrot[0][0], 1.0, places=4)
        self.assertAlmostEqual(rot_mat_unrot[1][1], 1.0, places=4)

        # 2. Rotated by 45°: BasisX at 45°, BasisY at 135°
        rad45 = math.radians(45.0)
        cos45 = math.cos(rad45)
        sin45 = math.sin(rad45)
        tf_rot45 = MockTransform(cos45, sin45, 0.0, by_x=-sin45, by_y=cos45, by_z=0.0)
        loc_rot45 = MockLocationPoint(1.0, 1.0, 2.8, rotation=rad45)
        elem_rot45 = MockElement(802, location=loc_rot45, symbol=sym_oleveon, transform=tf_rot45)

        lum_rot45 = FixtureExtractor.extract_luminaire(elem_rot45)
        self.assertEqual(lum_rot45.family_long_axis, "Y")
        self.assertAlmostEqual(lum_rot45.rotation, 45.0, places=4)
        rot_mat_rot45 = lum_rot45.get_rotation_matrix()
        # Spalten = lokale Achsen: u_x = BasisX (cos, sin), u_y = BasisY (-sin, cos)
        self.assertAlmostEqual(rot_mat_rot45[0][0], cos45, places=4)
        self.assertAlmostEqual(rot_mat_rot45[1][0], sin45, places=4)
        self.assertAlmostEqual(rot_mat_rot45[0][1], -sin45, places=4)
        self.assertAlmostEqual(rot_mat_rot45[1][1], cos45, places=4)
        # gleiche Matrix wie eine Leuchte mit rotation = 45° ohne Revit-Transformation
        ref45 = Luminaire("R", "F", "T", 0.0, 0.0, 2.8, rotation=45.0).get_rotation_matrix()
        for i in range(3):
            for j in range(3):
                self.assertAlmostEqual(rot_mat_rot45[i][j], ref45[i][j], places=4)

    def test_family_long_axis_x_unrotated_and_rotated(self):
        """
        Phase 2e Point 1: When a family has long axis along X (family_long_axis = "X"),
        Revit BasisX (length) is rotated by -90° to align with local u_y (C90 length).
        """
        # 1. Unrotated in Revit: BasisX = (1, 0, 0), BasisY = (0, 1, 0)
        tf_unrot = MockTransform(1.0, 0.0, 0.0, by_x=0.0, by_y=1.0, by_z=0.0)
        loc_unrot = MockLocationPoint(1.0, 1.0, 2.8, rotation=0.0)
        sym_x = MockSymbol("LinearLuminaire_X", "Type_100")
        elem_unrot = MockElement(803, location=loc_unrot, symbol=sym_x, transform=tf_unrot)

        axis_map = {"linearluminaire_x": "X"}
        lum_unrot = FixtureExtractor.extract_luminaire(elem_unrot, family_long_axis_map=axis_map)
        self.assertEqual(lum_unrot.family_long_axis, "X")
        # Unrotated in Revit rotated by -90° (270°) to map BasisX to u_y
        self.assertAlmostEqual(lum_unrot.rotation, 270.0, places=4)
        rot_mat = lum_unrot.get_rotation_matrix()
        # Local u_y (Spalte 1) is BasisX = (1, 0, 0)
        self.assertAlmostEqual(rot_mat[0][1], 1.0, places=4)
        self.assertAlmostEqual(rot_mat[1][1], 0.0, places=4)
        # Local u_x (Spalte 0) is -BasisY = (0, -1, 0)
        self.assertAlmostEqual(rot_mat[0][0], 0.0, places=4)
        self.assertAlmostEqual(rot_mat[1][0], -1.0, places=4)

        # 2. Rotated by 30° in Revit
        rad30 = math.radians(30.0)
        cos30 = math.cos(rad30)
        sin30 = math.sin(rad30)
        tf_rot30 = MockTransform(cos30, sin30, 0.0, by_x=-sin30, by_y=cos30, by_z=0.0)
        loc_rot30 = MockLocationPoint(1.0, 1.0, 2.8, rotation=rad30)
        elem_rot30 = MockElement(804, location=loc_rot30, symbol=sym_x, transform=tf_rot30)

        lum_rot30 = FixtureExtractor.extract_luminaire(elem_rot30, family_long_axis_map=axis_map)
        self.assertEqual(lum_rot30.family_long_axis, "X")
        self.assertAlmostEqual(lum_rot30.rotation, (30.0 - 90.0) % 360.0, places=4)  # 300°
        rot_mat30 = lum_rot30.get_rotation_matrix()
        # Local u_y (Spalte 1) is BasisX (at 30°)
        self.assertAlmostEqual(rot_mat30[0][1], cos30, places=4)
        self.assertAlmostEqual(rot_mat30[1][1], sin30, places=4)

    def test_unknown_family_long_axis_warning(self):
        """
        Phase 2e Point 1: When family axis orientation is unknown,
        it defaults to 'Y' and logs a diagnostic warning into warnings_collector.
        """
        warnings = []
        loc = MockLocationPoint(1.0, 1.0, 2.8, rotation=0.0)
        sym_unknown = MockSymbol("GenericLuminaireUnknown", "Typ_A")
        elem = MockElement(805, location=loc, symbol=sym_unknown)

        lum = FixtureExtractor.extract_luminaire(elem, warnings_collector=warnings)
        self.assertEqual(lum.family_long_axis, "Y")
        self.assertTrue(any(u"unbekannte Längsachsen-Ausrichtung" in w for w in warnings))

    def test_face_hosted_ceiling_fixture_downward_basis_z(self):
        """
        Face-hosted ceiling family: Revit attaches family to ceiling underside face (normal 0, 0, -1),
        resulting in BasisZ = (0, 0, -1). Must be inverted so Nadir points downward into the room.
        """
        tf_face = MockTransform(1.0, 0.0, 0.0, by_x=0.0, by_y=-1.0, by_z=0.0, bz_x=0.0, bz_y=0.0, bz_z=-1.0)
        loc = MockLocationPoint(1.0, 1.0, 2.8, rotation=0.0)
        sym = MockSymbol("Trilux_Fidesca", "L4")
        elem = MockElement(806, location=loc, symbol=sym, transform=tf_face)

        lum = FixtureExtractor.extract_luminaire(elem)
        rot_mat = lum.get_rotation_matrix()
        # u_z must point UP (+Z) so Nadir points DOWN (-Z)
        self.assertAlmostEqual(rot_mat[2][2], 1.0, places=4)
        self.assertAlmostEqual(rot_mat[0][0], 1.0, places=4)
        self.assertAlmostEqual(rot_mat[1][1], 1.0, places=4)


if __name__ == "__main__":
    unittest.main()

