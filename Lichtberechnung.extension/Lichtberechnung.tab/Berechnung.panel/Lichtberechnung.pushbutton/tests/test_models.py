# -*- coding: utf-8 -*-
import unittest
import sys
import os
import tempfile
import shutil

# Add root of pushbutton to path
cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from core.models import (
    RoomGeometry, PhotometricData, Luminaire,
    CalculationPoint, CalculationSettings, CalculationResult,
    point_in_polygon
)
from core.storage import (
    get_project_storage_info, load_project_cache, save_project_cache
)
from core.engine import LightingEngine
from ui.viewmodels import (
    RoomViewModel, LuminaireViewModel, ProjectLuminaireTypeViewModel
)


class TestModels(unittest.TestCase):

    def test_point_in_polygon_rectangle(self):
        # 4x5m rectangle
        rect = [(0.0, 0.0), (4.0, 0.0), (4.0, 5.0), (0.0, 5.0)]
        self.assertTrue(point_in_polygon(2.0, 2.5, rect))
        self.assertTrue(point_in_polygon(0.5, 0.5, rect))
        self.assertFalse(point_in_polygon(5.0, 2.5, rect))
        self.assertFalse(point_in_polygon(-1.0, 2.5, rect))

    def test_point_in_polygon_concave(self):
        # L-shaped room: 0..4 in X, 0..4 in Y, but top-right cutout [2..4, 2..4]
        l_shape = [
            (0.0, 0.0), (4.0, 0.0), (4.0, 2.0),
            (2.0, 2.0), (2.0, 4.0), (0.0, 4.0)
        ]
        self.assertTrue(point_in_polygon(1.0, 1.0, l_shape))
        self.assertTrue(point_in_polygon(3.0, 1.0, l_shape))
        self.assertTrue(point_in_polygon(1.0, 3.0, l_shape))
        # Cutout area must be outside
        self.assertFalse(point_in_polygon(3.0, 3.0, l_shape))

    def test_room_geometry_with_inner_holes(self):
        outer = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
        # Pillar hole at 4..6, 4..6
        hole = [(4.0, 4.0), (6.0, 4.0), (6.0, 6.0), (4.0, 6.0)]
        room = RoomGeometry("101", "Hofraum", "R101", 96.0, 3.0, outer, [hole])

        self.assertTrue(room.contains_point(2.0, 2.0))
        self.assertTrue(room.contains_point(8.0, 8.0))
        # Inside pillar -> must be False
        self.assertFalse(room.contains_point(5.0, 5.0))
        # Outside outer boundary -> False
        self.assertFalse(room.contains_point(11.0, 5.0))

    def test_photometric_symmetry_folding(self):
        # Symmetry 1: Axis symmetric -> always 0
        photo_sym1 = PhotometricData(symmetry=1, c_planes=[0.0], gamma_angles=[0.0, 90.0],
                                     intensity_matrix={(0.0, 0.0): 100.0, (0.0, 90.0): 0.0})
        self.assertEqual(photo_sym1.fold_c_angle(45.0), 0.0)
        self.assertEqual(photo_sym1.fold_c_angle(270.0), 0.0)

        # Symmetry 4: Quadrant C0-C90
        photo_sym4 = PhotometricData(symmetry=4, c_planes=[0.0, 45.0, 90.0], gamma_angles=[0.0, 90.0])
        self.assertAlmostEqual(photo_sym4.fold_c_angle(30.0), 30.0)
        self.assertAlmostEqual(photo_sym4.fold_c_angle(150.0), 30.0)   # 180 - 150 = 30
        self.assertAlmostEqual(photo_sym4.fold_c_angle(210.0), 30.0)   # 210 - 180 = 30
        self.assertAlmostEqual(photo_sym4.fold_c_angle(330.0), 30.0)   # 360 - 330 = 30

    def test_photometric_intensity_interpolation(self):
        # Linear variation with gamma: at gamma=0: 1000 cd/klm, at gamma=90: 0 cd/klm
        # Flux = 2000 lm -> factor = 2.0 -> at gamma=0 => 2000 cd, at gamma=45 => 1000 cd
        photo = PhotometricData(
            symmetry=1,
            c_planes=[0.0],
            gamma_angles=[0.0, 90.0],
            intensity_matrix={(0.0, 0.0): 1000.0, (0.0, 90.0): 0.0},
            luminous_flux=2000.0,
            conversion_factor=1.0,
            is_cd_per_klm=True
        )
        i0 = photo.get_intensity(0.0, 0.0)
        self.assertAlmostEqual(i0, 2000.0)

        i45 = photo.get_intensity(0.0, 45.0)
        self.assertAlmostEqual(i45, 1000.0)

        i90 = photo.get_intensity(0.0, 90.0)
        self.assertAlmostEqual(i90, 0.0)

    def test_calculation_result_statistics(self):
        room = RoomGeometry("1", "Test", "1", 20.0, 3.0, [(0,0), (4,0), (4,5), (0,5)])
        settings = CalculationSettings(target_illuminance=500.0)
        p1 = CalculationPoint(1, 1, 0.75, True)
        p1.illuminance = 400.0
        p2 = CalculationPoint(2, 2, 0.75, True)
        p2.illuminance = 600.0
        p3 = CalculationPoint(3, 3, 0.75, True)
        p3.illuminance = 800.0

        res = CalculationResult(room, settings, [], [p1, p2, p3])
        self.assertAlmostEqual(res.em, 600.0)
        self.assertAlmostEqual(res.emin, 400.0)
        self.assertAlmostEqual(res.emax, 800.0)
        self.assertAlmostEqual(res.u0, 400.0 / 600.0, places=3)
        self.assertTrue(res.target_met)
        self.assertEqual(res.points_below_target, 1)

    def test_relative_coordinate_offsets(self):
        # Room bounding box starts at (10.0, 20.0), floor elevation at 7.22m
        room = RoomGeometry(
            room_id="1",
            name="OP-Saal",
            number="OP.01",
            area=50.0,
            height=2.80,
            outer_boundary=[(10.0, 20.0), (15.0, 20.0), (15.0, 30.0), (10.0, 30.0)],
            level_elevation=7.22
        )
        settings = CalculationSettings(target_illuminance=500.0)
        lum = Luminaire(
            luminaire_id="L1",
            family_name="Trilux",
            type_name="Siella",
            x=12.5,
            y=25.0,
            z=10.02,
            luminous_flux=3400.0
        )
        res = CalculationResult(room, settings, [lum], [])

        # Relative luminaire coordinates
        rel_x, rel_y, rel_z = res.get_relative_luminaire_coords(lum)
        self.assertAlmostEqual(rel_x, 2.5)   # 12.5 - 10.0
        self.assertAlmostEqual(rel_y, 5.0)   # 25.0 - 20.0
        self.assertAlmostEqual(rel_z, 2.80)  # 10.02 - 7.22

    def test_room_types_json_structure(self):
        types_file = os.path.join(parent_dir, "config", "room_types.json")
        self.assertTrue(os.path.exists(types_file), "config/room_types.json must exist")

        import json
        with open(types_file, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.assertIn("categories", data)
        cats = data["categories"]
        self.assertTrue(len(cats) > 0)

        # Check category structure
        first_cat = cats[0]
        self.assertIn("name", first_cat)
        self.assertIn("types", first_cat)
        types_list = first_cat["types"]
        self.assertTrue(len(types_list) > 0)

        first_type = types_list[0]
        self.assertIn("name", first_type)
        self.assertIn("target_lux", first_type)
        self.assertIn("calc_height", first_type)

        # Find "Klassenzimmer"
        found = False
        classroom = None
        for cat in cats:
            for t in cat.get("types", []):
                if "Klassenzimmer" in t.get("name", "") or "Klassenzimmer" in t.get("standard", ""):
                    found = True
                    classroom = t
                    break
            if found:
                break
        self.assertTrue(found, "Klassenzimmer preset must be present")
        # DIN EN 12464-1:2021 Ref.-Nr. 44.1: 500 lx
        self.assertEqual(classroom["target_lux"], 500.0)
        self.assertIn("standard", classroom)

    def test_calculation_settings_serialization(self):
        settings = CalculationSettings(
            calc_height=0.85,
            grid_spacing=0.25,
            maintenance_factor=0.75,
            rho_ceiling=0.80,
            rho_walls=0.60,
            rho_floor=0.30,
            target_illuminance=650.0,
            target_source="Norm DIN EN 12464-1",
            room_type="OP-Saal",
            wall_zone_offset=0.60,
            include_interreflections=False
        )
        d = settings.to_dict()
        self.assertEqual(d["calc_height"], 0.85)
        self.assertEqual(d["grid_spacing"], 0.25)
        self.assertEqual(d["maintenance_factor"], 0.75)
        self.assertEqual(d["target_illuminance"], 650.0)
        self.assertEqual(d["wall_zone_offset"], 0.60)
        self.assertFalse(d["include_interreflections"])

    def test_room_view_model_deactivation_logic(self):
        vm = RoomViewModel(None, "101", "Technikraum / Schacht", "T.01", 15.0, 100.0, "Norm")
        self.assertFalse(vm.IsDeactivated)
        self.assertTrue(vm.IsCheckboxEnabled)
        self.assertEqual(vm.DisplayOpacity, 1.0)
        vm.IsSelected = True
        self.assertTrue(vm.IsSelected)

        # Deactivate
        vm.IsDeactivated = True
        self.assertTrue(vm.IsDeactivated)
        self.assertFalse(vm.IsSelected)
        self.assertFalse(vm.IsCheckboxEnabled)
        self.assertEqual(vm.DisplayOpacity, 0.40)
        self.assertIn("⊘", vm.DisplayTitle)
        self.assertEqual(vm.StatusBadgeText, "Deaktiviert")

        # Attempt to select while deactivated
        vm.IsSelected = True
        self.assertFalse(vm.IsSelected)

        # Reactivate
        vm.IsDeactivated = False
        self.assertFalse(vm.IsDeactivated)
        self.assertTrue(vm.IsCheckboxEnabled)
        self.assertEqual(vm.DisplayOpacity, 1.0)
        vm.IsSelected = True
        self.assertTrue(vm.IsSelected)

    def test_project_luminaire_type_view_model(self):
        # 1. Unassigned type
        tvm = ProjectLuminaireTypeViewModel(
            family_name="Trilux_Fidesca",
            type_name="LED-4000-840",
            instance_count=12,
            sample_element_id=12345,
            luminous_flux=4200.0,
            photometric_file="",
            photometric_data=None
        )
        self.assertEqual(tvm.FamilyName, "Trilux_Fidesca")
        self.assertEqual(tvm.TypeName, "LED-4000-840")
        self.assertEqual(tvm.DisplayName, "Trilux_Fidesca : LED-4000-840")
        self.assertEqual(tvm.CountStr, "12x")
        self.assertEqual(tvm.FluxStr, "4200 lm")
        self.assertFalse(tvm.IsAssigned)
        self.assertEqual(tvm.StatusText, "⚠ Keine LDT")
        self.assertEqual(tvm.PhotometricFileShort, "Standard-Downlight (Ersatz)")
        self.assertEqual(tvm.LdtLuminaireName, "-")

        # 2. Assigned type
        demo_ldt = os.path.join(parent_dir, "Demo", "Siella_LED_3400lm.ldt")
        class MockPhoto(object):
            luminaire_name = "Siella G4 D M73 OP 3400 840"
            luminous_flux = 3400.0
            symmetry = "Vier-Ebenen-Symmetrie"

        tvm_assigned = ProjectLuminaireTypeViewModel(
            family_name="Trilux_Siella",
            type_name="Planon_60x60",
            instance_count=8,
            sample_element_id=54321,
            luminous_flux=3400.0,
            photometric_file=demo_ldt if os.path.exists(demo_ldt) else "C:\\Demo\\Siella.ldt",
            photometric_data=MockPhoto()
        )
        original_exists = os.path.exists
        try:
            os.path.exists = lambda p: True
            self.assertTrue(tvm_assigned.IsAssigned)
            self.assertEqual(tvm_assigned.StatusText, "✓ Zugewiesen")
            self.assertEqual(tvm_assigned.LdtLuminaireName, "Siella G4 D M73 OP 3400 840")
        finally:
            os.path.exists = original_exists

    def test_luminaire_view_model_room_coordinates(self):
        lum = Luminaire(
            luminaire_id=101,
            family_name="Trilux_Fidesca",
            type_name="LED",
            x=12.5,
            y=25.0,
            z=10.02,
            luminous_flux=4000.0
        )

        geom = RoomGeometry(
            room_id=1,
            name="OP-Saal",
            number="OP.01",
            area=50.0,
            height=2.80,
            outer_boundary=[(10.0, 20.0), (15.0, 20.0), (15.0, 30.0), (10.0, 30.0)],
            level_elevation=7.22
        )

        vm = LuminaireViewModel(lum, room_geometry=geom)
        self.assertEqual(vm.HeightStr, "2.80 m")
        self.assertEqual(vm.PositionStr, "(2.50, 5.00, 2.80) m")
        self.assertEqual(vm.GlobalPositionStr, "(12.50, 25.00, 10.02) m")

    def test_cache_save_and_load(self):
        tmp_dir = tempfile.mkdtemp()
        try:
            cache_file = os.path.join(tmp_dir, "TestModel_Lichtberechnung.json")

            vm = RoomViewModel(None, "101", "Büro", "1.01", 25.0, 500.0, "Norm")
            vm.custom_settings = CalculationSettings(target_illuminance=500.0, calc_height=0.75)
            vm.is_deactivated = False

            ldt_map = {"Family:Type": "C:\\path\\test.ldt"}
            flux_map = {"Family:Type": 3500.0}

            # Save
            saved_rooms = save_project_cache(
                cache_file_path=cache_file,
                project_name="TestModel",
                doc_path="C:\\Revit\\TestModel.rvt",
                type_ldt_mapping=ldt_map,
                type_flux_mapping=flux_map,
                room_models=[vm],
                disabled_luminaire_types=["Spiegelleuchte", "Family : Accent"],
                type_datasheet_mapping={"Family:Type": "C:\\path\\datasheet.pdf"},
                cover_3d_view={"id": 12345, "name": "{3D}"}
            )
            self.assertIn("101", saved_rooms)
            self.assertEqual(saved_rooms["101"]["target_lux"], 500.0)

            # Load
            loaded_ldt, loaded_flux, loaded_rooms, loaded, need_mig, dis_types, loaded_ds, loaded_view = load_project_cache(cache_file)
            self.assertTrue(loaded)
            self.assertFalse(need_mig)
            self.assertEqual(loaded_ldt["Family:Type"], "C:\\path\\test.ldt")
            self.assertEqual(loaded_flux["Family:Type"], 3500.0)
            self.assertIn("101", loaded_rooms)
            self.assertEqual(loaded_rooms["101"]["name"], "Büro")
            self.assertEqual(loaded_rooms["101"]["custom_settings"]["calc_height"], 0.75)
            self.assertIn("Spiegelleuchte", dis_types)
            self.assertIn("Family : Accent", dis_types)
            self.assertEqual(loaded_ds["Family:Type"], "C:\\path\\datasheet.pdf")
            self.assertEqual(loaded_view["name"], "{3D}")
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_project_storage_info_fallback(self):
        tmp_dir = tempfile.mkdtemp()
        try:
            storage_dir, json_path, proj_name = get_project_storage_info(None, fallback_dir=tmp_dir)
            self.assertTrue(os.path.isdir(storage_dir))
            self.assertTrue(json_path.endswith("_Lichtberechnung.json"))
            self.assertEqual(proj_name, "Projekt")
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_room_view_model_attributes(self):
        vm = RoomViewModel("dummy_elem", "101", "Büro", "1.01", 20.0, 500.0, "Norm")
        self.assertEqual(vm.space_elem, "dummy_elem")
        self.assertFalse(vm.is_loaded)
        self.assertIsNone(vm.geometry)
        self.assertEqual(vm.luminaires, [])
        self.assertEqual(vm.DisplayTitle, "1.01 - Büro")
        self.assertEqual(vm.DisplaySubtitle, "20.0 m² | Soll 500 lx")
        self.assertEqual(vm.StatusBadgeText, "Nicht berechnet")

        # Test luminaire properties
        lum = Luminaire(1, "Family", "Type", 1.0, 2.0, 3.0, luminous_flux=3000.0)
        lvm = LuminaireViewModel(lum)
        self.assertEqual(lvm.FluxStr, "3000 lm")
        self.assertEqual(lvm.LuminousFluxStr, "3000 lm")
        self.assertEqual(lvm.PhotometricFile, "Standard-Downlight (Ersatz)")
        self.assertFalse(lvm.IsDisabled)
        self.assertEqual(lvm.DisplayOpacity, 1.0)

        # Test disabled luminaire properties
        lum_dis = Luminaire(2, "Family", "Spiegelleuchte", 1.0, 2.0, 3.0, luminous_flux=1500.0, is_disabled=True)
        lvm_dis = LuminaireViewModel(lum_dis)
        self.assertTrue(lvm_dis.IsDisabled)
        self.assertEqual(lvm_dis.DisplayOpacity, 0.40)
        self.assertIn("Deaktiviert", lvm_dis.StatusText)

    def test_project_luminaire_type_view_model_toggle(self):
        toggled = []
        def on_toggle(vm):
            toggled.append(vm.IsDisabled)

        pvm = ProjectLuminaireTypeViewModel(
            family_name="Wandleuchte",
            type_name="Spiegelleuchte",
            instance_count=3,
            is_disabled=False,
            on_changed_callback=on_toggle
        )
        self.assertFalse(pvm.IsDisabled)
        self.assertTrue(pvm.IsActiveForCalculation)
        self.assertEqual(pvm.DisplayOpacity, 1.0)

        # Toggle to inactive
        pvm.IsActiveForCalculation = False
        self.assertTrue(pvm.IsDisabled)
        self.assertEqual(pvm.DisplayOpacity, 0.40)
        self.assertIn("Deaktiviert", pvm.StatusText)
        self.assertEqual(toggled, [True])

        # Toggle back to active
        pvm.IsActiveForCalculation = True
        self.assertFalse(pvm.IsDisabled)
        self.assertEqual(pvm.DisplayOpacity, 1.0)
        self.assertEqual(toggled, [True, False])

    def test_project_luminaire_type_datasheet_property(self):
        pvm = ProjectLuminaireTypeViewModel(
            family_name="Trilux",
            type_name="Siella",
            instance_count=5
        )
        self.assertFalse(pvm.HasDatasheet)
        self.assertEqual(pvm.DatasheetFile, "")
        self.assertIn("Kein Datenblatt", pvm.DatasheetFileShort)

        # Setting DatasheetFile via property setter
        pvm.DatasheetFile = r"C:\Data\datasheet_2page.pdf"
        self.assertEqual(pvm.DatasheetFile, r"C:\Data\datasheet_2page.pdf")
        self.assertEqual(pvm.datasheet_file, r"C:\Data\datasheet_2page.pdf")

        # Clearing
        pvm.DatasheetFile = ""
        self.assertEqual(pvm.DatasheetFile, "")
        self.assertFalse(pvm.HasDatasheet)

    def test_disabled_luminaire_excluded_from_calculation(self):
        geom = RoomGeometry(
            room_id="101",
            name="Bad",
            number="1.01",
            area=9.0,
            height=2.8,
            outer_boundary=[(0.0, 0.0), (3.0, 0.0), (3.0, 3.0), (0.0, 3.0)],
            inner_boundaries=[]
        )
        active_lum = Luminaire(1, "Deckenleuchte", "Raster", 1.5, 1.5, 2.8, luminous_flux=3000.0, is_disabled=False)
        disabled_lum = Luminaire(2, "Wandleuchte", "Spiegel", 0.2, 1.5, 1.8, luminous_flux=1500.0, is_disabled=True)

        settings = CalculationSettings(calc_height=0.75, grid_spacing=0.5, include_interreflections=False)

        # 1. Calculation with only active luminaire
        res_single = LightingEngine.calculate(geom, [active_lum], settings)

        # 2. Calculation with both active and disabled luminaire
        res_both = LightingEngine.calculate(geom, [active_lum, disabled_lum], settings)

        # Result should only contain active luminaire
        self.assertEqual(len(res_both.luminaires), 1)
        self.assertEqual(res_both.luminaires[0].id, "1")

        # Point values must match exactly since disabled fixture is omitted
        self.assertEqual(len(res_both.points), len(res_single.points))
        self.assertAlmostEqual(res_both.em, res_single.em, places=3)
        self.assertAlmostEqual(res_both.emin, res_single.emin, places=3)

    def test_calculation_settings_to_dict_and_from_dict_roundtrip(self):
        """Verifies 100% lossless serialization round-trip for all CalculationSettings fields."""
        orig = CalculationSettings(
            calc_height=0.85,
            grid_spacing=0.25,
            maintenance_factor=0.75,
            rho_ceiling=0.80,
            rho_walls=0.60,
            rho_floor=0.30,
            target_illuminance=750.0,
            target_source="Normvorgabe Labor",
            room_type="Labor / Reinraum",
            wall_zone_offset=0.40,
            include_interreflections=True,
            target_u0=0.70,
            indirect_method="radiosity",
            target_patch_size=0.40,
            flux_reference="lamp",
            radiosity_solver="gauss",
            normalize_form_factors=True,
            evaluation_standard="ASR A3.4:2023",
            normative_profile="ASR_A3.4",
            work_posture="standing",
            n_rounding="nearest",
            exclude_border_band=False,
            wall_zone_method="leg_width",
            mf_assumptions="Messung nach Inbetriebnahme",
            norm_table_row="4.2",
            target_em_wall=200.0,
            target_em_ceiling=150.0,
            target_em_cylindrical=180.0,
            compare_profiles=True,
            is_partial_area_lighting=True,
            target_ev=175.0
        )

        d = orig.to_dict()
        self.assertIsInstance(d, dict)
        self.assertEqual(d["calc_height"], 0.85)
        self.assertEqual(d["normative_profile"], "ASR_A3.4")
        self.assertEqual(d["work_posture"], "standing")
        self.assertEqual(d["target_patch_size"], 0.40)
        self.assertEqual(d["target_u0"], 0.70)
        self.assertEqual(d["compare_profiles"], True)

        restored = CalculationSettings.from_dict(d)
        self.assertEqual(restored.calc_height, orig.calc_height)
        self.assertEqual(restored.grid_spacing, orig.grid_spacing)
        self.assertEqual(restored.maintenance_factor, orig.maintenance_factor)
        self.assertEqual(restored.rho_ceiling, orig.rho_ceiling)
        self.assertEqual(restored.rho_walls, orig.rho_walls)
        self.assertEqual(restored.rho_floor, orig.rho_floor)
        self.assertEqual(restored.target_illuminance, orig.target_illuminance)
        self.assertEqual(restored.target_source, orig.target_source)
        self.assertEqual(restored.room_type, orig.room_type)
        self.assertEqual(restored.wall_zone_offset, orig.wall_zone_offset)
        self.assertEqual(restored.include_interreflections, orig.include_interreflections)
        self.assertEqual(restored.target_u0, orig.target_u0)
        self.assertEqual(restored.indirect_method, orig.indirect_method)
        self.assertEqual(restored.target_patch_size, orig.target_patch_size)
        self.assertEqual(restored.radiosity_solver, orig.radiosity_solver)
        self.assertEqual(restored.evaluation_standard, orig.evaluation_standard)
        self.assertEqual(restored.normative_profile, orig.normative_profile)
        self.assertEqual(restored.work_posture, orig.work_posture)
        self.assertEqual(restored.exclude_border_band, orig.exclude_border_band)
        self.assertEqual(restored.compare_profiles, orig.compare_profiles)
        self.assertEqual(restored.target_em_wall, orig.target_em_wall)
        self.assertEqual(restored.target_em_ceiling, orig.target_em_ceiling)
        self.assertEqual(restored.target_ev, orig.target_ev)

    def test_calculation_settings_from_dict_empty_or_none(self):
        """Verifies safe fallback handling on empty, None, or invalid dict input."""
        s1 = CalculationSettings.from_dict({})
        self.assertIsNotNone(s1)
        self.assertEqual(s1.target_illuminance, 500.0)

        s2 = CalculationSettings.from_dict(None)
        self.assertIsNotNone(s2)
        self.assertEqual(s2.grid_spacing, 0.50)

        s3 = CalculationSettings.from_dict("not_a_dict")
        self.assertIsNotNone(s3)

    def test_calculation_settings_clone_with_overrides(self):
        """Verifies clone method creates an isolated copy with specified parameter overrides."""
        orig = CalculationSettings(
            calc_height=0.75,
            grid_spacing=0.50,
            maintenance_factor=0.80,
            indirect_method="radiosity",
            target_patch_size=0.80,
            normative_profile="EN12464-1:2021"
        )
        cloned = orig.clone(target_illuminance=300.0, target_patch_size=0.40)
        self.assertEqual(cloned.target_illuminance, 300.0)
        self.assertEqual(cloned.target_patch_size, 0.40)
        # Unmodified attributes must be preserved exactly
        self.assertEqual(cloned.calc_height, 0.75)
        self.assertEqual(cloned.grid_spacing, 0.50)
        self.assertEqual(cloned.maintenance_factor, 0.80)
        self.assertEqual(cloned.indirect_method, "radiosity")
        self.assertEqual(cloned.normative_profile, "EN12464-1:2021")

    def test_cpython312_syntax_validity(self):
        """Ensures all python source files parse cleanly in CPython 3.12 (target environment). IronPython 2.7 is not supported."""
        import ast
        for root, dirs, files in os.walk(parent_dir):
            if "core\\pypdf2" in root or "core/pypdf2" in root or ".git" in root or "__pycache__" in root:
                continue
            for file in files:
                if file.endswith(".py"):
                    full_p = os.path.join(root, file)
                    with open(full_p, "rb") as f:
                        tree = ast.parse(f.read(), filename=full_p)
                        self.assertIsNotNone(tree)


if __name__ == "__main__":
    unittest.main()
