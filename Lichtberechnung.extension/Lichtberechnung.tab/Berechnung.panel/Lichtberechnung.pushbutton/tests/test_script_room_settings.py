# -*- coding: utf-8 -*-
"""
tests/test_script_room_settings.py
Phase 2.4 (PLAN.md): Mehrfachberechnung mit Einstellungen je Raum.

script.py wird mit Ersatzmodulen für System (WPF) und pyrevit geladen; das Fenster
wird ohne XAML erzeugt, Steuerelemente sind einfache Platzhalter. Geprüft wird die
Logik, mit der "Alle berechnen" jedem Raum seinen Raumtyp und seine Anforderungen
zuordnet, statt die Einstellungen des gerade geöffneten Raums zu übernehmen.
"""

import copy
import os
import sys
import types
import unittest
import importlib.util

try:
    from unittest import mock
except ImportError:  # pragma: no cover
    mock = None

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
SCRIPT_PATH = os.path.join(parent_dir, "script.py")

OFFICE = u"Schreiben, Lesen, Datenverarbeitung (Standard-Büro)"
CORRIDOR = u"Verkehrsflächen und Flure"
WC = u"Garderoben, Waschräume & Toiletten/WC"
CLASSROOM = u"Unterrichtsräume (Grund- u. weiterführende Schulen)"
STORAGE = u"Vorrats- und Lagerräume"


# ------------------------------------------------------------------------------
# Ersatzmodule
# ------------------------------------------------------------------------------

class _ObservableList(list):
    def Add(self, item):
        self.append(item)

    @property
    def Count(self):
        return len(self)


class _ObservableCollectionFactory(object):
    def __getitem__(self, _type):
        return _ObservableList


class _Named(object):
    """Brushes.Red, Visibility.Visible, ... liefern einfach ihren Namen."""
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return name


class _Control(object):
    """Platzhalter für TextBox, ComboBox, CheckBox, ProgressBar usw."""
    def __init__(self):
        self.Text = u""
        self.IsChecked = None
        self.ItemsSource = None
        self.SelectedItem = None
        self._index = -1
        self.Value = 0
        self.Visibility = None

    @property
    def SelectedIndex(self):
        return self._index

    @SelectedIndex.setter
    def SelectedIndex(self, idx):
        self._index = idx
        items = list(self.ItemsSource or [])
        self.SelectedItem = items[idx] if 0 <= idx < len(items) else None


def _stub_modules(alerts):
    system = types.ModuleType("System")
    system.Object = object
    collections = types.ModuleType("System.Collections")
    object_model = types.ModuleType("System.Collections.ObjectModel")
    object_model.ObservableCollection = _ObservableCollectionFactory()
    windows = types.ModuleType("System.Windows")
    windows.Visibility = _Named()
    media = types.ModuleType("System.Windows.Media")
    media.Brushes = _Named()
    media.Color = _Named()
    winforms = types.ModuleType("System.Windows.Forms")
    winforms.Application = types.SimpleNamespace(DoEvents=lambda: None)
    system.Collections = collections
    collections.ObjectModel = object_model
    system.Windows = windows
    windows.Media = media
    windows.Forms = winforms

    pyrevit = types.ModuleType("pyrevit")
    forms = types.ModuleType("pyrevit.forms")

    class WPFWindow(object):
        def __init__(self, *args, **kwargs):
            pass

    def alert(msg, *args, **kwargs):
        alerts.append((msg, kwargs.get("title")))

    forms.WPFWindow = WPFWindow
    forms.alert = alert
    pyrevit.forms = forms
    pyrevit.revit = types.SimpleNamespace(doc=None)
    pyrevit.DB = types.SimpleNamespace()
    pyrevit.UI = types.SimpleNamespace()

    return {
        "System": system,
        "System.Collections": collections,
        "System.Collections.ObjectModel": object_model,
        "System.Windows": windows,
        "System.Windows.Media": media,
        "System.Windows.Forms": winforms,
        "pyrevit": pyrevit,
        "pyrevit.forms": forms,
    }


