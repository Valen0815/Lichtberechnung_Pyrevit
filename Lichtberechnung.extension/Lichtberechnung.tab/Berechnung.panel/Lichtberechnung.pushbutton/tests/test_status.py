# -*- coding: utf-8 -*-
"""
tests/test_status.py
PLAN.md 3.4 / 3.6: einheitliche Bewertung, Status je Raum, Erkennung "veraltet".
"""

import copy
import json
import os
import sys
import unittest

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from core.models import CalculationSettings, CalculationResult, RoomGeometry, Luminaire
from core.engine import LightingEngine
from core.ldt_parser import LDTParser
from core.room_types import load_catalog, find_type_by_name, settings_for_room_type
from core.storage import compute_room_fingerprint
from core.status import (
    requirement_checks, failed_checks, all_requirements_met, result_summary,
    apply_result_summary, room_status, STATUS_MET, STATUS_NOT_MET, STATUS_OUTDATED,
    STATUS_MISSING_TYPE, STATUS_NOT_CALCULATED, STATUS_DEACTIVATED
)
from ui.viewmodels import RoomViewModel, step_status_texts, room_matches_filter

CATALOG = load_catalog(os.path.join(parent_dir, "config", "room_types.json"))
OFFICE = u"Schreiben, Lesen, Datenverarbeitung (Standard-Büro)"


def _settings(type_name=OFFICE, **kw):
    hit = find_type_by_name(CATALOG, None, type_name)
    rt = CATALOG[hit[0]]["types"][hit[1]]
    s = settings_for_room_type(CalculationSettings(target_patch_size=1.2), rt)
    return s.clone(**kw) if kw else s


def _room():
    return RoomGeometry("R1", u"Büro", "1.01", 24.0, 2.8, [(0, 0), (6, 0), (6, 4), (0, 4)])


def _lums(flux=3000.0, rotation=0.0):
    photo = LDTParser.create_synthetic_downlight(flux=flux)
    out = []
    for i, (x, y) in enumerate(((1.5, 1.0), (4.5, 1.0), (1.5, 3.0), (4.5, 3.0))):
        lum = Luminaire("L%d" % i, "F", "T", x, y, 2.8, rotation=rotation)
        lum.set_photometry(photo)
        out.append(lum)
    return out


