# -*- coding: utf-8 -*-
"""
tests/test_evaluator_en.py
Thematic test suite for DIN EN 12464-1:2021 normative evaluations:
- Multi-area evaluation (task area, immediate surrounding area, background area, walls, ceiling)
- Table 3 thresholds for immediate surrounding area illuminance
- Luminaire spacing resonance detection (EN 12464-1 5.4)
- Room surface reflectance range checks (EN 12464-1 5.2.2)
- Cylindrical illuminance (Em,z) and report table integration
"""

import os
import sys
import unittest

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from core.models import (
    RoomGeometry, Luminaire, CalculationSettings, get_surrounding_target_em
)
from core.ldt_parser import LDTParser
from core.engine import LightingEngine
from core.report import generate_html_report


class TestTable3AndEvaluationAreas(unittest.TestCase):
    """EN 12464-1:2021 Abschnitte 5.3.3 bis 5.3.6 (Tabelle 3 & Bewertungsbereiche)."""

    def test_table_3_thresholds(self):
        """Exakte Schwellenwerte aus Tabelle 3 für unmittelbaren Umgebungsbereich."""
        self.assertEqual(get_surrounding_target_em(1000.0), 500.0)
        self.assertEqual(get_surrounding_target_em(750.0), 500.0)
        self.assertEqual(get_surrounding_target_em(600.0), 300.0)
        self.assertEqual(get_surrounding_target_em(500.0), 300.0)
        self.assertEqual(get_surrounding_target_em(400.0), 200.0)
        self.assertEqual(get_surrounding_target_em(300.0), 200.0)
        self.assertEqual(get_surrounding_target_em(250.0), 150.0)
        self.assertEqual(get_surrounding_target_em(200.0), 150.0)
        self.assertEqual(get_surrounding_target_em(100.0), 100.0)
        self.assertEqual(get_surrounding_target_em(50.0), 50.0)

    def test_multi_area_calculation_in_engine(self):
        """Alle 5 Bewertungsbereiche werden erzeugt und getrennt ausgewertet."""
        poly = [(0.0, 0.0), (5.0, 0.0), (5.0, 4.0), (0.0, 4.0)]
        room = RoomGeometry("R_multi", name="Büro 5x4", area=20.0, height=2.80, outer_boundary=poly)
        photo = LDTParser.create_synthetic_downlight(flux=2500.0)
        lums = [
            Luminaire("L1", "LED", "Downlight", 1.5, 1.2, 2.80),
            Luminaire("L2", "LED", "Downlight", 3.5, 1.2, 2.80),
            Luminaire("L3", "LED", "Downlight", 1.5, 2.8, 2.80),
            Luminaire("L4", "LED", "Downlight", 3.5, 2.8, 2.80),
        ]
        for l in lums:
            l.set_photometry(photo)

        settings = CalculationSettings(
            calc_height=0.75, target_illuminance=500.0, target_u0=0.40,
            maintenance_factor=0.80, evaluation_standard="EN 12464-1:2021"
        )
        result = LightingEngine.calculate(room, lums, settings)

        areas = result.evaluation_areas
        self.assertIn("task", areas)
        self.assertIn("surrounding", areas)
        self.assertIn("background", areas)
        self.assertIn("ceiling", areas)
        self.assertIn("walls", areas)

        # Task Area (5.3.3)
        task = areas["task"]
        self.assertEqual(task.target_em, 500.0)
        self.assertEqual(task.target_u0, 0.40)
        self.assertGreater(task.em, 0.0)

        # Surrounding Area (5.3.4, Tab 3: 500 lx Task -> 300 lx Surrounding)
        surr = areas["surrounding"]
        self.assertEqual(surr.target_em, 300.0)
        self.assertEqual(surr.target_u0, 0.40)
        self.assertGreater(surr.points_count, 0)

        # Background Area (5.3.5: 1/3 of Surrounding = 100 lx, U0 >= 0.10)
        bg = areas["background"]
        self.assertEqual(bg.target_em, 100.0)
        self.assertEqual(bg.target_u0, 0.10)
        self.assertEqual(bg.height, 0.0)

        # Ceiling (Tab. 34.2: 100 lx, U0 >= 0.10)
        ceil_res = areas["ceiling"]
        self.assertEqual(ceil_res.target_em, 100.0)
        self.assertEqual(ceil_res.target_u0, 0.10)
        self.assertEqual(ceil_res.height, 2.80)

        # Walls (Tab. 34.2: 150 lx, U0 >= 0.10)
        walls_res = areas["walls"]
        self.assertEqual(walls_res.target_em, 150.0)
        self.assertEqual(walls_res.target_u0, 0.10)
        self.assertIsNone(walls_res.height)