ALERTS = []
MODEL = {}
_patcher = None
script = None


def setUpModule():
    global _patcher, script
    if mock is None:  # pragma: no cover
        raise unittest.SkipTest("unittest.mock nicht verfügbar")
    # script.py entfernt beim Laden core.*, ui.*, revit_adapter.* aus sys.modules;
    # patch.dict stellt den vorherigen Zustand für die übrigen Tests wieder her.
    _patcher = mock.patch.dict(sys.modules, _stub_modules(ALERTS))
    _patcher.start()
    if parent_dir not in sys.path:
        sys.path.insert(0, parent_dir)
    spec = importlib.util.spec_from_file_location("lichtberechnung_script", SCRIPT_PATH)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)


def tearDownModule():
    if _patcher is not None:
        _patcher.stop()


def _make_window():
    class _TestWindow(script.LichtberechnungWindow):
        def __init__(self):
            pass  # kein XAML, keine Revit-Daten

        def __getattr__(self, name):
            # Steuerelemente (TxtX, CboX, ...) werden bei Bedarf angelegt
            if name[:1].isupper():
                ctl = _Control()
                object.__setattr__(self, name, ctl)
                return ctl
            raise AttributeError(name)

        # Revit / Dateisystem / Darstellung ausblenden
        def ensure_room_loaded(self, room_vm):
            # "Revit-Modell" des Tests: MODEL[room_id] = (geometry, luminaires)
            if room_vm.geometry is None and room_vm.Id in MODEL:
                geo, lums = MODEL[room_vm.Id]
                room_vm.geometry = geo
                room_vm.luminaires = [copy.copy(l) for l in lums]
            room_vm.is_loaded = True

        def save_cache(self, force=False):
            self.saved = True

        def refresh_room_list(self, preserve_selection=True):
            pass

        def refresh_multi_room_grid(self):
            pass

        def display_result(self, result):
            self.displayed = result

        def is_type_disabled(self, fam, typ):
            return False

    w = _TestWindow()
    w.doc = None
    w.room_models = []
    w.active_room_vm = None
    w.calculation_results = {}
    w.luminaire_catalog = []
    w._is_dirty = False
    w._suppress_category_event = False
    w._loading_room_inputs = False
    w.tool_settings = script.load_tool_settings(parent_dir)
    w.revit_actions = script.RevitActionQueue()  # ohne Revit: läuft sofort
    w.load_configurations()
    w.CboNormProfile.SelectedIndex = 0      # DIN EN 12464-1
    w.CboGridSpacing.SelectedIndex = 3      # 1,00 m (schnell)
    w.CboPatchSize.SelectedIndex = 2        # 1,20 m (schnell)
    w.TxtReflectances.Text = u"70 / 50 / 20"
    return w


def _select_type(w, type_name):
    hit = script.find_type_by_name(w.room_type_catalog, None, type_name)
    w.CboMainCategory.SelectedIndex = hit[0]
    w.update_subcategories_for_main_category(apply_inputs=False)
    w.CboSubCategory.SelectedIndex = hit[1]
    w.apply_preset_to_inputs(w.CboSubCategory.SelectedItem)
    return hit


def _room(name, number, target_lux=500.0, source=u"Standard"):
    vm = script.RoomViewModel(None, "id-" + number, name, number, 12.0, target_lux, source)
    geo = script.RoomGeometry("id-" + number, name, number, 12.0, 2.8,
                              [(0, 0), (4, 0), (4, 3), (0, 3)])
    photo = script.LDTParser.create_synthetic_downlight(flux=2500.0)
    lums = []
    for i, x in enumerate((1.0, 3.0)):
        lum = script.Luminaire("%s-L%d" % (number, i), "F", "T", x, 1.5, 2.8)
        lum.set_photometry(photo)
        lums.append(lum)
    vm.geometry = geo
    vm.luminaires = lums
    vm.is_loaded = True
    MODEL[vm.Id] = (geo, lums)
    return vm