class TestRequirementChecks(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.result = LightingEngine.calculate(_room(), _lums(), _settings())

    def test_checks_cover_all_requirements(self):
        keys = [c["key"] for c in requirement_checks(self.result)]
        for key in ("em", "u0", "walls", "ceiling", "cylindrical"):
            self.assertIn(key, keys)
        if self.result.ugr and self.result.ugr.get("available"):
            self.assertIn("ugr", keys)

    def test_overall_status_consistent_with_failed_checks(self):
        failed = failed_checks(self.result)
        self.assertEqual(all_requirements_met(self.result), not failed)

    def test_failing_wall_makes_room_not_met(self):
        res = copy.copy(self.result)
        res.evaluation_areas = dict(self.result.evaluation_areas)
        walls = copy.copy(res.evaluation_areas["walls"])
        walls.em, walls.em_met = 10.0, False
        res.evaluation_areas["walls"] = walls
        self.assertFalse(all_requirements_met(res))
        self.assertTrue(any(t.startswith(u"Wand 10 <") for t in failed_checks(res)))
        self.assertEqual(room_status(res), STATUS_NOT_MET)

    def test_summary_round_trip_through_project_file(self):
        summary = json.loads(json.dumps(result_summary(self.result)))
        restored = CalculationResult(_room(), _settings(), [], raw_points=[], compute_stats=False)
        restored.em, restored.u0 = self.result.em, self.result.u0
        apply_result_summary(restored, summary)
        self.assertEqual(failed_checks(restored), failed_checks(self.result))
        self.assertEqual(all_requirements_met(restored), all_requirements_met(self.result))
        self.assertEqual(restored.warnings, self.result.warnings)

    def test_old_project_file_without_summary(self):
        # früher: wiederhergestellte Ergebnisse galten immer als "nicht erfüllt"
        restored = CalculationResult(_room(), _settings(), [], raw_points=[], compute_stats=False)
        restored.em, restored.u0 = 520.0, 0.65
        self.assertTrue(all_requirements_met(restored))
        restored.em = 480.0
        self.assertFalse(all_requirements_met(restored))


class TestRoomStatus(unittest.TestCase):

    def _vm(self, **kw):
        vm = RoomViewModel(None, "1", u"Büro", "1.01", 24.0, 500.0, u"Norm")
        for k, v in kw.items():
            setattr(vm, k, v)
        return vm

    def test_status_codes(self):
        self.assertEqual(self._vm().StatusCode, STATUS_NOT_CALCULATED)
        self.assertEqual(self._vm(room_type_missing=True).StatusCode, STATUS_MISSING_TYPE)
        vm = self._vm()
        vm.IsDeactivated = True
        self.assertEqual(vm.StatusCode, STATUS_DEACTIVATED)

    def test_badge_for_calculated_and_outdated(self):
        res = CalculationResult(_room(), _settings(), [], raw_points=[], compute_stats=False)
        res.em, res.u0 = 523.0, 0.7
        vm = self._vm(result=res, room_type_name=OFFICE)
        self.assertEqual(vm.StatusCode, STATUS_MET)
        self.assertEqual(vm.StatusBadgeText, u"✓ 523 lx")
        self.assertIn(u"Em 523 / 500 lx", vm.DisplaySubtitle)
        res.is_outdated = True
        self.assertEqual(vm.StatusCode, STATUS_OUTDATED)
        self.assertEqual(vm.StatusBadgeText, u"Veraltet")
        self.assertTrue(vm.IssueLines[0].startswith(u"Veraltet"))

    def test_issues_line(self):
        res = CalculationResult(_room(), _settings(), [], raw_points=[], compute_stats=False)
        res.em, res.u0 = 410.0, 0.7
        res.warnings = [u"Hinweis A", u"Hinweis B"]
        vm = self._vm(result=res)
        self.assertEqual(vm.StatusBadgeText, u"✗ 410 lx")
        self.assertIn(u"✗ Em 410 < 500", vm.DisplayIssues)
        self.assertIn(u"2 Hinweise", vm.DisplayIssues)
        self.assertEqual(vm.IssuesVisibility, "Visible")
        self.assertEqual(self._vm().IssuesVisibility, "Collapsed")


class TestWorkflowSteps(unittest.TestCase):

    def _rooms(self):
        def vm(num, **kw):
            v = RoomViewModel(None, num, u"Raum", num, 20.0, 500.0, u"Norm")
            for k, val in kw.items():
                setattr(v, k, val)
            return v
        ok = CalculationResult(_room(), _settings(), [], raw_points=[], compute_stats=False)
        ok.em, ok.u0 = 520.0, 0.7
        bad = CalculationResult(_room(), _settings(), [], raw_points=[], compute_stats=False)
        bad.em, bad.u0 = 300.0, 0.7
        bad.warnings = [u"Hinweis"]
        old = CalculationResult(_room(), _settings(), [], raw_points=[], compute_stats=False)
        old.em, old.u0, old.is_outdated = 520.0, 0.7, True
        off = vm("5")
        off.IsDeactivated = True
        return [vm("1", result=ok), vm("2", result=bad), vm("3", result=old),
                vm("4", room_type_missing=True), off, vm("6")]

    def test_step_texts(self):
        class _T(object):
            def __init__(self, assigned, disabled=False):
                self.IsAssigned, self.is_disabled = assigned, disabled
        t1, t2, t3 = step_status_texts(self._rooms(), [_T(True), _T(False), _T(False, True)])
        self.assertEqual(t1, u"2 Typen · ⚠ 1 ohne LDT (Ersatz-Downlight)")
        self.assertEqual(t2, u"5 Räume · ⚠ 1 ohne Raumtyp")
        self.assertEqual(t3, u"✓ 1 erfüllt · ✗ 1 nicht erfüllt · 1 veraltet · 2 offen")
        self.assertEqual(step_status_texts([], [])[0], u"Keine Leuchten im Modell gefunden")

    def test_room_filter(self):
        rooms = self._rooms()
        pick = lambda key: [r.Number for r in rooms if room_matches_filter(r, key)]
        self.assertEqual(len(pick("all")), 6)
        self.assertEqual(pick("not_met"), ["2"])
        self.assertEqual(pick("outdated"), ["3"])
        self.assertEqual(pick("missing_type"), ["4"])
        self.assertEqual(pick("not_calculated"), ["4", "6"])
        self.assertEqual(pick("with_notes"), ["2"])


class TestFingerprint(unittest.TestCase):

    def test_stable(self):
        self.assertEqual(compute_room_fingerprint(_room(), _lums(), _settings()),
                         compute_room_fingerprint(_room(), _lums(), _settings()))

    def test_detects_changes(self):
        base = compute_room_fingerprint(_room(), _lums(), _settings())
        changed = [
            compute_room_fingerprint(_room(), _lums(rotation=90.0), _settings()),
            compute_room_fingerprint(_room(), _lums(flux=2500.0), _settings()),
            compute_room_fingerprint(_room(), _lums(), _settings(rho_walls=0.3)),
            compute_room_fingerprint(_room(), _lums(), _settings(u"Verkehrsflächen und Flure")),
            compute_room_fingerprint(_room(), _lums(), _settings(target_u0=0.7)),
            compute_room_fingerprint(_room(), _lums(), _settings(normative_profile="ASR_A3.4")),
        ]
        room9 = RoomGeometry("R1", u"Büro", "1.01", 24.0, 2.8,
                             [(0, 0), (6, 0), (6, 2), (5, 2), (5, 4), (0, 4), (0, 3), (0, 2), (0, 1)])
        changed.append(compute_room_fingerprint(room9, _lums(), _settings()))
        for fp in changed:
            self.assertNotEqual(fp, base)


if __name__ == "__main__":
    unittest.main()
