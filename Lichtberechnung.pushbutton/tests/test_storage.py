# -*- coding: utf-8 -*-
"""
Tests for cache persistence, JSON serialization performance, lazy points restoration,
and backward-compatibility between compact and legacy format.
"""

import os
import sys
import unittest
import tempfile
import json
import shutil

parent_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from core.models import CalculationResult, CalculationPoint, CalculationSettings, Luminaire, RoomGeometry
from core.storage import serialize_room_vm, save_project_cache, load_project_cache
from ui.viewmodels import RoomViewModel


class MockSpace(object):
    def __init__(self, id_val, name=u"Büro", number=u"101", area=25.0):
        self.Id = id_val
        self.Area = area / 0.09290304  # convert to sqft
        self.name = name
        self.number = number

    def LookupParameter(self, param_name):
        class MockParam(object):
            def __init__(self, val):
                self._val = val
            def AsString(self):
                return self._val
        if param_name in [u"Name", u"Raumname"]:
            return MockParam(self.name)
        elif param_name in [u"Nummer", u"Number"]:
            return MockParam(self.number)
        return None


class TestStorageOptimization(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="licht_test_storage_")
        self.cache_file = os.path.join(self.temp_dir, "TestModel_Lichtberechnung.json")

    def tearDown(self):
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_compact_points_serialization(self):
        geom = RoomGeometry("101", "Büro", "1.01", 20.0, 2.8, [(0,0), (5,0), (5,4), (0,4)], [])
        settings = CalculationSettings(target_illuminance=500.0)
        pts = [
            CalculationPoint(1.0, 2.0, 0.75, is_inside=True),
            CalculationPoint(3.0, 2.0, 0.75, is_inside=True)
        ]
        pts[0].illuminance = 480.5
        pts[1].illuminance = 520.1

        res = CalculationResult(geom, settings, [], points=pts)
        vm = RoomViewModel(MockSpace(101), "101", "Büro", "1.01", 20.0, 500.0, "Norm")
        vm.result = res

        s_id, entry = serialize_room_vm(vm)
        self.assertEqual(s_id, "101")
        self.assertIn("result", entry)
        points_data = entry["result"]["points"]
        self.assertEqual(len(points_data), 2)
        # Should be compact list format: [x, y, lux, z]
        self.assertIsInstance(points_data[0], list)
        self.assertEqual(points_data[0][0], 1.0)
        self.assertEqual(points_data[0][1], 2.0)
        self.assertEqual(points_data[0][2], 480.5)
        self.assertEqual(points_data[0][3], 0.75)

    def test_lazy_calculation_result_restoration(self):
        geom = RoomGeometry("101", "Büro", "1.01", 20.0, 2.8, [(0,0), (5,0), (5,4), (0,4)], [])
        settings = CalculationSettings(target_illuminance=500.0)
        compact_pts = [
            [1.5, 2.5, 450.0, 0.75],
            [3.5, 2.5, 550.0, 0.75]
        ]
        # Lazy initialization
        res = CalculationResult(geom, settings, [], raw_points=compact_pts, compute_stats=False)
        res.em = 500.0

        # Before accessing .points, _points is None
        self.assertIsNone(res._points)
        # Accessing .points property deserializes on demand
        self.assertEqual(len(res.points), 2)
        self.assertIsNotNone(res._points)
        self.assertEqual(res.points[0].x, 1.5)
        self.assertEqual(res.points[0].illuminance, 450.0)
        self.assertTrue(res.points[0].is_inside)

    def test_legacy_dict_points_backward_compatibility(self):
        geom = RoomGeometry("101", "Büro", "1.01", 20.0, 2.8, [(0,0), (5,0), (5,4), (0,4)], [])
        settings = CalculationSettings(target_illuminance=500.0)
        legacy_pts = [
            {"x": 1.0, "y": 2.0, "z": 0.8, "lux": 412.3, "inside": True},
            {"x": 3.0, "y": 2.0, "z": 0.8, "lux": 605.7, "inside": True}
        ]
        res = CalculationResult(geom, settings, [], raw_points=legacy_pts, compute_stats=False)
        self.assertEqual(len(res.points), 2)
        self.assertEqual(res.points[0].x, 1.0)
        self.assertEqual(res.points[0].illuminance, 412.3)

    def test_stale_placeholder_entries_filtered_on_load(self):
        # Create a cache file containing a stale 0.0 entry and a valid entry
        raw_data = {
            "format_version": "2.0",
            "rooms": {
                "3299926": {
                    "em": 0.0,
                    "target_met": False,
                    "timestamp": "2026-10-01 11:21:56"
                },
                "102": {
                    "em": 450.0,
                    "target_met": True,
                    "timestamp": "2026-10-05 10:00:00",
                    "points": [[1.0, 1.0, 450.0, 0.75]]
                }
            }
        }
        with open(self.cache_file, "w") as f:
            json.dump(raw_data, f)

        ldt_m, flux_m, rooms_c, loaded, need_mig, dis_types, ds_map, c_view = load_project_cache(self.cache_file)
        self.assertTrue(loaded)
        # Stale 0.0 room should be excluded
        self.assertNotIn("3299926", rooms_c)
        # Valid room must be preserved
        self.assertIn("102", rooms_c)

    def test_cache_restoration_roundtrip_with_heatmap_render(self):
        """
        Item 1 & Item 27: Verify that a room serialized to cache can be fully restored
        (including RestoredRoomGeom, Luminaire instances with luminaire_id, family_name, type_name)
        and fed into generate_svg_heatmap and report without errors.
        """
        from core.report import generate_svg_heatmap
        from core.storage import compute_room_fingerprint

        outer = [(0.0, 0.0), (6.0, 0.0), (6.0, 4.0), (0.0, 4.0)]
        geom = RoomGeometry("301", "Büro 3.01", "301", 24.0, 3.0, outer, level_elevation=3.5)
        settings = CalculationSettings(target_illuminance=500.0)

        lum1 = Luminaire(luminaire_id="5001", family_name="Trilux", type_name="L2", x=2.0, y=2.0, z=6.3, luminous_flux=3500.0)
        lum2 = Luminaire(luminaire_id="5002", family_name="Trilux", type_name="L2", x=4.0, y=2.0, z=6.3, luminous_flux=3500.0)

        pts = [
            CalculationPoint(1.0, 2.0, 4.25, is_inside=True),
            CalculationPoint(3.0, 2.0, 4.25, is_inside=True),
            CalculationPoint(5.0, 2.0, 4.25, is_inside=True)
        ]
        pts[0].illuminance = 450.0
        pts[1].illuminance = 550.0
        pts[2].illuminance = 480.0

        res = CalculationResult(geom, settings, [lum1, lum2], points=pts)
        vm = RoomViewModel(MockSpace(301, name="Büro 3.01", number="301", area=24.0), "301", "Büro 3.01", "301", 24.0, 500.0, "Norm")
        vm.result = res
        vm.room_geometry = geom

        # Compute fingerprint
        fp = compute_room_fingerprint(geom, [lum1, lum2], settings)
        self.assertIsNotNone(fp)

        # Save to cache file
        save_project_cache(
            self.cache_file, "TestProjekt", "C:\\test.rvt",
            type_ldt_mapping={}, type_flux_mapping={},
            room_models=[vm]
        )
        self.assertTrue(os.path.exists(self.cache_file))

        # Load from cache file
        _, _, rooms_cache, loaded, _, _, _, _ = load_project_cache(self.cache_file)
        self.assertTrue(loaded)
        self.assertIn("301", rooms_cache)
        r_entry = rooms_cache["301"]
        r_dict = r_entry.get("result", r_entry)

        # Restore geometry and luminaires (simulating script.py deserializer)
        r_elev = float(r_dict.get("level_elevation", 0.0))
        r_h = float(r_dict.get("room_height", 2.80))
        b_min_x, b_min_y, b_max_x, b_max_y = (0.0, 0.0, 6.0, 4.0)

        class RestoredRoomGeom(object):
            def __init__(self, id, name, number, area, elev, h, bbox, outer):
                self.id = id
                self.name = name
                self.number = number
                self.area = area
                self.level_elevation = elev
                self.height = h
                self.bounding_box = bbox
                self.outer_boundary = outer
                self.inner_boundaries = []
            @property
            def perimeter(self):
                return 20.0
            def contains_point(self, x, y):
                return True

        restored_geom = RestoredRoomGeom("301", "Büro 3.01", "301", 24.0, r_elev, r_h, (b_min_x, b_min_y, b_max_x, b_max_y), outer)

        restored_lums = []
        for ld in r_dict.get("luminaires", []):
            lum_obj = Luminaire(
                luminaire_id=str(ld.get("id", "")),
                family_name=ld.get("family", ""),
                type_name=ld.get("type", ""),
                x=float(ld.get("x", 0.0)),
                y=float(ld.get("y", 0.0)),
                z=float(ld.get("z", 0.0)),
                rotation=float(ld.get("rotation", 0.0)),
                luminous_flux=ld.get("flux")
            )
            restored_lums.append(lum_obj)

        self.assertEqual(len(restored_lums), 2)
        self.assertEqual(restored_lums[0].id, "5001")
        self.assertEqual(restored_lums[0].family_name, "Trilux")

        res_obj = CalculationResult(restored_geom, settings, restored_lums, raw_points=r_dict.get("points"), compute_stats=False)
        res_obj.em = float(r_dict.get("em", 0.0))
        res_obj.emin = float(r_dict.get("emin", 0.0))
        res_obj.emax = float(r_dict.get("emax", 0.0))
        res_obj.u0 = float(r_dict.get("u0", 0.0))

        # Crucial test: SVG heatmap must render without crashing on restored data
        svg = generate_svg_heatmap(res_obj, width=720, height=480, room_geometry=restored_geom)
        self.assertIn("<svg", svg)
        self.assertIn("circle", svg)

    def test_backup_rotation_and_purge_orphaned_rooms(self):
        """Item 17 & 18: Backup file is created and orphaned rooms purged."""
        geom = RoomGeometry("101", "Büro", "1.01", 20.0, 2.8, [(0,0), (5,0), (5,4), (0,4)], [])
        vm1 = RoomViewModel(MockSpace(101), "101", "Büro", "1.01", 20.0, 500.0, "Norm")
        vm2 = RoomViewModel(MockSpace(102), "102", "Flur", "1.02", 15.0, 200.0, "Norm")

        # Save initially with rooms 101 and 102
        save_project_cache(self.cache_file, "P1", "C:\\p.rvt", {}, {}, [vm1, vm2])
        self.assertTrue(os.path.exists(self.cache_file))

        # Save again with only room 101 valid (room 102 was deleted in Revit)
        save_project_cache(self.cache_file, "P1", "C:\\p.rvt", {}, {}, [vm1], valid_room_ids=["101"])

        # .bak file must exist
        bak_file = self.cache_file + ".bak"
        self.assertTrue(os.path.exists(bak_file))

        # Reload: 102 must be purged
        _, _, rooms_cache, _, _, _, _, _ = load_project_cache(self.cache_file)
        self.assertIn("101", rooms_cache)
        self.assertNotIn("102", rooms_cache)


if __name__ == "__main__":
    unittest.main()
