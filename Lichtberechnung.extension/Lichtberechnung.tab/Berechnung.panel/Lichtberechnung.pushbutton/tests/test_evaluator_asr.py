# -*- coding: utf-8 -*-
"""
tests/test_evaluator_asr.py
Thematic test suite for ASR A3.4:2023 normative evaluations:
- Multi-area evaluation (task area, surrounding area, surrounding room variant 1 w=0.0m)
- Work postures (sitting, standing, traffic) and reference planes (Eh, Ev)
- Vertical illuminance Ev in 4 orthogonal directions
- Partial area lighting minimum illuminance threshold (Emin >= 300 lx)
- Normative requirements database loading and row checks (4.2, 1.6, 3.5, 3.6)
- Comparison of EN 12464-1 and ASR A3.4 profiles
- Upward flux accounting (flush vs suspended mounting)
"""

import os
import sys
import unittest

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from core.models import (
    RoomGeometry, Luminaire, CalculationSettings, CalculationPoint
)
from core.ldt_parser import LDTParser
from core.engine import LightingEngine, calculate_direct_contribution
from core.config import (
    NORM_REQUIREMENTS_ASR, ASR_REFERENCE_PLANES
)
from tests.reference_rooms import (
    get_room_a, get_room_b, get_room_a_luminaires_flush,
    get_room_a_luminaires_suspended, DEMO_DIR, LDT_OLEVEONF_PATH, LDT_DOWNLIGHT_PATH
)


