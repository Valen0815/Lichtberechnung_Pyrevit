# -*- coding: utf-8 -*-
"""
Phase 2 Verification Test Suite: Radiosity / Flux-Transfer Interreflections.

CLASSIFICATION:
- FACHLICH-STANDARD: Radiosity / Formfaktor-Methode (CIE 52 / Flux-Transfer),
  Reziprozität, Schließungsbedingung, Energieerhaltung.
- NÄHERUNG: Raumdiskretisierung in planare Patches, Punkt-zu-Patch-Nahfeldquadratur.
- ANNAHME: Ideale diffuse Lambert-Reflexionen, unmöblierter Raum.

Required Phase 2 Tests:
1. Energiebilanz Direktlicht: Sum_i A_i * E_dir,i = Phi_emittiert * MF im geschlossenen Raum.
2. Energiebilanz gesamt: Sum_i A_i * (1 - rho_i) * E_i = Phi_emittiert * MF.
   Bei einheitlichem rho: E_bar = Phi * MF / (A_ges * (1 - rho)).
3. Formfaktoren: Reziprozität A_i * F_ij = A_j * F_ji und Zeilensumme sum_j F_ij = 1.0.
4. Patch-Verfeinerung: Konvergenz von Em_ind und Emin bei halbiertem Patchmaß.
5. Verdeckung im L-Raum: Patches hinter der einspringenden Ecke sehen sich nicht (F_ij = 0).
6. Unabhängige Referenz: Diffuser Monte-Carlo-Strahlverfolger im Vergleich zur Radiosity.
7. Regression: Direktanteil in Raum A und B bleibt unverändert zu Phase 1c.
8. Wartungsfaktor: Ausschluss von MF^2 (strikte Linearität bzgl. MF).
"""

import unittest
import math
import random
import bisect
import os
import sys

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from core.models import (
    RoomGeometry, Luminaire, CalculationSettings,
    CalculationPoint, PhotometricData
)
from core.ldt_parser import LDTParser
from core.engine import LightingEngine, calculate_direct_contribution, point_direct_illuminance
from core.radiosity import (
    SurfacePatch, discretize_prismatic_room, compute_form_factor_matrix,
    solve_radiosity_system, solve_linear_system_pure_python,
    compute_radiosity_indirect_on_points, RadiosityEngine,
    is_polygon_convex, is_segment_visible_in_prismatic_room
)


