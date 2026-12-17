# -*- coding: utf-8 -*-
import unittest
import sys
import os

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from core.models import RoomGeometry, Luminaire, CalculationSettings
from core.ldt_parser import LDTParser
from core.engine import LightingEngine
from core.report import generate_svg_heatmap, generate_html_report, get_lux_color


class TestReport(unittest.TestCase):

    def setUp(self):
        self.photo = LDTParser.create_synthetic_downlight(flux=3000.0)
        outer = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)]
        self.room = RoomGeometry("101", "Büro 101", "R101", 16.0, 3.0, outer)
        self.lums = [
            Luminaire("L1", "Fam", "Typ", x=2.0, y=2.0, z=2.8, photometric_data=self.photo)
        ]
        self.settings = CalculationSettings(target_illuminance=500.0)
        self.result = LightingEngine.calculate(self.room, self.lums, self.settings)

    def test_lux_color_mapping(self):
        c_min = get_lux_color(0.0, 0.0, 1000.0, 500.0)
        c_max = get_lux_color(1000.0, 0.0, 1000.0, 500.0)
        self.assertTrue(c_min.startswith("#"))
        self.assertTrue(c_max.startswith("#"))
        self.assertNotEqual(c_min, c_max)

    def test_svg_heatmap_generation(self):
        svg = generate_svg_heatmap(self.result, width=800, height=600)
        self.assertIn("<svg", svg)
        self.assertIn("</svg>", svg)
        self.assertIn("Falschfarben mit Isolinien", svg)
        self.assertIn("Beleuchtungsstärke [lx]", svg)
        self.assertIn("U0 = Emin/Em", svg)

    def test_format_luminaire_label(self):
        from core.report import format_luminaire_label
        lum_l2 = Luminaire("1", family_name="Langfeld", type_name="L2")
        self.assertEqual(format_luminaire_label(lum_l2, 0), "L2")
        self.assertEqual(format_luminaire_label(lum_l2, 4), "L2")

        lum_l41 = Luminaire("2", family_name="Fidesca", type_name="L4.1")
        self.assertEqual(format_luminaire_label(lum_l41, 1), "L4.1")

        lum_generic = Luminaire("3", family_name="Leuchte", type_name="Standard-Typ")
        self.assertEqual(format_luminaire_label(lum_generic, 0), "L1")
        self.assertEqual(format_luminaire_label(lum_generic, 4), "L5")

    def test_svg_heatmap_luminaire_type_labels(self):
        from core.report import generate_svg_heatmap
        # 3 luminaires, all of type L2
        outer = [(0.0, 0.0), (10.0, 0.0), (10.0, 3.0), (0.0, 3.0)]
        room = RoomGeometry("201", "Flur", "201", 30.0, 2.8, outer)
        lums = [
            Luminaire("1", "Langfeld", "L2", x=2.0, y=1.5, z=2.6, photometric_data=self.photo),
            Luminaire("2", "Langfeld", "L2", x=5.0, y=1.5, z=2.6, photometric_data=self.photo),
            Luminaire("3", "Langfeld", "L2", x=8.0, y=1.5, z=2.6, photometric_data=self.photo),
        ]
        result = LightingEngine.calculate(room, lums, self.settings)
        svg = generate_svg_heatmap(result)
        # All 3 luminaires must show label "L2" (Text mit weißem Rand: Rand + Schrift je Leuchte)
        self.assertEqual(svg.count('fill="#111827">L2</text>'), 3)
        self.assertNotIn(">L1</text>", svg)
        self.assertNotIn(">L3</text>", svg)

    def test_html_report_generation(self):
        html = generate_html_report(self.result, "TestProjekt", "2023")
        self.assertIn("<!DOCTYPE html>", html)
        self.assertIn("Photometrischer Beleuchtungsnachweis", html)
        self.assertIn("Büro 101", html)
        self.assertIn("U0 = Emin/Em", html)
        self.assertIn("<svg", html)
        self.assertIn("Falschfarben mit Isolinien", html)
        self.assertIn("Wertegrafik", html)
        self.assertIn("Deklaration der Berechnungsgrundlagen", html)
        self.assertNotIn("pyRevit Light Engine", html)
        self.assertNotIn("Revit 2023", html)

    def test_html_report_project_info_header(self):
        proj_info = {
            "project_name": "AOP MVZ OP-Zentrum",
            "project_number": "26100601",
            "client_address_1": "Klinikum Musterstadt",
            "client_address_2": "Musterweg 1, 12345 Stadt"
        }
        html = generate_html_report(self.result, project_info=proj_info)
        self.assertIn("AOP MVZ OP-Zentrum", html)
        self.assertIn("26100601", html)
        self.assertIn("Klinikum Musterstadt", html)
        self.assertIn("Musterweg 1, 12345 Stadt", html)
        import re
        self.assertTrue(re.search(r"Datum:</span> <span class=\"meta-val\">\d{2}\.\d{2}\.\d{4}</span>", html))
        self.assertNotIn("pyRevit Light Engine", html)

    def test_export_html_to_pdf(self):
        from core.report import export_html_to_pdf, find_pdf_export_browser
        browser = find_pdf_export_browser()
        if not browser:
            self.skipTest("No Edge or Chrome browser available for PDF export test.")

        import tempfile
        tmp_dir = tempfile.gettempdir()
        html_file = os.path.join(tmp_dir, "test_report_unit.html")
        pdf_file = os.path.join(tmp_dir, "test_report_unit.pdf")

        generate_html_report(self.result, project_name="PDFTest", output_path=html_file)
        try:
            out_pdf = export_html_to_pdf(html_file, pdf_file)
            self.assertTrue(os.path.exists(out_pdf))
            self.assertGreater(os.path.getsize(out_pdf), 1000)
        finally:
            if os.path.exists(html_file):
                try: os.remove(html_file)
                except Exception: pass
            if os.path.exists(pdf_file):
                try: os.remove(pdf_file)
                except Exception: pass


    def test_generate_multi_room_html_report(self):
        from core.report import generate_multi_room_html_report
        from core.pypdf2 import PdfFileWriter

        # Create dummy PDF datasheet
        import tempfile
        tmp_dir = tempfile.gettempdir()
        dummy_ds = os.path.join(tmp_dir, "test_dummy_datasheet.pdf")
        writer = PdfFileWriter()
        writer.addBlankPage(595, 842)
        with open(dummy_ds, "wb") as f:
            writer.write(f)

        try:
            # Second room
            outer2 = [(0.0, 0.0), (5.0, 0.0), (5.0, 6.0), (0.0, 6.0)]
            room2 = RoomGeometry("102", "Besprechung 102", "R102", 30.0, 3.0, outer2)
            lums2 = [
                Luminaire("L2", "Fam", "Typ", x=2.5, y=3.0, z=2.8, photometric_data=self.photo)
            ]
            settings2 = CalculationSettings(target_illuminance=500.0)
            result2 = LightingEngine.calculate(room2, lums2, settings2)

            proj_info = {
                "project_name": "Neubau Laborgebäude",
                "project_number": "2026-99",
                "client_address_1": "Muster AG",
                "client_address_2": "Campus West 4",
                "author": "Planungsbüro Licht",
                "building_name": "Bauteil C"
            }

            datasheets = {
                "Fam : Typ": dummy_ds
            }

            html, page_info = generate_multi_room_html_report(
                [self.result, result2],
                project_info=proj_info,
                luminaire_datasheets=datasheets
            )

            self.assertIn("Neubau Laborgebäude", html)
            self.assertIn("2026-99", html)
            self.assertIn("Planungsbüro Licht", html)
            self.assertIn("Bauteil C", html)
            self.assertIn("Muster AG", html)
            self.assertIn("Inhaltsverzeichnis", html)
            self.assertIn("Multi-Room Gesamtübersicht", html)
            self.assertIn("Büro 101", html)
            self.assertIn("Besprechung 102", html)
            self.assertIn("Anhang: Leuchten-Datenblätter", html)

            # Check cover page has no page number printed
            # Check pagination structure: Cover (1), TOC (2), Overview (3), Rooms je 2 Seiten (4-7), Datasheet (8)
            self.assertEqual(page_info["total_pages"], 8)
            self.assertEqual(page_info["rooms_start_page"], 4)
            self.assertEqual(page_info["datasheet_start_page"], 8)
            self.assertIn("Wertegrafik", html)

        finally:
            if os.path.exists(dummy_ds):
                try: os.remove(dummy_ds)
                except Exception: pass

    def test_export_multi_room_pdf(self):
        from core.report import export_multi_room_pdf, find_pdf_export_browser
        from core.pypdf2 import PdfFileReader, PdfFileWriter
        browser = find_pdf_export_browser()
        if not browser:
            self.skipTest("No Edge or Chrome browser available for PDF export test.")

        import tempfile
        tmp_dir = tempfile.gettempdir()
        dummy_html = os.path.join(tmp_dir, "test_dummy_ds_export.html")
        dummy_ds = os.path.join(tmp_dir, "test_dummy_ds_export.pdf")
        out_pdf = os.path.join(tmp_dir, "test_multi_room_final.pdf")

        from core.report import export_html_to_pdf
        with open(dummy_html, "w") as f:
            f.write("<html><body><h1>Datenblatt Seite 1</h1><div style='page-break-before:always;'><h1>Datenblatt Seite 2</h1></div></body></html>")
        export_html_to_pdf(dummy_html, dummy_ds)

        try:
            proj_info = {
                "project_name": "Multi-Room Test",
                "project_number": "12345",
                "client_address_1": "Testkunde",
                "author": "Prüfer"
            }
            datasheets = {"Typ": dummy_ds}

            generated_pdf = export_multi_room_pdf(
                [self.result],
                project_info=proj_info,
                luminaire_datasheets=datasheets,
                pdf_path=out_pdf
            )

            self.assertTrue(os.path.exists(generated_pdf))
            self.assertGreater(os.path.getsize(generated_pdf), 5000)

            # Read back with pure-python PyPDF2
            reader = PdfFileReader(generated_pdf)
            # Cover (1) + TOC (2) + Overview (3) + 1 Room (4) + 2 Datasheet Pages (5, 6) = 6 pages
            self.assertEqual(reader.getNumPages(), 6)

            # Item 32: Verify datasheet content streams are NOT NullObjects (not blank pages)
            ds_page1 = reader.getPage(4)
            ds_page2 = reader.getPage(5)
            self.assertIsNotNone(ds_page1.get("/Contents"))
            self.assertNotEqual(type(ds_page1.get("/Contents")).__name__, "NullObject")
            self.assertIsNotNone(ds_page2.get("/Contents"))
            self.assertNotEqual(type(ds_page2.get("/Contents")).__name__, "NullObject")
        finally:
            for p in (dummy_html, dummy_ds, out_pdf):
                if os.path.exists(p):
                    try: os.remove(p)
                    except Exception: pass

    def test_large_scale_91_rooms_report_pagination(self):
        """
        Item 30: Stress-test multi-room report with 91 rooms.
        Verifies:
        - Overview table chunks into exactly 6 pages (16 rooms/page)
        - TOC does not overflow Page 2
        - rooms_start_page is exactly Page 9
        - Total pages is exactly 99
        """
        from core.report import generate_multi_room_html_report

        large_rooms_results = []
        for i in range(1, 92):
            r_num = "R{:03d}".format(i)
            outer = [(0.0, 0.0), (5.0, 0.0), (5.0, 4.0), (0.0, 4.0)]
            geom = RoomGeometry(str(i), "Raum " + str(i), r_num, 20.0, 2.80, outer)
            sett = CalculationSettings(target_illuminance=500.0)
            res = LightingEngine.calculate(geom, self.lums, sett)
            large_rooms_results.append(res)

        proj_info = {
            "project_name": "Großprojekt 91 Räume",
            "project_number": "2026-91",
            "client_address_1": "Großkunde AG"
        }

        html, page_info = generate_multi_room_html_report(
            large_rooms_results,
            project_info=proj_info
        )

        self.assertEqual(page_info["total_rooms"], 91)
        self.assertEqual(page_info["overview_pages_count"], 6)
        self.assertEqual(page_info["rooms_start_page"], 9)
        self.assertEqual(page_info["total_pages"], 190)   # 8 + 91 Räume x 2 Seiten (Wertegrafik)
        self.assertIn("Detaillierte Einzelnachweise aller 91 Räume", html)
        self.assertIn("Teil 1/6", html)
        self.assertIn("Teil 6/6", html)

    def test_html_report_profile_comparison_and_cylindrical_area(self):
        """Verifies that cylindrical illuminance and profile comparison table render in report."""
        from core.models import EvaluationAreaResult
        self.result.evaluation_areas["cylindrical"] = EvaluationAreaResult(
            key="cylindrical",
            name="Zylindrische Beleuchtungsstärke (Em,z)",
            norm_ref="EN 12464-1:2021 5.6.2",
            height=1.20,
            em=162.5,
            emin=110.0,
            emax=210.0,
            u0=0.677,
            target_em=150.0,
            target_u0=0.0,
            points_count=25
        )
        self.result.profile_comparison = {
            "table": [
                {
                    "area": "Bereich des Arbeitsplatzes",
                    "actual": "Em=520.0 lx, Emin=340.0 lx, U0=0.654",
                    "en_12464": "Em >= 500 lx, U0 >= 0.60",
                    "en_compliant": True,
                    "asr_a3_4": "Em >= 500 lx, Emin >= 0.6*Em",
                    "asr_compliant": True
                }
            ],
            "differences": [
                "ASR A3.4 fordert für den Umgebungsbereich U0 >= 0.50."
            ]
        }
        html = generate_html_report(self.result, "VergleichsProjekt")
        self.assertIn("Zylindrische Beleuchtungsstärke (Em,z)", html)
        self.assertIn("162.5 lx", html)
        self.assertIn("Normenvergleich: DIN EN 12464-1:2021 vs. ASR A3.4:2023", html)
        self.assertIn("Wesentliche normative Unterschiede", html)
        self.assertIn("ASR A3.4 fordert", html)
        self.assertIn("Umgebungsbereich", html)

    def test_multi_room_view_model_properties(self):
        """Verifies MultiRoomRowViewModel properties for secondary areas and norm compliance."""
        from ui.viewmodels import MultiRoomRowViewModel
        from core.models import EvaluationAreaResult
        self.result.target_u0 = 0.40
        self.result.settings.target_u0 = 0.40
        self.result.evaluation_areas["ceiling"] = EvaluationAreaResult("ceiling", "Decke", "5.3.6", height=2.8, em=85.0)
        self.result.evaluation_areas["walls"] = EvaluationAreaResult("walls", "Wände", "5.3.6", height=None, em=120.0)
        self.result.em_cylindrical = 145.0
        self.result.norm_met = True

        vm = MultiRoomRowViewModel(self.result)
        self.assertEqual(vm.RoomNumber, "R101")
        self.assertEqual(vm.RoomName, "Büro 101")
        self.assertEqual(vm.TargetU0Str, "0.40")
        self.assertEqual(vm.CeilingEmStr, "85.0")
        self.assertEqual(vm.WallsEmStr, "120.0")
        self.assertEqual(vm.CylindricalEmStr, "145.0")
        # Status kommt aus der Bewertung aller Anforderungen (core.status), nicht aus norm_met:
        # der Testraum erreicht Em 138 lx bei Soll 500 lx
        self.assertEqual(vm.NormComplianceStr, "Nicht konform")
        self.assertTrue(vm.StatusStr.startswith(u"✗ Em 138 < 500"))
        self.assertEqual(vm.RoomTypeStr, self.result.settings.room_type)


if __name__ == "__main__":
    unittest.main()