class TestASRProfileRequirements(unittest.TestCase):
    """Profil ASR_A3.4 (Mai 2023) Prüfregeln und Berechnungen."""

    def test_asr_database_loaded_and_row_4_2(self):
        """Prüft, dass Tabellenzeilen aus Anhang 3 geladen sind und Zeile 4.2 korrekt ist."""
        self.assertGreaterEqual(len(NORM_REQUIREMENTS_ASR), 26)
        row_42 = NORM_REQUIREMENTS_ASR.get("4.2")
        self.assertIsNotNone(row_42)
        self.assertEqual(row_42["target_em"], 500.0)
        self.assertEqual(row_42["min_ra"], 80.0)
        self.assertEqual(row_42["target_ev"], 175.0)

    def test_work_postures_and_reference_planes(self):
        """ASR A3.4 Tab. 1: Bezugsebenen sitzend, stehend, Verkehr."""
        self.assertEqual(ASR_REFERENCE_PLANES["sitting"]["eh"], 0.75)
        self.assertEqual(ASR_REFERENCE_PLANES["sitting"]["ev"], 1.20)
        self.assertEqual(ASR_REFERENCE_PLANES["standing"]["eh"], 0.85)
        self.assertEqual(ASR_REFERENCE_PLANES["standing"]["ev"], 1.60)
        self.assertEqual(ASR_REFERENCE_PLANES["traffic"]["eh"], 0.20)
        self.assertIsNone(ASR_REFERENCE_PLANES["traffic"]["ev"])

    def test_asr_evaluation_rules_and_sub_areas(self):
        """ASR A3.4 Berechnung: Bereichsaufteilung und 4-Richtungs-Ev."""
        room = get_room_a(height=2.80)
        photo = LDTParser.create_synthetic_downlight(flux=3500.0)
        lums = [
            Luminaire("L1", "Downlight", "Typ", 1.75, 1.25, 2.80),
            Luminaire("L2", "Downlight", "Typ", 5.25, 1.25, 2.80),
            Luminaire("L3", "Downlight", "Typ", 1.75, 3.75, 2.80),
            Luminaire("L4", "Downlight", "Typ", 5.25, 3.75, 2.80),
        ]
        for l in lums:
            l.set_photometry(photo)

        settings = CalculationSettings(
            normative_profile="ASR_A3.4",
            norm_table_row="4.2",
            maintenance_factor=0.80,
            work_posture="sitting"
        )
        result = LightingEngine.calculate(room, lums, settings)

        self.assertEqual(result.normative_profile, "ASR_A3.4")
        self.assertEqual(result.work_posture, "sitting")

        areas = result.evaluation_areas
        self.assertIn("task", areas)
        self.assertIn("surrounding", areas)
        self.assertIn("surrounding_room", areas)
        self.assertIn("background", areas)
        self.assertIn("ceiling", areas)
        self.assertIn("walls", areas)

        self.assertEqual(areas["task"].target_u0, 0.60)
        self.assertEqual(areas["surrounding"].target_em, 300.0)
        self.assertEqual(areas["surrounding"].target_u0, 0.50)
        self.assertEqual(areas["surrounding_room"].target_em, 300.0)
        self.assertEqual(areas["surrounding_room"].target_u0, 0.50)
        self.assertTrue(areas["background"].omitted)
        self.assertEqual(areas["background"].points_count, 0)

        self.assertIsNotNone(result.ev_results)
        self.assertIn("ev_mean", result.ev_results)
        self.assertEqual(len(result.ev_results["directions"]), 4)
        self.assertIn("nicht prüfbar", result.main_task_check["status"])

    def test_partial_area_lighting_rule_emin_300(self):
        """ASR A3.4 6.2 Abs. 6: Bei Teilflächenbeleuchtung darf kein Einzelwert 300 lx unterschreiten."""
        room = get_room_a(height=2.80)
        photo = LDTParser.create_synthetic_downlight(flux=1500.0)
        lum = Luminaire("L1", "Downlight", "Typ", 3.5, 2.5, 2.80)
        lum.set_photometry(photo)

        settings = CalculationSettings(
            normative_profile="ASR_A3.4",
            norm_table_row="4.2",
            is_partial_area_lighting=True,
            maintenance_factor=0.80
        )
        result = LightingEngine.calculate(room, [lum], settings)
        self.assertTrue(settings.is_partial_area_lighting)
        if result.evaluation_areas["task"].emin < 300.0:
            self.assertFalse(result.evaluation_areas["task"].is_compliant)
            self.assertTrue(any("6.2 Abs. 6" in w for w in result.warnings))

    def test_compare_profiles_option(self):
        """Option compare_profiles vergleicht EN 12464-1 (34.2) und ASR A3.4 (4.2)."""
        room = get_room_a(height=2.80)
        photo = LDTParser.create_synthetic_downlight(flux=3000.0)
        lum = Luminaire("L1", "Downlight", "Typ", 3.5, 2.5, 2.80)
        lum.set_photometry(photo)

        settings = CalculationSettings(
            normative_profile="EN12464-1:2021",
            compare_profiles=True,
            maintenance_factor=0.80
        )
        result = LightingEngine.calculate(room, [lum], settings)

        self.assertIsNotNone(result.profile_comparison)
        comp = result.profile_comparison
        self.assertIn("profiles", comp)
        self.assertIn("table", comp)
        self.assertIn("differences", comp)
        self.assertEqual(len(comp["table"]), 6)
        self.assertIn("5.6.2 Anforderung", comp["table"][5]["en_12464"])

    def test_maintenance_factor_none_treated_as_initial_value(self):
        """Ohne Wartungsfaktor erfolgt Ausweis als Neuwert Ei."""
        room = RoomGeometry("R_init", name="Neuwert Raum", area=20.0, height=2.80,
                            outer_boundary=[(0.0, 0.0), (5.0, 0.0), (5.0, 4.0), (0.0, 4.0)])
        photo = LDTParser.create_synthetic_downlight(flux=2500.0)
        lum = Luminaire("L1", "Downlight", "Typ", 2.5, 2.0, 2.80)
        lum.set_photometry(photo)

        settings = CalculationSettings(maintenance_factor=None)
        result = LightingEngine.calculate(room, [lum], settings)

        self.assertTrue(result.is_initial_value)
        self.assertIsNone(result.f_m)
        self.assertTrue(any("Neuwert" in w for w in result.warnings))

    def test_direct_flux_conservation_oleveonf_real_ldt(self):
        """Direktlichtstrom und emittierter Lichtstrom stimmen im geschlossenen Raum überein (< 2.0%)."""
        from core.radiosity import discretize_prismatic_room
        if not os.path.exists(LDT_OLEVEONF_PATH):
            self.skipTest("Demo LDT not found: " + LDT_OLEVEONF_PATH)
        photo = LDTParser.parse_file(LDT_OLEVEONF_PATH)

        room = RoomGeometry("R_oleveon", "Oleveon Testraum", outer_boundary=[(0,0), (6,0), (6,4), (0,4)], height=3.0)
        lum = Luminaire("L1", "OleveonF", "1200", x=3.0, y=2.0, z=2.80)
        lum.set_photometry(photo)

        mf = 0.80
        emitted_flux = photo.integrate_luminous_flux() * mf
        patches = discretize_prismatic_room(room, target_patch_size=0.40)
        total_rec_flux = 0.0
        for p in patches:
            e_p = 0.0
            for sp in p.sub_points:
                pt = CalculationPoint(sp[0], sp[1], sp[2], normal=p.normal)
                e_p += calculate_direct_contribution(pt, lum, normal=p.normal, maintenance_factor=mf)
            e_p /= float(len(p.sub_points))
            total_rec_flux += p.area * e_p

        rel_diff = abs(total_rec_flux - emitted_flux) / emitted_flux
        self.assertLess(rel_diff, 0.02)

    def test_room_b_frozen_six_luminaires_recalculation(self):
        """Raum B Referenz mit fest 6 Leuchten LB1 bis LB6."""
        if not os.path.exists(LDT_DOWNLIGHT_PATH):
            self.skipTest("Demo LDT not found: " + LDT_DOWNLIGHT_PATH)
        photo_b = LDTParser.parse_file(LDT_DOWNLIGHT_PATH)

        room_b = get_room_b(height=3.00)
        lums_b = [
            Luminaire("LB1", "LED", "Linear", 2.0, 1.5, 2.90, rotation=0.0, tilt=0.0),
            Luminaire("LB2", "LED", "Linear", 4.0, 1.5, 2.90, rotation=0.0, tilt=0.0),
            Luminaire("LB3", "LED", "Linear", 6.5, 1.5, 2.90, rotation=0.0, tilt=0.0),
            Luminaire("LB4", "LED", "Linear", 1.5, 4.5, 2.90, rotation=90.0, tilt=0.0),
            Luminaire("LB5", "LED", "Linear", 3.5, 4.5, 2.90, rotation=90.0, tilt=0.0),
            Luminaire("LB6", "LED", "Linear", 2.5, 3.0, 2.90, rotation=45.0, tilt=10.0),
        ]
        for l in lums_b:
            l.set_photometric_data(photo_b)

        settings_norm = CalculationSettings(
            calc_height=0.75, grid_spacing=0.50, wall_zone_offset=0.50,
            maintenance_factor=0.80, indirect_method="radiosity",
            n_rounding="nearest"
        )
        engine = LightingEngine()
        res_b = engine.calculate(room_b, lums_b, settings_norm)

        self.assertEqual(res_b.points_count, 38)
        self.assertAlmostEqual(res_b.em, 332.45, delta=0.1)
        self.assertAlmostEqual(res_b.em_direct, 277.50, delta=0.1)
        self.assertAlmostEqual(res_b.em_indirect, 54.95, delta=0.1)
        self.assertAlmostEqual(res_b.u0, 0.628, delta=0.005)
        self.assertAlmostEqual(res_b.evaluation_areas["ceiling"].em, 63.23, delta=0.2)
        self.assertAlmostEqual(res_b.evaluation_areas["walls"].em, 160.46, delta=0.5)