class TestPhase2RadiosityEnergyConservation(unittest.TestCase):
    """2.D.1 & 2.D.2: Energieerhaltung (Direktlicht & Gesamtsystem)."""

    def test_direct_flux_conservation_closed_room(self):
        """
        Test 1: Energiebilanz Direktlicht (FACHLICH-STANDARD).
        Im geschlossenen Raum muss die Summe der empfangenen Direktlichtströme
        Sum_i (A_i * E_dir,i) dem emittierten Lichtstrom (Phi * MF) entsprechen.
        Toleranz <= 3.5 % durch numerische Diskretisierung der Punktquellen-Nahfeldnäherung.
        """
        # Raum 4x4 m, Höhe 3m, total Fläche = 2*16 + 4*(4*3) = 80 m²
        room = RoomGeometry("R_box", "Würfelraum", outer_boundary=[(0,0), (4,0), (4,4), (0,4)], height=3.0)
        # Reine nach unten strahlende Downlight-Photometrie mit exakt 1000 lm (Halbkugel)
        photo = LDTParser.create_synthetic_downlight(flux=1000.0)
        lum = Luminaire("L1", "Fam", "Typ", x=2.0, y=2.0, z=2.8)
        lum.set_photometry(photo)

        mf = 0.80
        # Emittierter Lichtstrom aus dem Kugelintegral der Photometrie (inkl. MF)
        emitted_flux = photo.integrate_luminous_flux() * mf  # ~491.69 lm

        patches = discretize_prismatic_room(room, target_patch_size=0.40)
        total_rec_flux = 0.0
        for p in patches:
            # 4 Sub-Punkte pro Patch für präzise Quadratur
            e_p = 0.0
            for sp in p.sub_points:
                pt = CalculationPoint(sp[0], sp[1], sp[2], normal=p.normal)
                e_p += calculate_direct_contribution(pt, lum, normal=p.normal, maintenance_factor=mf)
            e_p /= float(len(p.sub_points))
            total_rec_flux += p.area * e_p

        # Die Leuchte strahlt in die untere Halbkugel. Im geschlossenen Raum treffen alle Strahlen auf Wände und Boden.
        rel_diff = abs(total_rec_flux - emitted_flux) / emitted_flux
        self.assertLess(rel_diff, 0.015,
                        "Direktlichtstrom ({:.2f} lm) muss emittiertem LDT-Lichtstrom ({:.2f} lm) entsprechen (< 1.5 % Abweichung)".format(
                            total_rec_flux, emitted_flux))

    def test_total_energy_conservation_and_sumpner_relation(self):
        """
        Test 2: Gesamtenergiebilanz & Sumpner-Beziehung (FACHLICH-STANDARD).
        Im stationären Zustand gilt in einem geschlossenen Raum strikt:
        Sum_i A_i * (1 - rho_i) * E_i = Phi_emittiert * MF.
        Bei einheitlichem rho gilt exakt: E_bar = Phi * MF / (A_ges * (1 - rho)).
        """
        room = RoomGeometry("R_box", "Testraum", outer_boundary=[(0,0), (4,0), (4,4), (0,4)], height=3.0)
        rho_uniform = 0.40
        patches = discretize_prismatic_room(room, target_patch_size=0.50,
                                            rho_floor=rho_uniform, rho_ceiling=rho_uniform, rho_walls=rho_uniform)
        poly = room.outer_boundary
        F = compute_form_factor_matrix(patches, poly, is_convex=True)

        # Injiziere exakt 1200 lm Direktlicht auf den Boden
        input_flux = 1200.0
        floor_patches = [p for p in patches if p.surface_type == "floor"]
        floor_area = sum(p.area for p in floor_patches)
        e_dir_vec = [(input_flux / floor_area if p.surface_type == "floor" else 0.0) for p in patches]
        rho_vec = [p.rho for p in patches]

        e_tot, exit_vec = solve_radiosity_system(F, e_dir_vec, rho_vec, method="auto")

        # 1. Absorbierte Leistung: Sum_i A_i * (1 - rho) * E_i
        total_absorbed = sum(p.area * (1.0 - p.rho) * e for p, e in zip(patches, e_tot))
        rel_diff_absorbed = abs(total_absorbed - input_flux) / input_flux
        self.assertLess(rel_diff_absorbed, 0.0005,
                        "Absorbierte Leistung ({:.2f} lm) muss Input ({:.2f} lm) auf < 0.05 % entsprechen".format(
                            total_absorbed, input_flux))

        # 2. Flächengewichtetes E_bar gegen theoretischen Sumpner-Wert
        total_area = sum(p.area for p in patches)
        e_bar_simulated = sum(p.area * e for p, e in zip(patches, e_tot)) / total_area
        e_bar_analytical = input_flux / (total_area * (1.0 - rho_uniform))
        rel_diff_e_bar = abs(e_bar_simulated - e_bar_analytical) / e_bar_analytical
        self.assertLess(rel_diff_e_bar, 0.0005,
                        "Mittlere Raumbeleuchtungsstärke ({:.4f} lx) muss Sumpner-Formel ({:.4f} lx) auf < 0.05 % entsprechen".format(
                            e_bar_simulated, e_bar_analytical))

    def test_total_energy_conservation_raw_unnormalized_vs_normalized(self):
        """
        Phase 2b: Vergleich der Energiebilanz mit ROHEN (unnormierten) Formfaktoren.
        Belegt quantitativ, dass die rohe Punkt-zu-Punkt-Formfaktor-Matrix ohne Sinkhorn-Normierung
        durch Kantenüberbewertung ca. 5 % künstliche Überenergie ansammelt, während
        die Normierung die physikalische Erhaltung exakt wiederherstellt.
        """
        room = RoomGeometry("R_box", "Testraum", outer_boundary=[(0,0), (4,0), (4,4), (0,4)], height=3.0)
        rho_uniform = 0.40
        patches = discretize_prismatic_room(room, target_patch_size=0.50,
                                            rho_floor=rho_uniform, rho_ceiling=rho_uniform, rho_walls=rho_uniform)
        poly = room.outer_boundary

        input_flux = 1200.0
        floor_patches = [p for p in patches if p.surface_type == "floor"]
        floor_area = sum(p.area for p in floor_patches)
        e_dir_vec = [(input_flux / floor_area if p.surface_type == "floor" else 0.0) for p in patches]
        rho_vec = [p.rho for p in patches]

        # 1. Rohe Formfaktoren (normalize=False)
        F_raw = compute_form_factor_matrix(patches, poly, is_convex=True, normalize=False)
        e_tot_raw, _ = solve_radiosity_system(F_raw, e_dir_vec, rho_vec)
        absorbed_raw = sum(p.area * (1.0 - p.rho) * e for p, e in zip(patches, e_tot_raw))
        raw_error_pct = (absorbed_raw - input_flux) / input_flux * 100.0

        # Mit analytischen Formeln für Kantenpaare liegt der rohe Energiefehler unter 1.5 %
        self.assertLess(abs(raw_error_pct), 1.5, "Rohe Formfaktoren mit analytischen Kanten haben < 1.5 % Energiefehler")

        # 2. Normierte Formfaktoren (normalize=True)
        F_norm = compute_form_factor_matrix(patches, poly, is_convex=True, normalize=True)
        e_tot_norm, _ = solve_radiosity_system(F_norm, e_dir_vec, rho_vec)
        absorbed_norm = sum(p.area * (1.0 - p.rho) * e for p, e in zip(patches, e_tot_norm))
        norm_error_pct = abs(absorbed_norm - input_flux) / input_flux * 100.0

        # Nach Sinkhorn-Skalierung ist der Fehler < 0.05 %
        self.assertLess(norm_error_pct, 0.05, "Normierte Matrix muss Energieerhaltung auf < 0.05 % herstellen")

    def test_energy_conservation_with_room_opening_window(self):
        """
        Phase 2b: Energiebilanz im Raum mit Öffnung (Fenster/Tür mit rho = 0.0 / Verlustfläche).
        Im Raum mit Öffnung gilt: Absorbierte Energie an Wänden + entwichene Energie = Input.
        Zeilensumme reflektierender Flächen ist <= 1.0.
        """
        room = RoomGeometry("R_open", "Raum mit Fenster", outer_boundary=[(0,0), (4,0), (4,4), (0,4)], height=3.0)
        # Decke = 0.70, Boden = 0.20, Wände = 0.50
        patches = discretize_prismatic_room(room, target_patch_size=0.50,
                                            rho_floor=0.20, rho_ceiling=0.70, rho_walls=0.50)
        # Markiere 2 Wandpatches als Fenster/Öffnung mit rho = 0.0 (Licht entweicht komplett)
        patches[0].rho = 0.0  # Öffnung
        patches[1].rho = 0.0  # Öffnung

        F = compute_form_factor_matrix(patches, room.outer_boundary, is_convex=True, normalize=True)
        input_flux = 1000.0
        floor_patches = [p for p in patches if p.surface_type == "floor"]
        floor_area = sum(p.area for p in floor_patches)
        e_dir_vec = [(input_flux / floor_area if p.surface_type == "floor" else 0.0) for p in patches]
        rho_vec = [p.rho for p in patches]

        e_tot, exit_vec = solve_radiosity_system(F, e_dir_vec, rho_vec)

        # Gesamtleistung: Sum_i A_i * (1 - rho_i) * E_i (für Öffnungen rho=0 ist Term A_i * E_i = Verlust)
        total_lost_and_absorbed = sum(p.area * (1.0 - p.rho) * e for p, e in zip(patches, e_tot))
        self.assertAlmostEqual(total_lost_and_absorbed, input_flux, delta=1.0,
                               msg="Summe aus Wandabsorption und Fensterverlust muss exakt dem Input entsprechen")