class TestBuildSettingsForRoom(unittest.TestCase):

    def setUp(self):
        del ALERTS[:]
        self.w = _make_window()
        _select_type(self.w, OFFICE)
        self.ui = self.w.get_current_settings()

    def test_ui_shows_office_requirements(self):
        self.assertEqual(self.ui.room_type, OFFICE)
        self.assertAlmostEqual(self.ui.target_illuminance, 500.0)
        self.assertEqual(self.ui.norm_table_row, "34.2")

    def test_corridor_gets_its_own_requirements(self):
        vm = _room(u"Flur", "1.01")
        s = self.w.build_settings_for_room(vm, self.ui)
        self.assertEqual(s.room_type, CORRIDOR)
        self.assertAlmostEqual(s.target_illuminance, 100.0)
        self.assertAlmostEqual(s.target_u0, 0.40)
        self.assertEqual(s.norm_table_row, "VERK.FLUR")
        self.assertAlmostEqual(s.calc_height, 0.0)
        self.assertEqual(s.work_posture, "traffic")
        self.assertFalse(s.requirements_verified)
        # Methodenoptionen aus dem Fenster bleiben erhalten
        self.assertAlmostEqual(s.target_patch_size, self.ui.target_patch_size)
        self.assertEqual(s.indirect_method, self.ui.indirect_method)
        # UI-Einstellungen des aktiven Raums nicht verändert
        self.assertAlmostEqual(self.ui.target_illuminance, 500.0)
        # Raumtyp wird am Raum gemerkt (Name, nicht nur Index)
        self.assertEqual(vm.saved_subcategory_name, CORRIDOR)
        self.assertFalse(vm.room_type_missing)

    def test_legacy_default_type_replaced_by_name_match(self):
        # ältere Projektdateien: jeder angeklickte Raum stand auf 'Unterrichtsräume' (0, 0)
        vm = _room(u"WC Damen", "1.07")
        vm.saved_category_idx, vm.saved_subcategory_idx = 0, 0
        vm.custom_settings = script.CalculationSettings(target_illuminance=500.0, room_type=CLASSROOM)
        s = self.w.build_settings_for_room(vm, self.ui)
        self.assertEqual(s.room_type, WC)
        self.assertAlmostEqual(s.target_illuminance, 200.0)
        self.assertEqual(s.norm_table_row, "PAUSE.SANITAER")

    def test_user_target_kept_for_same_room_type(self):
        vm = _room(u"Büro", "2.05")
        vm.custom_settings = script.CalculationSettings(
            target_illuminance=750.0, target_u0=0.70, room_type=OFFICE, calc_height=0.80)
        s = self.w.build_settings_for_room(vm, self.ui)
        self.assertAlmostEqual(s.target_illuminance, 750.0)
        self.assertAlmostEqual(s.target_u0, 0.70)
        self.assertAlmostEqual(s.calc_height, 0.80)
        self.assertEqual(s.norm_table_row, "34.2")

    def test_stored_type_name_wins_over_room_name(self):
        vm = _room(u"Büro", "0.12")
        vm.saved_category_name = u"Lager- und Kühlräume"
        vm.saved_subcategory_name = STORAGE
        s = self.w.build_settings_for_room(vm, self.ui)
        self.assertEqual(s.room_type, STORAGE)

    def test_revit_parameter_target_kept(self):
        vm = _room(u"Flur", "1.02", target_lux=150.0, source=u"Revit-Parameter 'Beleuchtungsstärke'")
        s = self.w.build_settings_for_room(vm, self.ui)
        self.assertEqual(s.room_type, CORRIDOR)
        self.assertAlmostEqual(s.target_illuminance, 150.0)
        self.assertTrue(s.target_source.startswith(u"Revit"))

    def test_room_without_type_is_skipped(self):
        vm = _room(u"Raum 7", "0.07")
        self.assertIsNone(self.w.build_settings_for_room(vm, self.ui))
        self.assertIsNone(vm.custom_settings)

    def test_active_room_uses_ui_settings(self):
        vm = _room(u"Raum 7", "0.07")
        self.w.active_room_vm = vm
        self.assertIs(self.w.build_settings_for_room(vm, self.ui), self.ui)
        self.w.CboSubCategory.SelectedIndex = -1
        self.assertIsNone(self.w.build_settings_for_room(vm, self.ui))

    def test_asr_profile(self):
        self.w.CboNormProfile.SelectedIndex = 1
        _select_type(self.w, OFFICE)
        ui = self.w.get_current_settings()
        s = self.w.build_settings_for_room(_room(u"Flur", "1.03"), ui)
        self.assertEqual(s.normative_profile, "ASR_A3.4")
        self.assertEqual(s.norm_table_row, "1.1")

    def test_corridor_preset_keeps_floor_level(self):
        _select_type(self.w, CORRIDOR)
        self.assertEqual(self.w.TxtCalcHeight.Text, "0.0")
        self.assertEqual(self.w.CboWorkPosture.SelectedIndex, 2)
        s = self.w.get_current_settings()
        self.assertAlmostEqual(s.calc_height, 0.0)
        self.assertEqual(s.norm_table_row, "VERK.FLUR")