class TestPhase2jFeatures(unittest.TestCase):
    """Phase 2j Tests: Deckenabstand, Aufwärtslicht, ASR-Aktualisierungen und Raumbezogene Beleuchtung."""

    def test_mounting_flush_vs_suspended_and_upward_flux_accounting(self):
        """Raum A: Vergleich Flush (z = 2.80 m) vs Suspended (z = 2.70 m, 10 cm Abstand)."""
        if not os.path.exists(LDT_OLEVEONF_PATH):
            self.skipTest("Demo LDT not found: " + LDT_OLEVEONF_PATH)
        photo_a = LDTParser.parse_file(LDT_OLEVEONF_PATH)
        room_a = get_room_a(height=2.80)

        # Variante 1: Flush mounting (z = 2.80 m)
        lums_v1 = [
            Luminaire("L1", "OleveonF", "1200", 1.75, 1.25, 2.80, mounting="flush_ceiling"),
            Luminaire("L2", "OleveonF", "1200", 5.25, 1.25, 2.80, mounting="flush_ceiling"),
            Luminaire("L3", "OleveonF", "1200", 1.75, 3.75, 2.80, mounting="flush_ceiling"),
            Luminaire("L4", "OleveonF", "1200", 5.25, 3.75, 2.80, mounting="flush_ceiling"),
        ]
        for l in lums_v1:
            l.set_photometry(photo_a)

        settings = CalculationSettings(
            calc_height=0.75, grid_spacing=0.50, wall_zone_offset=0.50,
            maintenance_factor=0.80, indirect_method="radiosity", n_rounding="nearest"
        )
        res_v1 = LightingEngine.calculate(room_a, lums_v1, settings)

        self.assertAlmostEqual(res_v1.unassigned_upward_flux, 526.18, delta=1.0)
        self.assertEqual(len(res_v1.unassigned_flux_details), 4)
        for detail in res_v1.unassigned_flux_details:
            self.assertAlmostEqual(detail["unassigned_flux_with_mf"], 131.54, delta=0.5)
            self.assertAlmostEqual(detail["upward_fraction_pct"], 6.577, delta=0.05)

        ceiling_warns = [w for w in res_v1.warnings if u"weniger als 0.01 m unter der Decke" in w]
        self.assertGreaterEqual(len(ceiling_warns), 1)

        self.assertAlmostEqual(res_v1.em, 195.64, delta=0.2)
        self.assertAlmostEqual(res_v1.em_direct, 162.70, delta=0.2)
        self.assertAlmostEqual(res_v1.em_indirect, 32.95, delta=0.2)
        self.assertAlmostEqual(res_v1.u0, 0.781, delta=0.005)
        self.assertAlmostEqual(res_v1.evaluation_areas["ceiling"].em, 38.01, delta=0.2)

        # Variante 2: Suspended mounting (z = 2.70 m, 0.10 m unter Decke)
        lums_v2 = [
            Luminaire("L1", "OleveonF", "1200", 1.75, 1.25, 2.70, mounting="suspended", suspension_distance=0.10),
            Luminaire("L2", "OleveonF", "1200", 5.25, 1.25, 2.70, mounting="suspended", suspension_distance=0.10),
            Luminaire("L3", "OleveonF", "1200", 1.75, 3.75, 2.70, mounting="suspended", suspension_distance=0.10),
            Luminaire("L4", "OleveonF", "1200", 5.25, 3.75, 2.70, mounting="suspended", suspension_distance=0.10),
        ]
        for l in lums_v2:
            l.set_photometry(photo_a)

        res_v2 = LightingEngine.calculate(room_a, lums_v2, settings)

        self.assertAlmostEqual(res_v2.unassigned_upward_flux, 0.0, delta=0.1)
        ceiling_warns_v2 = [w for w in res_v2.warnings if u"weniger als 0.01 m unter der Decke" in w]
        self.assertEqual(len(ceiling_warns_v2), 0)

        self.assertAlmostEqual(res_v2.em, 208.31, delta=0.2)
        self.assertAlmostEqual(res_v2.em_direct, 168.51, delta=0.2)
        self.assertAlmostEqual(res_v2.em_indirect, 39.80, delta=0.2)
        self.assertAlmostEqual(res_v2.u0, 0.723, delta=0.005)
        self.assertAlmostEqual(res_v2.evaluation_areas["ceiling"].em, 59.44, delta=0.2)

    def test_asr_database_rows_1_6_and_3_5_and_3_6(self):
        """Prüft die Aktualisierungen in requirements_asr_a3_4_2023.json."""
        self.assertIn("1.6", NORM_REQUIREMENTS_ASR)
        row_16 = NORM_REQUIREMENTS_ASR["1.6"]
        self.assertEqual(row_16["target_em"], 400.0)
        self.assertEqual(row_16["min_ra"], 40.0)
        self.assertIn(u"Nachtbetrieb 50 lx", row_16.get("remarks", ""))

        self.assertIn("3.5", NORM_REQUIREMENTS_ASR)
        row_35 = NORM_REQUIREMENTS_ASR["3.5"]
        self.assertEqual(row_35["target_em"], 500.0)
        self.assertEqual(row_35["min_ra"], 90.0)
        self.assertEqual(row_35["target_ev"], 175.0)

        self.assertIn("3.6", NORM_REQUIREMENTS_ASR)
        row_36 = NORM_REQUIREMENTS_ASR["3.6"]
        self.assertEqual(row_36["target_em"], 200.0)
        self.assertEqual(row_36["min_ra"], 60.0)
        self.assertIn(u"Schaltgeräteräume", row_36.get("name", ""))

    def test_asr_surrounding_room_variant_1_whole_room_grid(self):
        """ASR Variante 1 (gesamter Raum) mit Randzone der Nutzebene (w = 0.50 m)."""
        if not os.path.exists(LDT_OLEVEONF_PATH):
            self.skipTest("Demo LDT not found: " + LDT_OLEVEONF_PATH)
        photo_a = LDTParser.parse_file(LDT_OLEVEONF_PATH)
        room_a = get_room_a(height=2.80)
        lums_a = [
            Luminaire("L1", "OleveonF", "1200", 1.75, 1.25, 2.80),
            Luminaire("L2", "OleveonF", "1200", 5.25, 1.25, 2.80),
            Luminaire("L3", "OleveonF", "1200", 1.75, 3.75, 2.80),
            Luminaire("L4", "OleveonF", "1200", 5.25, 3.75, 2.80),
        ]
        for l in lums_a:
            l.set_photometry(photo_a)

        set_asr = CalculationSettings(
            normative_profile="ASR_A3.4", norm_table_row="4.2",
            maintenance_factor=0.80, work_posture="sitting", n_rounding="nearest"
        )
        res_a = LightingEngine.calculate(room_a, lums_a, set_asr)
        sr_a = res_a.evaluation_areas["surrounding_room"]
        self.assertEqual(sr_a.points_count, 54)
        self.assertAlmostEqual(sr_a.em, 195.64, delta=0.2)
        self.assertAlmostEqual(sr_a.emin, 152.75, delta=0.2)
        self.assertAlmostEqual(sr_a.u0, 0.781, delta=0.005)

        # Raum B
        if not os.path.exists(LDT_DOWNLIGHT_PATH):
            self.skipTest("Demo LDT not found: " + LDT_DOWNLIGHT_PATH)
        photo_b = LDTParser.parse_file(LDT_DOWNLIGHT_PATH)
        room_b = get_room_b(height=3.00)
        lums_b = [
            Luminaire("LB1", "LED", "Linear", 2.0, 1.5, 2.90, rotation=0.0, tilt=0.0),
            Luminaire("LB2", "LED", "Linear", 4.0, 1.5, 2.90, rotation=0.0, tilt=0.0),
            Luminaire("LB3", "LED", "Linear", 6.5, 1.5, 2.90, rotation=0.0, tilt=0.0),
            Luminaire("LB4", "LED", "Linear", 1.5, 4.5, 2.90, rotation=90.0, tilt=0.0),
            Luminaire("LB5", "LED", "Linear", 3.5, 4.5, 2.90, rotation=90.0, tilt=0.0),
            Luminaire("LB6", "LED", "Linear", 2.5, 3.0, 2.90, rotation=45.0, tilt=10.0),
        ]
        for l in lums_b:
            l.set_photometry(photo_b)

        res_b = LightingEngine.calculate(room_b, lums_b, set_asr)
        sr_b = res_b.evaluation_areas["surrounding_room"]
        self.assertEqual(sr_b.points_count, 38)
        self.assertAlmostEqual(sr_b.em, 332.45, delta=0.2)
        self.assertAlmostEqual(sr_b.emin, 207.38, delta=0.2)
        self.assertAlmostEqual(sr_b.u0, 0.624, delta=0.005)


if __name__ == "__main__":
    unittest.main()