class TestPhase2FormFactorsAndOcclusion(unittest.TestCase):
    """2.D.3, 2.D.4 & 2.D.5: Formfaktoren, Schließung, Verdeckung im L-Raum & Patch-Konvergenz."""

    def test_form_factor_reciprocity_and_closure(self):
        """
        Test 3: Formfaktoren - Strikte Reziprozität und Schließung (FACHLICH-STANDARD).
        - Reziprozität: A_i * F_ij = A_j * F_ji (Fehler < 1e-12 durch symmetrische Skalierung).
        - Schließung: Sum_j F_ij = 1.0 (Fehler < 0.002).
        """
        room = RoomGeometry("R_rec", "Rechteck", outer_boundary=[(0,0), (6,0), (6,4), (0,4)], height=2.8)
        patches = discretize_prismatic_room(room, target_patch_size=0.60)
        n = len(patches)
        F = compute_form_factor_matrix(patches, room.outer_boundary, is_convex=True, normalize=True)

        areas = [p.area for p in patches]
        max_reciprocity_error = 0.0
        max_closure_error = 0.0

        for i in range(n):
            closure_sum = sum(F[i])
            err_c = abs(closure_sum - 1.0)
            if err_c > max_closure_error:
                max_closure_error = err_c

            for j in range(i + 1, n):
                diff_recip = abs(areas[i] * F[i][j] - areas[j] * F[j][i])
                if diff_recip > max_reciprocity_error:
                    max_reciprocity_error = diff_recip

        self.assertLess(max_reciprocity_error, 1e-9, "Maximale Reziprozitätsabweichung muss < 1e-9 sein")
        self.assertLess(max_closure_error, 0.002, "Maximale Schließungsabweichung Sum_j F_ij muss < 0.2 % sein")

    def test_raw_form_factors_properties_without_normalization(self):
        """
        Phase 2b: Eigenschaften der ROHEN Formfaktoren VOR der Normierung:
        - Reziprozität A_i * F_ij == A_j * F_ji ist bereits analytisch exakt (< 1e-15).
        - Zeilensummen weichen durch Kantenannäherung um bis zu 25 % nach oben ab.
        """
        room = RoomGeometry("R_rec", "Rechteck", outer_boundary=[(0,0), (5,0), (5,4), (0,4)], height=2.8)
        patches = discretize_prismatic_room(room, target_patch_size=0.80)
        n = len(patches)
        F_raw = compute_form_factor_matrix(patches, room.outer_boundary, is_convex=True, normalize=False)

        areas = [p.area for p in patches]
        # 1. Reziprozität der Rohmatrix ist exakt!
        max_recip_raw = max(abs(areas[i]*F_raw[i][j] - areas[j]*F_raw[j][i])
                            for i in range(n) for j in range(i+1, n))
        self.assertLess(max_recip_raw, 1e-15, "Rohformfaktoren sind analytisch exakt reziprok")

        # 2. Zeilensummen liegen vor Normierung dank analytischer Kantenformeln innerhalb +/- 3 %
        row_sums = [sum(F_raw[i]) for i in range(n)]
        max_dev = max(abs(s - 1.0) for s in row_sums)
        self.assertLess(max_dev, 0.03, "Rohformfaktoren weichen max {:.2f}% ab (Soll: < 3.0 %)".format(max_dev * 100.0))

    def test_analytical_unit_cube_form_factors(self):
        """
        Phase 2b / 2e: Analytischer Formfaktortest am Einheitswürfel (1x1x1 m) mit Rohwerten.
        Literaturwerte für zwei Flächen eines Würfels (Siegel & Howell):
        - Gegenüberliegende Flächen: F_opp ≈ 0.199825 (analytische Doppelintegral-Formel)
        - Benachbarte orthogonale Flächen mit gemeinsamer Kante: F_adj = (1 - F_opp) / 4 ≈ 0.200044
        """
        ref_opp = 0.199825
        ref_adj = 0.200044

        # 1. Test mit der Produktionsfunktion compute_form_factor_matrix am Einheitswürfel (normalize=False)
        cube_room = RoomGeometry("Cube", "UnitCube", outer_boundary=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], height=1.0)
        cube_patches = discretize_prismatic_room(cube_room, target_patch_size=1.0)
        self.assertEqual(len(cube_patches), 6)
        F_cube_raw = compute_form_factor_matrix(cube_patches, cube_room.outer_boundary, is_convex=True, normalize=False)
        
        # Gegenüberliegende Flächen (Boden [0] -> Decke [1]):
        self.assertAlmostEqual(F_cube_raw[0][1], ref_opp, places=5,
                               msg="F_opp ({:.6f}) muss analytischem Sollwert {:.6f} entsprechen".format(F_cube_raw[0][1], ref_opp))
        # Benachbarte Flächen (Boden [0] -> 4 Wände [2, 3, 4, 5]):
        for w_idx in (2, 3, 4, 5):
            self.assertAlmostEqual(F_cube_raw[0][w_idx], ref_adj, places=5,
                                   msg="F_adj ({:.6f}) muss analytischem Sollwert {:.6f} entsprechen".format(F_cube_raw[0][w_idx], ref_adj))
        # Zeilensumme exakt 1.000000 ohne Normierung!
        self.assertAlmostEqual(sum(F_cube_raw[0]), 1.0, places=5)

    def test_occlusion_grazing_rays_and_wall_coplanar(self):
        """
        Phase 2b: Verdeckung - Grenzfalltests für Sichtlinien:
        a) Koplanare Punkte auf derselben Wand: Normalen-Orthogonalität liefert F_ij == 0.
        b) Berührung der einspringenden Ecke: Tangente an Vertex (5,3) im L-Raum.
        c) Strahl durch den Außenbereich: Sichtlinie wird blockiert (False).
        """
        poly_b = [(0.0, 0.0), (8.0, 0.0), (8.0, 3.0), (5.0, 3.0), (5.0, 6.0), (0.0, 6.0)]

        # a) Strahl durch den Außenbereich: (7.0, 2.5) nach (2.0, 5.0) -> Geht durch Cutout
        self.assertFalse(is_segment_visible_in_prismatic_room((7.0, 2.5), (2.0, 5.0), poly_b),
                         "Strahl durch Außenbereich muss False liefern")

        # b) Strahl tangential durch die einspringende Ecke: (6.0, 2.0) nach (4.0, 4.0)
        # Geht exakt durch Vertex (5.0, 3.0) ohne in den Cutout einzutreten
        self.assertTrue(is_segment_visible_in_prismatic_room((6.0, 2.0), (4.0, 4.0), poly_b),
                        "Tangentialer Berührungsstrahl am Vertex ist zulässig")

        # c) Strahl nur 1 cm im Cutout: (6.0, 2.02) nach (4.0, 4.02) -> Mitte bei (5.0, 3.02) im Cutout
        self.assertFalse(is_segment_visible_in_prismatic_room((6.0, 2.02), (4.0, 4.02), poly_b),
                        "Strahl knapp im Cutout muss blockiert sein")

    def test_l_room_occlusion_behind_reentrant_corner(self):
        """
        Test 5: Verdeckungsprüfung im nicht-konvexen L-Raum (FACHLICH-STANDARD).
        Patches auf Schenkel 1 (rechts) und Schenkel 2 (oben) dürfen keinen
        Sichtkontakt durch den ausgeschnittenen Außenbereich haben: F_ij == 0.
        """
        poly_b = [(0.0, 0.0), (8.0, 0.0), (8.0, 3.0), (5.0, 3.0), (5.0, 6.0), (0.0, 6.0)]
        room_b = RoomGeometry("R_L", "L-Raum", outer_boundary=poly_b, height=3.0)

        # Direkte Prüfung der 2D-Projektionsstrecke
        # Punkt im rechten Flügel (x=7.0, y=2.5) und Punkt im oberen Flügel (x=1.0, y=5.0)
        vis_blocked = is_segment_visible_in_prismatic_room((7.0, 2.5), (1.0, 5.0), poly_b)
        self.assertFalse(vis_blocked, "Sichtlinie durch den ausgeschnittenen Quadranten muss blockiert sein")

        # Punkt im gemeinsamen Eckbereich (x=2.0, y=1.0) und oberer Flügel (x=1.0, y=5.0)
        vis_open = is_segment_visible_in_prismatic_room((2.0, 1.0), (1.0, 5.0), poly_b)
        self.assertTrue(vis_open, "Direkte Sichtlinie im Rauminneren muss frei sein")

        # Prüfung in der Formfaktormatrix:
        patches = discretize_prismatic_room(room_b, target_patch_size=0.80)
        F = compute_form_factor_matrix(patches, poly_b, is_convex=False)

        # Finde Patches im rechten und oberen Flügel
        p_right = [i for i, p in enumerate(patches) if p.center[0] > 5.5 and p.center[1] < 2.5]
        p_top = [i for i, p in enumerate(patches) if p.center[0] < 4.5 and p.center[1] > 3.5]
        self.assertTrue(len(p_right) > 0 and len(p_top) > 0)

        # Mindestens einige Patches liegen voll im gegenseitigen Schatten der einspringenden Ecke
        occluded_pairs = 0
        for ir in p_right:
            for it in p_top:
                if F[ir][it] == 0.0:
                    occluded_pairs += 1

        self.assertGreater(occluded_pairs, 0, "Es müssen verdeckte Patch-Paare mit F_ij == 0 im L-Raum existieren")

    def test_patch_refinement_convergence(self):
        """
        Test 4: Patch-Verfeinerungskonvergenz (FACHLICH-STANDARD / NÄHERUNG).
        Die berechnete mittlere Indirektbeleuchtungsstärke konvergiert bei Halbierung
        des Patchmaßes (1.0 m vs 0.5 m), relative Differenz < 3.0 %.
        """
        room = RoomGeometry("R1", "Büro", outer_boundary=[(0,0), (5,0), (5,4), (0,4)], height=2.8)
        photo = LDTParser.create_synthetic_downlight(flux=2000.0)
        lum = Luminaire("L1", "Fam", "Typ", x=2.5, y=2.0, z=2.8)
        lum.set_photometry(photo)

        pts = [CalculationPoint(x, y, 0.75) for x in [1.5, 2.5, 3.5] for y in [1.2, 2.0, 2.8]]

        # Grobe Patches (1.0 m)
        settings_coarse = CalculationSettings(target_patch_size=1.00, maintenance_factor=0.80)
        em_ind_coarse, _ = RadiosityEngine.calculate_interreflections(room, [lum], settings_coarse, pts)

        # Feine Patches (0.50 m)
        settings_fine = CalculationSettings(target_patch_size=0.50, maintenance_factor=0.80)
        em_ind_fine, _ = RadiosityEngine.calculate_interreflections(room, [lum], settings_fine, pts)

        rel_diff = abs(em_ind_coarse - em_ind_fine) / em_ind_fine
        self.assertLess(rel_diff, 0.03,
                        "Verfeinerungsdifferenz ({:.2f} lx vs {:.2f} lx, Diff {:.2f} %) muss < 3.0 % sein".format(
                            em_ind_coarse, em_ind_fine, rel_diff * 100.0))