class TestCalculateAll(unittest.TestCase):

    def test_each_room_evaluated_against_its_room_type(self):
        del ALERTS[:]
        w = _make_window()
        office = _room(u"Büro", "2.01")
        corridor = _room(u"Flur", "2.02")
        unknown = _room(u"Raum 7", "2.07")
        w.room_models = [office, corridor, unknown]
        w.active_room_vm = office
        _select_type(w, OFFICE)

        w.OnCalculateClick(None, None, target_rooms=[office, corridor, unknown])

        self.assertIn(office.Id, w.calculation_results)
        self.assertIn(corridor.Id, w.calculation_results)
        self.assertNotIn(unknown.Id, w.calculation_results)

        r_office = w.calculation_results[office.Id]
        r_corr = w.calculation_results[corridor.Id]
        self.assertEqual(r_office.settings.room_type, OFFICE)
        self.assertAlmostEqual(r_office.settings.target_illuminance, 500.0)
        self.assertAlmostEqual(r_office.evaluation_areas["walls"].target_em, 150.0)
        self.assertEqual(r_corr.settings.room_type, CORRIDOR)
        self.assertAlmostEqual(r_corr.settings.target_illuminance, 100.0)
        self.assertAlmostEqual(r_corr.evaluation_areas["walls"].target_em, 50.0)
        self.assertTrue(any(u"Vorschlagswerte" in m for m in r_corr.warnings))

        # Raumtyp am Raum gespeichert, Raum ohne Typ gemeldet
        self.assertEqual(office.saved_subcategory_name, OFFICE)
        self.assertEqual(corridor.saved_subcategory_name, CORRIDOR)
        self.assertAlmostEqual(corridor.target_lux, 100.0)
        self.assertTrue(any(u"Kein Raumtyp" in m and u"Raum 7" in m for m, _t in ALERTS))
        self.assertIn(u"ohne Raumtyp", w.TxtStatus.Text)
        self.assertIs(w.displayed, office.result)


