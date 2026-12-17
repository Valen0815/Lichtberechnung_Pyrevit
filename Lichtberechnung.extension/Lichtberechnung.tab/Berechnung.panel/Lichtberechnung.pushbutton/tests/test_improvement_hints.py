# -*- coding: utf-8 -*-
"""Verbesserungsvorschläge je nicht erfüllter Anforderung (core/status.improvement_hints)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from core.status import improvement_hints


class _Res(object):
    def __init__(self, checks, wall_zone=0.10):
        self.stored_checks = checks
        self.grid_info = {"wall_zone_offset": wall_zone}


def _c(key, met, actual=0.0, target=0.0, text=u""):
    return {"key": key, "label": key, "met": met, "actual": actual, "target": target, "text": text}


class TestImprovementHints(unittest.TestCase):
    def test_all_met_gives_no_hints(self):
        self.assertEqual(improvement_hints(_Res([_c("em", True, 600, 500)])), [])

    def test_ugr_hint_names_value(self):
        hints = improvement_hints(_Res([_c("ugr", False, 19.3, 19.0, u"UGR 19,3 > 19,0")]))
        self.assertEqual(len(hints), 1)
        self.assertIn(u"UGR 19,3 > 19,0", hints[0])
        self.assertIn(u"Neuzustand", hints[0])

    def test_em_hint_gives_shortfall(self):
        hints = improvement_hints(_Res([_c("em", False, 400.0, 500.0)]))
        self.assertIn(u"20 %", hints[0])

    def test_uniformity_hints_deduplicated_and_name_wall_zone(self):
        hints = improvement_hints(_Res([_c("u0", False, 0.5, 0.6),
                                        _c("surrounding_room_u0", False, 0.36, 0.5)], wall_zone=0.10))
        self.assertEqual(len(hints), 1)
        self.assertIn(u"0,10 m", hints[0])

    def test_walls_and_ceiling(self):
        hints = improvement_hints(_Res([_c("walls", False, 100, 150), _c("ceiling_u0", False, 0.05, 0.1)]))
        self.assertEqual(len(hints), 2)
        self.assertIn(u"Wände", hints[0])
        self.assertIn(u"Decke", hints[1])


if __name__ == "__main__":
    unittest.main()
