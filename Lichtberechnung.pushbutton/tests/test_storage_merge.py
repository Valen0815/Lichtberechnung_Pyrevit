# -*- coding: utf-8 -*-
"""
tests/test_storage_merge.py
PLAN.md 4.2: Zwei Personen arbeiten im Zentralmodell und speichern dieselbe
Projektdatei. Änderungen der einen dürfen die der anderen nicht überschreiben.
"""

import os
import sys
import json
import time
import shutil
import tempfile
import unittest

parent_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from core.models import CalculationResult, CalculationPoint, CalculationSettings, RoomGeometry
from core.storage import (
    save_project_cache, load_project_cache, make_cache_base, remember_room_states,
    disk_room_stamps, room_state_key, merge_mapping, merge_list,
)
from ui.viewmodels import RoomViewModel

ROOMS = (("101", u"Büro"), ("102", u"Flur"), ("103", u"WC"))


class Session(object):
    """Simplified window: loads the project file like load_cache/load_rooms_fast."""

    def __init__(self, path, room_ids=None):
        self.path = path
        ldt, flux, rooms, loaded, _mig, dis, ds, cover = load_project_cache(path)
        self.ldt, self.flux, self.ds, self.disabled, self.cover = dict(ldt), dict(flux), dict(ds), set(dis), dict(cover)
        from_file = loaded and os.path.exists(path)
        self.base = make_cache_base({"type_ldt_mapping": ldt, "type_flux_mapping": flux,
                                     "type_datasheet_mapping": ds}, dis, cover, rooms.keys() if from_file else [])
        self.base["track_rooms"] = from_file
        self.base["disk_room_stamps"] = disk_room_stamps(rooms) if from_file else {}
        self.cache = rooms
        self.rooms = []
        wanted = room_ids or [r for r, _n in ROOMS]
        for r_id, name in ROOMS:
            if r_id not in wanted:
                continue
            vm = RoomViewModel(None, r_id, name, r_id, 12.0, 500.0, u"Norm")
            entry = rooms.get(r_id)
            if entry:
                res = entry.get("result") or entry
                if res.get("em", 0.0) > 0.0:
                    vm.cached_summary = dict(res)
                if entry.get("custom_settings"):
                    vm.custom_settings = CalculationSettings.from_dict(entry["custom_settings"])
                    vm.target_lux = vm.custom_settings.target_illuminance
                elif "target_lux" in entry:
                    vm.target_lux = float(entry["target_lux"])
                vm.saved_subcategory_name = entry.get("saved_subcategory_name")
                vm.is_deactivated = bool(entry.get("is_deactivated"))
            self.rooms.append(vm)
        remember_room_states(self.base, self.rooms)

    def room(self, r_id):
        return [r for r in self.rooms if r.Id == r_id][0]

    def calculate(self, r_id, em, stamp):
        vm = self.room(r_id)
        geom = RoomGeometry(r_id, vm.Name, r_id, 12.0, 2.8, [(0, 0), (4, 0), (4, 3), (0, 3)])
        settings = CalculationSettings(target_illuminance=vm.target_lux)
        pts = [CalculationPoint(1.0, 1.0, 0.75), CalculationPoint(3.0, 2.0, 0.75)]
        for p in pts:
            p.illuminance = em
        res = CalculationResult(geom, settings, [], points=pts)
        res.timestamp = stamp
        vm.result = res
        vm.cached_summary = None
        vm.custom_settings = settings

    def save(self):
        report = {}
        self.cache = save_project_cache(
            self.path, "P", "C:\\p.rvt", self.ldt, self.flux, self.rooms, existing_cache=self.cache,
            disabled_luminaire_types=self.disabled, type_datasheet_mapping=self.ds, cover_3d_view=self.cover,
            valid_room_ids=[r.Id for r in self.rooms], base=self.base, merge_report=report)
        self.base = report["base"]
        data = report["data"]
        self.ldt = dict(data["type_ldt_mapping"])
        self.disabled = set(data["disabled_luminaire_types"])
        return report


def _file_rooms(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)["rooms"]


class TestMergeHelpers(unittest.TestCase):

    def test_merge_mapping(self):
        base = {"A": "a.ldt", "B": "b.ldt", "C": "c.ldt"}
        ours = {"A": "a2.ldt", "B": "b.ldt", "D": "d.ldt"}          # A geändert, C entfernt, D neu
        disk = {"A": "a.ldt", "B": "b3.ldt", "C": "c.ldt", "E": "e.ldt"}  # B und E von anderen
        self.assertEqual(merge_mapping(base, ours, disk),
                         {"A": "a2.ldt", "B": "b3.ldt", "D": "d.ldt", "E": "e.ldt"})

    def test_merge_list(self):
        self.assertEqual(merge_list(["x", "y"], ["y", "z"], ["x", "y", "w"]), ["w", "y", "z"])

    def test_settings_round_trip_keeps_state_key(self):
        """from_dict(to_dict()) must not look like a change, else every room would be overwritten."""
        vm = RoomViewModel(None, "1", u"Büro", "1", 12.0, 500.0, u"Norm")
        vm.custom_settings = CalculationSettings(target_illuminance=500.0, room_type=u"Büro")
        key = room_state_key(vm)
        vm.custom_settings = CalculationSettings.from_dict(json.loads(json.dumps(vm.custom_settings.to_dict())))
        self.assertEqual(room_state_key(vm), key)