class TestCalculateChangedAndCancel(unittest.TestCase):

    def setUp(self):
        del ALERTS[:]
        self.w = _make_window()
        self.office = _room(u"Büro", "3.01")
        self.corridor = _room(u"Flur", "3.02")
        self.w.room_models = [self.office, self.corridor]
        self.w.active_room_vm = self.office
        _select_type(self.w, OFFICE)

    def test_only_changed_rooms_are_recalculated(self):
        w = self.w
        w.OnCalculateChangedClick(None, None)          # nichts berechnet -> beide rechnen
        first_office = self.office.result
        first_corr = self.corridor.result
        self.assertIsNotNone(first_office)
        self.assertIsNotNone(first_corr)

        del ALERTS[:]
        w.OnCalculateChangedClick(None, None)          # nichts geändert
        self.assertIs(self.office.result, first_office)
        self.assertIs(self.corridor.result, first_corr)
        self.assertTrue(any(t == u"Aktuell" for _m, t in ALERTS))

        # Leuchte im Flur im "Modell" gedreht -> nur der Flur wird neu berechnet
        geo, lums = MODEL[self.corridor.Id]
        lums[0].rotation = 45.0
        w.OnCalculateChangedClick(None, None)
        self.assertIs(self.office.result, first_office)
        self.assertIsNot(self.corridor.result, first_corr)
        self.assertFalse(self.corridor.result.is_outdated)

    def test_cancel_stops_calculation(self):
        w = self.w
        forms_app = script.System.Windows.Forms.Application
        original = forms_app.DoEvents

        def _click_cancel():
            w.OnCancelCalculationClick(None, None)
        forms_app.DoEvents = _click_cancel
        try:
            w.OnCalculateClick(None, None, target_rooms=[self.office, self.corridor])
        finally:
            forms_app.DoEvents = original
        self.assertIsNone(self.office.result)
        self.assertIsNone(self.corridor.result)
        self.assertIn(u"abgebrochen", w.TxtStatus.Text)
        self.assertTrue(w.BtnCalculate.IsEnabled)


class TestPhotometryAssignment(unittest.TestCase):
    """PLAN.md 3.3: Reihenfolge Einzelleuchte > Typ > Revit-Typparameter > Katalog (nur auto_assign)."""

    def setUp(self):
        import shutil
        import tempfile
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.w = _make_window()
        self.w.ldt_library = script.LdtLibrary(self.tmp, script.cur_dir,
                                               {"ldt_library_paths": [], "copy_files_to_project": True})
        self.w.type_ldt_mapping = {}
        self.w.type_flux_mapping = {}
        self.w.disabled_luminaire_types = set()
        self.demo = os.path.join(script.cur_dir, "Demo")

    def _lum(self, revit_file=u""):
        return script.Luminaire("L1", u"Hersteller Panel", u"P-4000", 1.0, 1.0, 2.8, photometric_file=revit_file)

    def test_no_silent_name_guessing(self):
        self.w.luminaire_catalog = [{"family_pattern": ".*Panel.*", "type_pattern": ".*",
                                     "ldt_file": "35470.ldt"}]
        lum = self._lum()
        self.w.match_luminaire_photometric(lum)
        self.assertEqual(lum.photometric_file, u"")      # Ersatz-Downlight, nicht geraten
        self.w.luminaire_catalog[0]["auto_assign"] = True
        lum = self._lum()
        self.w.match_luminaire_photometric(lum)
        self.assertEqual(os.path.basename(lum.photometric_file), "35470.ldt")

    def test_revit_type_parameter_then_type_mapping_then_single(self):
        self.w.luminaire_catalog = []
        lum = self._lum(revit_file=u"39814.ldt")           # Typparameter "LDT-Datei"
        self.w.match_luminaire_photometric(lum)
        self.assertEqual(os.path.basename(lum.photometric_file), "39814.ldt")

        adopted = self.w.adopt_photometry_file(os.path.join(self.demo, "35470.ldt"))
        self.w.set_type_mapping(self.w.type_ldt_mapping, u"Hersteller Panel", u"P-4000", adopted)
        self.assertEqual(self.w.type_ldt_mapping[u"P-4000"], "LDT/35470.ldt")
        self.assertEqual(self.w.type_ldt_mapping[u"Hersteller Panel : P-4000"], "LDT/35470.ldt")
        lum = self._lum(revit_file=u"39814.ldt")
        self.w.match_luminaire_photometric(lum)
        self.assertEqual(os.path.basename(lum.photometric_file), "35470.ldt")

        single = self.w.adopt_photometry_file(os.path.join(self.demo, "2005.2575.ldt"))
        self.w.type_ldt_mapping[self.w._single_luminaire_key("L1")] = self.w.ldt_library.to_stored(single)
        lum = self._lum()
        self.w.match_luminaire_photometric(lum)
        self.assertEqual(os.path.basename(lum.photometric_file), "2005.2575.ldt")


if __name__ == "__main__":
    unittest.main()