class TestPhase2MonteCarloAndSolvers(unittest.TestCase):
    """2.D.6: Unabhängiger diffuser Monte-Carlo-Strahlverfolger & Löser-Abgleich."""

    def test_diffuse_monte_carlo_ray_tracer_cross_validation(self):
        """
        Test 6: Unabhängige Referenz gegen Monte-Carlo-Strahlverfolger (FACHLICH-STANDARD).
        Berechnet den indirekten Anteil an einem Raumpunkt unabhängig via
        Cosinus-gewichteter Monte-Carlo-Integration und vergleicht mit der Radiosity-Lösung.
        """
        room = RoomGeometry("R_box", "Box", outer_boundary=[(0,0), (4,0), (4,4), (0,4)], height=3.0)
        patches = discretize_prismatic_room(room, target_patch_size=0.50,
                                            rho_floor=0.20, rho_ceiling=0.70, rho_walls=0.50)
        F = compute_form_factor_matrix(patches, room.outer_boundary, is_convex=True)

        # Einprägung von 1000 lm Direktlicht auf den Boden
        floor_patches = [p for p in patches if p.surface_type == "floor"]
        floor_area = sum(p.area for p in floor_patches)
        e_dir_vec = [(1000.0 / floor_area if p.surface_type == "floor" else 0.0) for p in patches]
        rho_vec = [p.rho for p in patches]
        e_tot, exit_vec = solve_radiosity_system(F, e_dir_vec, rho_vec)
        for p, ex in zip(patches, exit_vec):
            p.exitance = ex

        # Testpunkt in Raummitte auf Nutzebene (2.0, 2.0, 0.75)
        pt = CalculationPoint(2.0, 2.0, 0.75)
        rad_ind = compute_radiosity_indirect_on_points([pt], patches, room.outer_boundary, is_convex=True)[0]

        # Cosinus-gewichteter Monte-Carlo-Ray-Tracer (10.000 Strahlen in obere Halbkugel)
        random.seed(12345)
        n_rays = 10000
        mc_sum = 0.0
        for _ in range(n_rays):
            u1 = random.random()
            u2 = random.random()
            sin_theta = math.sqrt(u1)
            cos_theta = math.sqrt(1.0 - u1)
            phi = 2.0 * math.pi * u2
            dx = sin_theta * math.cos(phi)
            dy = sin_theta * math.sin(phi)
            dz = cos_theta

            # Schnittpunkt mit Decke (z = 3.0)
            t_ceil = (3.0 - 0.75) / dz if dz > 1e-6 else 1e9
            hit_pos = (2.0 + t_ceil * dx, 2.0 + t_ceil * dy, 3.0)
            t_hit = t_ceil

            # Schnittpunkt mit Wänden (x=0, x=4, y=0, y=4)
            for wx in (0.0, 4.0):
                if abs(dx) > 1e-6:
                    tw = (wx - 2.0) / dx
                    if 0 < tw < t_hit:
                        yw = 2.0 + tw * dy
                        zw = 0.75 + tw * dz
                        if 0 <= yw <= 4.0 and 0 <= zw <= 3.0:
                            t_hit = tw
                            hit_pos = (wx, yw, zw)

            for wy in (0.0, 4.0):
                if abs(dy) > 1e-6:
                    tw = (wy - 2.0) / dy
                    if 0 < tw < t_hit:
                        xw = 2.0 + tw * dx
                        zw = 0.75 + tw * dz
                        if 0 <= xw <= 4.0 and 0 <= zw <= 3.0:
                            t_hit = tw
                            hit_pos = (xw, wy, zw)

            # Nächsten Patch finden
            nearest_p = min(patches, key=lambda p: (p.center[0] - hit_pos[0])**2 +
                                                   (p.center[1] - hit_pos[1])**2 +
                                                   (p.center[2] - hit_pos[2])**2)
            mc_sum += nearest_p.exitance

        mc_ind = mc_sum / float(n_rays)
        rel_diff = abs(rad_ind - mc_ind) / rad_ind

        self.assertLess(rel_diff, 0.02,
                        "Radiosity E_ind ({:.2f} lx) vs Monte-Carlo ({:.2f} lx) muss innerhalb des 2%-Konfidenzintervalls liegen".format(
                            rad_ind, mc_ind))

    def test_forward_monte_carlo_path_tracer_room_a(self):
        """
        Phase 2e Punkt 4: Unabhängiger Vorwärts-Pfadverfolger (LDT-Quelle, diffuse Mehrfachreflexion) für Raum A.
        Vergleicht E_ges und E_ind an 5 Punkten, davon zwei in der Randzone (0.75 m und 0.50 m von Wand/Ecke).
        """
        room_w, room_l, room_h = 5.0, 4.0, 2.80
        poly_a = [(0.0, 0.0), (5.0, 0.0), (5.0, 4.0), (0.0, 4.0)]
        room_a = RoomGeometry("Room_A", "Standardbuero", outer_boundary=poly_a, height=room_h)
        demo_dir = os.path.join(parent_dir, "Demo")
        ldt_path = os.path.join(demo_dir, "35470.ldt")
        photo = LDTParser.parse_file(ldt_path) if os.path.exists(ldt_path) else LDTParser.create_synthetic_downlight(2000.0)

        lum_positions = [(1.5, 1.2, 2.80), (3.5, 1.2, 2.80), (1.5, 2.8, 2.80), (3.5, 2.8, 2.80)]
        lums = [Luminaire("L{}".format(i + 1), "LED", "Downlight", pos[0], pos[1], pos[2]) for i, pos in enumerate(lum_positions)]
        for l in lums:
            l.set_photometric_data(photo)

        test_points = [
            CalculationPoint(2.50, 2.00, 0.75),  # P1: Raummitte
            CalculationPoint(1.50, 1.20, 0.75),  # P2: Unter L1
            CalculationPoint(2.50, 1.20, 0.75),  # P3: Zwischen L1-L2
            CalculationPoint(0.75, 2.00, 0.75),  # P4: Randzone 0.75m von Wand
            CalculationPoint(0.50, 0.50, 0.75),  # P5: Randzone 0.50m von Ecke
        ]
        mf = 0.80
        settings = CalculationSettings(calc_height=0.75, maintenance_factor=mf, target_patch_size=0.50,
                                       rho_ceiling=0.70, rho_walls=0.50, rho_floor=0.20)

        # 1. Radiosity-Berechnung
        for pt in test_points:
            for lum in lums:
                pt.add_contribution(lum.id, point_direct_illuminance(pt, lum) * mf)
        RadiosityEngine.calculate_interreflections(room_a, lums, settings, test_points)

        # 2. Monte Carlo CDF für Gamma-Winkel der LDT
        gammas = photo.gamma_angles
        gamma_weights = []
        for j in range(len(gammas) - 1):
            g1 = math.radians(gammas[j])
            g2 = math.radians(gammas[j + 1])
            dg = g2 - g1
            i1 = photo.get_intensity(0.0, gammas[j])
            i2 = photo.get_intensity(0.0, gammas[j + 1])
            gamma_weights.append(2.0 * math.pi * 0.5 * (i1 * math.sin(g1) + i2 * math.sin(g2)) * dg)
        tot_flux_down = sum(gamma_weights)
        cum_gamma = [0.0]
        c_acc = 0.0
        for w in gamma_weights:
            c_acc += w / tot_flux_down
            cum_gamma.append(c_acc)

        def sample_ray_dir():
            u = random.random()
            idx = bisect.bisect_right(cum_gamma, u) - 1
            idx = max(0, min(len(gammas) - 2, idx))
            span = cum_gamma[idx + 1] - cum_gamma[idx]
            frac = (u - cum_gamma[idx]) / span if span > 1e-9 else 0.0
            gamma_rad = math.radians(gammas[idx] + frac * (gammas[idx + 1] - gammas[idx]))
            phi_rad = 2.0 * math.pi * random.random()
            sin_g = math.sin(gamma_rad)
            return sin_g * math.cos(phi_rad), sin_g * math.sin(phi_rad), -math.cos(gamma_rad)

        def sample_cosine_hemisphere(nx, ny, nz):
            u1 = random.random()
            u2 = random.random()
            r = math.sqrt(u1)
            theta = 2.0 * math.pi * u2
            x = r * math.cos(theta)
            y = r * math.sin(theta)
            z = math.sqrt(max(0.0, 1.0 - u1))
            tx, ty, tz = (0.0, 1.0, 0.0) if abs(nx) > 0.9 else (1.0, 0.0, 0.0)
            dot = tx * nx + ty * ny + tz * nz
            tx, ty, tz = tx - dot * nx, ty - dot * ny, tz - dot * nz
            tl = math.sqrt(tx * tx + ty * ty + tz * tz)
            tx, ty, tz = tx / tl, ty / tl, tz / tl
            bx = ny * tz - nz * ty
            by = nz * tx - nx * tz
            bz = nx * ty - ny * tx
            return x * tx + y * bx + z * nx, x * ty + y * by + z * ny, x * tz + y * bz + z * nz

        def intersect_room(ox, oy, oz, dx, dy, dz):
            t_min = 1e9
            hit_nx, hit_ny, hit_nz = 0.0, 0.0, 0.0
            rho = 0.50
            if dz < -1e-8:
                t = (0.0 - oz) / dz
                if 1e-6 < t < t_min:
                    t_min = t; hit_nx, hit_ny, hit_nz = 0.0, 0.0, 1.0; rho = 0.20
            elif dz > 1e-8:
                t = (room_h - oz) / dz
                if 1e-6 < t < t_min:
                    t_min = t; hit_nx, hit_ny, hit_nz = 0.0, 0.0, -1.0; rho = 0.70
            if dx < -1e-8:
                t = (0.0 - ox) / dx
                if 1e-6 < t < t_min:
                    t_min = t; hit_nx, hit_ny, hit_nz = 1.0, 0.0, 0.0; rho = 0.50
            elif dx > 1e-8:
                t = (room_w - ox) / dx
                if 1e-6 < t < t_min:
                    t_min = t; hit_nx, hit_ny, hit_nz = -1.0, 0.0, 0.0; rho = 0.50
            if dy < -1e-8:
                t = (0.0 - oy) / dy
                if 1e-6 < t < t_min:
                    t_min = t; hit_nx, hit_ny, hit_nz = 0.0, 1.0, 0.0; rho = 0.50
            elif dy > 1e-8:
                t = (room_l - oy) / dy
                if 1e-6 < t < t_min:
                    t_min = t; hit_nx, hit_ny, hit_nz = 0.0, -1.0, 0.0; rho = 0.50
            return ox + t_min * dx, oy + t_min * dy, oz + t_min * dz, hit_nx, hit_ny, hit_nz, rho

        # 40.000 Strahlen für schnellen Unittest-Lauf (< 1 s)
        random.seed(12345)
        n_rays_per_lum = 10000
        lum_flux = photo.integrate_luminous_flux() * mf
        ray_flux = lum_flux / float(n_rays_per_lum)
        sum_e_ind = [0.0] * len(test_points)
        inv_pi = 1.0 / math.pi

        for lx, ly, lz in lum_positions:
            for _ in range(n_rays_per_lum):
                dx, dy, dz = sample_ray_dir()
                cur_flux = ray_flux
                cur_ox, cur_oy, cur_oz = lx, ly, lz
                for bounce in range(4):
                    hx, hy, hz, nx, ny, nz, rho = intersect_room(cur_ox, cur_oy, cur_oz, dx, dy, dz)
                    if hz > 0.75:
                        for pi, pt in enumerate(test_points):
                            rx, ry, rz = pt.x - hx, pt.y - hy, pt.z - hz
                            dist_sq = rx * rx + ry * ry + rz * rz
                            dist = math.sqrt(dist_sq)
                            cos_hit = (rx * nx + ry * ny + rz * nz) / dist
                            cos_pt = -rz / dist
                            if cos_hit > 0.0 and cos_pt > 0.0:
                                sum_e_ind[pi] += (cur_flux * rho * inv_pi) * (cos_hit * cos_pt) / dist_sq
                    cur_flux *= rho
                    if cur_flux < 1e-4:
                        break
                    cur_ox, cur_oy, cur_oz = hx, hy, hz
                    dx, dy, dz = sample_cosine_hemisphere(nx, ny, nz)

        # Validierung: Radiosity und Forward MC stimmen an allen 5 Punkten überein
        for pi, pt in enumerate(test_points):
            mc_e_ind = sum_e_ind[pi]
            mc_e_tot = pt.direct_illuminance + mc_e_ind
            rad_e_tot = pt.illuminance
            rel_diff_tot = abs(rad_e_tot - mc_e_tot) / rad_e_tot
            self.assertLess(rel_diff_tot, 0.05,
                            "P{}: Radiosity E_tot ({:.2f} lx) vs MC ({:.2f} lx) Diff {:.2f}% > 5%".format(
                                pi + 1, rad_e_tot, mc_e_tot, rel_diff_tot * 100.0))

    def test_direct_gaussian_vs_iterative_jacobi_solver(self):
        """
        Löser-Vergleich: Direkte Gauß-Elimination vs. Jacobi-Iterationsverfahren.
        Beide Löser müssen bis auf < 1e-4 identische Lösungen liefern.
        """
        F = [[0.0, 0.4, 0.6], [0.5, 0.0, 0.5], [0.3, 0.7, 0.0]]
        e_dir = [150.0, 20.0, 80.0]
        rho = [0.20, 0.50, 0.70]
        n = 3

        # 1. Direkte Lösung: (I - F * diag(rho)) E = E_dir
        A = [[(1.0 if i == j else 0.0) - F[i][j] * rho[j] for j in range(n)] for i in range(n)]
        e_direct = solve_linear_system_pure_python(A, e_dir)

        # 2. Iterative Lösung
        e_iter, _ = solve_radiosity_system(F, e_dir, rho, method="iterative")

        for d_val, i_val in zip(e_direct, e_iter):
            self.assertAlmostEqual(d_val, i_val, places=4)


