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

Änderung 2026-12 (vom Nutzer freigegeben): Teilquellen-Zerlegung bis zum 5-fachen Leuchtenmaß
(core/direct.py, SUBSOURCE_TRIGGER = 5.0). Damit hält jede Teilquelle das Kriterium
Abstand >= 5 x Quellenmaß ein; vorher galt die Punktquellen-Näherung schon ab dem 1-fachen Maß.
Direkt- und Gesamtwerte auf der Nutzebene sinken um etwa 1-2,5 %, Decken- und Wandwerte
ändern sich leicht, die Punkt-Hashes in Fall 1-4 ändern sich. Gleiche Werte in
test_evaluator_asr.py und test_radiosity.py angepasst.

Änderung 2026-12 (vom Nutzer freigegeben): ASR A3.4 "Raumbezogene Beleuchtung (gesamter Raum)"
wird mit der Randzone der Nutzebene bewertet statt bis an die Wand (w = 0). Betrifft nur die
Fläche surrounding_room in Fall 4 (und test_evaluator_asr.py).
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
        self.assertAlmostEqual(res.em, 195.64, delta=0.1, msg="Em Nutzebene Raum A bündig")
        self.assertAlmostEqual(res.em_direct, 162.70, delta=0.1, msg="Em,dir Nutzebene Raum A bündig")
        self.assertAlmostEqual(res.em_indirect, 32.95, delta=0.1, msg="Em,ind Nutzebene Raum A bündig")
        self.assertAlmostEqual(res.emin, 152.75, delta=0.1, msg="Emin Nutzebene Raum A bündig")
        self.assertAlmostEqual(res.emax, 220.63, delta=0.2, msg="Emax Nutzebene Raum A bündig")
        self.assertAlmostEqual(res.u0, 0.781, delta=0.003, msg="U0 Nutzebene Raum A bündig")

        # Decke & Wände
        self.assertIn("ceiling", res.evaluation_areas)
        ceil_res = res.evaluation_areas["ceiling"]
        self.assertEqual(ceil_res.points_count, 54, "Raum A Deckenpunkte")
        self.assertAlmostEqual(ceil_res.em, 38.13, delta=0.1, msg="Em Decke Raum A bündig")
        self.assertAlmostEqual(ceil_res.u0, 0.953, delta=0.005, msg="U0 Decke Raum A bündig")

        self.assertIn("walls", res.evaluation_areas)
        wall_res = res.evaluation_areas["walls"]
        self.assertEqual(wall_res.points_count, 396, "Raum A Wandpunkte")
        self.assertAlmostEqual(wall_res.em, 96.91, delta=0.2, msg="Em Wände Raum A bündig (Gesamt)")

        # Zylindrische Beleuchtungsstärke
        self.assertAlmostEqual(res.em_cylindrical, 80.47, delta=0.1, msg="Em,z Raum A")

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
        self.assertAlmostEqual(p_inds[0], 30.97, delta=0.1, msg="P1 Indirektwert bündig")
        self.assertAlmostEqual(p_inds[1], 34.50, delta=0.1, msg="P2 Indirektwert bündig")
        self.assertAlmostEqual(p_inds[2], 31.77, delta=0.1, msg="P3 Indirektwert bündig")
        self.assertAlmostEqual(p_inds[3], 32.81, delta=0.1, msg="P4 Indirektwert bündig")
        self.assertAlmostEqual(p_inds[4], 34.50, delta=0.1, msg="P5 Indirektwert bündig")

        # Erweiterter Golden Master (Phase 2k Punkt 5): Hash, Ev-Richtungen, Split-Flux
        hash_pts = compute_point_field_hash(res.points)
        self.assertEqual(hash_pts, "1a319eb06193a19f0ad75a7f83caa31c9a19e3b1fa603793dbf8673df21a3f76")

        # Legacy Split-Flux Gegenrechnung
        settings_sf = CalculationSettings(
            calc_height=0.75, grid_spacing=0.50, wall_zone_offset=0.50,
            maintenance_factor=0.80, indirect_method="legacy_split_flux", n_rounding="nearest",
            normative_profile="EN12464-1:2021", norm_table_row="34.2"
        )
        res_sf = LightingEngine.calculate(room_a, lums_flush, settings_sf)
        self.assertAlmostEqual(res_sf.em, 201.94, delta=0.1, msg="Raum A bündig Split-Flux Em")
        self.assertAlmostEqual(res_sf.em_indirect, 39.25, delta=0.1, msg="Raum A bündig Split-Flux Eind")
        self.assertEqual(compute_point_field_hash(res_sf.points), "746ce629ab615a39b46425fdab191e7e2feed5e9d1e25775cd1c7131c3b98c96")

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
        self.assertAlmostEqual(res.em, 208.31, delta=0.1, msg="Em Nutzebene Raum A abgependelt")
        self.assertAlmostEqual(res.em_direct, 168.51, delta=0.1, msg="Em,dir Nutzebene Raum A abgependelt")
        self.assertAlmostEqual(res.em_indirect, 39.80, delta=0.1, msg="Em,ind Nutzebene Raum A abgependelt")
        self.assertAlmostEqual(res.emin, 150.67, delta=0.1, msg="Emin Nutzebene Raum A abgependelt")
        self.assertAlmostEqual(res.emax, 241.73, delta=0.2, msg="Emax Nutzebene Raum A abgependelt")
        self.assertAlmostEqual(res.u0, 0.723, delta=0.003, msg="U0 Nutzebene Raum A abgependelt")

        # Decke & Wände
        ceil_res = res.evaluation_areas["ceiling"]
        self.assertEqual(ceil_res.points_count, 54)
        self.assertAlmostEqual(ceil_res.em, 59.44, delta=0.1, msg="Em Decke Raum A abgependelt")
        self.assertAlmostEqual(ceil_res.u0, 0.694, delta=0.005, msg="U0 Decke Raum A abgependelt")

        wall_res = res.evaluation_areas["walls"]
        self.assertEqual(wall_res.points_count, 396)
        self.assertAlmostEqual(wall_res.em, 100.86, delta=0.2, msg="Em Wände Raum A abgependelt (Gesamt)")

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
        self.assertAlmostEqual(p_inds[0], 38.29, delta=0.1, msg="P1 Indirektwert abgependelt")
        self.assertAlmostEqual(p_inds[1], 40.20, delta=0.1, msg="P2 Indirektwert abgependelt")
        self.assertAlmostEqual(p_inds[2], 38.13, delta=0.1, msg="P3 Indirektwert abgependelt")
        self.assertAlmostEqual(p_inds[3], 39.10, delta=0.1, msg="P4 Indirektwert abgependelt")
        self.assertAlmostEqual(p_inds[4], 40.20, delta=0.1, msg="P5 Indirektwert abgependelt")

        # Erweiterter Golden Master: Hash, Ev-Richtungen, Split-Flux
        hash_pts = compute_point_field_hash(res.points)
        self.assertEqual(hash_pts, "438c8192a91d83ff08aa39eb75f72079408154abadd6fa06d0ccb19af4e78141")

        # Legacy Split-Flux Gegenrechnung
        settings_sf = CalculationSettings(
            calc_height=0.75, grid_spacing=0.50, wall_zone_offset=0.50,
            maintenance_factor=0.80, indirect_method="legacy_split_flux", n_rounding="nearest",
            normative_profile="EN12464-1:2021", norm_table_row="34.2"
        )
        res_sf = LightingEngine.calculate(room_a, lums_susp, settings_sf)
        self.assertAlmostEqual(res_sf.em, 207.76, delta=0.1, msg="Raum A abgependelt Split-Flux Em")
        self.assertAlmostEqual(res_sf.em_indirect, 39.25, delta=0.1, msg="Raum A abgependelt Split-Flux Eind")
        self.assertEqual(compute_point_field_hash(res_sf.points), "6386fb4ba3572fda1f18a9dceecc7ebdfcdd02d5cdc763179cc2b4fa866d6ad3")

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
        self.assertAlmostEqual(res.em, 332.45, delta=0.1, msg="Em Nutzebene Raum B EN")
        self.assertAlmostEqual(res.em_direct, 277.50, delta=0.1, msg="Em,dir Nutzebene Raum B EN")
        self.assertAlmostEqual(res.em_indirect, 54.95, delta=0.1, msg="Em,ind Nutzebene Raum B EN")
        self.assertAlmostEqual(res.emin, 207.38, delta=0.1, msg="Emin Nutzebene Raum B EN")
        self.assertAlmostEqual(res.emax, 463.89, delta=0.2, msg="Emax Nutzebene Raum B EN")
        self.assertAlmostEqual(res.u0, 0.624, delta=0.003, msg="U0 Nutzebene Raum B EN")

        # Decke & Wände
        ceil_res = res.evaluation_areas["ceiling"]
        self.assertEqual(ceil_res.points_count, 38)
        self.assertAlmostEqual(ceil_res.em, 63.23, delta=0.1, msg="Em Decke Raum B EN")

        wall_res = res.evaluation_areas["walls"]
        self.assertEqual(wall_res.points_count, 396)
        self.assertAlmostEqual(wall_res.em, 160.46, delta=0.2, msg="Em Wände Raum B EN")

        # Zylindrische Beleuchtungsstärke
        self.assertAlmostEqual(res.em_cylindrical, 138.36, delta=0.1, msg="Em,z Raum B EN")

        # Erweiterter Golden Master: Hash, Split-Flux
        hash_pts = compute_point_field_hash(res.points)
        self.assertEqual(hash_pts, "9238892eed6ce1f7d2b491bc0c84f720dc7db444b31dd4fbc26eb26184a70a4d")

        settings_sf = CalculationSettings(
            calc_height=0.75, grid_spacing=0.50, wall_zone_offset=0.50,
            maintenance_factor=0.80, indirect_method="legacy_split_flux", n_rounding="nearest",
            normative_profile="EN12464-1:2021", norm_table_row="34.2"
        )
        res_sf = LightingEngine.calculate(room_b, lums_b, settings_sf)
        self.assertAlmostEqual(res_sf.em, 331.11, delta=0.1, msg="Raum B EN Split-Flux Em")
        self.assertAlmostEqual(res_sf.em_indirect, 53.62, delta=0.1, msg="Raum B EN Split-Flux Eind")
        self.assertEqual(compute_point_field_hash(res_sf.points), "c8f0b48eb03e5a54160c848acd7a9363c1e535a0abb9206c4f065cbdead6d995")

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
        self.assertAlmostEqual(task_area.em, 332.45, delta=0.1)
        self.assertAlmostEqual(task_area.u0, 0.624, delta=0.003)

        # Raumbezogene Beleuchtung: Grundfläche abzgl. Randzone der Nutzebene (w = 0.50 m, 2026-12 freigegeben)
        self.assertIn("surrounding_room", res.evaluation_areas)
        sr_area = res.evaluation_areas["surrounding_room"]
        self.assertEqual(sr_area.points_count, 38, "Raum B Grundfläche abzgl. Randzone muss genau 38 Punkte haben")
        self.assertAlmostEqual(sr_area.em, 332.45, delta=0.1, msg="Em Grundfläche Raum B ASR")
        self.assertAlmostEqual(sr_area.emin, 207.38, delta=0.1, msg="Emin Grundfläche Raum B ASR")
        self.assertAlmostEqual(sr_area.emax, 463.89, delta=0.1, msg="Emax Grundfläche Raum B ASR")
        self.assertAlmostEqual(sr_area.u0, 0.624, delta=0.003, msg="U0 Grundfläche Raum B ASR")

        # Ev Ergebnisse
        self.assertIsNotNone(res.ev_results)
        self.assertAlmostEqual(res.ev_results["ev_mean"], 138.36, delta=0.1, msg="Ev 4-Richtungen Mittelwert Raum B ASR")

        # Erweiterter Golden Master: Hash, Richtungs-Ev, Statusprüfungen
        hash_pts = compute_point_field_hash(res.points)
        self.assertEqual(hash_pts, "9238892eed6ce1f7d2b491bc0c84f720dc7db444b31dd4fbc26eb26184a70a4d")

        dirs = res.ev_results["directions"]
        self.assertAlmostEqual(dirs["0_deg"]["em"], 143.38, delta=0.1)
        self.assertAlmostEqual(dirs["90_deg"]["em"], 141.06, delta=0.1)
        self.assertAlmostEqual(dirs["180_deg"]["em"], 135.83, delta=0.1)
        self.assertAlmostEqual(dirs["270_deg"]["em"], 133.17, delta=0.1)

        # Normative Statusliste
        self.assertFalse(task_area.is_compliant)  # 337 lx < 500 lx
        self.assertTrue(sr_area.is_compliant)     # 332 lx >= 300 lx, U0 0,62 >= 0,50
        self.assertFalse(res.ev_results["is_compliant"]) # 140 lx < 175 lx


if __name__ == "__main__":
    unittest.main()