class _FakeWriteReport(object):
    def __init__(self, n):
        self.rooms_written = n
        self.ok = True

    def message_lines(self):
        return [u"{} Räume aktualisiert (0 Werte).".format(self.rooms_written)]


class TestWriteResultsToRevit(unittest.TestCase):
    """PLAN.md 3.2: Ergebnisse über die Aktionswarteschlange in die MEP-Räume schreiben."""

    def setUp(self):
        del ALERTS[:]
        self.w = _make_window()
        self.office = _room(u"Büro", "4.01")
        self.corridor = _room(u"Flur", "4.02")
        self.office.space_elem = "ELEM-4.01"
        self.corridor.space_elem = "ELEM-4.02"
        self.w.room_models = [self.office, self.corridor]
        self.w.active_room_vm = self.office
        _select_type(self.w, OFFICE)
        self.calls = []

        def _fake_write(doc, entries, DB):
            self.calls.append(entries)
            return _FakeWriteReport(len(entries))
        self._patch = mock.patch.object(script, "write_room_results", _fake_write)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()

    def test_nothing_calculated(self):
        self.w.OnWriteToRevitClick(None, None)
        self.assertEqual(self.calls, [])
        self.assertTrue(any(u"keine berechneten" in m for m, _t in ALERTS))

    def test_writes_calculated_rooms_with_configured_names(self):
        self.w.OnCalculateClick(None, None, target_rooms=[self.office, self.corridor])
        del ALERTS[:]
        self.w.OnWriteToRevitClick(None, None)
        self.assertEqual(len(self.calls), 1)
        entries = self.calls[0]
        self.assertEqual([e[0] for e in entries], ["ELEM-4.01", "ELEM-4.02"])
        values = dict((name, value) for name, _k, value in entries[1][2])
        self.assertAlmostEqual(values[u"LB_Em_Soll"], 100.0)
        self.assertEqual(values[u"LB_Raumtyp"], CORRIDOR)
        self.assertIn(values[u"LB_Status"], (u"Erfüllt", u"Nicht erfüllt"))
        self.assertTrue(any(u"2 Räume aktualisiert" in m for m, _t in ALERTS))
        self.assertIn(u"geschrieben", self.w.TxtStatus.Text)

    def test_checked_rooms_only(self):
        self.w.OnCalculateClick(None, None, target_rooms=[self.office, self.corridor])
        self.corridor.IsSelected = True
        self.w.OnWriteToRevitClick(None, None)
        self.assertEqual([e[0] for e in self.calls[0]], ["ELEM-4.02"])

    def test_auto_write_after_calculation(self):
        self.w.tool_settings["write_results_after_calculation"] = True
        del ALERTS[:]
        self.w.OnCalculateClick(None, None, target_rooms=[self.corridor])
        self.assertEqual([e[0] for e in self.calls[0]], ["ELEM-4.02"])
        # stiller Modus: keine Meldung, wenn alles geschrieben wurde
        self.assertFalse(any(t == u"Ergebnisse in Revit schreiben" for _m, t in ALERTS))


class TestMergeReport(unittest.TestCase):
    """PLAN.md 4.2: Zusammengeführter Stand wird ins Fenster übernommen."""

    def test_mappings_taken_over_and_rooms_of_others_reported(self):
        w = _make_window()
        office = _room(u"Büro", "5.01")
        w.room_models = [office]
        w.type_ldt_mapping = {}
        w._apply_merge_report({
            "base": {"room_keys": {}},
            "data": {"type_ldt_mapping": {"Panel : P1": "LDT/p1.ldt"}, "disabled_luminaire_types": ["N : N1"]},
            "rooms_from_others": [office.Id],
        })
        self.assertEqual(w.type_ldt_mapping, {"Panel : P1": "LDT/p1.ldt"})
        self.assertEqual(w.disabled_luminaire_types, {"N : N1"})
        self.assertIn(u"5.01 Büro", w.TxtStatus.Text)
        self.assertIn(u"Aus Revit neu einlesen", w.TxtStatus.Text)

    def test_no_base_no_change(self):
        w = _make_window()
        w.type_ldt_mapping = {"A": "a.ldt"}
        w._apply_merge_report({"base": None, "data": {}})
        self.assertEqual(w.type_ldt_mapping, {"A": "a.ldt"})


