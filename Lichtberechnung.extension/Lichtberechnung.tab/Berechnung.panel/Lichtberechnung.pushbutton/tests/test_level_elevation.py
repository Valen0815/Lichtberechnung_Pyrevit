# -*- coding: utf-8 -*-
"""
tests/test_level_elevation.py
Regressionstests Höhenbezug (PLAN.md 1.1 / 1.5):
- Ein Raum liefert auf jeder Geschosshöhe (Ebene +-0,00, OG, NN-Höhe) identische
  Ergebnisse: Direkt-/Indirektanteil, U0, UGR, Wand-/Decken-/Zylinderwerte.
- Ergebnis-Punkte und -Leuchten stehen in Weltkoordinaten.
- Die Berechnung verändert die übergebenen Raum- und Leuchtenobjekte nicht.
"""

import os
import sys
import unittest

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from core.models import RoomGeometry, Luminaire
from core.engine import LightingEngine
from tests.reference_rooms import (
    get_room_a, get_room_a_luminaires_suspended,
    get_room_b, get_room_b_luminaires, get_standard_settings
)

ELEVATIONS = [7.20, -3.50, 112.35]


def _shift(room, lums, elev):
    """Gleicher Raum und gleiche Leuchten, um elev nach oben verschoben."""
    shifted_room = RoomGeometry(
        room.id, room.name, room.number, room.area, room.height,
        room.outer_boundary, room.inner_boundaries, level_elevation=elev
    )
    shifted_lums = []
    for lum in lums:
        c = Luminaire(lum.id, lum.family_name, lum.type_name, lum.x, lum.y, lum.z + elev,
                      rotation=lum.rotation, luminous_flux=lum.luminous_flux,
                      photometric_data=lum.photometric_data, mounting=lum.mounting,
                      suspension_distance=lum.suspension_distance)
        shifted_lums.append(c)
    return shifted_room, shifted_lums


def _key_values(res):
    ugr = res.ugr or {}
    return {
        "em": res.em,
        "em_direct": res.em_direct,
        "em_indirect": res.em_indirect,
        "emin": res.emin,
        "u0": res.u0,
        "ugr_max": ugr.get("max") or 0.0,
        "em_ceiling": res.em_ceiling,
        "em_walls": res.em_walls,
        "em_cylindrical": res.em_cylindrical or 0.0,
        "points": float(len(res.points)),
    }


class TestLevelElevationInvariance(unittest.TestCase):

    def _assert_invariant(self, room, lums, settings):
        base = LightingEngine.calculate(room, lums, settings)
        base_vals = _key_values(base)
        self.assertGreater(base_vals["em_indirect"], 1.0, "Referenz ohne Indirektanteil")

        for elev in ELEVATIONS:
            s_room, s_lums = _shift(room, lums, elev)
            res = LightingEngine.calculate(s_room, s_lums, settings)
            vals = _key_values(res)
            for key, ref in base_vals.items():
                self.assertAlmostEqual(
                    vals[key], ref, delta=max(1e-6, abs(ref) * 1e-6),
                    msg=u"{} weicht auf Ebene {:+.2f} ab: {} statt {}".format(key, elev, vals[key], ref)
                )

    def test_room_a_suspended_en(self):
        self._assert_invariant(get_room_a(), get_room_a_luminaires_suspended(),
                               get_standard_settings())

    def test_room_b_l_shape_en(self):
        self._assert_invariant(get_room_b(), get_room_b_luminaires(),
                               get_standard_settings())

    def test_room_b_l_shape_asr(self):
        self._assert_invariant(
            get_room_b(), get_room_b_luminaires(),
            get_standard_settings(normative_profile="ASR_A3.4", norm_table_row="4.2")
        )


class TestWorldCoordinatesAndNoSideEffects(unittest.TestCase):

    def setUp(self):
        self.elev = 7.20
        self.room, self.lums = _shift(get_room_a(), get_room_a_luminaires_suspended(), self.elev)
        self.settings = get_standard_settings()

    def test_result_points_in_world_coordinates(self):
        res = LightingEngine.calculate(self.room, self.lums, self.settings)
        for pt in res.points:
            self.assertAlmostEqual(pt.z, self.elev + self.settings.calc_height, places=9)
        self.assertAlmostEqual(res.level_elevation, self.elev, places=9)
        self.assertIs(res.room_geometry, self.room)

    def test_result_luminaires_in_world_coordinates(self):
        res = LightingEngine.calculate(self.room, self.lums, self.settings)
        by_id = dict((l.id, l) for l in self.lums)
        for lum in res.luminaires:
            self.assertAlmostEqual(lum.z, by_id[lum.id].z, places=9)
            rel = res.get_relative_luminaire_coords(lum)
            self.assertAlmostEqual(rel[2], 2.70, places=6)

    def test_inputs_not_modified(self):
        # Abgehängte Leuchten an der Decke (z = Decke) und eine Leuchte ohne LDT
        lums = get_room_a_luminaires_suspended(z=2.80, suspension_distance=0.40)
        room, lums = _shift(get_room_a(), lums, self.elev)
        no_ldt = Luminaire("L5", "Unbekannt", "Typ", 3.5, 2.5, self.elev + 2.80, luminous_flux=2000.0)
        lums.append(no_ldt)
        before = [(l.x, l.y, l.z, l.photometric_data) for l in lums]

        res = LightingEngine.calculate(room, lums, self.settings)

        after = [(l.x, l.y, l.z, l.photometric_data) for l in lums]
        self.assertEqual(before, after)
        self.assertIsNone(no_ldt.photometric_data)
        self.assertAlmostEqual(room.level_elevation, self.elev, places=9)
        self.assertTrue(res.has_synthetic_fallback)

        # Abhängung wird in der Berechnung berücksichtigt (2,80 - 0,40 = 2,40 m)
        suspended = [l for l in res.luminaires if l.mounting == "suspended"]
        for lum in suspended:
            self.assertAlmostEqual(lum.z - self.elev, 2.40, places=6)

    def test_repeated_calculation_is_stable(self):
        lums = get_room_a_luminaires_suspended(z=2.80, suspension_distance=0.40)
        room, lums = _shift(get_room_a(), lums, self.elev)
        r1 = LightingEngine.calculate(room, lums, self.settings)
        r2 = LightingEngine.calculate(room, lums, self.settings)
        self.assertAlmostEqual(r1.em, r2.em, places=9)
        self.assertAlmostEqual(r1.u0, r2.u0, places=9)


if __name__ == "__main__":
    unittest.main()