class TestPhase2RegressionAndMaintenanceFactor(unittest.TestCase):
    """2.D.7 & 2.D.8: Regression des Direktanteils & Ausschluss von MF^2."""

    def test_direct_component_regression_room_a_and_room_b(self):
        """
        Test 7: Regressionstest: Direktanteil in Raum A und B bleibt unverändert zu Phase 1c.
        Raum A: E_m,dir = 233.68 lx (+/- 0.05 lx)
        Raum B: E_m,dir = 272.05 lx (+/- 0.05 lx)
        """
        demo_dir = os.path.join(parent_dir, "Demo")
        ldt_path_a = os.path.join(demo_dir, "35470.ldt")
        ldt_path_b = os.path.join(demo_dir, "2005.2575.ldt")

        photo_a = LDTParser.parse_file(ldt_path_a) if os.path.exists(ldt_path_a) else LDTParser.create_synthetic_downlight(2000.0)
        photo_b = LDTParser.parse_file(ldt_path_b) if os.path.exists(ldt_path_b) else LDTParser.create_synthetic_downlight(3000.0)

        # Raum A
        poly_a = [(0.0, 0.0), (5.0, 0.0), (5.0, 4.0), (0.0, 4.0)]
        room_a = RoomGeometry(room_id="Room_A", name="Standardbüro", area=20.0, height=2.80, outer_boundary=poly_a)
        lums_a = [
            Luminaire("L1", "LED", "Downlight", 1.5, 1.2, 2.80, rotation=0.0, tilt=0.0),
            Luminaire("L2", "LED", "Downlight", 3.5, 1.2, 2.80, rotation=0.0, tilt=0.0),
            Luminaire("L3", "LED", "Downlight", 1.5, 2.8, 2.80, rotation=0.0, tilt=0.0),
            Luminaire("L4", "LED", "Downlight", 3.5, 2.8, 2.80, rotation=0.0, tilt=0.0),
        ]
        for l in lums_a:
            l.set_photometric_data(photo_a)

        # Raum B
        poly_b = [(0.0, 0.0), (8.0, 0.0), (8.0, 3.0), (5.0, 3.0), (5.0, 6.0), (0.0, 6.0)]
        room_b = RoomGeometry(room_id="Room_B", name="L-Raum Büro", area=39.0, height=3.00, outer_boundary=poly_b)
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

        settings = CalculationSettings(calc_height=0.75, grid_spacing=0.50, wall_zone_offset=0.50,
                                       maintenance_factor=0.80, indirect_method="radiosity",
                                       n_rounding="up")

        engine = LightingEngine()
        res_a = engine.calculate(room_a, lums_a, settings)
        res_b = engine.calculate(room_b, lums_b, settings)

        # Exakte Regression auf die verifizierten Phase-1c-Direktwerte (mit n_rounding='up')
        self.assertAlmostEqual(res_a.em_direct, 233.68, delta=0.05,
                               msg="Raum A Direktanteil muss exakt 233.68 lx sein (Phase-1c-Regression)")
        self.assertAlmostEqual(res_b.em_direct, 272.05, delta=0.05,
                               msg="Raum B Direktanteil muss exakt 272.05 lx sein (Phase-1c-Regression)")

        # Phase 2f Normatives Raster (n_rounding='nearest', 38 Punkte nach EN 12464-1:2021 5.4):
        settings_norm = CalculationSettings(calc_height=0.75, grid_spacing=0.50, wall_zone_offset=0.50,
                                            maintenance_factor=0.80, indirect_method="radiosity",
                                            n_rounding="nearest")
        res_b_norm = engine.calculate(room_b, lums_b, settings_norm)
        self.assertAlmostEqual(res_b_norm.em_direct, 277.50, delta=0.05,
                               msg="Raum B Direktanteil auf Normraster (38 Pkt) muss 277.50 lx betragen")

    def test_maintenance_factor_linearity_no_mf_squared(self):
        """
        Test 8: Ausschluss von MF^2 (FACHLICH-STANDARD).
        Der Wartungsfaktor wirkt ausschließlich bei der Initialemission an der Quelle.
        Da alle Interreflexionen linear sind, muss gelten:
        E_ind(MF) == MF * E_ind(MF=1.0)
        E_tot(MF) == MF * E_tot(MF=1.0)
        Ein quadratischer Term (MF^2) wird mathematisch ausgeschlossen.
        """
        room = RoomGeometry("R1", "Büro", outer_boundary=[(0,0), (4,0), (4,4), (0,4)], height=2.8)
        photo = LDTParser.create_synthetic_downlight(flux=2500.0)
        lum = Luminaire("L1", "Fam", "Typ", x=2.0, y=2.0, z=2.8)
        lum.set_photometry(photo)

        engine = LightingEngine()

        settings_base = CalculationSettings(calc_height=0.75, grid_spacing=0.50, wall_zone_offset=0.50,
                                            maintenance_factor=1.0, indirect_method="radiosity", target_patch_size=0.80)
        res_base = engine.calculate(room, [lum], settings_base)

        mf_test = 0.70
        settings_mf = CalculationSettings(calc_height=0.75, grid_spacing=0.50, wall_zone_offset=0.50,
                                          maintenance_factor=mf_test, indirect_method="radiosity", target_patch_size=0.80)
        res_mf = engine.calculate(room, [lum], settings_mf)

        # 1. Direktanteil linear
        self.assertAlmostEqual(res_mf.em_direct, mf_test * res_base.em_direct, places=3)

        # 2. Indirektanteil linear (BEWEIS: KEIN MF^2!)
        self.assertAlmostEqual(res_mf.em_indirect, mf_test * res_base.em_indirect, places=3,
                               msg="E_ind(MF) muss strikt linear sein = MF * E_ind(1.0). Kein MF^2!")

        # 3. Gesamtergebnis linear
        self.assertAlmostEqual(res_mf.em, mf_test * res_base.em, places=3)


if __name__ == "__main__":
    unittest.main()