class _FakeDoc(object):
    def __init__(self, title, valid=True):
        self.Title = title
        self.PathName = u"C:\\Projekte\\{}.rvt".format(title)
        self.IsValidObject = valid

    def Equals(self, other):
        return other is self


class _FakeSelection(object):
    def __init__(self):
        self.ids = None

    def SetElementIds(self, ids):
        self.ids = list(ids)


class _FakeUiDoc(object):
    def __init__(self, doc):
        self.Document = doc
        self.Selection = _FakeSelection()
        self.shown = None

    def ShowElements(self, ids):
        self.shown = ids


class TestModelContext(unittest.TestCase):
    """PLAN.md 4.1 / 4.3: Revit-Aufrufe über die Warteschlange, nur im eigenen Modell."""

    def setUp(self):
        self.w = _make_window()
        self.doc = _FakeDoc(u"Schule")
        self.w.doc = self.doc
        generic = types.ModuleType("System.Collections.Generic")
        generic.List = _ObservableCollectionFactory()
        self._mods = mock.patch.dict(sys.modules, {"System.Collections.Generic": generic})
        self._mods.start()
        script.DB.ElementId = lambda i: ("ElementId", i)

    def tearDown(self):
        self._mods.stop()
        del script.DB.ElementId

    def test_select_and_show_in_own_model(self):
        uidoc = _FakeUiDoc(self.doc)
        script.revit.uidoc = uidoc
        try:
            self.w.select_and_show("ID-7", u"Raum gezeigt")
        finally:
            del script.revit.uidoc
        self.assertEqual(uidoc.Selection.ids, ["ID-7"])
        self.assertEqual(self.w.TxtStatus.Text, u"Raum gezeigt")

    def test_select_and_show_refused_in_other_model(self):
        uidoc = _FakeUiDoc(_FakeDoc(u"Büro"))
        script.revit.uidoc = uidoc
        try:
            self.w.select_and_show("ID-7", u"Raum gezeigt")
        finally:
            del script.revit.uidoc
        self.assertIsNone(uidoc.Selection.ids)
        self.assertIn(u"anderes Modell", self.w.TxtStatus.Text)

    def test_belongs_to(self):
        self.assertTrue(self.w.belongs_to(self.doc))
        self.assertFalse(self.w.belongs_to(_FakeDoc(u"Büro")))
        self.doc.IsValidObject = False
        self.assertFalse(self.w.belongs_to(self.doc))

    def test_closed_model_closes_window_once(self):
        del ALERTS[:]
        closed = []
        self.w.Close = lambda: closed.append(True)
        self.w.doc_title = u"Schule"
        self.w._doc_closed_reported = False
        self.w.OnWindowActivated(None, None)          # Modell offen: nichts
        self.assertEqual(closed, [])
        self.doc.IsValidObject = False
        self.w.OnWindowActivated(None, None)
        self.w.OnWindowActivated(None, None)
        self.assertEqual(closed, [True])
        self.assertEqual(len(ALERTS), 1)

    def test_reuse_window_only_for_same_model(self):
        activated, closed = [], []
        self.w.Activate = lambda: activated.append(True)
        self.w.Close = lambda: closed.append(True)
        self.w.WindowState = "Normal"
        script.System.Windows.WindowState = types.SimpleNamespace(Minimized="Minimized", Normal="Normal")
        script._active_window = self.w
        script.revit.doc = self.doc
        try:
            self.assertTrue(script._reuse_open_window())
            self.assertEqual(activated, [True])
            script.revit.doc = _FakeDoc(u"Büro")
            self.assertFalse(script._reuse_open_window())
            self.assertEqual(closed, [True])
            self.assertIsNone(script._active_window)
        finally:
            script._active_window = None
            script.revit.doc = None
