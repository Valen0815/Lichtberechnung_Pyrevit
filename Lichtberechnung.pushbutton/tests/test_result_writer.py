# -*- coding: utf-8 -*-
"""
tests/test_result_writer.py
PLAN.md 3.2: Werte für die Ergebnisparameter und Schreiben in Revit (mit Ersatz-API).
"""

import os
import sys
import types
import unittest

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from core.result_parameters import (
    room_result_values, parameter_assignments, normalize_parameter_mapping,
    format_text_value, KIND_LUX, KIND_NUMBER, KIND_TEXT, DEFAULT_RESULT_PARAMETERS,
)
from core.ldt_library import load_tool_settings
from revit_adapter.result_writer import write_room_results, set_parameter_value
from revit_adapter.external_event import RevitActionQueue


# ------------------------------------------------------------------------------
# Ersatz für die Revit-API
# ------------------------------------------------------------------------------

class _StorageType(object):
    String, Double, Integer, ElementId = "String", "Double", "Integer", "ElementId"


class _Definition(object):
    def __init__(self, spec):
        self.spec = spec

    def GetDataType(self):
        return self.spec


class _Param(object):
    def __init__(self, storage, spec="number", read_only=False):
        self.StorageType = storage
        self.Definition = _Definition(spec)
        self.IsReadOnly = read_only
        self.value = None

    def Set(self, v):
        self.value = v
        return True


class _Element(object):
    def __init__(self, eid, params):
        self.Id = eid
        self.params = params
        self.IsValidObject = True

    def LookupParameter(self, name):
        return self.params.get(name)


class _Transaction(object):
    log = []

    def __init__(self, doc, name):
        self.name = name
        self._started = self._ended = False

    def Start(self):
        self._started = True
        _Transaction.log.append("start")

    def Commit(self):
        self._ended = True
        _Transaction.log.append("commit")

    def RollBack(self):
        self._ended = True
        _Transaction.log.append("rollback")

    def HasStarted(self):
        return self._started

    def HasEnded(self):
        return self._ended


class _Doc(object):
    def __init__(self, owned=()):
        self.IsWorkshared = True
        self.owned = set(owned)


def _make_db():
    db = types.SimpleNamespace()
    db.StorageType = _StorageType
    db.SpecTypeId = types.SimpleNamespace(Illuminance="illuminance")
    db.UnitTypeId = types.SimpleNamespace(Lux="lux")
    # Revit intern: lm/ft² (1 lx = 0,09290304 lm/ft²)
    db.UnitUtils = types.SimpleNamespace(ConvertToInternalUnits=lambda v, u: v * 0.09290304)
    db.CheckoutStatus = types.SimpleNamespace(OwnedByOtherUser="other", OwnedByCurrentUser="me", NotOwned="free")
    db.WorksharingUtils = types.SimpleNamespace(
        GetCheckoutStatus=lambda doc, eid: "other" if eid in doc.owned else "free")
    db.Transaction = _Transaction
    return db


class _Check(dict):
    pass


def _result_vm(em=523.4, u0=0.62, ugr=18.2, met=True, room_type=u"Büro", outdated=False):
    settings = types.SimpleNamespace(target_illuminance=500.0, room_type=room_type)
    checks = [{"key": "em", "met": True, "text": u"Em 523 ≥ 500"}]
    if not met:
        checks.append({"key": "ugr", "met": False, "text": u"UGR 21,3 > 19,0"})
    result = types.SimpleNamespace(em=em, u0=u0, settings=settings, stored_checks=checks,
                                   ugr={"available": True, "max": ugr}, timestamp="2026-12-15 10:00:00",
                                   is_outdated=outdated, warnings=[])
    return types.SimpleNamespace(result=result, cached_summary=None, is_deactivated=False,
                                 room_type_missing=False, room_type_name=room_type, target_lux=500.0)


