# -*- coding: utf-8 -*-
"""
tests/test_golden_master.py
Automatisierter Golden-Master-Regressionstest für pyRevit Lichtberechnung.
Fixiert alle Referenzergebnisse aus dem Code-Inventurbericht (Phase R0 / Phase 2j).

Geprüfte Referenzfälle:
1. Raum A – bündig (z = 2.80 m, mounting='flush_ceiling', Aufwärtslicht verworfen)
2. Raum A – abgependelt (z = 2.70 m, mounting='suspended', Aufwärtslicht auf Decke)
3. Raum B – EN 12464-1:2021 Profil (6 Leuchten LB1-LB6, Randband 0.50 m, nearest)
4. Raum B – ASR A3.4:2023 Profil (Arbeitsbereich 38 Pkt, gesamte Grundfläche w=0.0 m 54 Pkt)

Dieser Test dient als unveränderliche Referenz für alle anstehenden Aufräumarbeiten.
Er darf NICHT gelockert oder verändert werden.

Änderung 2026-12 (vom Nutzer freigegeben): Teilquellen-Zerlegung im Nahfeld
(core/direct.py, SUBSOURCE_TRIGGER = 1.0). Deckennahe Leuchten werden nicht mehr als
Punktquelle gerechnet; dadurch sinken Decken- und Indirektwerte in Fall 2 und die
Punkt-Hashes in Fall 2-4 ändern sich. Direktwerte auf der Nutzebene bleiben gleich.

Änderung 2026-12 (vom Nutzer freigegeben, nach Abgleich mit DIALux evo): adaptives Nahfeld beim
Indirektanteil (core/radiosity.py, USE_ADAPTIVE_NEAR_FIELD = True). Wand- und Deckenstücke nahe am
Rechenpunkt werden fein integriert statt über 4 Stützpunkte; Indirekt-, Decken- und Wandwerte sowie
die Punkt-Hashes in Fall 1-4 ändern sich um etwa 1-2 %. Direktwerte bleiben gleich.
"""

import unittest
import os
import sys
import json

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

import hashlib
from core.models import RoomGeometry, Luminaire, CalculationSettings, GridProfile, CalculationPoint
from core.ldt_parser import LDTParser
from core.engine import LightingEngine
from core.geometry import generate_ceiling_points, generate_wall_points, generate_calculation_grid
from core.radiosity import compute_radiosity_indirect_on_points