class TestEngineeringChecksAndWarnings(unittest.TestCase):
    """Spacing Resonance & Reflectance Warnings (EN 12464-1:2021 5.2.2 & 5.4)."""

    def test_luminaire_spacing_resonance_warning(self):
        """Warnung wenn Rasterabstand nahezu mit Leuchtenabstand übereinstimmt."""
        poly = [(0.0, 0.0), (4.0, 0.0), (4.0, 3.0), (0.0, 3.0)]
        room = RoomGeometry("R_res", outer_boundary=poly, height=2.80)
        photo = LDTParser.create_synthetic_downlight(flux=1000.0)

        lums = [
            Luminaire("L1", "Fam", "Typ", 1.00, 1.50, 2.80),
            Luminaire("L2", "Fam", "Typ", 1.50, 1.50, 2.80),
        ]
        for l in lums:
            l.set_photometry(photo)

        settings = CalculationSettings(wall_zone_offset=0.0, indirect_method="none")
        result = LightingEngine.calculate(room, lums, settings)

        self.assertGreater(len(result.spacing_warnings), 0)
        self.assertTrue(any("Resonanz" in w for w in result.spacing_warnings))

    def test_reflectance_range_warnings(self):
        """Warnung bei Eingaben außerhalb der empfohlenen Reflexionsgrade nach 5.2.2."""
        poly = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)]
        room = RoomGeometry("R_rho", outer_boundary=poly, height=2.80)
        photo = LDTParser.create_synthetic_downlight(flux=1000.0)
        lum = Luminaire("L1", "Fam", "Typ", 2.0, 2.0, 2.80)
        lum.set_photometry(photo)

        s_ok = CalculationSettings(rho_ceiling=0.80, rho_walls=0.60, rho_floor=0.30, indirect_method="none")
        res_ok = LightingEngine.calculate(room, [lum], s_ok)
        self.assertEqual(len(res_ok.reflectance_warnings), 0)

        s_bad = CalculationSettings(rho_ceiling=0.50, rho_walls=0.90, rho_floor=0.10, indirect_method="none")
        res_bad = LightingEngine.calculate(room, [lum], s_bad)
        self.assertEqual(len(res_bad.reflectance_warnings), 3)


class TestReportIntegration(unittest.TestCase):
    """HTML Report Integration with Normative Areas Table."""

    def test_report_renders_normative_table(self):
        poly = [(0.0, 0.0), (5.0, 0.0), (5.0, 4.0), (0.0, 4.0)]
        room = RoomGeometry("R_rep", name="Testraum", area=20.0, height=2.80, outer_boundary=poly)
        photo = LDTParser.create_synthetic_downlight(flux=2500.0)
        lum = Luminaire("L1", "Fam", "Typ", 2.5, 2.0, 2.80)
        lum.set_photometry(photo)

        settings = CalculationSettings()
        result = LightingEngine.calculate(room, [lum], settings)
        html = generate_html_report(result, room)

        self.assertIn("Normative Bewertungsbereiche (EN 12464-1:2021", html)
        self.assertIn("Aufgaben-/Tätigkeitsbereich", html)
        self.assertIn("Unmittelbarer Umgebungsbereich", html)
        self.assertIn("Hintergrundbereich", html)
        self.assertIn("Decke", html)
        self.assertIn("Wände", html)
        self.assertIn("Wartungsfaktor (EN 12464-1:2021 6.3 Gl. 3)", html)
        self.assertIn("Tabellenzeile 34.2", html)
        self.assertIn("ENTFÄLLT", html)

    def test_norm_table_34_2_defaults_and_targets(self):
        settings = CalculationSettings(norm_table_row="34.2")
        self.assertEqual(settings.norm_table_row, "34.2")
        self.assertEqual(settings.target_u0, 0.60)
        self.assertEqual(settings.target_em_wall, 150.0)
        self.assertEqual(settings.target_em_ceiling, 100.0)
        self.assertEqual(settings.target_em_cylindrical, 150.0)

    def test_background_omitted_when_task_covers_room(self):
        poly = [(0.0, 0.0), (5.0, 0.0), (5.0, 4.0), (0.0, 4.0)]
        room = RoomGeometry("R_bg", name="Testraum", area=20.0, height=2.80, outer_boundary=poly)
        photo = LDTParser.create_synthetic_downlight(flux=2500.0)
        lum = Luminaire("L1", "Fam", "Typ", 2.5, 2.0, 2.80)
        lum.set_photometry(photo)

        settings = CalculationSettings(norm_table_row="34.2", task_area_geometry=None)
        result = LightingEngine.calculate(room, [lum], settings)

        bg_area = result.evaluation_areas["background"]
        self.assertTrue(bg_area.omitted)
        self.assertEqual(bg_area.points_count, 0)
        self.assertTrue(bg_area.is_compliant)
        self.assertIn("Aufgabenfläche belegt gesamten Raum", bg_area.omitted_reason)

    def test_explicit_task_area_geometry(self):
        poly = [(0.0, 0.0), (5.0, 0.0), (5.0, 4.0), (0.0, 4.0)]
        room = RoomGeometry("R_exp", name="Testraum", area=20.0, height=2.80, outer_boundary=poly)
        photo = LDTParser.create_synthetic_downlight(flux=2500.0)
        lum = Luminaire("L1", "Fam", "Typ", 2.5, 2.0, 2.80)
        lum.set_photometry(photo)

        settings = CalculationSettings(
            norm_table_row="34.2",
            task_area_geometry={"x": 1.5, "y": 1.0, "width": 2.0, "height": 2.0}
        )
        result = LightingEngine.calculate(room, [lum], settings)

        task_area = result.evaluation_areas["task"]
        self.assertFalse(task_area.is_proposal)
        self.assertIn("Rechteck 2.00 x 2.00 m", task_area.geometry_desc)
        self.assertGreater(task_area.points_count, 0)


if __name__ == "__main__":
    unittest.main()