class TestResultValues(unittest.TestCase):

    def test_full_result(self):
        v = room_result_values(_result_vm(met=False))
        self.assertAlmostEqual(v["em"], 523.4)
        self.assertAlmostEqual(v["em_target"], 500.0)
        self.assertAlmostEqual(v["ugr"], 18.2)
        self.assertEqual(v["status"], u"Nicht erfüllt")
        self.assertEqual(v["issues"], u"UGR 21,3 > 19,0")
        self.assertEqual(v["room_type"], u"Büro")
        self.assertEqual(v["calculated_at"], "2026-12-15 10:00:00")

    def test_outdated_result(self):
        self.assertEqual(room_result_values(_result_vm(outdated=True))["status"], u"Veraltet")

    def test_cached_summary_of_unloaded_room(self):
        vm = types.SimpleNamespace(
            result=None, is_deactivated=False, room_type_missing=False, room_type_name=None, target_lux=300.0,
            cached_summary={"em": 310.0, "u0": 0.55, "timestamp": "t",
                            "summary": {"all_met": True, "ugr": 17.0, "room_type": u"Klassenraum", "checks": []}})
        v = room_result_values(vm)
        self.assertEqual(v["status"], u"Erfüllt")
        self.assertAlmostEqual(v["em_target"], 300.0)
        self.assertAlmostEqual(v["ugr"], 17.0)
        self.assertEqual(v["room_type"], u"Klassenraum")
        self.assertEqual(v["issues"], u"")

    def test_no_result_or_deactivated(self):
        vm = _result_vm()
        vm.is_deactivated = True
        self.assertIsNone(room_result_values(vm))
        self.assertIsNone(parameter_assignments(vm, {}))
        vm2 = types.SimpleNamespace(result=None, cached_summary=None, is_deactivated=False)
        self.assertIsNone(room_result_values(vm2))

    def test_mapping_disable_and_rename(self):
        mapping = normalize_parameter_mapping({"issues": "", "em": u"Beleuchtungsstärke Ist", "foo": "x"})
        self.assertEqual(mapping["issues"], u"")
        self.assertEqual(mapping["em"], u"Beleuchtungsstärke Ist")
        self.assertEqual(mapping["u0"], DEFAULT_RESULT_PARAMETERS["u0"])
        names = [n for n, _k, _v in parameter_assignments(_result_vm(), mapping)]
        self.assertIn(u"Beleuchtungsstärke Ist", names)
        self.assertNotIn(u"LB_Hinweise", names)
        self.assertNotIn("x", names)

    def test_settings_file_matches_defaults(self):
        s = load_tool_settings(parent_dir)
        self.assertEqual(s["result_parameters"], DEFAULT_RESULT_PARAMETERS)
        self.assertFalse(s["write_results_after_calculation"])

    def test_shared_parameter_file_lists_default_names(self):
        import io
        path = os.path.join(parent_dir, "config", "Lichtberechnung_SharedParameters.txt")
        with io.open(path, "r", encoding="utf-16") as f:
            text = f.read()
        for name in DEFAULT_RESULT_PARAMETERS.values():
            self.assertIn(u"\t{}\t".format(name), text)

    def test_text_format(self):
        self.assertEqual(format_text_value(KIND_LUX, 523.4), u"523")
        self.assertEqual(format_text_value(KIND_NUMBER, 0.615), u"0,61")
        self.assertEqual(format_text_value(KIND_TEXT, None), u"")