class TestTwoUsers(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="licht_merge_")
        self.path = os.path.join(self.tmp, "Modell_Lichtberechnung.json")
        first = Session(self.path)
        first.calculate("101", 400.0, "2026-12-01 08:00:00")
        first.calculate("102", 120.0, "2026-12-01 08:00:00")
        first.ldt = {"Panel : P1": "LDT/p1.ldt"}
        first.save()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_results_of_both_users_kept(self):
        anna = Session(self.path)
        ben = Session(self.path)
        anna.calculate("101", 520.0, "2026-12-15 09:00:00")
        anna.save()
        ben.calculate("103", 210.0, "2026-12-15 09:05:00")
        report = ben.save()                       # früher: 101 wieder auf 400 lx

        rooms = _file_rooms(self.path)
        self.assertAlmostEqual(rooms["101"]["em"], 520.0)
        self.assertAlmostEqual(rooms["103"]["em"], 210.0)
        self.assertAlmostEqual(rooms["102"]["em"], 120.0)
        self.assertEqual(report["rooms_written"], 1)
        self.assertEqual(report["rooms_from_others"], ["101"])

        # Ben speichert erneut: Annas Raum bleibt, ohne erneute Meldung
        report = ben.save()
        self.assertAlmostEqual(_file_rooms(self.path)["101"]["em"], 520.0)
        self.assertEqual(report["rooms_from_others"], [])
        self.assertEqual(report["rooms_written"], 0)

    def test_same_room_last_change_wins(self):
        anna = Session(self.path)
        ben = Session(self.path)
        anna.calculate("101", 520.0, "2026-12-15 09:00:00")
        anna.save()
        ben.calculate("101", 610.0, "2026-12-15 09:10:00")
        ben.save()
        self.assertAlmostEqual(_file_rooms(self.path)["101"]["em"], 610.0)

    def test_mappings_and_disabled_types_merged(self):
        anna = Session(self.path)
        ben = Session(self.path)
        anna.ldt["Downlight : D1"] = "LDT/d1.ldt"
        anna.disabled.add("Notleuchte : N1")
        anna.save()
        ben.ldt["Panel : P1"] = "LDT/p1_neu.ldt"
        ben.save()
        with open(self.path, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["type_ldt_mapping"], {"Panel : P1": "LDT/p1_neu.ldt", "Downlight : D1": "LDT/d1.ldt"})
        self.assertEqual(data["disabled_luminaire_types"], ["Notleuchte : N1"])
        self.assertIn("Downlight : D1", ben.ldt)   # Ben sieht Annas Zuordnung

    def test_room_deleted_in_own_model_removed_new_room_of_others_kept(self):
        anna = Session(self.path)
        ben = Session(self.path, room_ids=["101", "103"])   # 102 bei Ben gelöscht (synchronisiert)
        anna.rooms.append(RoomViewModel(None, "104", u"Lager", "104", 8.0, 100.0, u"Norm"))
        anna.calculate("104", 150.0, "2026-12-15 09:00:00")  # neuer Raum, bei Ben noch nicht synchronisiert
        anna.save()
        ben.calculate("103", 210.0, "2026-12-15 09:05:00")
        report = ben.save()
        rooms = _file_rooms(self.path)
        self.assertNotIn("102", rooms)
        self.assertIn("104", rooms)
        self.assertEqual(report["rooms_removed"], 1)

    def test_unchanged_session_writes_nothing(self):
        anna = Session(self.path)
        before = _file_rooms(self.path)
        report = anna.save()
        self.assertEqual(report["rooms_written"], 0)
        self.assertEqual(_file_rooms(self.path), before)

    def test_first_save_without_file_writes_everything(self):
        path2 = os.path.join(self.tmp, "Neu_Lichtberechnung.json")
        s = Session(path2)
        self.assertFalse(s.base["track_rooms"])
        s.calculate("101", 300.0, "t")
        report = s.save()
        self.assertEqual(set(_file_rooms(path2)), {"101", "102", "103"})
        self.assertEqual(report["rooms_from_others"], [])
        # danach wird zusammengeführt
        self.assertTrue(s.base["room_keys"])


if __name__ == "__main__":
    unittest.main()