def compute_point_field_hash(points):
    """Computes SHA-256 hash of calculation points (coords + E-values rounded to 1e-9)."""
    lines = []
    for pt in points:
        x = round(float(pt.x), 9)
        y = round(float(pt.y), 9)
        z = round(float(pt.z), 9)
        e = round(float(pt.illuminance), 9)
        lines.append(f"{x:.9f},{y:.9f},{z:.9f},{e:.9f}")
    payload = "\n".join(lines).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class TestGoldenMasterRegression(unittest.TestCase):
    """Automatisierter Golden-Master-Regressionstest."""

    @classmethod
    def setUpClass(cls):
        # Lade LDTs
        cls.ldt_oleveon_path = os.path.join(parent_dir, "Demo", "OLEVEONF_12_B_22-68_16_ML-840_STAGE_1__TOC_7663140.ldt")
        cls.ldt_regent_path = os.path.join(parent_dir, "Demo", "2005.2575.ldt")
        assert os.path.exists(cls.ldt_oleveon_path), f"LDT nicht gefunden: {cls.ldt_oleveon_path}"
        assert os.path.exists(cls.ldt_regent_path), f"LDT nicht gefunden: {cls.ldt_regent_path}"
        cls.photo_oleveon = LDTParser.parse_file(cls.ldt_oleveon_path)
        cls.photo_regent = LDTParser.parse_file(cls.ldt_regent_path)

        # Lade Golden-Master-JSON falls vorhanden zur Konsistenzprüfung
        cls.json_master_path = os.path.join(cur_dir, "golden_master_results.json")
        cls.golden_json = None
        if os.path.exists(cls.json_master_path):
            with open(cls.json_master_path, "r", encoding="utf-8") as f:
                cls.golden_json = json.load(f)

    def test_case_1_room_a_flush_ceiling(self):
        """
        Fall 1: Raum A – bündig (z = 2.80 m, mounting='flush_ceiling').
        - Nutzebene (0.75 m, w = 0.50 m): 54 Pkt, Em = 198.15 lx, Em,dir = 164.98 lx, Em,ind = 33.17 lx, U0 = 0.787
        - Decke (2.80 m, w = 0.50 m): 54 Pkt, Em = 38.96 lx, U0 = 0.959
        - Wände (H = 2.80 m, w = 0.50 m): 396 Pkt, Em = 79.43 lx
        - Unverteilter Lichtstrom: 526.18 lm (bei fm = 0.80)
        - Deckenabstandswarnung aktiv
        """
        poly_a = [(0.0, 0.0), (7.0, 0.0), (7.0, 5.0), (0.0, 5.0)]
        room_a = RoomGeometry("Room_A", "Raum A", area=35.0, height=2.80, outer_boundary=poly_a)

        lums_flush = [
            Luminaire("L1", "OleveonF", "1200", 1.75, 1.25, 2.80, mounting="flush_ceiling"),
            Luminaire("L2", "OleveonF", "1200", 5.25, 1.25, 2.80, mounting="flush_ceiling"),
            Luminaire("L3", "OleveonF", "1200", 1.75, 3.75, 2.80, mounting="flush_ceiling"),
            Luminaire("L4", "OleveonF", "1200", 5.25, 3.75, 2.80, mounting="flush_ceiling"),
        ]
        for l in lums_flush:
            l.set_photometry(self.photo_oleveon)

        settings = CalculationSettings(
            calc_height=0.75, grid_spacing=0.50, wall_zone_offset=0.50,
            maintenance_factor=0.80, indirect_method="radiosity", n_rounding="nearest",
            normative_profile="EN12464-1:2021", norm_table_row="34.2"
        )
        res = LightingEngine.calculate(room_a, lums_flush, settings)

        # Nutzebene
        self.assertEqual(res.points_count, 54, "Raum A nearest muss genau 54 Nutzebenenpunkte haben")
        self.assertAlmostEqual(res.em, 197.45, delta=0.1, msg="Em Nutzebene Raum A bündig")
        self.assertAlmostEqual(res.em_direct, 164.98, delta=0.1, msg="Em,dir Nutzebene Raum A bündig")
        self.assertAlmostEqual(res.em_indirect, 32.48, delta=0.1, msg="Em,ind Nutzebene Raum A bündig")
        self.assertAlmostEqual(res.emin, 155.38, delta=0.1, msg="Emin Nutzebene Raum A bündig")
        self.assertAlmostEqual(res.emax, 224.82, delta=0.2, msg="Emax Nutzebene Raum A bündig")
        self.assertAlmostEqual(res.u0, 0.787, delta=0.003, msg="U0 Nutzebene Raum A bündig")

        # Decke & Wände
        self.assertIn("ceiling", res.evaluation_areas)
        ceil_res = res.evaluation_areas["ceiling"]
        self.assertEqual(ceil_res.points_count, 54, "Raum A Deckenpunkte")
        self.assertAlmostEqual(ceil_res.em, 38.01, delta=0.1, msg="Em Decke Raum A bündig")
        self.assertAlmostEqual(ceil_res.u0, 0.953, delta=0.005, msg="U0 Decke Raum A bündig")

        self.assertIn("walls", res.evaluation_areas)
        wall_res = res.evaluation_areas["walls"]
        self.assertEqual(wall_res.points_count, 396, "Raum A Wandpunkte")
        self.assertAlmostEqual(wall_res.em, 96.58, delta=0.2, msg="Em Wände Raum A bündig (Gesamt)")

        # Zylindrische Beleuchtungsstärke
        self.assertAlmostEqual(res.em_cylindrical, 81.17, delta=0.1, msg="Em,z Raum A")

        # Unverteilter Aufwärtslichtstrom
        self.assertAlmostEqual(res.unassigned_upward_flux, 526.18, delta=0.5, msg="Unverteilter Aufwärtslichtstrom 4x OleveonF mit fm=0.80")
        self.assertEqual(len(res.unassigned_flux_details), 4)

        # Deckenabstandswarnung
        ceiling_warns = [w for w in res.warnings if u"weniger als 0.01 m unter der Decke" in w]
        self.assertEqual(len(ceiling_warns), 4, "Deckenabstandswarnung je bündige Leuchte")

        # Indirektwerte an den 5 Referenzpunkten P1..P5
        ref_points = [
            CalculationPoint(3.5, 2.5, 0.75),        # P1 (Mitte)
            CalculationPoint(0.8333, 0.8333, 0.75),  # P2 (Ecke)
            CalculationPoint(0.8333, 2.5, 0.75),     # P3 (Rand X)
            CalculationPoint(3.5, 0.8333, 0.75),     # P4 (Rand Y)
            CalculationPoint(6.1667, 4.1667, 0.75)   # P5 (Diagonale)
        ]
        p_inds = compute_radiosity_indirect_on_points(ref_points, res.radiosity_patches, poly_a)
        self.assertAlmostEqual(p_inds[0], 30.51, delta=0.1, msg="P1 Indirektwert bündig")
        self.assertAlmostEqual(p_inds[1], 34.18, delta=0.1, msg="P2 Indirektwert bündig")
        self.assertAlmostEqual(p_inds[2], 31.37, delta=0.1, msg="P3 Indirektwert bündig")
        self.assertAlmostEqual(p_inds[3], 32.47, delta=0.1, msg="P4 Indirektwert bündig")
        self.assertAlmostEqual(p_inds[4], 34.18, delta=0.1, msg="P5 Indirektwert bündig")

        # Erweiterter Golden Master (Phase 2k Punkt 5): Hash, Ev-Richtungen, Split-Flux
        hash_pts = compute_point_field_hash(res.points)
        self.assertEqual(hash_pts, "569eda55ac0ae29f73b6d063f060f82a639bb66ff660672dffd08a1d4fec0cb8")

        # Legacy Split-Flux Gegenrechnung
        settings_sf = CalculationSettings(
            calc_height=0.75, grid_spacing=0.50, wall_zone_offset=0.50,
            maintenance_factor=0.80, indirect_method="legacy_split_flux", n_rounding="nearest",
            normative_profile="EN12464-1:2021", norm_table_row="34.2"
        )
        res_sf = LightingEngine.calculate(room_a, lums_flush, settings_sf)
        self.assertAlmostEqual(res_sf.em, 204.22, delta=0.1, msg="Raum A bündig Split-Flux Em")
        self.assertAlmostEqual(res_sf.em_indirect, 39.25, delta=0.1, msg="Raum A bündig Split-Flux Eind")
        self.assertEqual(compute_point_field_hash(res_sf.points), "248938e6dedb67c6f1890f0ac9386030cde6d0ff913bf020ed83b069d290e450")

    def test_case_2_room_a_suspended(self):
        """
        Fall 2: Raum A – abgependelt (z = 2.70 m, mounting='suspended', 0.10 m unter Decke).
        - Nutzebene (0.75 m, w = 0.50 m): 54 Pkt, Em = 210.95 lx, Em,dir = 171.08 lx, Em,ind = 39.87 lx, U0 = 0.729
        - Decke (2.80 m, w = 0.50 m): 54 Pkt, Em = 59.80 lx, U0 = 0.687
        - Wände (H = 2.80 m, w = 0.50 m): 396 Pkt, Em = 100.81 lx
        - Unverteilter Lichtstrom: 0.00 lm (Aufwärtslicht trifft Decke direkt)
        - Keine Deckenabstandswarnung
        """
        poly_a = [(0.0, 0.0), (7.0, 0.0), (7.0, 5.0), (0.0, 5.0)]
        room_a = RoomGeometry("Room_A", "Raum A", area=35.0, height=2.80, outer_boundary=poly_a)

        lums_susp = [
            Luminaire("L1", "OleveonF", "1200", 1.75, 1.25, 2.70, mounting="suspended", suspension_distance=0.10),
            Luminaire("L2", "OleveonF", "1200", 5.25, 1.25, 2.70, mounting="suspended", suspension_distance=0.10),
            Luminaire("L3", "OleveonF", "1200", 1.75, 3.75, 2.70, mounting="suspended", suspension_distance=0.10),
            Luminaire("L4", "OleveonF", "1200", 5.25, 3.75, 2.70, mounting="suspended", suspension_distance=0.10),
        ]
        for l in lums_susp:
            l.set_photometry(self.photo_oleveon)

        settings = CalculationSettings(
            calc_height=0.75, grid_spacing=0.50, wall_zone_offset=0.50,
            maintenance_factor=0.80, indirect_method="radiosity", n_rounding="nearest",
            normative_profile="EN12464-1:2021", norm_table_row="34.2"
        )
        res = LightingEngine.calculate(room_a, lums_susp, settings)

        # Nutzebene
        self.assertEqual(res.points_count, 54)
        self.assertAlmostEqual(res.em, 210.17, delta=0.1, msg="Em Nutzebene Raum A abgependelt")
        self.assertAlmostEqual(res.em_direct, 171.08, delta=0.1, msg="Em,dir Nutzebene Raum A abgependelt")
        self.assertAlmostEqual(res.em_indirect, 39.09, delta=0.1, msg="Em,ind Nutzebene Raum A abgependelt")
        self.assertAlmostEqual(res.emin, 153.21, delta=0.1, msg="Emin Nutzebene Raum A abgependelt")
        self.assertAlmostEqual(res.emax, 247.22, delta=0.2, msg="Emax Nutzebene Raum A abgependelt")
        self.assertAlmostEqual(res.u0, 0.729, delta=0.003, msg="U0 Nutzebene Raum A abgependelt")

        # Decke & Wände
        ceil_res = res.evaluation_areas["ceiling"]
        self.assertEqual(ceil_res.points_count, 54)
        self.assertAlmostEqual(ceil_res.em, 58.84, delta=0.1, msg="Em Decke Raum A abgependelt")
        self.assertAlmostEqual(ceil_res.u0, 0.676, delta=0.005, msg="U0 Decke Raum A abgependelt")

        wall_res = res.evaluation_areas["walls"]
        self.assertEqual(wall_res.points_count, 396)
        self.assertAlmostEqual(wall_res.em, 99.90, delta=0.2, msg="Em Wände Raum A abgependelt (Gesamt)")

        # Unverteilter Aufwärtslichtstrom muss 0 sein
        self.assertAlmostEqual(res.unassigned_upward_flux, 0.0, delta=0.01)

        # Keine Deckenabstandswarnung
        ceiling_warns = [w for w in res.warnings if u"weniger als 0.01 m unter der Decke" in w]
        self.assertEqual(len(ceiling_warns), 0)

        # Indirektwerte P1..P5
        ref_points = [
            CalculationPoint(3.5, 2.5, 0.75),
            CalculationPoint(0.8333, 0.8333, 0.75),
            CalculationPoint(0.8333, 2.5, 0.75),
            CalculationPoint(3.5, 0.8333, 0.75),
            CalculationPoint(6.1667, 4.1667, 0.75)
        ]
        p_inds = compute_radiosity_indirect_on_points(ref_points, res.radiosity_patches, poly_a)
        self.assertAlmostEqual(p_inds[0], 37.55, delta=0.1, msg="P1 Indirektwert abgependelt")
        self.assertAlmostEqual(p_inds[1], 39.64, delta=0.1, msg="P2 Indirektwert abgependelt")
        self.assertAlmostEqual(p_inds[2], 37.50, delta=0.1, msg="P3 Indirektwert abgependelt")
        self.assertAlmostEqual(p_inds[3], 38.53, delta=0.1, msg="P4 Indirektwert abgependelt")
        self.assertAlmostEqual(p_inds[4], 39.64, delta=0.1, msg="P5 Indirektwert abgependelt")

        # Erweiterter Golden Master: Hash, Ev-Richtungen, Split-Flux
        hash_pts = compute_point_field_hash(res.points)
        self.assertEqual(hash_pts, "71ca1c526532a5934b82d6a9de4285d410600c553fc861c1b21b227c9b1dc761")

        # Legacy Split-Flux Gegenrechnung
        settings_sf = CalculationSettings(
            calc_height=0.75, grid_spacing=0.50, wall_zone_offset=0.50,
            maintenance_factor=0.80, indirect_method="legacy_split_flux", n_rounding="nearest",
            normative_profile="EN12464-1:2021", norm_table_row="34.2"
        )
        res_sf = LightingEngine.calculate(room_a, lums_susp, settings_sf)
        self.assertAlmostEqual(res_sf.em, 210.33, delta=0.1, msg="Raum A abgependelt Split-Flux Em")
        self.assertAlmostEqual(res_sf.em_indirect, 39.25, delta=0.1, msg="Raum A abgependelt Split-Flux Eind")
        self.assertEqual(compute_point_field_hash(res_sf.points), "8e5a8735016427375dc43725e8048d7da22cf8f055c7fe302377c7c9cc094821")

    def test_case_3_room_b_en_profile(self):
        """
        Fall 3: Raum B – EN 12464-1:2021 Profil (L-Form 8x6 m, 6 Leuchten LB1-LB6).
        - Nutzebene (0.75 m, w = 0.50 m, nearest): 38 Pkt
        - Em = 337.13 lx, Em,dir = 281.28 lx, Em,ind = 55.85 lx, Emin = 213.52 lx, Emax = 439.46 lx, U0 = 0.633
        - Decke (3.00 m, w = 0.50 m): 38 Pkt, Em = 63.75 lx
        - Wände (H = 3.00 m, w = 0.50 m): 396 Pkt, Em = 160.58 lx
        - Em,z = 140.35 lx (Kopfhöhe 1.20 m)
        """
        poly_b = [(0.0, 0.0), (8.0, 0.0), (8.0, 3.0), (5.0, 3.0), (5.0, 6.0), (0.0, 6.0)]
        room_b = RoomGeometry("Room_B", "Raum B", area=39.0, height=3.00, outer_boundary=poly_b)

        lums_b = [
            Luminaire("LB1", "LED", "Linear", 2.0, 1.5, 2.90, rotation=0.0, tilt=0.0),
            Luminaire("LB2", "LED", "Linear", 4.0, 1.5, 2.90, rotation=0.0, tilt=0.0),
            Luminaire("LB3", "LED", "Linear", 6.5, 1.5, 2.90, rotation=0.0, tilt=0.0),
            Luminaire("LB4", "LED", "Linear", 1.5, 4.5, 2.90, rotation=90.0, tilt=0.0),
            Luminaire("LB5", "LED", "Linear", 3.5, 4.5, 2.90, rotation=90.0, tilt=0.0),
            Luminaire("LB6", "LED", "Linear", 2.5, 3.0, 2.90, rotation=45.0, tilt=10.0),
        ]
        for l in lums_b:
            l.set_photometry(self.photo_regent)

        settings = CalculationSettings(
            calc_height=0.75, grid_spacing=0.50, wall_zone_offset=0.50,
            maintenance_factor=0.80, indirect_method="radiosity", n_rounding="nearest",
            normative_profile="EN12464-1:2021", norm_table_row="34.2"
        )
        res = LightingEngine.calculate(room_b, lums_b, settings)

        # Nutzebene
        self.assertEqual(res.points_count, 38, "Raum B nearest Nutzebenenpunkte mit w=0.50 m")
        self.assertAlmostEqual(res.em, 335.70, delta=0.1, msg="Em Nutzebene Raum B EN")
        self.assertAlmostEqual(res.em_direct, 281.28, delta=0.1, msg="Em,dir Nutzebene Raum B EN")
        self.assertAlmostEqual(res.em_indirect, 54.42, delta=0.1, msg="Em,ind Nutzebene Raum B EN")
        self.assertAlmostEqual(res.emin, 210.79, delta=0.1, msg="Emin Nutzebene Raum B EN")
        self.assertAlmostEqual(res.emax, 470.43, delta=0.2, msg="Emax Nutzebene Raum B EN")
        self.assertAlmostEqual(res.u0, 0.628, delta=0.003, msg="U0 Nutzebene Raum B EN")

        # Decke & Wände
        ceil_res = res.evaluation_areas["ceiling"]
        self.assertEqual(ceil_res.points_count, 38)
        self.assertAlmostEqual(ceil_res.em, 63.02, delta=0.1, msg="Em Decke Raum B EN")

        wall_res = res.evaluation_areas["walls"]
        self.assertEqual(wall_res.points_count, 396)
        self.assertAlmostEqual(wall_res.em, 159.23, delta=0.2, msg="Em Wände Raum B EN")

        # Zylindrische Beleuchtungsstärke
        self.assertAlmostEqual(res.em_cylindrical, 139.31, delta=0.1, msg="Em,z Raum B EN")

        # Erweiterter Golden Master: Hash, Split-Flux
        hash_pts = compute_point_field_hash(res.points)
        self.assertEqual(hash_pts, "20c2fff9d7c5cf2382456535628d3e71a0c030fa29ae57823661fc9686627012")

        settings_sf = CalculationSettings(
            calc_height=0.75, grid_spacing=0.50, wall_zone_offset=0.50,
            maintenance_factor=0.80, indirect_method="legacy_split_flux", n_rounding="nearest",
            normative_profile="EN12464-1:2021", norm_table_row="34.2"
        )
        res_sf = LightingEngine.calculate(room_b, lums_b, settings_sf)
        self.assertAlmostEqual(res_sf.em, 334.90, delta=0.1, msg="Raum B EN Split-Flux Em")
        self.assertAlmostEqual(res_sf.em_indirect, 53.62, delta=0.1, msg="Raum B EN Split-Flux Eind")
        self.assertEqual(compute_point_field_hash(res_sf.points), "0a3cbf00f3590cd18a14b7fddc648532de762d44b32cabd455592087f92aa9db")

    def test_case_4_room_b_asr_profile(self):
        """
        Fall 4: Raum B – ASR A3.4:2023 Profil.
        - Arbeitsplatzbereich (w = 0.50 m): 38 Pkt, Em = 337.13 lx, U0 = 0.633
        - Raumbezogene Beleuchtung nach 6.2 Abs. 4 (w = 0.00 m):
          54 Pkt, Em = 280.57 lx, Emin = 98.92 lx, Emax = 462.41 lx, U0 = 0.353
        - Vertikale Beleuchtungsstärke Ev (Kopfhöhe 1.20 m, 4 Richtungen): 140.35 lx
        """
        poly_b = [(0.0, 0.0), (8.0, 0.0), (8.0, 3.0), (5.0, 3.0), (5.0, 6.0), (0.0, 6.0)]
        room_b = RoomGeometry("Room_B", "Raum B", area=39.0, height=3.00, outer_boundary=poly_b)

        lums_b = [
            Luminaire("LB1", "LED", "Linear", 2.0, 1.5, 2.90, rotation=0.0, tilt=0.0),
            Luminaire("LB2", "LED", "Linear", 4.0, 1.5, 2.90, rotation=0.0, tilt=0.0),
            Luminaire("LB3", "LED", "Linear", 6.5, 1.5, 2.90, rotation=0.0, tilt=0.0),
            Luminaire("LB4", "LED", "Linear", 1.5, 4.5, 2.90, rotation=90.0, tilt=0.0),
            Luminaire("LB5", "LED", "Linear", 3.5, 4.5, 2.90, rotation=90.0, tilt=0.0),
            Luminaire("LB6", "LED", "Linear", 2.5, 3.0, 2.90, rotation=45.0, tilt=10.0),
        ]
        for l in lums_b:
            l.set_photometry(self.photo_regent)

        settings = CalculationSettings(
            calc_height=0.75, grid_spacing=0.50, wall_zone_offset=0.50,
            maintenance_factor=0.80, indirect_method="radiosity", n_rounding="nearest",
            normative_profile="ASR_A3.4", norm_table_row="4.2", work_posture="sitting"
        )
        res = LightingEngine.calculate(room_b, lums_b, settings)

        # Arbeitsbereich
        task_area = res.evaluation_areas["task"]
        self.assertEqual(task_area.points_count, 38)
        self.assertAlmostEqual(task_area.em, 335.70, delta=0.1)
        self.assertAlmostEqual(task_area.u0, 0.628, delta=0.003)

        # Raumbezogene Beleuchtung gesamte Grundfläche (w = 0.0 m)
        self.assertIn("surrounding_room", res.evaluation_areas)
        sr_area = res.evaluation_areas["surrounding_room"]
        self.assertEqual(sr_area.points_count, 54, "Raum B gesamte Grundfläche w=0.0 m muss genau 54 Punkte haben")
        self.assertAlmostEqual(sr_area.em, 279.45, delta=0.1, msg="Em gesamte Grundfläche Raum B ASR")
        self.assertAlmostEqual(sr_area.emin, 98.56, delta=0.1, msg="Emin gesamte Grundfläche Raum B ASR")
        self.assertAlmostEqual(sr_area.emax, 462.41, delta=0.1, msg="Emax gesamte Grundfläche Raum B ASR")
        self.assertAlmostEqual(sr_area.u0, 0.353, delta=0.003, msg="U0 gesamte Grundfläche Raum B ASR")

        # Ev Ergebnisse
        self.assertIsNotNone(res.ev_results)
        self.assertAlmostEqual(res.ev_results["ev_mean"], 139.31, delta=0.1, msg="Ev 4-Richtungen Mittelwert Raum B ASR")

        # Erweiterter Golden Master: Hash, Richtungs-Ev, Statusprüfungen
        hash_pts = compute_point_field_hash(res.points)
        self.assertEqual(hash_pts, "20c2fff9d7c5cf2382456535628d3e71a0c030fa29ae57823661fc9686627012")

        dirs = res.ev_results["directions"]
        self.assertAlmostEqual(dirs["0_deg"]["em"], 143.97, delta=0.1)
        self.assertAlmostEqual(dirs["90_deg"]["em"], 142.71, delta=0.1)
        self.assertAlmostEqual(dirs["180_deg"]["em"], 136.36, delta=0.1)
        self.assertAlmostEqual(dirs["270_deg"]["em"], 134.21, delta=0.1)

        # Normative Statusliste
        self.assertFalse(task_area.is_compliant)  # 337 lx < 500 lx
        self.assertFalse(sr_area.is_compliant)    # 280 lx < 300 lx
        self.assertFalse(res.ev_results["is_compliant"]) # 140 lx < 175 lx


if __name__ == "__main__":
    unittest.main()