class TestSetParameter(unittest.TestCase):

    def setUp(self):
        self.DB = _make_db()

    def test_illuminance_converted_to_internal_units(self):
        p = _Param(_StorageType.Double, spec="illuminance")
        self.assertTrue(set_parameter_value(p, KIND_LUX, 500.0, self.DB))
        self.assertAlmostEqual(p.value, 46.45152)

    def test_plain_number_kept_in_lux(self):
        p = _Param(_StorageType.Double)
        set_parameter_value(p, KIND_LUX, 500.0, self.DB)
        self.assertAlmostEqual(p.value, 500.0)

    def test_text_and_integer(self):
        p = _Param(_StorageType.String)
        set_parameter_value(p, KIND_NUMBER, 0.6, self.DB)
        self.assertEqual(p.value, u"0,60")
        p = _Param(_StorageType.Integer)
        set_parameter_value(p, KIND_LUX, 499.6, self.DB)
        self.assertEqual(p.value, 500)

    def test_wrong_type_or_read_only(self):
        self.assertFalse(set_parameter_value(_Param(_StorageType.Double), KIND_TEXT, u"Erfüllt", self.DB))
        self.assertFalse(set_parameter_value(_Param(_StorageType.String, read_only=True), KIND_TEXT, u"x", self.DB))
        self.assertFalse(set_parameter_value(_Param(_StorageType.ElementId), KIND_NUMBER, 1.0, self.DB))

    def test_none_clears_text_keeps_number(self):
        p = _Param(_StorageType.String)
        p.value = u"alt"
        self.assertTrue(set_parameter_value(p, KIND_NUMBER, None, self.DB))
        self.assertEqual(p.value, u"")
        p = _Param(_StorageType.Double)
        p.value = 12.0
        self.assertTrue(set_parameter_value(p, KIND_NUMBER, None, self.DB))
        self.assertEqual(p.value, 12.0)


class TestWriteRoomResults(unittest.TestCase):

    def setUp(self):
        self.DB = _make_db()
        _Transaction.log = []

    def test_writes_and_reports(self):
        em = _Param(_StorageType.Double, spec="illuminance")
        status = _Param(_StorageType.String)
        ro = _Param(_StorageType.String, read_only=True)
        a = _Element(1, {u"LB_Em": em, u"LB_Status": status, u"LB_Hinweise": ro})
        b = _Element(2, {u"LB_Em": _Param(_StorageType.Double)})  # ausgeliehen
        gone = _Element(3, {})
        gone.IsValidObject = False
        assignments = [(u"LB_Em", KIND_LUX, 500.0), (u"LB_Status", KIND_TEXT, u"Erfüllt"),
                       (u"LB_Hinweise", KIND_TEXT, u""), (u"LB_UGR", KIND_NUMBER, 18.0)]
        report = write_room_results(_Doc(owned=[2]), [(a, u"1.01 Büro", assignments),
                                                      (b, u"1.02 Büro", assignments),
                                                      (gone, u"1.03 Lager", assignments)], self.DB)
        self.assertEqual(_Transaction.log, ["start", "commit"])
        self.assertAlmostEqual(em.value, 46.45152)
        self.assertEqual(status.value, u"Erfüllt")
        self.assertEqual(report.rooms_written, 1)
        self.assertEqual(report.values_written, 2)
        self.assertEqual(report.missing_parameters, {u"LB_UGR": 1})
        self.assertEqual(report.read_only_parameters, {u"LB_Hinweise": 1})
        self.assertEqual(report.owned_by_others, [u"1.02 Büro"])
        self.assertEqual(len(report.errors), 1)
        self.assertFalse(report.ok)
        text = u"\n".join(report.message_lines())
        self.assertIn(u"LB_UGR", text)
        self.assertIn(u"1.02 Büro", text)
        self.assertIn(u"Lichtberechnung_SharedParameters.txt", text)

    def test_rollback_on_unexpected_error(self):
        class _Broken(_Element):
            def LookupParameter(self, name):
                raise RuntimeError("API")
        doc = _Doc()
        with self.assertRaises(RuntimeError):
            write_room_results(doc, [(_Broken(1, {}), u"x", [(u"LB_Em", KIND_LUX, 1.0)])], self.DB)
        self.assertEqual(_Transaction.log, ["start", "rollback"])


class TestActionQueue(unittest.TestCase):

    def test_runs_immediately_without_revit(self):
        q = RevitActionQueue()
        self.assertFalse(q.is_deferred)
        got = []
        q.run(lambda uiapp: 42, lambda res, err: got.append((res, err)))
        self.assertEqual(got, [(42, None)])

    def test_error_passed_to_callback(self):
        q = RevitActionQueue()
        got = []

        def _fail(uiapp):
            raise ValueError("kaputt")
        q.run(_fail, lambda res, err: got.append((res, err)))
        self.assertIsNone(got[0][0])
        self.assertIsInstance(got[0][1], ValueError)


if __name__ == "__main__":
    unittest.main()
