# -*- coding: utf-8 -*-
"""
pyRevit Pushbutton: Lichtberechnung
Photometrische Beleuchtungsberechnung für MEP-Räume nach DIN EN 12464-1.
Ermittelt tatsächliche Raumgrenzen, Leuchten und LDT-Lichtstärkeverteilungen.
Modelloses Fenster, Fast Startup / Lazy Loading, persistenter Cache & Typenvererbung.
"""

__title__ = "Licht-\nberechnung"
__doc__ = "Punktweise photometrische Beleuchtungsberechnung für MEP-Räume nach DIN EN 12464-1."
__persistentengine__ = True

import os
import sys
import json
import codecs
import re
import math
import tempfile
import traceback

cur_dir = os.path.dirname(os.path.abspath(__file__))
if cur_dir not in sys.path:
    sys.path.insert(0, cur_dir)

# Ensure pyRevit persistent engine loads fresh submodules on each execution
for _mod_name in list(sys.modules.keys()):
    if _mod_name.startswith("core") or _mod_name.startswith("revit_adapter") or _mod_name.startswith("ui"):
        sys.modules.pop(_mod_name, None)

import System
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import Visibility
from System.Windows.Media import Brushes, Color

from pyrevit import revit, DB, UI, forms

from core.models import (
    RoomGeometry, Luminaire,
    CalculationPoint, CalculationSettings, CalculationResult,
    GridProfile
)
from core.photometry import PhotometricData
from core.ldt_parser import LDTParser, LDTParseError
from core.grid import generate_calculation_grid, GridProfile
from core.engine import LightingEngine
from core.report import (
    generate_svg_heatmap, generate_html_report, export_html_to_pdf,
    generate_multi_room_html_report, export_multi_room_pdf
)
from core.report import clean_source_label
from core.ldt_library import LdtLibrary, load_tool_settings
from core.result_parameters import parameter_assignments, has_result
from core.storage import (
    get_project_storage_info, load_project_cache, save_project_cache, compute_room_fingerprint,
    make_cache_base, remember_room_states, disk_room_stamps,
)
from core.room_types import (
    find_room_type, find_type_by_name, apply_room_type, settings_for_room_type,
    room_type_requirements, norm_row_label, work_posture_for_height
)
from core.status import (
    apply_result_summary, room_status, failed_checks, result_warnings, improvement_hints,
    requirement_checks, STATUS_OUTDATED, STATUS_NOT_CALCULATED, STATUS_MISSING_TYPE, STATUS_MET, STATUS_NOT_MET
)
from core.logger import log_info, log_warning, log_error, log_debug, get_last_error

from revit_adapter.common import (
    get_element_id_int, extract_project_information, export_view_to_image, is_same_document,
    is_document_open,
)
from revit_adapter.space_extractor import SpaceExtractor, get_level_elevation_ft
from revit_adapter.fixture_extractor import FixtureExtractor
from revit_adapter.ceiling_finder import CeilingFinder
from core.version import version_text
from core.ceiling import (
    resolve_ceiling_height, parse_length_m, is_plausible as ceiling_is_plausible,
    CEILING_MIN, CEILING_MAX
)
from revit_adapter.external_event import RevitActionQueue
from revit_adapter.result_writer import write_room_results

from ui.viewmodels import (
    RoomCategoryItem, RoomTypeItem, RoomViewModel, LuminaireViewModel,
    LuminaireTypeGroupItem, ProjectLuminaireTypeViewModel, MultiRoomRowViewModel,
    ROOM_FILTERS, room_matches_filter, step_status_texts
)


PHOTOMETRY_FILE_FILTER = "Photometrie (*.ldt;*.ies)|*.ldt;*.ies|EULUMDAT (*.ldt)|*.ldt|IES (*.ies)|*.ies"


# ==============================================================================
# HAUPTFENSTER DER ANWENDUNG
# ==============================================================================

class CalculationCancelled(Exception):
    """Raised from the progress callback when the user clicks 'Abbrechen'."""
    pass


class LichtberechnungWindow(forms.WPFWindow):
    def __init__(self):
        xaml_path = os.path.join(cur_dir, "xaml.xaml")
        forms.WPFWindow.__init__(self, xaml_path)

        self.doc = revit.doc
        # Das Fenster gehört fest zu diesem Modell (PLAN.md 4.3)
        self.doc_path = getattr(self.doc, "PathName", "") if self.doc else ""
        self.doc_title = getattr(self.doc, "Title", "") if self.doc else ""
        self._doc_closed_reported = False
        try:
            if self.doc_title:
                self.Title = u"Lichtberechnung – {}".format(self.doc_title)
        except Exception:
            pass
        # Stand des Tools sichtbar machen (Abgleich mit dem neuesten Paket)
        self.tool_version = version_text(cur_dir)
        try:
            self.TxtToolVersion.Text = self.tool_version
        except Exception:
            pass
        log_info(u"Lichtberechnung (pyRevit) {} geöffnet für Modell '{}'".format(self.tool_version, self.doc_title))
        self.storage_dir, self.cache_file_path, self.project_name = get_project_storage_info(self.doc)
        self.tool_settings = load_tool_settings(cur_dir)
        FixtureExtractor.USE_GEOMETRY_LIGHT_POINT = bool(self.tool_settings.get("light_point_from_geometry", True))
        _pend = self.tool_settings.get("pendant_length_parameters")
        if isinstance(_pend, (str, type(u""))):
            _pend = [_pend]
        if isinstance(_pend, list):
            FixtureExtractor.PENDANT_PARAM_NAMES = [p for p in _pend if p]
        CeilingFinder.configure(self.doc, self.tool_settings)
        self.ldt_library = LdtLibrary(self.storage_dir, cur_dir, self.tool_settings)
        # Schreibzugriffe aus dem modelllosen Fenster laufen über ein ExternalEvent (PLAN.md 3.2)
        self.revit_actions = RevitActionQueue()
        self.room_models = []
        self.all_fixtures_elements = None  # Cache on demand
        self.cached_fixture_tuples = None
        CeilingFinder.reset()
        self.room_presets = []
        self.room_presets_objs = []
        self.luminaire_catalog = []
        self.active_room_vm = None
        self.calculation_results = {}
        self.type_ldt_mapping = {}  # {type_name: ldt_path}
        self.type_flux_mapping = {}  # {type_name: float flux}
        self.type_datasheet_mapping = {}  # {type_name: datasheet_path}
        self.cover_3d_view_info = {}  # {"id": int, "name": str}
        self.project_luminaire_types = []
        self.calculation_cache = {}
        self.disabled_luminaire_types = set()
        self._is_dirty = False
        self._pending_heatmap_file = None
        self._pending_heatmap_result = None
        self._suppress_selection_event = False
        self._suppress_category_event = False
        self._suppress_deactivate_event = False
        self._cancel_requested = False

        self.load_cache()
        self.load_configurations()
        self.load_3d_views()
        self.init_events()
        self.load_rooms_fast()
        self.scan_project_luminaire_types()

        self.Closed += self.OnWindowClosed
        try:
            self.Activated += self.OnWindowActivated
        except Exception:
            pass

    def OnWindowActivated(self, sender, e):
        """Model closed while the window was open: save and close the window."""
        if self._doc_closed_reported or is_document_open(self.doc):
            return
        self._doc_closed_reported = True
        forms.alert(u"Das Modell '{}' wurde geschlossen. Die Projektdaten werden gespeichert und das "
                    u"Fenster geschlossen.".format(self.doc_title), title=u"Lichtberechnung")
        try:
            self.Close()
        except Exception:
            pass

    def belongs_to(self, doc):
        """True if this window works on doc (and its model is still open)."""
        return is_document_open(self.doc) and is_same_document(self.doc, doc)

    def OnWindowClosed(self, sender, e):
        global _active_window
        try:
            self.save_cache(force=False)
        except Exception:
            pass
        try:
            self.revit_actions.dispose()
        except Exception:
            pass
        _active_window = None

    def is_type_disabled(self, fam, typ):
        """Returns True if the luminaire family/type has been marked disabled by the user."""
        if not getattr(self, "disabled_luminaire_types", None):
            return False
        return (typ in self.disabled_luminaire_types) or (u"{} : {}".format(fam, typ) in self.disabled_luminaire_types)

    def load_cache(self):
        """
        Loads cached room calculation results, user settings, type-to-LDT mappings,
        disabled luminaire types, datasheet mappings, and cover 3D view from the project cache file.
        Also automatically migrates from the old extension cache file if found.
        """
        target_file = getattr(self, "cache_file_path", None)
        storage_dir = getattr(self, "storage_dir", None)
        legacy_file = os.path.join(cur_dir, "config", "calculation_cache.json")
        ldt_map, flux_map, rooms_cache, loaded, need_mig, dis_types, ds_map, cover_view = load_project_cache(
            target_file, storage_dir, legacy_file
        )
        self.type_ldt_mapping = ldt_map
        self.type_flux_mapping = flux_map
        self.calculation_cache = rooms_cache
        self.disabled_luminaire_types = set(dis_types or [])
        self.type_datasheet_mapping = ds_map or {}
        self.cover_3d_view_info = cover_view or {}
        # Stand beim Laden merken: beim Speichern wird mit der Datei zusammengeführt (PLAN.md 4.2)
        from_project_file = bool(target_file) and os.path.exists(target_file) and loaded and not need_mig
        self._cache_base = make_cache_base(
            {"type_ldt_mapping": ldt_map, "type_flux_mapping": flux_map, "type_datasheet_mapping": ds_map},
            dis_types, cover_view, rooms_cache.keys() if from_project_file else [])
        self._cache_base["track_rooms"] = from_project_file
        self._cache_base["disk_room_stamps"] = disk_room_stamps(rooms_cache) if from_project_file else {}
        # Ältere Projektdateien: absolute Pfade -> Dateien in den Projektordner, relativ speichern
        lib = getattr(self, "ldt_library", None)
        if lib is not None:
            try:
                self.type_ldt_mapping, n_ldt = lib.migrate_mapping(self.type_ldt_mapping, "ldt")
                self.type_datasheet_mapping, n_ds = lib.migrate_mapping(self.type_datasheet_mapping, "datasheet")
                if n_ldt or n_ds:
                    log_info(u"{} LDT- und {} Datenblatt-Pfade in den Projektordner übernommen.".format(n_ldt, n_ds))
                    need_mig = True
            except Exception as ex:
                log_warning(u"LDT-Pfade nicht übernommen: {}".format(ex))
        if need_mig:
            self._is_dirty = True
            self.save_cache(force=True)

    def save_cache(self, force=False):
        """
        Persists all room calculation results, custom settings, norms/subcategories,
        view orientations, type-to-LDT mappings, disabled types, datasheets, and cover 3D view:
        <Projektordner>/Lichtberechnung/<Modell>_Lichtberechnung.json
        Only writes to disk if modified (is_dirty) or forced, avoiding network lag.
        """
        if not force and not getattr(self, "_is_dirty", False):
            return
        try:
            target_file = getattr(self, "cache_file_path", None)
            if not target_file:
                return

            # Auto-commit active room inputs to custom_settings before persisting
            if self.active_room_vm:
                try:
                    cur_s = self.get_current_settings()
                    self.active_room_vm.custom_settings = cur_s
                    self.active_room_vm.target_lux = cur_s.target_illuminance
                    self.active_room_vm.target_source = cur_s.target_source
                    self.store_room_type(self.active_room_vm, self.selected_room_type_hit())
                except Exception:
                    pass

            doc_path = getattr(self, "doc_path", "")
            if not doc_path and is_document_open(self.doc):
                doc_path = getattr(self.doc, "PathName", "")
            proj_name = getattr(self, "project_name", "Revit Modell")

            valid_ids = [r.Id for r in self.room_models] if self.room_models else None
            merge_report = {}
            self.calculation_cache = save_project_cache(
                cache_file_path=target_file,
                project_name=proj_name,
                doc_path=doc_path,
                type_ldt_mapping=self.type_ldt_mapping,
                type_flux_mapping=self.type_flux_mapping,
                room_models=self.room_models,
                existing_cache=self.calculation_cache,
                disabled_luminaire_types=self.disabled_luminaire_types,
                type_datasheet_mapping=self.type_datasheet_mapping,
                cover_3d_view=self.cover_3d_view_info,
                valid_room_ids=valid_ids,
                base=getattr(self, "_cache_base", None),
                merge_report=merge_report,
            )
            self._is_dirty = False
            self._apply_merge_report(merge_report)
        except Exception as ex:
            log_error(u"Fehler in save_cache: {}".format(ex), exc=ex)
            if hasattr(self, "TxtStatus") and self.TxtStatus:
                self.TxtStatus.Text = u"Fehler beim Speichern der Projektdaten: {}".format(ex)

    def _apply_merge_report(self, report):
        """Takes over what others saved in the meantime (mappings) and reports updated rooms."""
        if not report or report.get("base") is None:
            return
        data = report.get("data") or {}
        self._cache_base = report["base"]
        self.type_ldt_mapping = dict(data.get("type_ldt_mapping") or {})
        self.type_flux_mapping = dict(data.get("type_flux_mapping") or {})
        self.type_datasheet_mapping = dict(data.get("type_datasheet_mapping") or {})
        self.disabled_luminaire_types = set(data.get("disabled_luminaire_types") or [])
        self.cover_3d_view_info = dict(data.get("cover_3d_view") or {})
        others = report.get("rooms_from_others") or []
        if others:
            names = []
            by_id = dict((r.Id, r) for r in (self.room_models or []))
            for r_id in others[:5]:
                vm = by_id.get(r_id)
                names.append(self._room_label(vm) if vm is not None else r_id)
            more = u" …" if len(others) > 5 else u""
            msg = (u"{} Raum/Räume wurden inzwischen von anderen gespeichert ({}{}). "
                   u"'Aus Revit neu einlesen' zeigt deren Stand.").format(len(others), u", ".join(names), more)
            log_info(msg)
            if hasattr(self, "TxtStatus") and self.TxtStatus:
                self.TxtStatus.Text = msg

    def load_3d_views(self):
        """Populates CboCover3DView with non-template 3D views from the Revit document."""
        if not hasattr(self, "CboCover3DView") or not self.CboCover3DView:
            return
        try:
            views = []
            if self.doc:
                collector = DB.FilteredElementCollector(self.doc).OfClass(DB.View3D)
                for v in collector:
                    try:
                        if not v.IsTemplate:
                            views.append(v)
                    except Exception:
                        pass

            views.sort(key=lambda x: getattr(x, "Name", ""))
            obs = ObservableCollection[System.Object]()
            selected_view = None
            saved_name = self.cover_3d_view_info.get("name", "") if self.cover_3d_view_info else ""
            saved_id = self.cover_3d_view_info.get("id") if self.cover_3d_view_info else None

            for v in views:
                obs.Add(v)
                v_id = get_element_id_int(v)
                if saved_id is not None and v_id == saved_id:
                    selected_view = v
                elif not selected_view and saved_name and v.Name == saved_name:
                    selected_view = v
                elif not selected_view and not saved_name and "{3D}" in v.Name:
                    selected_view = v

            self.CboCover3DView.ItemsSource = obs
            if selected_view:
                self.CboCover3DView.SelectedItem = selected_view
            elif obs.Count > 0:
                self.CboCover3DView.SelectedIndex = 0
        except Exception:
            pass

    def OnCover3DViewChanged(self, sender, e):
        """Stores the selected 3D view for documentation cover page."""
        try:
            sel_v = self.CboCover3DView.SelectedItem
            if sel_v:
                self.cover_3d_view_info = {
                    "id": get_element_id_int(sel_v),
                    "name": getattr(sel_v, "Name", "")
                }
                self._is_dirty = True
                self.save_cache()
        except Exception:
            pass

    def load_configurations(self):
        """Loads room types and luminaire catalog from JSON config."""
        types_file = os.path.join(cur_dir, "config", "room_types.json")
        self.room_presets = []
        self.category_items = []
        self.flat_room_presets_objs = []
        self.room_type_catalog = []

        if os.path.exists(types_file):
            try:
                with codecs.open(types_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    cats_raw = data.get("categories", [])
                    self.room_type_catalog = cats_raw
                    if cats_raw:
                        for cat in cats_raw:
                            c_name = cat.get("name", u"")
                            sub_types = []
                            for rt in cat.get("types", []):
                                item = RoomTypeItem(rt, category_name=c_name)
                                sub_types.append(item)
                                self.flat_room_presets_objs.append(item)
                                self.room_presets.append(rt)
                            cat_item = RoomCategoryItem(c_name, sub_types)
                            self.category_items.append(cat_item)
                    else:
                        flat_types = data.get("room_types", [])
                        self.room_presets = flat_types
                        self.room_type_catalog = [{"name": u"Standard", "types": flat_types}]
                        sub_types = [RoomTypeItem(rt, u"Allgemein") for rt in flat_types]
                        self.flat_room_presets_objs = list(sub_types)
                        self.category_items.append(RoomCategoryItem(u"Standard", sub_types))
            except Exception as ex:
                forms.alert(u"Fehler beim Laden von room_types.json:\n{}".format(ex))

        # Populate Main Category ComboBox with WPF-compatible objects
        cat_obs = ObservableCollection[System.Object]()
        for cat in self.category_items:
            cat_obs.Add(cat)
        self.CboMainCategory.ItemsSource = cat_obs

        if cat_obs.Count > 0:
            # Default to Ausbildungsstätten or Büro
            default_cat_idx = 0
            for idx, cat in enumerate(self.category_items):
                c_lower = cat.Name.lower()
                if u"schule" in c_lower or u"ausbildung" in c_lower or u"büro" in c_lower:
                    default_cat_idx = idx
                    break
            self.CboMainCategory.SelectedIndex = default_cat_idx
            self.update_subcategories_for_main_category()

        catalog_file = os.path.join(cur_dir, "config", "luminaire_catalog.json")
        if os.path.exists(catalog_file):
            try:
                with codecs.open(catalog_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.luminaire_catalog = data.get("catalog", [])
            except Exception:
                pass

    def update_subcategories_for_main_category(self, apply_inputs=True):
        """Populates CboSubCategory based on selected CboMainCategory."""
        try:
            selected_cat = self.CboMainCategory.SelectedItem
            if not selected_cat:
                return
            sub_obs = ObservableCollection[System.Object]()
            for rt in selected_cat.Types:
                sub_obs.Add(rt)
            self.CboSubCategory.ItemsSource = sub_obs
            if sub_obs.Count > 0:
                self.CboSubCategory.SelectedIndex = 0
                self.update_standard_info(sub_obs[0])
                if apply_inputs and not getattr(self, "_suppress_category_event", False):
                    self.apply_preset_to_inputs(sub_obs[0])
        except Exception:
            pass

    def update_standard_info(self, preset_item):
        """Updates standard info banner text."""
        try:
            if hasattr(self, "TxtStandardInfo") and self.TxtStandardInfo and preset_item:
                self.TxtStandardInfo.Text = u"Norm: {}".format(preset_item.Standard)
        except Exception:
            pass

    def current_norm_profile(self):
        """Normative profile selected in the UI ('EN12464-1:2021' or 'ASR_A3.4')."""
        try:
            if hasattr(self, "CboNormProfile") and self.CboNormProfile and self.CboNormProfile.SelectedIndex == 1:
                return "ASR_A3.4"
        except Exception:
            pass
        return "EN12464-1:2021"

    def apply_preset_targets(self, preset):
        """Sets target illuminance, U0 and source of a room type for the selected profile."""
        if not preset:
            return
        profile = self.current_norm_profile()
        req = room_type_requirements(preset.Data, profile)
        self.TxtTargetLux.Text = u"{:.0f}".format(req["target_illuminance"])
        if hasattr(self, "TxtTargetU0") and self.TxtTargetU0:
            self.TxtTargetU0.Text = u"{:.2f}".format(req["target_u0"])
        norm_name = u"ASR A3.4" if profile == "ASR_A3.4" else u"DIN EN 12464-1"
        self.TxtTargetSource.Text = u"Quelle: {} {} ('{}')".format(
            norm_name, norm_row_label(req.get("norm_table_row"), profile), preset.Name)

    def apply_preset_to_inputs(self, preset):
        """Populates parameter textboxes from a RoomTypeItem preset."""
        try:
            if not preset:
                return
            self.apply_preset_targets(preset)
            self.TxtCalcHeight.Text = str(preset.CalcHeight)
            self.TxtMaintenanceFactor.Text = str(preset.MaintenanceFactor)
            self.TxtWallZone.Text = str(preset.WallZone)
            if hasattr(self, "CboWorkPosture") and self.CboWorkPosture:
                # Ereignis unterdrücken: OnWorkPostureChanged würde die Nutzebene des
                # Raumtyps (z. B. 0,00 m bei Fluren) mit 0,75/0,85/0,20 m überschreiben
                prev_loading = getattr(self, "_loading_room_inputs", False)
                self._loading_room_inputs = True
                try:
                    posture = work_posture_for_height(float(preset.CalcHeight))
                    self.CboWorkPosture.SelectedIndex = {"standing": 1, "traffic": 2}.get(posture, 0)
                except Exception:
                    pass
                finally:
                    self._loading_room_inputs = prev_loading
            self.update_standard_info(preset)
        except Exception:
            pass

    def OnWorkPostureChanged(self, sender, e):
        """Updates TxtCalcHeight when user changes work posture."""
        if getattr(self, "_loading_room_inputs", False):
            return
        try:
            if not hasattr(self, "CboWorkPosture") or not self.CboWorkPosture:
                return
            idx = self.CboWorkPosture.SelectedIndex
            if idx == 0:
                self.TxtCalcHeight.Text = "0.75"
            elif idx == 1:
                self.TxtCalcHeight.Text = "0.85"
            elif idx == 2:
                self.TxtCalcHeight.Text = "0.20"
        except Exception:
            pass

    def OnNormProfileChanged(self, sender, e):
        """Updates standard info banner when user changes normative profile."""
        try:
            if not hasattr(self, "CboNormProfile") or not self.CboNormProfile:
                return
            idx = self.CboNormProfile.SelectedIndex
            if hasattr(self, "TxtStandardInfo") and self.TxtStandardInfo:
                if idx == 1:
                    self.TxtStandardInfo.Text = u"Normativer Bezug: ASR A3.4:2023"
                elif idx == 2:
                    self.TxtStandardInfo.Text = u"Normativer Bezug: DIN EN 12464-1 & ASR A3.4"
                else:
                    self.TxtStandardInfo.Text = u"Normativer Bezug: DIN EN 12464-1:2021"
            # Sollwerte des Raumtyps für das gewählte Regelwerk (z. B. Flur: EN 100 lx, ASR 50 lx)
            if not getattr(self, "_loading_room_inputs", False) and hasattr(self, "CboSubCategory") and self.CboSubCategory:
                preset = self.CboSubCategory.SelectedItem
                if preset:
                    self.apply_preset_targets(preset)
        except Exception:
            pass

    def OnMainCategoryChanged(self, sender, e):
        if getattr(self, "_suppress_category_event", False):
            return
        try:
            self.update_subcategories_for_main_category(apply_inputs=True)
        except Exception:
            pass

    def OnSubCategoryChanged(self, sender, e):
        if getattr(self, "_suppress_category_event", False):
            return
        try:
            selected_sub = self.CboSubCategory.SelectedItem
            if selected_sub:
                self.apply_preset_to_inputs(selected_sub)
                if self.active_room_vm:
                    self.active_room_vm.room_type_missing = False
                    self.active_room_vm.room_type_name = selected_sub.Name
        except Exception:
            pass

    def init_events(self):
        """Subscribes WPF UI events."""
        self.BtnSelectAllRooms.Click += self.OnSelectAllRooms
        self.BtnDeselectAllRooms.Click += self.OnDeselectAllRooms
        self.BtnCalculate.Click += self.OnCalculateClick
        self.BtnApplyRoomType.Click += self.OnApplyRoomType
        self.BtnSaveSettings.Click += self.OnSaveSettings
        self.BtnAssignLdtByType.Click += self.OnAssignLdtByType
        self.BtnAssignLdtSingle.Click += self.OnAssignLdtSingle
        self.DgLuminaires.SelectionChanged += self.OnLuminaireSelectionChanged
        self.BtnExportReport.Click += self.OnExportReport
        if hasattr(self, 'BtnExportPdf'):
            self.BtnExportPdf.Click += self.OnExportPdf
        self.LstRooms.SelectionChanged += self.OnRoomSelectionChanged
        self.TxtSearchRoom.TextChanged += self.OnSearchRoomChanged
        self.CboMainCategory.SelectionChanged += self.OnMainCategoryChanged
        self.CboSubCategory.SelectionChanged += self.OnSubCategoryChanged
        self.TabWorkspace.SelectionChanged += self.OnTabWorkspaceSelectionChanged
        if hasattr(self, "CboNormProfile") and self.CboNormProfile:
            self.CboNormProfile.SelectionChanged += self.OnNormProfileChanged
        if hasattr(self, "CboWorkPosture") and self.CboWorkPosture:
            self.CboWorkPosture.SelectionChanged += self.OnWorkPostureChanged
        # Model navigation & refresh buttons
        if hasattr(self, "BtnShowRoomInModel") and self.BtnShowRoomInModel:
            self.BtnShowRoomInModel.Click += self.OnShowRoomInModelClick
        if hasattr(self, "BtnRefreshActiveRoom") and self.BtnRefreshActiveRoom:
            self.BtnRefreshActiveRoom.Click += self.OnRefreshActiveRoomClick
        if hasattr(self, "BtnShowLuminaireInModel") and self.BtnShowLuminaireInModel:
            self.BtnShowLuminaireInModel.Click += self.OnShowLuminaireInModelClick
        if hasattr(self, "BtnRefreshLuminaires") and self.BtnRefreshLuminaires:
            self.BtnRefreshLuminaires.Click += self.OnRefreshLuminairesClick
        if hasattr(self, "BtnShowRoomInModelHeatmap") and self.BtnShowRoomInModelHeatmap:
            self.BtnShowRoomInModelHeatmap.Click += self.OnShowRoomInModelClick
        if hasattr(self, "BtnRefreshAndRecalc") and self.BtnRefreshAndRecalc:
            self.BtnRefreshAndRecalc.Click += self.OnRefreshAndRecalcClick
        if hasattr(self, "CboPlanView") and self.CboPlanView:
            self.CboPlanView.SelectionChanged += self.OnPlanViewChanged
        if hasattr(self, "BtnReloadModel") and self.BtnReloadModel:
            self.BtnReloadModel.Click += self.OnReloadModelClick
        if hasattr(self, "BtnCalculateChanged") and self.BtnCalculateChanged:
            self.BtnCalculateChanged.Click += self.OnCalculateChangedClick
        if hasattr(self, "BtnWriteToRevit") and self.BtnWriteToRevit:
            self.BtnWriteToRevit.Click += self.OnWriteToRevitClick
        if hasattr(self, "BtnCancelCalculation") and self.BtnCancelCalculation:
            self.BtnCancelCalculation.Click += self.OnCancelCalculationClick
        if hasattr(self, "CboRoomFilter") and self.CboRoomFilter:
            self.CboRoomFilter.SelectionChanged += self.OnRoomFilterChanged
        if hasattr(self, "BtnStepLuminaires") and self.BtnStepLuminaires:
            self.BtnStepLuminaires.Click += self.OnStepLuminairesClick
        if hasattr(self, "BtnStepRooms") and self.BtnStepRooms:
            self.BtnStepRooms.Click += self.OnStepRoomsClick
        if hasattr(self, "BtnStepResults") and self.BtnStepResults:
            self.BtnStepResults.Click += self.OnStepResultsClick

        # Double-click support for quick navigation
        self.LstRooms.MouseDoubleClick += self.OnRoomListDoubleClick
        self.DgLuminaires.MouseDoubleClick += self.OnLuminaireGridDoubleClick

        # Room deactivation & exclusion controls
        if hasattr(self, "ChkHideDeactivated") and self.ChkHideDeactivated:
            self.ChkHideDeactivated.Checked += self.OnHideDeactivatedChanged
            self.ChkHideDeactivated.Unchecked += self.OnHideDeactivatedChanged
        if hasattr(self, "BtnToggleDeactivateRoom") and self.BtnToggleDeactivateRoom:
            self.BtnToggleDeactivateRoom.Click += self.OnToggleDeactivateRoom
        if hasattr(self, "MnuToggleDeactivateRoom") and self.MnuToggleDeactivateRoom:
            self.MnuToggleDeactivateRoom.Click += self.OnToggleDeactivateRoom
        if hasattr(self, "MnuShowRoomInModel") and self.MnuShowRoomInModel:
            self.MnuShowRoomInModel.Click += self.OnShowRoomInModelClick
        if hasattr(self, "ChkRoomIsActive") and self.ChkRoomIsActive:
            self.ChkRoomIsActive.Checked += self.OnChkRoomIsActiveChanged
            self.ChkRoomIsActive.Unchecked += self.OnChkRoomIsActiveChanged

        # Global project luminaire type controls
        if hasattr(self, "DgProjectLuminaireTypes") and self.DgProjectLuminaireTypes:
            self.DgProjectLuminaireTypes.SelectionChanged += self.OnProjectLuminaireTypeSelectionChanged
            self.DgProjectLuminaireTypes.MouseDoubleClick += self.OnProjectLuminaireGridDoubleClick
        if hasattr(self, "BtnToggleTypeActive") and self.BtnToggleTypeActive:
            self.BtnToggleTypeActive.Click += self.OnToggleTypeActiveClick
        if hasattr(self, "BtnGlobalAssignLdt") and self.BtnGlobalAssignLdt:
            self.BtnGlobalAssignLdt.Click += self.OnGlobalAssignLdtClick
        if hasattr(self, "BtnGlobalClearLdt") and self.BtnGlobalClearLdt:
            self.BtnGlobalClearLdt.Click += self.OnGlobalClearLdtClick
        if hasattr(self, "BtnSaveTypeFlux") and self.BtnSaveTypeFlux:
            self.BtnSaveTypeFlux.Click += self.OnSaveTypeFluxClick
        if hasattr(self, "BtnAutoMatchAllLdt") and self.BtnAutoMatchAllLdt:
            self.BtnAutoMatchAllLdt.Click += self.OnAutoMatchAllLdtClick
        if hasattr(self, "BtnShowTypeInModel") and self.BtnShowTypeInModel:
            self.BtnShowTypeInModel.Click += self.OnShowTypeInModelClick
        if hasattr(self, "BtnScanProjectLuminaires") and self.BtnScanProjectLuminaires:
            self.BtnScanProjectLuminaires.Click += self.OnScanProjectLuminairesClick

        # Datasheet assignment controls
        if hasattr(self, "BtnAssignDatasheet") and self.BtnAssignDatasheet:
            self.BtnAssignDatasheet.Click += self.OnAssignDatasheetClick
        if hasattr(self, "BtnClearDatasheet") and self.BtnClearDatasheet:
            self.BtnClearDatasheet.Click += self.OnClearDatasheetClick

        # Multi-Room documentation export & 3D view controls
        if hasattr(self, "CboExportScope") and self.CboExportScope:
            self.CboExportScope.SelectionChanged += self.OnExportScopeChanged
        if hasattr(self, "CboCover3DView") and self.CboCover3DView:
            self.CboCover3DView.SelectionChanged += self.OnCover3DViewChanged
        if hasattr(self, "BtnExportMultiRoomPdf") and self.BtnExportMultiRoomPdf:
            self.BtnExportMultiRoomPdf.Click += self.OnExportMultiRoomPdf
        if hasattr(self, "BtnExportMultiRoomHtml") and self.BtnExportMultiRoomHtml:
            self.BtnExportMultiRoomHtml.Click += self.OnExportMultiRoomHtml

    def load_rooms_fast(self):
        """
        Fast startup: Only scans space element headers and metadata.
        Does NOT compute polygon boundaries or luminaire assignments for all 158 rooms upfront.
        Instantaneous startup in < 0.2s!
        """
        spaces = SpaceExtractor.get_all_spaces(self.doc)
        if not spaces:
            self.TxtStatus.Text = "Keine MEP-Räume im Modell gefunden."
            return

        self.room_models = []
        FEET_TO_METERS = 0.3048
        SQFT_TO_SQMETERS = 0.09290304

        for s in spaces:
            try:
                s_id = str(get_element_id_int(s))
                name_p = s.LookupParameter(u"Name")
                r_name = name_p.AsString() if (name_p and name_p.AsString()) else u"Raum"

                num_p = s.LookupParameter(u"Nummer") or s.LookupParameter(u"Number")
                r_num = num_p.AsString() if (num_p and num_p.AsString()) else s_id

                area_m2 = (s.Area * SQFT_TO_SQMETERS) if (hasattr(s, "Area") and s.Area > 0) else 0.0

                # Sollwert: Revit-Parameter, sonst Raumtyp (Zuordnung über Raumname), sonst 500 lx
                target_lux, target_src = SpaceExtractor.extract_target_illuminance(s, None)
                type_hit = find_room_type(r_name, self.room_type_catalog)
                if type_hit and not target_src.startswith(u"Revit"):
                    rt_data = self.room_type_catalog[type_hit[0]]["types"][type_hit[1]]
                    target_lux = float(rt_data.get("target_lux", target_lux))
                    target_src = u"Raumtyp '{}'".format(rt_data.get("name", u""))

                vm = RoomViewModel(s, s_id, r_name, r_num, area_m2, target_lux, target_src)
                vm._on_selected_changed = self._on_room_checked_changed

                # Check if this room has cached calculation results or custom settings
                if s_id in self.calculation_cache:
                    cached_data = self.calculation_cache[s_id]
                    if "is_deactivated" in cached_data:
                        vm.IsDeactivated = bool(cached_data["is_deactivated"])

                    res_data = cached_data.get("result") or cached_data
                    if isinstance(res_data, dict):
                        clean_res = dict(res_data)
                        clean_res.pop("cached_summary", None)
                        if clean_res.get("em", 0.0) > 0.0 or clean_res.get("points"):
                            vm.cached_summary = clean_res

                    # Restore custom calculation settings
                    if "custom_settings" in cached_data and cached_data["custom_settings"]:
                        cs_d = cached_data["custom_settings"]
                        vm.custom_settings = CalculationSettings.from_dict(cs_d)
                        vm.target_lux = vm.custom_settings.target_illuminance
                        vm.target_source = vm.custom_settings.target_source
                    elif "target_lux" in cached_data:
                        vm.target_lux = float(cached_data["target_lux"])
                        if "target_source" in cached_data:
                            vm.target_source = cached_data["target_source"]

                    # Restore norm category selection
                    if "saved_category_idx" in cached_data:
                        vm.saved_category_idx = cached_data["saved_category_idx"]
                    if "saved_subcategory_idx" in cached_data:
                        vm.saved_subcategory_idx = cached_data["saved_subcategory_idx"]
                    if "saved_category_name" in cached_data:
                        vm.saved_category_name = cached_data["saved_category_name"]
                    if "saved_subcategory_name" in cached_data:
                        vm.saved_subcategory_name = cached_data["saved_subcategory_name"]

                    # Restore view orientation
                    if "orientation" in cached_data and cached_data["orientation"]:
                        vm.custom_rotation_deg = cached_data["orientation"].get("rotation_deg", 0)
                        vm.custom_flip_h = cached_data["orientation"].get("flip_h", False)
                        vm.custom_flip_v = cached_data["orientation"].get("flip_v", False)
                    else:
                        vm.custom_rotation_deg = res_data.get("view_rotation_deg", 0)
                        vm.custom_flip_h = res_data.get("view_flip_h", False)
                        vm.custom_flip_v = res_data.get("view_flip_v", False)

                    # Reconstruct CalculationResult if full points exist (high-performance lazy points)
                    if "result" in cached_data and isinstance(cached_data["result"], dict):
                        r_dict = cached_data["result"]
                        pts_raw = r_dict.get("points", [])
                        if pts_raw:
                            try:
                                xs = [p[0] for p in pts_raw if isinstance(p, (list, tuple)) and len(p) >= 2]
                                ys = [p[1] for p in pts_raw if isinstance(p, (list, tuple)) and len(p) >= 2]
                                b_min_x = min(xs) if xs else 0.0
                                b_max_x = max(xs) if xs else 5.0
                                b_min_y = min(ys) if ys else 0.0
                                b_max_y = max(ys) if ys else 5.0
                                r_bbox = (b_min_x, b_min_y, b_max_x, b_max_y)
                                r_outer = [(b_min_x, b_min_y), (b_max_x, b_min_y), (b_max_x, b_max_y), (b_min_x, b_max_y)]
                                r_elev = float(r_dict.get("level_elevation", 0.0))
                                r_h = float(r_dict.get("room_height", 2.80))
                                if abs(r_elev) < 1e-4 and s:
                                    try:
                                        lvl = getattr(s, "Level", None)
                                        if not lvl and hasattr(s, "LevelId") and s.LevelId:
                                            s_doc = getattr(s, "Document", None)
                                            if s_doc:
                                                lvl = s_doc.GetElement(s.LevelId)
                                        if lvl and (hasattr(lvl, "ProjectElevation") or hasattr(lvl, "Elevation")):
                                            base_off = 0.0
                                            bo_p = s.LookupParameter(u"Unterer Versatz") or s.LookupParameter(u"Base Offset")
                                            if bo_p and bo_p.AsDouble():
                                                base_off = bo_p.AsDouble() * 0.3048
                                            r_elev = (get_level_elevation_ft(lvl) * 0.3048) + base_off
                                    except Exception:
                                        pass
                                if abs(r_elev) < 1e-4 and r_dict.get("luminaires"):
                                    l_zs = [float(ld.get("z", 0.0)) for ld in r_dict.get("luminaires") if ld.get("z")]
                                    if l_zs:
                                        avg_z = sum(l_zs) / float(len(l_zs))
                                        if avg_z > (r_h + 1.0):
                                            r_elev = round(avg_z - r_h, 2)

                                class RestoredRoomGeom(object):
                                    def __init__(self, id, name, number, area, elev, h, bbox, outer):
                                        self.id = id
                                        self.name = name
                                        self.number = number
                                        self.area = area
                                        self.level_elevation = elev
                                        self.height = h
                                        self.bounding_box = bbox
                                        self.outer_boundary = outer
                                        self.inner_boundaries = []

                                    @property
                                    def perimeter(self):
                                        return 4.0 * math.sqrt(max(1.0, self.area))

                                    def contains_point(self, x, y):
                                        return True

                                r_geom = RestoredRoomGeom(s_id, r_name, r_num, area_m2, r_elev, r_h, r_bbox, r_outer)
                                r_settings = vm.custom_settings or CalculationSettings(
                                    target_illuminance=vm.target_lux,
                                    target_source=vm.target_source
                                )

                                lums = []
                                for ld in r_dict.get("luminaires", []):
                                    fam_name = ld.get("family", "")
                                    t_name = ld.get("type", "")
                                    lum_obj = Luminaire(
                                        luminaire_id=str(ld.get("id", "")),
                                        family_name=fam_name,
                                        type_name=t_name,
                                        x=float(ld.get("x", 0.0)),
                                        y=float(ld.get("y", 0.0)),
                                        z=float(ld.get("z", 0.0)),
                                        rotation=float(ld.get("rotation", 0.0)),
                                        luminous_flux=ld.get("flux"),
                                        is_disabled=self.is_type_disabled(fam_name, t_name)
                                    )
                                    lum_obj.photometric_file = ld.get("file", "")
                                    lums.append(lum_obj)

                                res_obj = CalculationResult(r_geom, r_settings, lums, raw_points=pts_raw, compute_stats=False)
                                res_obj.em = float(r_dict.get("em", 0.0))
                                res_obj.em_direct = float(r_dict.get("em_direct", res_obj.em))
                                res_obj.em_indirect = float(r_dict.get("em_indirect", 0.0))
                                res_obj.emin = float(r_dict.get("emin", 0.0))
                                res_obj.emax = float(r_dict.get("emax", 0.0))
                                res_obj.u0 = float(r_dict.get("u0", 0.0))
                                res_obj.points_count = int(r_dict.get("points_count", len(pts_raw)))
                                res_obj.points_below_target = int(r_dict.get("points_below_target", 0))
                                res_obj.percent_below_target = float(r_dict.get("percent_below_target", 0.0))
                                res_obj.target_met = bool(r_dict.get("target_met", False))
                                res_obj.timestamp = r_dict.get("timestamp", "")
                                res_obj.view_rotation_deg = vm.custom_rotation_deg
                                res_obj.view_flip_h = vm.custom_flip_h
                                res_obj.view_flip_v = vm.custom_flip_v
                                res_obj.model_fingerprint = r_dict.get("model_fingerprint")
                                res_obj.is_outdated = False
                                res_obj.ceiling_source = r_dict.get("ceiling_source")
                                res_obj.ceiling_label = r_dict.get("ceiling_label")
                                # Bewertung (Em, U0, Wand, Decke, UGR ...) und Hinweise wie berechnet
                                apply_result_summary(res_obj, r_dict.get("summary"))

                                vm.result = res_obj
                                self.calculation_results[s_id] = res_obj
                            except Exception as restore_ex:
                                print(u"Hinweis: Konnte Ergebnis für Raum {} nicht aus Cache deserialisieren: {}".format(s_id, restore_ex))

                hit = self.resolve_room_type(vm)
                vm.room_type_missing = hit is None
                vm.room_type_name = self.category_items[hit[0]].Types[hit[1]].Name if hit else None

                self.room_models.append(vm)
            except Exception:
                pass

        remember_room_states(getattr(self, "_cache_base", None), self.room_models)
        self.refresh_room_list()

        # Populate Multi-Room Overview based on export scope
        self.refresh_multi_room_grid()

        if self.room_models:
            self.LstRooms.SelectedIndex = 0
            storage_label = os.path.basename(getattr(self, "cache_file_path", "Lichtberechnung.json"))
            self.TxtStatus.Text = u"Bereit. {} MEP-Räume erfasst (Projektdatenbank: {}).".format(
                len(self.room_models), storage_label
            )

    def ensure_room_loaded(self, room_vm):
        """
        Lazy loader: Extracts geometry and assigns luminaires only when room is activated or calculated.
        Safe against unplaced MEP spaces or missing geometry.
        """
        if room_vm.is_loaded and room_vm.geometry is not None:
            return

        try:
            # 1. Extract geometry
            geom = SpaceExtractor.extract_geometry(room_vm.space_elem)
            if not geom or not geom.outer_boundary or len(geom.outer_boundary) < 3:
                room_vm.geometry = None
                room_vm.luminaires = []
                room_vm.is_loaded = True
                return

            room_vm.geometry = geom
            room_vm.room_area = geom.area

            # 2. Extract fixtures on-demand (Item 15)
            if self.all_fixtures_elements is None or self.cached_fixture_tuples is None:
                self.all_fixtures_elements = FixtureExtractor.get_all_fixtures(self.doc)
                self.cached_fixture_tuples = FixtureExtractor.prepare_fixtures_cache(self.doc, self.all_fixtures_elements)

            lums = FixtureExtractor.get_fixtures_for_room(self.doc, geom, self.cached_fixture_tuples)
            for lum in lums:
                self.match_luminaire_photometric(lum)
            room_vm.luminaires = lums
            room_vm.is_loaded = True

            # Item 5: Validate model fingerprint against live Revit geometry and fixtures
            if room_vm.result and getattr(room_vm.result, "model_fingerprint", None):
                from core.storage import compute_room_fingerprint
                current_fp = compute_room_fingerprint(room_vm.geometry, room_vm.luminaires, room_vm.custom_settings)
                if current_fp != room_vm.result.model_fingerprint:
                    room_vm.result.is_outdated = True
                    log_info(u"Raum '{}' als veraltet markiert (Modelländerung erkannt).".format(room_vm.Name))
        except Exception as ex:
            log_error(u"Fehler beim Laden von Raum '{}': {}".format(room_vm.Name, ex), exc=ex)
            room_vm.geometry = None
            room_vm.luminaires = []
            room_vm.is_loaded = True

    # ------------------------------------------------------------------
    # Photometrie-Zuordnung (PLAN.md 3.3)
    # ------------------------------------------------------------------
    @staticmethod
    def _single_luminaire_key(lum_id):
        return u"#ID:{}".format(lum_id)

    def mapped_file(self, mapping, fam, typ):
        """Absolute path of the file mapped to a type (stored relative / by name), or None."""
        stored = mapping.get(typ) or mapping.get(u"{} : {}".format(fam, typ))
        return self.ldt_library.resolve(stored) if stored else None

    def set_type_mapping(self, mapping, fam, typ, abs_path):
        stored = self.ldt_library.to_stored(abs_path)
        mapping[typ] = stored
        if fam:
            mapping[u"{} : {}".format(fam, typ)] = stored

    def resolved_datasheet_mapping(self):
        """{type key: absolute datasheet path} for the report (stored paths are relative)."""
        out = {}
        for key, stored in (self.type_datasheet_mapping or {}).items():
            path = self.ldt_library.resolve(stored) if stored else None
            if path:
                out[key] = path
        return out

    def load_photometry(self, path):
        """Parsed LDT/IES (each file is read once)."""
        return self.ldt_library.load_photometry(path, LDTParser.parse_file)

    def adopt_photometry_file(self, path, kind="ldt"):
        """File chosen by the user -> copy in the project folder (config/settings.json)."""
        return self.ldt_library.adopt(path, kind)

    def photometry_for_type(self, fam, typ, revit_file_hint=None, lum_id=None):
        """
        Photometry of a luminaire: (abs_path, data, source) or (None, None, None).
        Order: single luminaire assignment, type assignment, file name from the Revit type
        parameter (searched in project folder / library), luminaire catalog.
        """
        candidates = []
        if lum_id:
            stored = self.type_ldt_mapping.get(self._single_luminaire_key(lum_id))
            if stored:
                candidates.append((self.ldt_library.resolve(stored), u"Einzelleuchte", stored))
        stored = self.type_ldt_mapping.get(typ) or self.type_ldt_mapping.get(u"{} : {}".format(fam, typ))
        if stored:
            candidates.append((self.ldt_library.resolve(stored), u"Typzuordnung", stored))
        if revit_file_hint:
            candidates.append((self.ldt_library.resolve(revit_file_hint), u"Revit-Typparameter", revit_file_hint))
        candidates.append((self._catalog_match(fam, typ, auto_only=True), u"Katalog", None))
        for path, source, stored in candidates:
            if not path:
                if stored:
                    log_warning(u"LDT-Datei '{}' für '{} : {}' ({}) nicht gefunden – Projektordner/Bibliothek prüfen.".format(
                        stored, fam, typ, source))
                continue
            try:
                return path, self.load_photometry(path), source
            except Exception as ex:
                log_warning(u"LDT-Datei '{}' nicht lesbar: {}".format(path, ex))
        return None, None, None

    def _catalog_match(self, fam, typ, auto_only=False):
        """
        LDT file of the first matching entry in config/luminaire_catalog.json, or None.
        auto_only: only entries with "auto_assign": true (used without asking the user).
        """
        combined_name = u"{} {}".format(fam, typ)
        for entry in self.luminaire_catalog:
            if auto_only and not entry.get("auto_assign", False):
                continue
            fam_pat = entry.get("family_pattern", ".*")
            typ_pat = entry.get("type_pattern", ".*")
            try:
                fam_match = bool(re.search(fam_pat, fam, re.IGNORECASE))
                typ_match = bool(re.search(typ_pat, typ, re.IGNORECASE))
                comb_match = bool(re.search(fam_pat, combined_name, re.IGNORECASE)) and (
                    typ_pat == ".*" or bool(re.search(typ_pat, combined_name, re.IGNORECASE))
                )
            except re.error:
                continue
            if (fam_match and typ_match) or comb_match:
                ldt_name = entry.get("ldt_file", "")
                if not ldt_name:
                    continue
                for candidate_path in (os.path.join(cur_dir, "config", ldt_name), os.path.join(cur_dir, ldt_name)):
                    if os.path.exists(candidate_path):
                        return candidate_path
                found = self.ldt_library.resolve(ldt_name)
                if found:
                    return found
        return None

    def _try_auto_match_ldt(self, fam, typ):
        """
        'Vorschläge suchen' button only: catalog, then file names in the Demo folder that
        contain words of the family/type name. Returns (ldt_path, photo_obj) or (None, None).
        Not used automatically, because a name match is no proof of the right luminaire.
        """
        cat_path = self._catalog_match(fam, typ)
        if cat_path:
            try:
                return cat_path, self.load_photometry(cat_path)
            except Exception:
                pass
        # 2. Direct matching from Demo folder
        demo_dir = os.path.join(cur_dir, "Demo")
        if os.path.isdir(demo_dir):
            try:
                demo_files = [f for f in os.listdir(demo_dir) if f.lower().endswith((".ldt", ".ies"))]
                keywords = [k.lower() for k in (fam + " " + typ).replace("-", " ").replace("_", " ").split() if len(k) >= 3]
                for df in demo_files:
                    df_base = os.path.splitext(df)[0].lower()
                    if any(k in df_base for k in keywords):
                        full_df_path = os.path.join(demo_dir, df)
                        try:
                            return full_df_path, self.load_photometry(full_df_path)
                        except Exception:
                            pass
            except Exception:
                pass

        return None, None

    def match_luminaire_photometric(self, lum):
        """Matches a luminaire against the user type cache, catalog, or synthetic fallback."""
        typ = lum.type_name
        fam = lum.family_name
        lum.is_disabled = self.is_type_disabled(fam, typ)

        # Check user flux override
        if typ in self.type_flux_mapping:
            lum.luminous_flux = self.type_flux_mapping[typ]
        elif u"{} : {}".format(fam, typ) in self.type_flux_mapping:
            lum.luminous_flux = self.type_flux_mapping[u"{} : {}".format(fam, typ)]

        if lum.has_photometric_data:
            return

        # 1.-4. Einzelleuchte, Typzuordnung, Revit-Typparameter, Katalog
        revit_hint = lum.photometric_file or None
        path, photo, _source = self.photometry_for_type(fam, typ, revit_hint, lum_id=lum.id)
        if path and photo:
            lum.photometric_data = photo
            lum.photometric_file = path
            # Lichtstrom kommt aus der LDT; ein Revit-Parameter skaliert sie nicht.
            # Nur ein eigener Wert unter Leuchtentypen (Leuchtenlichtstrom) ersetzt ihn.
            if typ not in self.type_flux_mapping and u"{} : {}".format(fam, typ) not in self.type_flux_mapping:
                lum.luminous_flux = None
            return

        # 5. Fallback: synthetic downlight (Ergebnis "nicht nachweisfähig")
        lum.photometric_file = u""
        flux = lum.luminous_flux or 3000.0
        lum.photometric_data = LDTParser.create_synthetic_downlight(
            flux=flux, name=u"Standard: " + typ
        )

    def refresh_room_list(self, preserve_selection=True):
        """Filters and refreshes the room list while preserving current room selection."""
        current_active = self.active_room_vm
        active_id = current_active.Id if current_active else None

        hide_deactivated = False
        if hasattr(self, "ChkHideDeactivated") and self.ChkHideDeactivated:
            try:
                hide_deactivated = bool(self.ChkHideDeactivated.IsChecked)
            except Exception:
                hide_deactivated = False

        search = (self.TxtSearchRoom.Text or "").strip().lower()
        status_filter = self.current_room_filter()
        filtered = []
        item_to_reselect = None
        for vm in self.room_models:
            if hide_deactivated and vm.is_deactivated:
                continue
            if not room_matches_filter(vm, status_filter):
                continue
            if not search or (search in vm.Name.lower() or search in vm.Number.lower()):
                filtered.append(vm)
                if active_id is not None and vm.Id == active_id:
                    item_to_reselect = vm

        obs = ObservableCollection[System.Object]()
        for item in filtered:
            obs.Add(item)

        self._suppress_selection_event = True
        try:
            self.LstRooms.ItemsSource = obs
            if preserve_selection and item_to_reselect:
                self.LstRooms.SelectedItem = item_to_reselect
                self.active_room_vm = item_to_reselect
        finally:
            self._suppress_selection_event = False
        self.update_step_status()

    def current_room_filter(self):
        """Status filter selected in CboRoomFilter ('all', 'not_met', ...)."""
        try:
            idx = self.CboRoomFilter.SelectedIndex if (hasattr(self, "CboRoomFilter") and self.CboRoomFilter) else 0
        except Exception:
            idx = 0
        return ROOM_FILTERS[idx] if 0 <= idx < len(ROOM_FILTERS) else "all"

    def set_room_filter(self, filter_key):
        if hasattr(self, "CboRoomFilter") and self.CboRoomFilter and filter_key in ROOM_FILTERS:
            self.CboRoomFilter.SelectedIndex = ROOM_FILTERS.index(filter_key)
        self.refresh_room_list(preserve_selection=True)

    def OnRoomFilterChanged(self, sender, e):
        self.refresh_room_list(preserve_selection=True)

    def update_step_status(self):
        """Updates the three workflow step texts (luminaires, room types, results)."""
        try:
            t1, t2, t3 = step_status_texts(self.room_models, getattr(self, "project_luminaire_types", None))
            if hasattr(self, "TxtStepLuminaires") and self.TxtStepLuminaires:
                self.TxtStepLuminaires.Text = t1
            if hasattr(self, "TxtStepRooms") and self.TxtStepRooms:
                self.TxtStepRooms.Text = t2
            if hasattr(self, "TxtStepResults") and self.TxtStepResults:
                self.TxtStepResults.Text = t3
        except Exception as ex:
            log_warning(u"Status der Arbeitsschritte nicht aktualisiert: {}".format(ex))

    def OnStepLuminairesClick(self, sender, e):
        if hasattr(self, "TabProjectLuminaires") and self.TabProjectLuminaires:
            self.TabWorkspace.SelectedItem = self.TabProjectLuminaires

    def OnStepRoomsClick(self, sender, e):
        missing = any(r.room_type_missing and not r.is_deactivated for r in self.room_models)
        self.set_room_filter("missing_type" if missing else "all")
        if hasattr(self, "TabSettings") and self.TabSettings:
            self.TabWorkspace.SelectedItem = self.TabSettings

    def OnStepResultsClick(self, sender, e):
        self.refresh_multi_room_grid()
        if hasattr(self, "TabMultiRoom") and self.TabMultiRoom:
            self.TabWorkspace.SelectedItem = self.TabMultiRoom

    def OnHideDeactivatedChanged(self, sender, e):
        """Filters out deactivated rooms when checked."""
        self.refresh_room_list(preserve_selection=True)

    def OnToggleDeactivateRoom(self, sender, e):
        """Toggles deactivation state for all selected rooms in LstRooms or active room."""
        rooms_to_toggle = []
        if self.LstRooms.SelectedItems and self.LstRooms.SelectedItems.Count > 0:
            rooms_to_toggle = list(self.LstRooms.SelectedItems)
        elif self.active_room_vm:
            rooms_to_toggle = [self.active_room_vm]

        if not rooms_to_toggle:
            return

        new_state = not rooms_to_toggle[0].is_deactivated
        for vm in rooms_to_toggle:
            vm.IsDeactivated = new_state

        if self.active_room_vm in rooms_to_toggle:
            self._suppress_deactivate_event = True
            try:
                if hasattr(self, "ChkRoomIsActive") and self.ChkRoomIsActive:
                    self.ChkRoomIsActive.IsChecked = not self.active_room_vm.is_deactivated
            finally:
                self._suppress_deactivate_event = False

        self.refresh_room_list(preserve_selection=True)
        self.refresh_multi_room_grid()
        self._is_dirty = True
        self.save_cache()

        status_text = u"deaktiviert (ausgeschlossen)" if new_state else u"wieder aktiviert"
        if len(rooms_to_toggle) == 1:
            self.TxtStatus.Text = u"Raum '{}' wurde {}.".format(rooms_to_toggle[0].Name, status_text)
        else:
            self.TxtStatus.Text = u"{} Räume wurden {}.".format(len(rooms_to_toggle), status_text)

    def OnChkRoomIsActiveChanged(self, sender, e):
        """Synchronizes Tab 1 ChkRoomIsActive with active room deactivation state."""
        if getattr(self, "_suppress_deactivate_event", False) or not self.active_room_vm:
            return

        is_active = bool(self.ChkRoomIsActive.IsChecked)
        self.active_room_vm.IsDeactivated = not is_active
        self.refresh_room_list(preserve_selection=True)
        self.refresh_multi_room_grid()
        self._is_dirty = True
        self.save_cache()

        status_text = u"aktiviert" if is_active else u"deaktiviert (ausgeschlossen)"
        self.TxtStatus.Text = u"Raum '{}' ist nun {}.".format(self.active_room_vm.Name, status_text)

    def OnSearchRoomChanged(self, sender, e):
        self.refresh_room_list()

    def OnSelectAllRooms(self, sender, e):
        search = (self.TxtSearchRoom.Text or "").strip().lower()
        for vm in self.room_models:
            if vm.is_deactivated:
                vm.IsSelected = False
                continue
            if not search or (search in vm.Name.lower() or search in vm.Number.lower()):
                vm.IsSelected = True
        self.refresh_room_list()
        self.refresh_multi_room_grid()

    def OnDeselectAllRooms(self, sender, e):
        search = (self.TxtSearchRoom.Text or "").strip().lower()
        for vm in self.room_models:
            if not search or (search in vm.Name.lower() or search in vm.Number.lower()):
                vm.IsSelected = False
        self.refresh_room_list()
        self.refresh_multi_room_grid()

    def resolve_room_type(self, room_vm):
        """
        Room type of a room as (cat_idx, sub_idx) or None:
        1. stored type (by name), 2. stored indices, 3. keyword match on the room name.
        Older project files stored 'Unterrichtsräume' (0, 0) as silent fallback for
        every room that was clicked; if the room name clearly points to another type,
        the name match wins over such a stored (0, 0).
        """
        cats = getattr(self, "room_type_catalog", None) or []
        hit = find_type_by_name(cats, getattr(room_vm, "saved_category_name", None),
                                getattr(room_vm, "saved_subcategory_name", None))
        if hit:
            return hit
        name_hit = find_room_type(getattr(room_vm, "Name", u""), cats)
        c_idx = getattr(room_vm, "saved_category_idx", None)
        s_idx = getattr(room_vm, "saved_subcategory_idx", None)
        if c_idx is not None and s_idx is not None:
            try:
                c_idx, s_idx = int(c_idx), int(s_idx)
                if 0 <= c_idx < len(cats) and 0 <= s_idx < len(cats[c_idx].get("types", [])):
                    if (c_idx, s_idx) == (0, 0) and name_hit and name_hit != (0, 0):
                        return name_hit
                    return (c_idx, s_idx)
            except (TypeError, ValueError):
                pass
        return name_hit

    def room_type_item(self, hit):
        """RoomTypeItem for (cat_idx, sub_idx) or None."""
        if not hit:
            return None
        try:
            return self.category_items[hit[0]].Types[hit[1]]
        except (IndexError, AttributeError):
            return None

    def selected_room_type_hit(self):
        """(cat_idx, sub_idx) of the room type selected in the UI, or None."""
        try:
            c_idx = self.CboMainCategory.SelectedIndex
            s_idx = self.CboSubCategory.SelectedIndex
        except AttributeError:
            return None
        if c_idx is None or s_idx is None or c_idx < 0 or s_idx < 0:
            return None
        return (c_idx, s_idx)

    def store_room_type(self, room_vm, hit):
        """Remembers the room type of a room (indices and names)."""
        item = self.room_type_item(hit)
        if not item:
            return
        room_vm.saved_category_idx = hit[0]
        room_vm.saved_subcategory_idx = hit[1]
        room_vm.saved_category_name = self.category_items[hit[0]].Name
        room_vm.saved_subcategory_name = item.Name
        room_vm.room_type_name = item.Name
        room_vm.room_type_missing = False

    def build_settings_for_room(self, room_vm, ui_settings):
        """
        Calculation settings for one room of a (multi-room) calculation, or None if
        the room has no room type (it is then skipped instead of being evaluated
        against wrong requirements).
        - active room: current UI inputs (already contain its room type requirements)
        - room with stored settings: stored settings, requirements refreshed from its room type
        - otherwise: method options from the UI, planning values and requirements from its room type
        """
        if room_vm == self.active_room_vm:
            has_type = hasattr(self, "CboSubCategory") and self.CboSubCategory and self.CboSubCategory.SelectedItem is not None
            return ui_settings if has_type else None

        hit = self.resolve_room_type(room_vm)
        item = self.room_type_item(hit)
        if not item:
            return None
        self.store_room_type(room_vm, hit)

        cs = getattr(room_vm, "custom_settings", None)
        if cs:
            # Eingegebene Sollwerte nur behalten, wenn sie zum selben Raumtyp gehören
            same_type = (getattr(cs, "room_type", None) == item.Name)
            room_settings = apply_room_type(cs, item.Data, keep_user_targets=same_type)
        else:
            room_settings = settings_for_room_type(ui_settings, item.Data)
        if (room_vm.target_source or u"").startswith(u"Revit"):
            room_settings = room_settings.clone(target_illuminance=room_vm.target_lux,
                                                target_source=room_vm.target_source)
        return room_settings

    def find_matching_category(self, room_name):
        """Finds (cat_idx, sub_idx) for a room name, or (None, None) if no room type matches."""
        hit = find_room_type(room_name, getattr(self, "room_type_catalog", None) or [])
        if hit:
            return hit
        return None, None

    def OnRoomSelectionChanged(self, sender, e):
        """Updates right-side tabs when user clicks a room."""
        if getattr(self, "_suppress_selection_event", False):
            return

        try:
            selected_vm = self.LstRooms.SelectedItem
            if not selected_vm:
                return

            # Auto-save current UI parameter inputs to previous active room
            if self.active_room_vm and self.active_room_vm != selected_vm:
                try:
                    prev_settings = self.get_current_settings()
                    self.active_room_vm.custom_settings = prev_settings
                    self.active_room_vm.target_lux = prev_settings.target_illuminance
                    self.active_room_vm.target_source = prev_settings.target_source
                    if (hasattr(self, "CboMainCategory") and self.CboMainCategory and self.CboMainCategory.SelectedIndex >= 0
                            and hasattr(self, "CboSubCategory") and self.CboSubCategory and self.CboSubCategory.SelectedIndex >= 0):
                        self.store_room_type(self.active_room_vm,
                                             (self.CboMainCategory.SelectedIndex, self.CboSubCategory.SelectedIndex))
                except Exception:
                    pass

            self.active_room_vm = selected_vm

            # Sync active room deactivation checkbox
            self._suppress_deactivate_event = True
            try:
                if hasattr(self, "ChkRoomIsActive") and self.ChkRoomIsActive:
                    self.ChkRoomIsActive.IsChecked = not selected_vm.is_deactivated
            finally:
                self._suppress_deactivate_event = False

            # Lazy load room geometry & luminaires
            self.ensure_room_loaded(selected_vm)
            geom = selected_vm.geometry

            if not geom:
                self.TxtActiveRoomName.Text = u"{} (Keine Geometrie / Nicht platziert)".format(selected_vm.Name)
                self.TxtActiveRoomArea.Text = u"0.00 m²"
                self.TxtActiveRoomHeight.Text = u"0.00 m"
                self._set_ceiling_source_text(u"")
                self.DgLuminaires.ItemsSource = ObservableCollection[System.Object]()
                self.clear_result_display()
                self.TxtStatus.Text = u"Raum '{}' hat keine berechenbare Raumgeometrie im Modell.".format(selected_vm.Name)
                return

            self.TxtActiveRoomName.Text = u"{} (Nr. {})".format(geom.name, geom.number)
            self.TxtActiveRoomArea.Text = u"{:.2f} m²".format(geom.area)
            self.show_ceiling_height(selected_vm)

            # Determine room type: stored type, else keyword match on the room name
            type_hit = self.resolve_room_type(selected_vm)
            selected_vm.room_type_missing = type_hit is None
            cat_idx, sub_idx = type_hit if type_hit else (None, None)

            # Update category combos FIRST with suppressed events to prevent overwriting inputs
            self._suppress_category_event = True
            self._loading_room_inputs = True
            try:
                if cat_idx is not None and cat_idx < len(self.category_items):
                    self.CboMainCategory.SelectedIndex = cat_idx
                    self.update_subcategories_for_main_category(apply_inputs=False)
                    if sub_idx is not None and sub_idx < len(self.category_items[cat_idx].Types):
                        self.CboSubCategory.SelectedIndex = sub_idx
                        self.update_standard_info(self.category_items[cat_idx].Types[sub_idx])
                        selected_vm.room_type_name = self.category_items[cat_idx].Types[sub_idx].Name
                else:
                    # Kein Raumtyp erkannt: nichts still annehmen, Nutzer muss wählen
                    self.CboSubCategory.SelectedIndex = -1
                    self.CboMainCategory.SelectedIndex = -1
                    if hasattr(self, "TxtStandardInfo") and self.TxtStandardInfo:
                        self.TxtStandardInfo.Text = u"⚠ Kein Raumtyp erkannt – bitte Kategorie und Raumtyp wählen."
            finally:
                self._suppress_category_event = False

            # Populate parameter inputs: use custom_settings if present, else preset/defaults
            try:
                self._populate_room_inputs(selected_vm)
            finally:
                self._loading_room_inputs = False

            self._show_room_details(selected_vm, geom)
        except Exception as ex:
            self._loading_room_inputs = False
            self.TxtStatus.Text = u"Hinweis: Raumauswahl aktualisiert ({})".format(ex)

    def _populate_room_inputs(self, selected_vm):
        """Fills the parameter inputs from the room's stored settings or its room type."""
        if getattr(selected_vm, "custom_settings", None):
            cs = selected_vm.custom_settings
            self.TxtTargetLux.Text = u"{:.0f}".format(cs.target_illuminance)
            self.TxtTargetSource.Text = u"Quelle: {}".format(clean_source_label(cs.target_source))
            if hasattr(self, "TxtTargetU0") and self.TxtTargetU0:
                self.TxtTargetU0.Text = u"{:.2f}".format(getattr(cs, "target_u0", 0.60) if cs.target_u0 is not None else 0.60)
            self.TxtCalcHeight.Text = u"{:.2f}".format(cs.calc_height)
            if hasattr(self, "TxtCeilingHeight") and self.TxtCeilingHeight:
                ch = getattr(cs, "ceiling_height", None)
                self.TxtCeilingHeight.Text = u"{:.2f}".format(ch) if ch is not None else u""
            self.TxtMaintenanceFactor.Text = u"{:.2f}".format(cs.maintenance_factor) if cs.maintenance_factor is not None else u"0.80"
            self.TxtWallZone.Text = u"{:.2f}".format(cs.wall_zone_offset if cs.wall_zone_offset is not None else 0.50)
            if hasattr(self, "ChkExcludeBorderBand") and self.ChkExcludeBorderBand:
                self.ChkExcludeBorderBand.IsChecked = bool(getattr(cs, "exclude_border_band", True))
            rho_c_pct = int(round(cs.rho_ceiling * 100))
            rho_w_pct = int(round(cs.rho_walls * 100))
            rho_f_pct = int(round(cs.rho_floor * 100))
            self.TxtReflectances.Text = u"{} / {} / {}".format(rho_c_pct, rho_w_pct, rho_f_pct)
            if hasattr(self, "CboGridSpacing") and self.CboGridSpacing:
                if abs(cs.grid_spacing - 0.25) < 0.05:
                    self.CboGridSpacing.SelectedIndex = 1
                elif abs(cs.grid_spacing - 1.0) < 0.05:
                    self.CboGridSpacing.SelectedIndex = 3
                elif getattr(cs, "grid_profile", None) and getattr(cs.grid_profile, "custom_spacing", None) is None:
                    self.CboGridSpacing.SelectedIndex = 0
                else:
                    self.CboGridSpacing.SelectedIndex = 2
            if hasattr(self, "CboNormProfile") and self.CboNormProfile:
                np = str(getattr(cs, "normative_profile", "EN12464-1:2021"))
                if getattr(cs, "compare_profiles", False):
                    self.CboNormProfile.SelectedIndex = 2
                elif "ASR" in np.upper():
                    self.CboNormProfile.SelectedIndex = 1
                else:
                    self.CboNormProfile.SelectedIndex = 0
            if hasattr(self, "CboWorkPosture") and self.CboWorkPosture:
                wp = str(getattr(cs, "work_posture", "sitting")).lower()
                if "stand" in wp:
                    self.CboWorkPosture.SelectedIndex = 1
                elif "traffic" in wp or "verkehr" in wp:
                    self.CboWorkPosture.SelectedIndex = 2
                elif "custom" in wp or "benutzer" in wp:
                    self.CboWorkPosture.SelectedIndex = 3
                else:
                    self.CboWorkPosture.SelectedIndex = 0
            if hasattr(self, "CboIndirectMethod") and self.CboIndirectMethod:
                im = str(getattr(cs, "indirect_method", "radiosity")).lower()
                if not getattr(cs, "include_interreflections", True) or im in ("none", "false", "off"):
                    self.CboIndirectMethod.SelectedIndex = 2
                elif "split" in im:
                    self.CboIndirectMethod.SelectedIndex = 1
                else:
                    self.CboIndirectMethod.SelectedIndex = 0
            if hasattr(self, "CboPatchSize") and self.CboPatchSize:
                ps = getattr(cs, "target_patch_size", 0.80)
                ps = 0.80 if ps is None else float(ps)
                if ps <= 0.0:
                    self.CboPatchSize.SelectedIndex = 3  # Automatisch
                elif abs(ps - 0.40) < 0.05:
                    self.CboPatchSize.SelectedIndex = 1
                elif abs(ps - 1.20) < 0.05:
                    self.CboPatchSize.SelectedIndex = 2
                else:
                    self.CboPatchSize.SelectedIndex = 0
            if hasattr(self, "ChkInterreflections") and self.ChkInterreflections:
                self.ChkInterreflections.IsChecked = cs.include_interreflections
        else:
            if hasattr(self, "TxtCeilingHeight") and self.TxtCeilingHeight:
                self.TxtCeilingHeight.Text = u""
            selected_preset = self.CboSubCategory.SelectedItem if hasattr(self, "CboSubCategory") and self.CboSubCategory else None
            if selected_preset:
                self.apply_preset_to_inputs(selected_preset)
            else:
                self.TxtTargetLux.Text = u"{:.0f}".format(selected_vm.target_lux)
                self.TxtTargetSource.Text = u"Quelle: {}".format(clean_source_label(selected_vm.target_source))
                if hasattr(self, "TxtTargetU0") and self.TxtTargetU0:
                    self.TxtTargetU0.Text = u"0.60"

        # Gespeicherte Sollwerte gehören zu einem anderen Raumtyp (z. B. alter Standard
        # 'Unterrichtsräume'): Sollwerte des jetzt zugeordneten Raumtyps anzeigen
        cs = getattr(selected_vm, "custom_settings", None)
        sub_item = self.CboSubCategory.SelectedItem if hasattr(self, "CboSubCategory") and self.CboSubCategory else None
        if cs is not None and sub_item is not None and getattr(cs, "room_type", None) != sub_item.Name:
            self.apply_preset_targets(sub_item)

    def _set_ceiling_source_text(self, text):
        if hasattr(self, "TxtActiveRoomHeightSource") and self.TxtActiveRoomHeightSource:
            self.TxtActiveRoomHeightSource.Text = text or u""
            self.TxtActiveRoomHeightSource.ToolTip = text or None

    def show_ceiling_height(self, room_vm):
        """Shows the ceiling height used for the calculation and where it comes from in the room header."""
        geom = getattr(room_vm, "geometry", None) if room_vm else None
        if not geom:
            self.TxtActiveRoomHeight.Text = u"0.00 m"
            self._set_ceiling_source_text(u"")
            return
        cs = getattr(room_vm, "custom_settings", None)
        manual = getattr(cs, "ceiling_height", None) if cs is not None else None
        try:
            h, _src, label = resolve_ceiling_height(geom, getattr(room_vm, "luminaires", None), manual)
        except Exception as ex:
            log_warning(u"Deckenhöhe nicht ermittelbar: {}".format(ex))
            h, label = float(getattr(geom, "height", 0.0) or 0.0), u""
        self.TxtActiveRoomHeight.Text = u"{:.2f} m".format(h)
        self._set_ceiling_source_text(label)

    def _show_room_details(self, selected_vm, geom):
        """Updates luminaire table, status line and result display for the selected room."""
        # Update luminaires table
        lum_obs = ObservableCollection[System.Object]()
        for lum in selected_vm.luminaires:
            lum_obs.Add(LuminaireViewModel(lum, getattr(self.active_room_vm, "geometry", None)))
        self.DgLuminaires.ItemsSource = lum_obs

        # Update distinct luminaire types in CboLuminaireTypes
        self.update_luminaire_types_combo(selected_vm.luminaires)

        total_fixtures = len(self.all_fixtures_elements) if self.all_fixtures_elements is not None else 0
        self.TxtStatus.Text = u"Raum '{}' (Nr. {}): {} Leuchten erfasst (Modell gesamt: {} Leuchten).".format(
            geom.name, geom.number, len(selected_vm.luminaires), total_fixtures
        )

        if getattr(selected_vm, "room_type_missing", False):
            self.TxtStatus.Text += u" ⚠ Kein Raumtyp zugeordnet – Raum wird erst nach Wahl des Raumtyps berechnet."

        # If already calculated, show results
        if selected_vm.result:
            self.display_result(selected_vm.result)
        elif selected_vm.cached_summary:
            self.display_cached_summary(selected_vm.cached_summary)
        else:
            self.clear_result_display()

    def update_luminaire_types_combo(self, luminaires):
        """Populates CboLuminaireTypes with distinct Familientypen from given luminaires."""
        type_counts = {}
        type_families = {}
        type_samples = {}
        for lum in (luminaires or []):
            t_name = lum.type_name or u"Standard-Typ"
            type_counts[t_name] = type_counts.get(t_name, 0) + 1
            if t_name not in type_families and lum.family_name:
                type_families[t_name] = lum.family_name
            if t_name not in type_samples:
                type_samples[t_name] = lum

        type_obs = ObservableCollection[System.Object]()
        for t_name in sorted(type_counts.keys()):
            count = type_counts[t_name]
            fam = type_families.get(t_name, u"")
            sample = type_samples.get(t_name, None)
            type_obs.Add(LuminaireTypeGroupItem(t_name, count, fam, sample_luminaire=sample))

        self.CboLuminaireTypes.ItemsSource = type_obs
        if type_obs.Count > 0:
            self.CboLuminaireTypes.SelectedIndex = 0

    def OnLuminaireSelectionChanged(self, sender, e):
        """Synchronizes selected luminaire row with CboLuminaireTypes dropdown."""
        selected_lum_vm = self.DgLuminaires.SelectedItem
        if not selected_lum_vm or not self.CboLuminaireTypes.ItemsSource:
            return
        t_name = selected_lum_vm.luminaire.type_name
        for item in self.CboLuminaireTypes.ItemsSource:
            if item.TypeName == t_name:
                self.CboLuminaireTypes.SelectedItem = item
                break

    def OnApplyRoomType(self, sender, e):
        """Applies values from selected room type preset."""
        try:
            preset = self.CboSubCategory.SelectedItem if hasattr(self, "CboSubCategory") and self.CboSubCategory else None
            if not preset:
                return

            self.apply_preset_to_inputs(preset)

            if self.active_room_vm:
                # Sollwerte wie in den Eingabefeldern (abhängig vom Normprofil EN / ASR)
                applied = self.get_current_settings()
                self.active_room_vm.custom_settings = applied
                self.active_room_vm.target_lux = applied.target_illuminance
                self.active_room_vm.target_source = applied.target_source
                self.store_room_type(self.active_room_vm, self.selected_room_type_hit())
                self._is_dirty = True
                self.save_cache()
                self.refresh_room_list(preserve_selection=True)
                self.TxtStatus.Text = u"Werte aus Norm '{}' ({:.0f} lx) für Raum '{}' übernommen und gespeichert.".format(
                    preset.Name, preset.TargetLux, self.active_room_vm.Name
                )
        except Exception as ex:
            log_error(u"Fehler in OnApplyRoomType: {}".format(ex), exc=ex)
            forms.alert(u"Fehler beim Übernehmen der Normwerte:\n{}".format(ex), title="Fehler")

    def OnAssignLdtByType(self, sender, e):
        """
        Assigns an external LDT file to ALL luminaires of the selected Familientyp.
        Propagates across active room and any loaded rooms in memory, and persists in calculation_cache.json.
        """
        selected_type_item = self.CboLuminaireTypes.SelectedItem
        if not selected_type_item:
            forms.alert("Bitte wählen Sie zuerst einen Familientyp in der Auswahlliste aus.", title="Kein Familientyp gewählt")
            return

        target_type = selected_type_item.TypeName

        ldt_path = forms.pick_file(
            files_filter=PHOTOMETRY_FILE_FILTER,
            init_dir=self.ldt_library.default_pick_dir(),
            title=u"LDT / IES Datei für '{}' auswählen".format(target_type)
        )
        if not ldt_path:
            return

        try:
            photo = LDTParser.parse_file(ldt_path)
            ldt_path = self.adopt_photometry_file(ldt_path)

            # 1. Update in active room
            updated_count = 0
            if self.active_room_vm:
                for lum in self.active_room_vm.luminaires:
                    if lum.type_name == target_type:
                        lum.photometric_data = photo
                        lum.photometric_file = ldt_path
                        updated_count += 1

                # Refresh DataGrid
                lum_obs = ObservableCollection[System.Object]()
                for lum in self.active_room_vm.luminaires:
                    lum_obs.Add(LuminaireViewModel(lum))
                self.DgLuminaires.ItemsSource = lum_obs

            # 2. Propagate to ALL other loaded rooms in memory
            other_rooms_updated = 0
            for vm in self.room_models:
                if vm != self.active_room_vm and vm.is_loaded and vm.luminaires:
                    for lum in vm.luminaires:
                        if lum.type_name == target_type:
                            lum.photometric_data = photo
                            lum.photometric_file = ldt_path
                            other_rooms_updated += 1

            # 3. Save mapping for future rooms & restarts (relativ zum Projektordner)
            self.set_type_mapping(self.type_ldt_mapping, selected_type_item.FamilyName, target_type, ldt_path)
            self._is_dirty = True
            self.save_cache()

            msg = u"LDT-Datei erfolgreich zugewiesen an Familientyp:\n{}\n\n" \
                  u"Datei: {}\n" \
                  u"Name lt. LDT: {}\n" \
                  u"Lichtstrom: {:.0f} lm | Symmetrie: {}\n\n" \
                  u"→ {} Leuchten im aktiven Raum aktualisiert".format(
                      target_type, os.path.basename(ldt_path), photo.luminaire_name,
                      photo.luminous_flux, photo.symmetry, updated_count
                  )
            if other_rooms_updated > 0:
                msg += u"\n→ {} Leuchten in weiteren Räumen aktualisiert".format(other_rooms_updated)

            forms.alert(msg, title="Photometrie für Familientyp zugewiesen")
        except Exception as ex:
            forms.alert(u"Fehler beim Parsen der LDT-Datei:\n{}".format(ex), title="Ungültige LDT-Datei")

    def OnAssignLdtSingle(self, sender, e):
        """
        Assigns an external LDT file ONLY to the single selected luminaire in the table.
        """
        selected_lum_vm = self.DgLuminaires.SelectedItem
        if not selected_lum_vm:
            forms.alert("Bitte wählen Sie zuerst eine einzelne Leuchte in der Tabelle aus.", title="Keine Leuchte gewählt")
            return

        ldt_path = forms.pick_file(
            files_filter=PHOTOMETRY_FILE_FILTER,
            init_dir=self.ldt_library.default_pick_dir(),
            title="LDT / IES Datei für Einzelleuchte auswählen"
        )
        if not ldt_path:
            return

        try:
            photo = LDTParser.parse_file(ldt_path)
            ldt_path = self.adopt_photometry_file(ldt_path)
            selected_lum_vm.luminaire.photometric_data = photo
            selected_lum_vm.luminaire.photometric_file = ldt_path
            # dauerhaft speichern (bisher ging die Zuordnung beim Neueinlesen verloren)
            self.type_ldt_mapping[self._single_luminaire_key(selected_lum_vm.luminaire.id)] = \
                self.ldt_library.to_stored(ldt_path)
            self._is_dirty = True
            self.save_cache()

            # Refresh table
            if self.active_room_vm:
                lum_obs = ObservableCollection[System.Object]()
                for lum in self.active_room_vm.luminaires:
                    lum_obs.Add(LuminaireViewModel(lum))
                self.DgLuminaires.ItemsSource = lum_obs

            forms.alert(
                u"LDT-Datei erfolgreich für Einzelleuchte ID {} zugewiesen:\n{}\nLichtstrom: {:.0f} lm".format(
                    selected_lum_vm.luminaire.id, photo.luminaire_name, photo.luminous_flux
                ),
                title="Photometrie für Einzelleuchte zugewiesen"
            )
        except Exception as ex:
            forms.alert(u"Fehler beim Parsen der LDT-Datei:\n{}".format(ex), title="Ungültige LDT-Datei")

    def get_current_settings(self):
        """Constructs CalculationSettings instance from UI fields."""
        try:
            target_lux = float(self.TxtTargetLux.Text.replace(",", "."))
        except (ValueError, AttributeError):
            target_lux = 500.0

        try:
            target_u0 = float(self.TxtTargetU0.Text.replace(",", ".")) if (hasattr(self, "TxtTargetU0") and self.TxtTargetU0) else 0.60
        except (ValueError, AttributeError):
            target_u0 = 0.60

        try:
            calc_h = float(self.TxtCalcHeight.Text.replace(",", "."))
        except (ValueError, AttributeError):
            calc_h = 0.75

        # Deckenhöhe: leer = automatisch (Raumparameter, Modell, Leuchten, Revit-Raum)
        ceiling_h = None
        if hasattr(self, "TxtCeilingHeight") and self.TxtCeilingHeight:
            ceiling_h = parse_length_m(self.TxtCeilingHeight.Text)
            if ceiling_h is not None and not ceiling_is_plausible(ceiling_h):
                self.TxtStatus.Text = u"Deckenhöhe '{}' ist nicht plausibel ({:.2f}–{:.0f} m) und wird ignoriert.".format(
                    self.TxtCeilingHeight.Text, CEILING_MIN, CEILING_MAX)
                ceiling_h = None

        try:
            mf = float(self.TxtMaintenanceFactor.Text.replace(",", ".")) if (hasattr(self, "TxtMaintenanceFactor") and self.TxtMaintenanceFactor and self.TxtMaintenanceFactor.Text) else 0.80
        except (ValueError, AttributeError):
            mf = 0.80

        try:
            wz = float(self.TxtWallZone.Text.replace(",", ".")) if (hasattr(self, "TxtWallZone") and self.TxtWallZone and self.TxtWallZone.Text) else 0.50
        except (ValueError, AttributeError):
            wz = 0.50

        exclude_bb = bool(self.ChkExcludeBorderBand.IsChecked) if (hasattr(self, "ChkExcludeBorderBand") and self.ChkExcludeBorderBand) else True

        # Normative Profile & Standards
        norm_idx = self.CboNormProfile.SelectedIndex if (hasattr(self, "CboNormProfile") and self.CboNormProfile) else 0
        if norm_idx == 1:
            norm_profile = "ASR_A3.4"
            eval_std = "ASR A3.4:2023"
            compare_prof = False
        elif norm_idx == 2:
            norm_profile = "EN12464-1:2021"
            eval_std = "DIN EN 12464-1 & ASR A3.4"
            compare_prof = True
        else:
            norm_profile = "EN12464-1:2021"
            eval_std = "DIN EN 12464-1:2021"
            compare_prof = False

        # Work Posture
        posture_idx = self.CboWorkPosture.SelectedIndex if (hasattr(self, "CboWorkPosture") and self.CboWorkPosture) else 0
        if posture_idx == 1:
            posture = "standing"
        elif posture_idx == 2:
            posture = "traffic"
        elif posture_idx == 3:
            posture = "custom"
        else:
            posture = "sitting"

        # Grid Spacing
        idx = self.CboGridSpacing.SelectedIndex if (hasattr(self, "CboGridSpacing") and self.CboGridSpacing) else 2
        custom_sp = None
        if idx == 0:
            spacing = 0.50
            custom_sp = None
        elif idx == 1:
            spacing = 0.25
            custom_sp = 0.25
        elif idx == 3:
            spacing = 1.00
            custom_sp = 1.00
        else:
            spacing = 0.50
            custom_sp = 0.50

        # Indirect Method
        ind_idx = self.CboIndirectMethod.SelectedIndex if (hasattr(self, "CboIndirectMethod") and self.CboIndirectMethod) else 0
        if ind_idx == 1:
            indirect_method = "legacy_split_flux"
            include_refl = True
        elif ind_idx == 2:
            indirect_method = "none"
            include_refl = False
        else:
            indirect_method = "radiosity"
            include_refl = True

        # Patch size
        patch_idx = self.CboPatchSize.SelectedIndex if (hasattr(self, "CboPatchSize") and self.CboPatchSize) else 0
        if patch_idx == 1:
            patch_size = 0.40
        elif patch_idx == 2:
            patch_size = 1.20
        elif patch_idx == 3:
            patch_size = 0.0  # Automatisch nach Raumgröße (core.radiosity.auto_patch_size)
        else:
            patch_size = 0.80

        preset = self.CboSubCategory.SelectedItem if hasattr(self, "CboSubCategory") and self.CboSubCategory else None
        if not preset:
            preset = getattr(self, "CboRoomType", None)
            if preset:
                preset = preset.SelectedItem
        room_type_name = preset.Name if preset else u"Büro"

        # Parse reflectances: "70 / 50 / 20"
        rho_c = 0.70
        rho_w = 0.50
        rho_f = 0.20
        try:
            txt_ref = self.TxtReflectances.Text.strip()
            parts = re.split(r'[/,;\s]+', txt_ref)
            parts = [p for p in parts if p]
            if len(parts) >= 3:
                v0 = float(parts[0])
                v1 = float(parts[1])
                v2 = float(parts[2])
                rho_c = (v0 / 100.0) if v0 > 1.0 else v0
                rho_w = (v1 / 100.0) if v1 > 1.0 else v1
                rho_f = (v2 / 100.0) if v2 > 1.0 else v2
        except Exception:
            pass

        existing = getattr(self.active_room_vm, "custom_settings", None) if getattr(self, "active_room_vm", None) else None
        grid_prof = GridProfile(
            norm_version=norm_profile,
            wall_zone_offset=wz,
            custom_spacing=custom_sp,
            exclude_border_band=exclude_bb,
            n_rounding=getattr(existing, "n_rounding", "up") if existing else "up",
            wall_zone_method=getattr(existing, "wall_zone_method", "bounding_box") if existing else "bounding_box"
        )

        if existing:
            cur = existing.clone(
                calc_height=calc_h,
                grid_spacing=spacing,
                maintenance_factor=mf,
                rho_ceiling=rho_c,
                rho_walls=rho_w,
                rho_floor=rho_f,
                target_illuminance=target_lux,
                target_source=clean_source_label(self.TxtTargetSource.Text) or u"Normvorgabe DIN EN 12464-1",
                room_type=room_type_name,
                wall_zone_offset=wz,
                include_interreflections=include_refl,
                target_u0=target_u0,
                exclude_border_band=exclude_bb,
                normative_profile=norm_profile,
                evaluation_standard=eval_std,
                work_posture=posture,
                compare_profiles=compare_prof,
                indirect_method=indirect_method,
                target_patch_size=patch_size,
                grid_custom_spacing=custom_sp,
                ceiling_height=ceiling_h
            )
        else:
            cur = CalculationSettings(
                calc_height=calc_h,
                grid_spacing=spacing,
                maintenance_factor=mf,
                rho_ceiling=rho_c,
                rho_walls=rho_w,
                rho_floor=rho_f,
                target_illuminance=target_lux,
                target_source=clean_source_label(self.TxtTargetSource.Text) or u"Normvorgabe DIN EN 12464-1",
                room_type=room_type_name,
                wall_zone_offset=wz,
                include_interreflections=include_refl,
                target_u0=target_u0,
                exclude_border_band=exclude_bb,
                normative_profile=norm_profile,
                evaluation_standard=eval_std,
                work_posture=posture,
                compare_profiles=compare_prof,
                indirect_method=indirect_method,
                target_patch_size=patch_size,
                grid_profile=grid_prof,
                ceiling_height=ceiling_h
            )

        # Anforderungen (Wand, Decke, Ez, UGR, Normzeile) immer aus dem gewählten Raumtyp;
        # Sollwert und U0 bleiben die im Fenster eingegebenen Werte.
        sub_item = self.CboSubCategory.SelectedItem if hasattr(self, "CboSubCategory") and self.CboSubCategory else None
        if sub_item is not None and hasattr(sub_item, "Data"):
            cur = apply_room_type(cur, sub_item.Data, keep_user_targets=True)
        return cur

    def OnSaveSettings(self, sender, e):
        """Saves current UI parameter settings to the active room and persists to project storage."""
        try:
            if not self.active_room_vm:
                forms.alert("Bitte wählen Sie zuerst einen Raum aus.", title="Kein Raum aktiv")
                return

            settings = self.get_current_settings()
            self.active_room_vm.target_lux = settings.target_illuminance
            self.active_room_vm.target_source = u"Manuelle Vorgabe ({:.0f} lx)".format(settings.target_illuminance)
            self.active_room_vm.custom_settings = settings
            self.store_room_type(self.active_room_vm, self.selected_room_type_hit())
            self.show_ceiling_height(self.active_room_vm)

            self.TxtTargetSource.Text = u"Quelle: Manuelle Vorgabe ({:.0f} lx)".format(settings.target_illuminance)
            self.refresh_room_list(preserve_selection=True)

            # If already calculated, re-evaluate target compliance
            if self.active_room_vm.result:
                self.active_room_vm.result.settings = settings
                try:
                    self.active_room_vm.result.compute_statistics()
                except Exception as stat_err:
                    log_warning(u"compute_statistics in OnSaveSettings: {}".format(stat_err))
                self.display_result(self.active_room_vm.result)

            # Persist immediately to project database
            self._is_dirty = True
            self.save_cache()

            storage_file = os.path.basename(getattr(self, "cache_file_path", "Lichtberechnung.json"))
            t_u0 = getattr(settings, "target_u0", 0.60) or 0.60
            h_val = getattr(settings, "calc_height", 0.75) or 0.75
            wz_val = getattr(settings, "wall_zone_offset", 0.50) or 0.50
            self.TxtStatus.Text = u"Einstellungen für Raum '{}' gespeichert (Soll: {:.0f} lx, U0: {:.2f}, h={:.2f} m, Rand={:.2f} m) in: {}".format(
                self.active_room_vm.Name, settings.target_illuminance, t_u0, h_val, wz_val, storage_file
            )
        except Exception as ex:
            log_error(u"Fehler in OnSaveSettings: {}".format(ex), exc=ex)
            forms.alert(u"Fehler beim Speichern der Raum-Einstellungen:\n{}".format(ex), title="Fehler")

    @staticmethod
    def _room_label(room_vm):
        return u"{} {}".format(room_vm.Number or u"", room_vm.Name or u"").strip()

    @staticmethod
    def _format_room_report(sections, limit=25):
        """Text for an alert listing rooms per reason."""
        parts = []
        for title, rooms in sections:
            lines = list(rooms[:limit])
            if len(rooms) > limit:
                lines.append(u"... und {} weitere".format(len(rooms) - limit))
            parts.append(u"{}\n  {}".format(title, u"\n  ".join(lines)))
        return u"\n\n".join(parts)

    def _begin_long_task(self):
        """Shows progress bar and 'Abbrechen' button."""
        self._cancel_requested = False
        self.PbCalculation.Visibility = Visibility.Visible
        self.PbCalculation.Value = 0
        if hasattr(self, "BtnCancelCalculation") and self.BtnCancelCalculation:
            self.BtnCancelCalculation.Visibility = Visibility.Visible
            self.BtnCancelCalculation.IsEnabled = True
        for name in ("BtnCalculate", "BtnCalculateChanged"):
            btn = getattr(self, name, None)
            if btn is not None:
                btn.IsEnabled = False

    def _end_long_task(self):
        self.PbCalculation.Value = 100
        self.PbCalculation.Visibility = Visibility.Collapsed
        if hasattr(self, "BtnCancelCalculation") and self.BtnCancelCalculation:
            self.BtnCancelCalculation.Visibility = Visibility.Collapsed
        for name in ("BtnCalculate", "BtnCalculateChanged"):
            btn = getattr(self, name, None)
            if btn is not None:
                btn.IsEnabled = True

    def OnCancelCalculationClick(self, sender, e):
        """Stops the running calculation at the next progress step."""
        self._cancel_requested = True
        self.TxtStatus.Text = u"Abbruch angefordert – laufender Rechenschritt wird beendet..."
        if hasattr(self, "BtnCancelCalculation") and self.BtnCancelCalculation:
            self.BtnCancelCalculation.IsEnabled = False

    def check_for_changes(self, rooms):
        """
        Reads the rooms again from Revit and compares each stored result with the current
        state (geometry, luminaires, photometry, settings of its room type). Marks changed
        results as outdated. Returns the rooms that need a calculation (changed or never
        calculated); rooms without room type or geometry are left out.
        """
        self.all_fixtures_elements = None
        self.cached_fixture_tuples = None
        CeilingFinder.reset()
        ui_settings = self.get_current_settings()
        need = []
        total = max(1, len(rooms))
        for idx, room_vm in enumerate(rooms):
            if room_vm.is_deactivated:
                continue
            if self._cancel_requested:
                break
            self.TxtStatus.Text = u"Prüfe Änderungen: Raum {} von {} ({})...".format(idx + 1, len(rooms), room_vm.Name)
            self.PbCalculation.Value = int(100.0 * idx / total)
            try:
                System.Windows.Forms.Application.DoEvents()
            except Exception:
                pass
            room_vm.is_loaded = False
            room_vm.geometry = None
            room_vm.luminaires = []
            self.ensure_room_loaded(room_vm)
            if not room_vm.geometry or getattr(room_vm.geometry, "area", 0) <= 0:
                continue
            for lum in room_vm.luminaires or []:
                lum.is_disabled = self.is_type_disabled(lum.family_name, lum.type_name)
            settings = self.build_settings_for_room(room_vm, ui_settings)
            if settings is None:
                continue
            if room_vm.result is None:
                need.append(room_vm)
                continue
            current_fp = compute_room_fingerprint(room_vm.geometry, room_vm.luminaires, settings)
            changed = current_fp != getattr(room_vm.result, "model_fingerprint", None)
            room_vm.result.is_outdated = changed
            if changed:
                need.append(room_vm)
        return need

    def OnCalculateChangedClick(self, sender, e):
        """Calculates only rooms that changed since their last calculation or were never calculated."""
        rooms = self.checked_rooms() or [r for r in self.room_models if not r.is_deactivated]
        if not rooms:
            forms.alert(u"Keine aktiven Räume vorhanden.", title=u"Nichts zu berechnen")
            return
        self._begin_long_task()
        try:
            need = self.check_for_changes(rooms)
        finally:
            self._end_long_task()
        self.refresh_room_list(preserve_selection=True)
        if self._cancel_requested:
            self.TxtStatus.Text = u"Prüfung abgebrochen."
            return
        if not need:
            self.TxtStatus.Text = u"Alle {} geprüften Ergebnisse sind aktuell.".format(len(rooms))
            forms.alert(u"Alle Ergebnisse sind aktuell. Es muss nichts neu berechnet werden.", title=u"Aktuell")
            return
        self.OnCalculateClick(None, None, target_rooms=need)

    # ------------------------------------------------------------------
    # Ergebnisse in Revit schreiben (PLAN.md 3.2)
    # ------------------------------------------------------------------
    def rooms_for_writing(self):
        """Checked rooms with a result, else all rooms with a result."""
        checked = [r for r in self.checked_rooms() if has_result(r)]
        if checked:
            return checked
        return [r for r in self.room_models if has_result(r)]

    def OnWriteToRevitClick(self, sender, e):
        rooms = self.rooms_for_writing()
        if not rooms:
            forms.alert(u"Es gibt noch keine berechneten Räume.", title=u"Ergebnisse in Revit schreiben")
            return
        self.write_results_to_revit(rooms)

    def write_results_to_revit(self, rooms, quiet=False):
        """
        Writes the results of rooms into the parameters configured in
        config/settings.json. quiet: only report problems.
        """
        mapping = self.tool_settings.get("result_parameters")
        entries = []
        for vm in rooms:
            assignments = parameter_assignments(vm, mapping)
            if assignments:
                entries.append((vm.space_elem, self._room_label(vm), assignments))
        if not entries:
            if not quiet:
                forms.alert(u"Keine Ergebnisparameter konfiguriert (config/settings.json, result_parameters).",
                            title=u"Ergebnisse in Revit schreiben")
            return
        doc = self.doc
        self.TxtStatus.Text = u"Schreibe Ergebnisse von {} Räumen in Revit ...".format(len(entries))

        def _write(uiapp):
            return write_room_results(doc, entries, DB)

        def _done(report, error):
            if error is not None:
                log_error(u"Ergebnisse konnten nicht geschrieben werden: {}".format(error), exc=error)
                self.TxtStatus.Text = u"Ergebnisse konnten nicht geschrieben werden."
                forms.alert(u"Ergebnisse konnten nicht geschrieben werden:\n{}".format(error),
                            title=u"Ergebnisse in Revit schreiben")
                return
            self.TxtStatus.Text = u"Ergebnisse in Revit geschrieben: {} Räume.".format(report.rooms_written)
            for line in report.message_lines()[1:]:
                if line.strip():
                    log_warning(line)
            if not quiet or not report.ok:
                forms.alert(u"\n".join(report.message_lines()), title=u"Ergebnisse in Revit schreiben")

        self.revit_actions.run(_write, _done)

    def checked_rooms(self):
        """Checked, active rooms (restricted to the search filter, if any)."""
        search = (self.TxtSearchRoom.Text or "").strip().lower()
        rooms = [r for r in self.room_models if r.IsSelected and not r.is_deactivated]
        if search:
            rooms = [r for r in rooms if search in r.Name.lower() or search in r.Number.lower()]
        return rooms

    def OnCalculateClick(self, sender, e, target_rooms=None):
        """Executes photometric calculation for selected rooms (or active room)."""
        if target_rooms is not None:
            selected_rooms = list(target_rooms)
        else:
            selected_rooms = self.checked_rooms()

            # Fallback: if no checkbox checked, calculate active room
            if not selected_rooms and self.active_room_vm:
                if self.active_room_vm.is_deactivated:
                    forms.alert("Der aktive Raum ist deaktiviert. Bitte aktivieren Sie den Raum zuerst, um ihn zu berechnen.", title="Raum deaktiviert")
                    return
                selected_rooms = [self.active_room_vm]

        if not selected_rooms:
            forms.alert("Bitte haken Sie mindestens einen aktiven Raum in der Liste an.", title="Keine Räume ausgewählt")
            return

        settings = self.get_current_settings()

        # Sync active room target lux and category indices
        if self.active_room_vm and self.active_room_vm in selected_rooms:
            self.active_room_vm.target_lux = settings.target_illuminance
            self.active_room_vm.custom_settings = settings
            self.store_room_type(self.active_room_vm, self.selected_room_type_hit())

        self._begin_long_task()

        total = len(selected_rooms)
        calculated_count = 0
        calculated_vms = []
        skipped_no_type = []
        skipped_no_geometry = []
        failed_rooms = []
        cancelled = False
        for idx, room_vm in enumerate(selected_rooms):
            if room_vm.is_deactivated:
                continue
            if self._cancel_requested:
                cancelled = True
                break

            self.TxtStatus.Text = u"Berechne Raum {} von {} ({})...".format(idx + 1, total, room_vm.Name)
            self.PbCalculation.Value = int((float(idx) / total) * 100)

            # Ensure geometry and fixtures are loaded
            self.ensure_room_loaded(room_vm)

            if not room_vm.geometry or getattr(room_vm.geometry, "area", 0) <= 0:
                self.TxtStatus.Text = u"Raum '{}' hat keine berechenbare Geometrie und wird übersprungen.".format(room_vm.Name)
                skipped_no_geometry.append(self._room_label(room_vm))
                continue

            # Ensure luminaire disabled state is up to date with project settings
            if room_vm.luminaires:
                for lum in room_vm.luminaires:
                    lum.is_disabled = self.is_type_disabled(lum.family_name, lum.type_name)

            # Room specific settings (Raumtyp-Anforderungen je Raum, nicht die des aktiven Raums)
            room_settings = self.build_settings_for_room(room_vm, settings)
            if room_settings is None:
                skipped_no_type.append(self._room_label(room_vm))
                continue

            def _calc_progress(sub_pct, msg):
                try:
                    room_weight = 100.0 / max(1, total)
                    overall_pct = int(idx * room_weight + (sub_pct / 100.0) * room_weight)
                    self.PbCalculation.Value = min(100, max(0, overall_pct))
                    self.TxtStatus.Text = u"Berechne Raum {}/{} ({}): {}% - {}".format(
                        idx + 1, total, room_vm.Name, sub_pct, msg
                    )
                    System.Windows.Forms.Application.DoEvents()
                except Exception:
                    pass
                if self._cancel_requested:
                    raise CalculationCancelled()

            try:
                result = LightingEngine.calculate(
                    room_vm.geometry, room_vm.luminaires, room_settings,
                    progress_callback=_calc_progress
                )
                result.view_rotation_deg = 0
                result.view_flip_h = False
                result.view_flip_v = False
                from core.storage import compute_room_fingerprint
                result.model_fingerprint = compute_room_fingerprint(room_vm.geometry, room_vm.luminaires, room_settings)
                result.is_outdated = False

                room_vm.result = result
                room_vm.cached_summary = None
                room_vm.custom_settings = room_settings
                room_vm.target_lux = room_settings.target_illuminance
                room_vm.target_source = room_settings.target_source

                self.calculation_results[room_vm.Id] = result
                calculated_count += 1
                calculated_vms.append(room_vm)
            except CalculationCancelled:
                cancelled = True
                break
            except Exception as calc_err:
                log_error(u"Fehler bei Berechnung von Raum '{}': {}".format(room_vm.Name, calc_err), exc=calc_err)
                self.TxtStatus.Text = u"Fehler bei Berechnung von Raum '{}': {}".format(room_vm.Name, calc_err)
                failed_rooms.append(u"{}: {}".format(self._room_label(room_vm), calc_err))

        self._end_long_task()
        self.TxtStatus.Text = u"Berechnung {} für {} Raum/Räume.".format(
            u"abgebrochen" if cancelled else u"abgeschlossen", calculated_count)
        if skipped_no_type:
            self.TxtStatus.Text += u" {} ohne Raumtyp übersprungen.".format(len(skipped_no_type))
        report = []
        if failed_rooms:
            report.append((u"Fehler bei der Berechnung (Details im Protokoll):", failed_rooms))
        if skipped_no_type:
            report.append((u"Kein Raumtyp zugeordnet (Raum auswählen, Raumtyp wählen, 'Raumtyp übernehmen'):", skipped_no_type))
        if skipped_no_geometry:
            report.append((u"Keine berechenbare Geometrie (Raum nicht platziert oder nicht umschlossen):", skipped_no_geometry))
        if report:
            forms.alert(self._format_room_report(report), title=u"Nicht alle Räume berechnet")

        if calculated_vms and self.tool_settings.get("write_results_after_calculation"):
            self.write_results_to_revit(calculated_vms, quiet=True)

        # Update Multi-Room Grid according to active export scope
        self.refresh_multi_room_grid()

        # Plausibilitätsprüfung der Leuchtenzuordnung (Item 3)
        fixture_to_rooms = {}
        for r_vm in self.room_models:
            if getattr(r_vm, "luminaires", None):
                for lum in r_vm.luminaires:
                    fixture_to_rooms.setdefault(lum.id, []).append(r_vm.Name)

        multi_assigned = [f_id for f_id, rms in fixture_to_rooms.items() if len(rms) > 1]
        if multi_assigned:
            log_warning(u"Plausibilitätsprüfung: {} Leuchte(n) mehr als einem Raum zugeordnet: {}".format(
                len(multi_assigned), multi_assigned
            ))
            if hasattr(self, "TxtMultiRoomSummary") and self.TxtMultiRoomSummary:
                self.TxtMultiRoomSummary.Text += u" ⚠️ Hinweis: {} Leuchte(n) in >1 Räumen erfasst.".format(len(multi_assigned))
        else:
            log_info(u"Plausibilitätsprüfung: Alle Leuchten sind eindeutig höchstens einem Raum zugeordnet.")

        # Save to persistent cache
        self._is_dirty = True
        self.save_cache()

        # Refresh list badges
        self.refresh_room_list()

        # Display active room results
        if self.active_room_vm and self.active_room_vm.result:
            if len(selected_rooms) > 1 and hasattr(self, "TabMultiRoom") and self.TabMultiRoom:
                self.TabWorkspace.SelectedItem = self.TabMultiRoom
            elif hasattr(self, "TabHeatmap") and self.TabHeatmap:
                self.TabWorkspace.SelectedItem = self.TabHeatmap
            self._last_rendered_result_id = None
            self.display_result(self.active_room_vm.result)

    def display_result(self, result):
        """Displays KPI cards and renders SVG Heatmap via temp file (crash-safe)."""
        self.TxtResultEm.Text = u"{:.1f} lx".format(result.em)
        self.TxtResultMinMax.Text = u"{:.1f} / {:.1f} lx".format(result.emin, result.emax)
        self.TxtResultU0.Text = u"{:.3f}".format(result.u0)
        self.TxtResultTargetCmp.Text = u"Soll: {:.0f} lx".format(result.settings.target_illuminance)
        if hasattr(self, "TxtResultEmBreakdown"):
            self.TxtResultEmBreakdown.Text = u"Direkt: {:.0f} lx | Indirekt: {:.0f} lx".format(
                getattr(result, "em_direct", result.em), getattr(result, "em_indirect", 0.0)
            )

        if getattr(result, "is_outdated", False):
            self.TxtResultStatus.Text = u"VERALTET (Modell geändert)"
            self.TxtResultStatus.Foreground = Brushes.DarkOrange
            self.BorderResultStatus.Background = Brushes.LightSalmon
        elif result.target_met:
            self.TxtResultStatus.Text = u"ERFÜLLT"
            self.TxtResultStatus.Foreground = Brushes.Green
            self.BorderResultStatus.Background = Brushes.Honeydew
        else:
            self.TxtResultStatus.Text = u"NICHT ERFÜLLT"
            self.TxtResultStatus.Foreground = Brushes.Red
            self.BorderResultStatus.Background = Brushes.MistyRose

        self.show_requirement_summary(result)

        # Target U0 comparison
        if hasattr(self, "TxtResultTargetU0Cmp") and self.TxtResultTargetU0Cmp:
            self.TxtResultTargetU0Cmp.Text = u"Soll: ≥ {:.2f}".format(getattr(result, "target_u0", 0.60) or 0.60)

        # Secondary Areas: Ceiling & Walls (EN 12464-1 5.3.6)
        if hasattr(self, "TxtResultCeilingEm") and self.TxtResultCeilingEm:
            self.TxtResultCeilingEm.Text = u"{:.1f} lx".format(result.em_ceiling)
        if hasattr(self, "TxtResultCeilingTarget") and self.TxtResultCeilingTarget:
            c_area = getattr(result, "evaluation_areas", {}).get("ceiling")
            s_c = getattr(c_area, "target_em", getattr(result, "target_em_ceiling", 100.0))
            self.TxtResultCeilingTarget.Text = u"Soll: ≥ {:.0f} lx (EN 5.3.6)".format(s_c)

        if hasattr(self, "TxtResultWallsEm") and self.TxtResultWallsEm:
            self.TxtResultWallsEm.Text = u"{:.1f} lx".format(result.em_walls)
        if hasattr(self, "TxtResultWallsTarget") and self.TxtResultWallsTarget:
            w_area = getattr(result, "evaluation_areas", {}).get("walls")
            s_w = getattr(w_area, "target_em", getattr(result, "target_em_wall", 150.0))
            self.TxtResultWallsTarget.Text = u"Soll: ≥ {:.0f} lx (EN 5.3.6)".format(s_w)

        # Cylindrical / Vertical illuminance (Em,z / Ev)
        if hasattr(self, "TxtResultCylindricalEm") and self.TxtResultCylindricalEm:
            em_cyl = getattr(result, "em_cylindrical", 0.0) or 0.0
            self.TxtResultCylindricalEm.Text = u"{:.1f} lx".format(em_cyl)
        if hasattr(self, "TxtResultCylindricalTarget") and self.TxtResultCylindricalTarget:
            cyl_area = getattr(result, "evaluation_areas", {}).get("cylindrical")
            s_cyl = getattr(cyl_area, "target_em", getattr(result, "target_em_cylindrical", 150.0))
            self.TxtResultCylindricalTarget.Text = u"Soll: ≥ {:.0f} lx (EN 5.6.2)".format(s_cyl)

        # Normative compliance
        if hasattr(self, "TxtResultNormCompliance") and self.TxtResultNormCompliance:
            is_compliant = getattr(result, "norm_met", result.target_met)
            if is_compliant:
                self.TxtResultNormCompliance.Text = u"KONFORM"
                self.TxtResultNormCompliance.Foreground = Brushes.Green
                if hasattr(self, "BorderResultNorm") and self.BorderResultNorm:
                    self.BorderResultNorm.Background = Brushes.Honeydew
            else:
                self.TxtResultNormCompliance.Text = u"NICHT KONFORM"
                self.TxtResultNormCompliance.Foreground = Brushes.Red
                if hasattr(self, "BorderResultNorm") and self.BorderResultNorm:
                    self.BorderResultNorm.Background = Brushes.MistyRose
        if hasattr(self, "TxtResultNormDetail") and self.TxtResultNormDetail:
            std_name = "DIN EN 12464-1" if "EN" in str(getattr(result, "normative_profile", "EN")) else "ASR A3.4"
            em_check = u"✓" if getattr(result, "em_met", True) else u"✗"
            u0_check = u"✓" if getattr(result, "u0_met", True) else u"✗"
            self.TxtResultNormDetail.Text = u"{}: Em {} | U0 {}".format(std_name, em_check, u0_check)
            if not bool(getattr(result, "requirements_verified", True)):
                self.TxtResultNormDetail.Text += u" · Sollwerte ungeprüft (Vorschlag)"
                self.TxtResultNormDetail.ToolTip = (u"Die Anforderungswerte dieses Raumtyps sind Vorschlagswerte und noch nicht "
                                                    u"gegen den Normtext geprüft (data/requirements_en_12464_1_2021.json, 'verified').")
            else:
                self.TxtResultNormDetail.ToolTip = None

        # Only render heatmap when the Heatmap tab is actually visible to avoid WPF crashes
        is_heatmap_visible = False
        try:
            if hasattr(self, "TabHeatmap") and self.TabHeatmap:
                is_heatmap_visible = (self.TabWorkspace.SelectedItem == self.TabHeatmap)
            else:
                is_heatmap_visible = (self.TabWorkspace.SelectedIndex == 3)
        except Exception:
            is_heatmap_visible = False

        if is_heatmap_visible:
            self._render_heatmap_to_browser(result)
        else:
            # Store for later rendering when tab becomes active
            self._pending_heatmap_result = result

    _PLAN_MODES = ("falsecolor", "isolines", "values")

    def current_plan_mode(self):
        try:
            idx = int(self.CboPlanView.SelectedIndex)
        except Exception:
            idx = 0
        return self._PLAN_MODES[idx] if 0 <= idx < len(self._PLAN_MODES) else "falsecolor"

    def OnPlanViewChanged(self, sender, args):
        """Andere Grundrissdarstellung gewählt: Grafik des aktiven Raums neu zeichnen."""
        self._last_rendered_result_id = None
        vm = getattr(self, "active_room_vm", None)
        if vm is not None and getattr(vm, "result", None) is not None:
            self._render_heatmap_to_browser(vm.result)

    def _render_heatmap_to_browser(self, result):
        """Renders the heatmap SVG to a temp HTML file and navigates the WebBrowser to it."""
        if result is None:
            return
        mode = self.current_plan_mode()
        if getattr(self, "_last_rendered_result_id", None) == (id(result), mode):
            return
        self._last_rendered_result_id = (id(result), mode)

        try:
            geom = getattr(self.active_room_vm, "geometry", None) if self.active_room_vm else getattr(result, "geometry", None)
            svg = generate_svg_heatmap(result, width=820, height=540, room_geometry=geom, mode=mode)
            html = u"""<!DOCTYPE html>
<html>
<head>
    <meta http-equiv="X-UA-Compatible" content="IE=edge" />
    <meta charset="utf-8" />
    <style>
        html, body {{
            margin: 0;
            padding: 0;
            width: 100%;
            height: 100%;
            background-color: #ffffff;
            overflow: hidden;
            display: flex;
            align-items: center;
            justify-content: center;
        }}
        svg {{
            width: 98%;
            height: 98%;
            display: block;
        }}
    </style>
</head>
<body>
    {}
</body>
</html>""".format(svg)

            import os as _os
            pid = _os.getpid() if hasattr(_os, "getpid") else 0
            tmp_path = _os.path.join(tempfile.gettempdir(), "revit_light_heatmap_{}.html".format(pid))
            with codecs.open(tmp_path, "w", encoding="utf-8") as f:
                f.write(html)
            self._pending_heatmap_file = tmp_path

            try:
                self.WebHeatmap.Navigate(System.Uri(tmp_path))
            except Exception:
                # Fallback: NavigateToString for older WebBrowser control
                try:
                    self.WebHeatmap.NavigateToString(html)
                except Exception:
                    pass
        except Exception:
            pass

    def display_cached_summary(self, cached):
        """Displays cached results when room was calculated previously."""
        self.TxtResultEm.Text = u"{:.1f} lx".format(cached.get("em", 0.0))
        self.TxtResultMinMax.Text = u"{:.1f} / {:.1f} lx".format(cached.get("emin", 0.0), cached.get("emax", 0.0))
        self.TxtResultU0.Text = u"{:.3f}".format(cached.get("u0", 0.0))
        self.TxtResultTargetCmp.Text = u"Gespeicherter Zustand"

        is_met = cached.get("target_met", False)
        if cached.get("is_outdated", False):
            self.TxtResultStatus.Text = u"VERALTET (Modell geändert)"
            self.TxtResultStatus.Foreground = Brushes.DarkOrange
            self.BorderResultStatus.Background = Brushes.LightSalmon
        elif is_met:
            self.TxtResultStatus.Text = u"ERFÜLLT (Cache)"
            self.TxtResultStatus.Foreground = Brushes.Green
            self.BorderResultStatus.Background = Brushes.Honeydew
        else:
            self.TxtResultStatus.Text = u"NICHT ERFÜLLT (Cache)"
            self.TxtResultStatus.Foreground = Brushes.Red
            self.BorderResultStatus.Background = Brushes.MistyRose

        self.TxtResultBelowQuota.Text = u"Zuletzt: " + cached.get("timestamp", u"")

        # Update secondary KPI cards if present
        cached_areas = cached.get("evaluation_areas", {})
        ceil_data = cached_areas.get("ceiling", {}) if isinstance(cached_areas, dict) else {}
        wall_data = cached_areas.get("walls", {}) if isinstance(cached_areas, dict) else {}
        cyl_data = cached_areas.get("cylindrical", {}) if isinstance(cached_areas, dict) else {}

        if hasattr(self, "TxtResultTargetU0Cmp") and self.TxtResultTargetU0Cmp:
            self.TxtResultTargetU0Cmp.Text = u"Soll: ≥ {:.2f}".format(cached.get("target_u0", 0.60))
        if hasattr(self, "TxtResultCeilingEm") and self.TxtResultCeilingEm:
            self.TxtResultCeilingEm.Text = u"{:.1f} lx".format(ceil_data.get("em", cached.get("em_ceiling", 0.0)))
        if hasattr(self, "TxtResultWallsEm") and self.TxtResultWallsEm:
            self.TxtResultWallsEm.Text = u"{:.1f} lx".format(wall_data.get("em", cached.get("em_walls", 0.0)))
        if hasattr(self, "TxtResultCylindricalEm") and self.TxtResultCylindricalEm:
            self.TxtResultCylindricalEm.Text = u"{:.1f} lx".format(cyl_data.get("em", cached.get("em_cylindrical", 0.0)))
        if hasattr(self, "TxtResultNormCompliance") and self.TxtResultNormCompliance:
            norm_met = cached.get("norm_met", cached.get("target_met", False))
            if norm_met:
                self.TxtResultNormCompliance.Text = u"KONFORM (Cache)"
                self.TxtResultNormCompliance.Foreground = Brushes.Green
                if hasattr(self, "BorderResultNorm") and self.BorderResultNorm:
                    self.BorderResultNorm.Background = Brushes.Honeydew
            else:
                self.TxtResultNormCompliance.Text = u"NICHT KONFORM (Cache)"
                self.TxtResultNormCompliance.Foreground = Brushes.Red
                if hasattr(self, "BorderResultNorm") and self.BorderResultNorm:
                    self.BorderResultNorm.Background = Brushes.MistyRose
        if hasattr(self, "TxtResultNormDetail") and self.TxtResultNormDetail:
            self.TxtResultNormDetail.Text = u"Status aus Zwischenspeicher"

    def show_requirement_summary(self, result):
        """Status card: failed requirements instead of a point count, plus improvement hints."""
        checks = requirement_checks(result)
        failed = [c["text"] for c in checks if not c["met"]]
        if failed:
            self.TxtResultBelowQuota.Text = u"✗ " + u"; ".join(failed)
        elif checks:
            self.TxtResultBelowQuota.Text = u"Alle {} Anforderungen erfüllt".format(len(checks))
        else:
            self.TxtResultBelowQuota.Text = u""
        if hasattr(self, "BorderResultHints") and self.BorderResultHints:
            hints = improvement_hints(result) if failed else []
            self.TxtResultHints.Text = u"\n".join(u"• " + h for h in hints)
            self.BorderResultHints.Visibility = Visibility.Visible if hints else Visibility.Collapsed

    def clear_result_display(self):
        """Clears KPI cards when room is uncalculated."""
        self.TxtResultEm.Text = u"0.0 lx"
        self.TxtResultMinMax.Text = u"0 / 0 lx"
        self.TxtResultU0.Text = u"0.000"
        self.TxtResultStatus.Text = u"Ausstehend"
        self.TxtResultStatus.Foreground = Brushes.Gray
        self.BorderResultStatus.Background = Brushes.WhiteSmoke
        self.TxtResultBelowQuota.Text = u""
        if hasattr(self, "BorderResultHints") and self.BorderResultHints:
            self.BorderResultHints.Visibility = Visibility.Collapsed
        if hasattr(self, "TxtResultTargetU0Cmp") and self.TxtResultTargetU0Cmp:
            self.TxtResultTargetU0Cmp.Text = u"Soll: ≥ 0.60"
        if hasattr(self, "TxtResultCeilingEm") and self.TxtResultCeilingEm:
            self.TxtResultCeilingEm.Text = u"0.0 lx"
        if hasattr(self, "TxtResultCeilingTarget") and self.TxtResultCeilingTarget:
            self.TxtResultCeilingTarget.Text = u"Soll: 100 lx (EN 5.3.6)"
        if hasattr(self, "TxtResultWallsEm") and self.TxtResultWallsEm:
            self.TxtResultWallsEm.Text = u"0.0 lx"
        if hasattr(self, "TxtResultWallsTarget") and self.TxtResultWallsTarget:
            self.TxtResultWallsTarget.Text = u"Soll: 150 lx (EN 5.3.6)"
        if hasattr(self, "TxtResultCylindricalEm") and self.TxtResultCylindricalEm:
            self.TxtResultCylindricalEm.Text = u"0.0 lx"
        if hasattr(self, "TxtResultCylindricalTarget") and self.TxtResultCylindricalTarget:
            self.TxtResultCylindricalTarget.Text = u"Soll: 150 lx (EN 5.6.2)"
        if hasattr(self, "TxtResultNormCompliance") and self.TxtResultNormCompliance:
            self.TxtResultNormCompliance.Text = u"Ausstehend"
            self.TxtResultNormCompliance.Foreground = Brushes.Gray
        if hasattr(self, "BorderResultNorm") and self.BorderResultNorm:
            self.BorderResultNorm.Background = Brushes.WhiteSmoke
        if hasattr(self, "TxtResultNormDetail") and self.TxtResultNormDetail:
            self.TxtResultNormDetail.Text = u"Regelwerk: DIN EN 12464-1"
        self._pending_heatmap_result = None
        try:
            empty_html = u"<html><head><meta http-equiv='X-UA-Compatible' content='IE=edge'/></head><body style='background:#ffffff;'></body></html>"
            self.WebHeatmap.NavigateToString(empty_html)
        except Exception:
            pass

    # --------------------------------------------------------------------------
    # TAB EVENTS
    # --------------------------------------------------------------------------

    def OnTabWorkspaceSelectionChanged(self, sender, e):
        """Renders pending heatmap when user switches to the Heatmap tab."""
        try:
            is_heatmap = False
            if hasattr(self, "TabHeatmap") and self.TabHeatmap:
                is_heatmap = (self.TabWorkspace.SelectedItem == self.TabHeatmap)
            else:
                is_heatmap = (self.TabWorkspace.SelectedIndex == 3)

            if is_heatmap:
                pending = getattr(self, "_pending_heatmap_result", None)
                if pending is not None:
                    self._render_heatmap_to_browser(pending)
                    self._pending_heatmap_result = None
                elif self.active_room_vm and self.active_room_vm.result:
                    self._render_heatmap_to_browser(self.active_room_vm.result)

            is_multi = False
            if hasattr(self, "TabMultiRoom") and self.TabMultiRoom:
                is_multi = (self.TabWorkspace.SelectedItem == self.TabMultiRoom)
            if is_multi:
                self.refresh_multi_room_grid()
        except Exception:
            pass


    # --------------------------------------------------------------------------
    # MODEL NAVIGATION & LIVE DATA REFRESH
    # --------------------------------------------------------------------------

    def OnShowRoomInModelClick(self, sender, e):
        """Selects and zooms to active room in Revit."""
        self.show_room_in_model()

    def OnRoomListDoubleClick(self, sender, e):
        """Double-clicking a room in the list selects it in Revit and zooms to it."""
        try:
            selected_vm = self.LstRooms.SelectedItem
            if selected_vm:
                self.show_room_in_model(selected_vm)
        except Exception:
            pass

    def show_room_in_model(self, room_vm=None):
        """Highlights and zooms to the room/space element in the active Revit view."""
        vm = room_vm or self.active_room_vm
        if not vm or not vm.space_elem:
            forms.alert(u"Bitte wählen Sie zuerst einen Raum aus.", title=u"Kein Raum gewählt")
            return

        self.select_and_show(vm.space_elem.Id,
                             u"Raum '{}' (ID {}) in Revit ausgewählt und herangezoomt.".format(vm.Name, vm.Id))

    def select_and_show(self, elem_id, done_text):
        """
        Selects an element and zooms to it. Runs in the Revit API context
        (ExternalEvent, PLAN.md 4.1) and only in the model of this window.
        """
        doc = self.doc

        def _show(uiapp):
            uidoc = uiapp.ActiveUIDocument if uiapp is not None else revit.uidoc
            if not uidoc:
                return u"Kein aktives Revit-Dokumentfenster gefunden."
            if doc is not None and not is_same_document(uidoc.Document, doc):
                return u"Im aktiven Revit-Fenster ist ein anderes Modell geöffnet."
            from System.Collections.Generic import List
            id_list = List[DB.ElementId]()
            id_list.Add(elem_id)
            uidoc.Selection.SetElementIds(id_list)
            try:
                uidoc.ShowElements(id_list)
            except Exception:
                try:
                    uidoc.ShowElements(elem_id)
                except Exception:
                    pass
            return done_text

        def _done(text, error):
            if error is not None:
                self.TxtStatus.Text = u"Hinweis zu Modellauswahl: {}".format(error)
            elif text:
                self.TxtStatus.Text = text

        self.revit_actions.run(_show, _done)

    def OnShowLuminaireInModelClick(self, sender, e):
        """Selects and zooms to selected luminaire in Revit."""
        self.show_luminaire_in_model()

    def OnLuminaireGridDoubleClick(self, sender, e):
        """Double-clicking a luminaire in the table selects and zooms to it in Revit."""
        try:
            self.show_luminaire_in_model()
        except Exception:
            pass

    def show_luminaire_in_model(self):
        """Selects and zooms to the selected luminaire in Revit."""
        selected_lum_vm = self.DgLuminaires.SelectedItem
        if not selected_lum_vm or not selected_lum_vm.luminaire:
            forms.alert(u"Bitte wählen Sie zuerst eine Leuchte in der Tabelle aus.", title=u"Keine Leuchte gewählt")
            return

        lum = selected_lum_vm.luminaire
        try:
            int_id = int(lum.id)
        except Exception:
            return
        try:
            elem_id = DB.ElementId(int_id)
        except Exception as ex:
            self.TxtStatus.Text = u"Hinweis zu Leuchtenauswahl: {}".format(ex)
            return
        self.select_and_show(elem_id, u"Leuchte ID {} ('{}', Typ '{}') in Revit ausgewählt.".format(
            int_id, lum.family_name, lum.type_name))

    def OnRefreshActiveRoomClick(self, sender, e):
        """Re-reads room geometry and luminaires from Revit."""
        self.reload_active_room(recalculate=False)

    def OnRefreshLuminairesClick(self, sender, e):
        """Re-reads luminaires in active room from Revit."""
        self.reload_active_room(recalculate=False)

    def OnRefreshAndRecalcClick(self, sender, e):
        """Re-reads active room and immediately runs calculation and refreshes heatmap."""
        self.reload_active_room(recalculate=True)

    def OnReloadModelClick(self, sender, e):
        """Re-scans all MEP spaces and fixtures from the Revit model."""
        self.reload_entire_model()

    def reload_active_room(self, recalculate=False):
        """
        Re-reads active room geometry, height, boundaries, and lighting fixtures from Revit.
        Updates UI textboxes, luminaires table, and optionally recalculates.
        """
        if not self.active_room_vm:
            forms.alert(u"Bitte wählen Sie zuerst einen Raum aus.", title=u"Kein Raum gewählt")
            return

        room_vm = self.active_room_vm
        try:
            self.TxtStatus.Text = u"Aktualisiere Raum '{}' aus dem Revit-Modell...".format(room_vm.Name)

            # 1. Clear fixture cache to capture moved/added/deleted fixtures
            self.all_fixtures_elements = None
            self.cached_fixture_tuples = None
            CeilingFinder.reset()

            # 2. Reset loaded status on VM
            room_vm.is_loaded = False
            room_vm.geometry = None
            room_vm.luminaires = []

            # 3. Reload geometry and fixtures
            self.ensure_room_loaded(room_vm)
            geom = room_vm.geometry

            if geom:
                # Update basic metadata on room_vm
                room_vm.room_area = geom.area
                SQFT_TO_SQMETERS = 0.09290304
                if hasattr(room_vm.space_elem, "Area") and room_vm.space_elem.Area > 0:
                    room_vm.Area = room_vm.space_elem.Area * SQFT_TO_SQMETERS

                # Update UI fields
                self.TxtActiveRoomName.Text = u"{} (Nr. {})".format(geom.name, geom.number)
                self.TxtActiveRoomArea.Text = u"{:.2f} m²".format(geom.area)
                self.show_ceiling_height(room_vm)

                # Update luminaires table
                lum_obs = ObservableCollection[System.Object]()
                for lum in room_vm.luminaires:
                    lum_obs.Add(LuminaireViewModel(lum, geom))
                self.DgLuminaires.ItemsSource = lum_obs
                self.update_luminaire_types_combo(room_vm.luminaires)

                self.TxtStatus.Text = u"Raum '{}' aktualisiert: {:.2f} m², Höhe {:.2f} m, {} Leuchte(n).".format(
                    geom.name, geom.area, geom.height, len(room_vm.luminaires)
                )

                if recalculate:
                    self.OnCalculateClick(None, None, target_rooms=[room_vm])
                elif room_vm.result:
                    self.TxtStatus.Text += u" Hinweis: Bitte '▶ Berechnen' anklicken, um neues Ergebnis zu sehen."
            else:
                self.TxtStatus.Text = u"Raum '{}' hat keine berechenbare Raumgeometrie im Modell.".format(room_vm.Name)

            self.refresh_room_list(preserve_selection=True)
        except Exception as ex:
            self.TxtStatus.Text = u"Fehler beim Aktualisieren: {}".format(ex)

    def reload_entire_model(self):
        """Re-scans all MEP spaces and fixtures fresh from the Revit model."""
        try:
            self.TxtStatus.Text = u"Lese MEP-Räume und Leuchten neu ein..."
            # Eigene Änderungen speichern und den Stand der anderen aus der Projektdatei übernehmen
            self.save_cache(force=False)
            self.load_cache()
            self.all_fixtures_elements = None
            self.cached_fixture_tuples = None
            CeilingFinder.reset()
            self.load_rooms_fast()
            self.scan_project_luminaire_types()
            if self.active_room_vm:
                self.ensure_room_loaded(self.active_room_vm)
            self.TxtStatus.Text = u"Modell aktualisiert: {} MEP-Räume und {} Leuchtentypen erfasst.".format(
                len(self.room_models), len(self.project_luminaire_types)
            )
        except Exception as ex:
            self.TxtStatus.Text = u"Fehler beim Neuladen des Modells: {}".format(ex)


    # --------------------------------------------------------------------------
    # GLOBALE LEUCHTENTYPEN IM PROJEKT (TAB 2)
    # --------------------------------------------------------------------------

    def scan_project_luminaire_types(self):
        """
        Scans all placed lighting fixtures in the Revit document.
        Groups them by distinct (Family, Type) and matches against cached LDT assignments,
        catalog presets, and user flux overrides.
        Populates DgProjectLuminaireTypes.
        """
        try:
            if self.all_fixtures_elements is None or self.cached_fixture_tuples is None:
                self.all_fixtures_elements = FixtureExtractor.get_all_fixtures(self.doc)
                self.cached_fixture_tuples = FixtureExtractor.prepare_fixtures_cache(self.doc, self.all_fixtures_elements)

            groups = {}  # (fam, typ) -> dict

            if self.cached_fixture_tuples:
                for elem, lum in self.cached_fixture_tuples:
                    key = (lum.family_name, lum.type_name)
                    if key not in groups:
                        groups[key] = {
                            "family": lum.family_name,
                            "type": lum.type_name,
                            "count": 1,
                            "sample_elem": elem,
                            "sample_flux": lum.luminous_flux,
                            "sample_file": lum.photometric_file
                        }
                    else:
                        groups[key]["count"] += 1
            else:
                fixtures = self.all_fixtures_elements or []
                for elem in fixtures:
                    try:
                        fam, typ, _ = FixtureExtractor.extract_family_and_type(elem)
                        key = (fam, typ)
                        if key not in groups:
                            groups[key] = {
                                "family": fam,
                                "type": typ,
                                "count": 1,
                                "sample_elem": elem,
                                "sample_flux": None
                            }
                        else:
                            groups[key]["count"] += 1
                    except Exception:
                        pass

            self.project_luminaire_types = []
            for key in sorted(groups.keys(), key=lambda k: (k[0], k[1])):
                info = groups[key]
                fam = info["family"]
                typ = info["type"]
                count = info["count"]
                elem = info["sample_elem"]
                sample_id = elem.Id if elem else None

                # 1. Determine luminous flux (override -> sample -> default)
                flux = None
                combo_key = u"{} : {}".format(fam, typ)
                if typ in self.type_flux_mapping:
                    flux = self.type_flux_mapping[typ]
                elif combo_key in self.type_flux_mapping:
                    flux = self.type_flux_mapping[combo_key]
                elif info["sample_flux"] is not None:
                    flux = info["sample_flux"]

                # 2. Determine photometric assignment
                photo_file = u""
                photo_data = None

                found_path, found_photo, _src = self.photometry_for_type(fam, typ, info.get("sample_file"))
                if found_path and found_photo:
                    photo_file, photo_data = found_path, found_photo

                is_dis = self.is_type_disabled(fam, typ)
                ds_file = self.mapped_file(self.type_datasheet_mapping, fam, typ) or u""
                vm = ProjectLuminaireTypeViewModel(
                    family_name=fam,
                    type_name=typ,
                    instance_count=count,
                    sample_element_id=sample_id,
                    luminous_flux=flux,
                    photometric_file=photo_file,
                    photometric_data=photo_data,
                    is_disabled=is_dis,
                    datasheet_file=ds_file,
                    on_changed_callback=self.on_project_luminaire_type_toggled
                )
                self.project_luminaire_types.append(vm)

            obs = ObservableCollection[System.Object]()
            for item in self.project_luminaire_types:
                obs.Add(item)

            if hasattr(self, "DgProjectLuminaireTypes") and self.DgProjectLuminaireTypes:
                self.DgProjectLuminaireTypes.ItemsSource = obs
                if obs.Count > 0:
                    self.DgProjectLuminaireTypes.SelectedIndex = 0
                    self.update_selected_project_type_details(obs[0])
                else:
                    if hasattr(self, "TxtSelectedTypeTitle") and self.TxtSelectedTypeTitle:
                        self.TxtSelectedTypeTitle.Text = u"Keine Leuchten im Modell platziert"
        except Exception as ex:
            self.TxtStatus.Text = u"Hinweis beim Scannen der Leuchtentypen: {}".format(ex)
        self.update_step_status()

    def refresh_project_luminaire_grid(self, preserve_selection=True):
        """Refreshes DgProjectLuminaireTypes ItemsSource while optionally preserving selected row."""
        selected_vm = self.DgProjectLuminaireTypes.SelectedItem if hasattr(self, "DgProjectLuminaireTypes") else None
        sel_name = selected_vm.DisplayName if selected_vm else None

        obs = ObservableCollection[System.Object]()
        item_to_reselect = None
        for item in self.project_luminaire_types:
            obs.Add(item)
            if sel_name and item.DisplayName == sel_name:
                item_to_reselect = item

        if hasattr(self, "DgProjectLuminaireTypes") and self.DgProjectLuminaireTypes:
            self.DgProjectLuminaireTypes.ItemsSource = obs
            if preserve_selection and item_to_reselect:
                self.DgProjectLuminaireTypes.SelectedItem = item_to_reselect
        self.update_step_status()

    def on_project_luminaire_type_toggled(self, type_vm):
        """Called when a user toggles the IsActiveForCalculation checkbox in DgProjectLuminaireTypes."""
        if not type_vm:
            return
        self._apply_type_disabled_state(type_vm)

    def OnToggleTypeActiveClick(self, sender, e):
        """Called when clicking the BtnToggleTypeActive button."""
        selected_type_vm = self.DgProjectLuminaireTypes.SelectedItem if hasattr(self, "DgProjectLuminaireTypes") else None
        if not selected_type_vm:
            forms.alert(u"Bitte wählen Sie zuerst einen Leuchtentyp aus der Tabelle aus.", title=u"Kein Typ gewählt")
            return
        selected_type_vm.IsActiveForCalculation = not selected_type_vm.IsActiveForCalculation

    def _apply_type_disabled_state(self, type_vm):
        """Synchronizes disabled state to loaded rooms, updates active room grid, and saves cache."""
        fam = type_vm.FamilyName
        typ = type_vm.TypeName
        combo_key = u"{} : {}".format(fam, typ)
        is_dis = type_vm.IsDisabled

        if is_dis:
            self.disabled_luminaire_types.add(typ)
            if fam:
                self.disabled_luminaire_types.add(combo_key)
        else:
            self.disabled_luminaire_types.discard(typ)
            self.disabled_luminaire_types.discard(combo_key)

        # Propagate to all loaded rooms in memory
        for r_vm in self.room_models:
            if r_vm.is_loaded and r_vm.luminaires:
                for lum in r_vm.luminaires:
                    if lum.type_name == typ or (lum.family_name == fam and lum.type_name == typ):
                        lum.is_disabled = is_dis

        # Refresh active room luminaire grid if displayed
        if self.active_room_vm and self.active_room_vm.is_loaded:
            lum_obs = ObservableCollection[System.Object]()
            for lum in self.active_room_vm.luminaires:
                lum_obs.Add(LuminaireViewModel(lum, getattr(self.active_room_vm, "geometry", None)))
            self.DgLuminaires.ItemsSource = lum_obs

        self.update_selected_project_type_details(type_vm)
        self._is_dirty = True
        self.save_cache()
        state_str = u"deaktiviert (wird von Berechnung & Heatmap ausgeschlossen)" if is_dis else u"aktiviert"
        self.TxtStatus.Text = u"Leuchtentyp '{} : {}' wurde {}.".format(fam, typ, state_str)

    def OnProjectLuminaireTypeSelectionChanged(self, sender, e):
        """Updates lower detail card when user clicks a row in DgProjectLuminaireTypes."""
        try:
            selected_type_vm = self.DgProjectLuminaireTypes.SelectedItem
            if selected_type_vm:
                self.update_selected_project_type_details(selected_type_vm)
        except Exception:
            pass

    def update_selected_project_type_details(self, type_vm):
        """Populates the detail panel for the currently selected project luminaire type."""
        if not type_vm:
            return

        if hasattr(self, "TxtSelectedTypeTitle") and self.TxtSelectedTypeTitle:
            self.TxtSelectedTypeTitle.Text = u"{} : {} ({} Leuchte(n) im Modell)".format(
                type_vm.FamilyName, type_vm.TypeName, type_vm.instance_count
            )

        if hasattr(self, "BtnToggleTypeActive") and self.BtnToggleTypeActive:
            if getattr(type_vm, "IsDisabled", False):
                self.BtnToggleTypeActive.Content = u"Typ aktivieren"
                self.BtnToggleTypeActive.ToolTip = u"Diesen Leuchtentyp wieder für Berechnungen und Heatmap aktivieren"
            else:
                self.BtnToggleTypeActive.Content = u"Typ deaktivieren"
                self.BtnToggleTypeActive.ToolTip = u"Diesen Leuchtentyp von der Berechnung und Heatmap ausschließen"

        if hasattr(self, "TxtTypeLuminousFlux") and self.TxtTypeLuminousFlux:
            if type_vm.luminous_flux is not None and type_vm.luminous_flux > 0:
                self.TxtTypeLuminousFlux.Text = u"{:.0f}".format(type_vm.luminous_flux)
            elif type_vm.photometric_data and getattr(type_vm.photometric_data, "luminous_flux", None):
                self.TxtTypeLuminousFlux.Text = u"{:.0f}".format(type_vm.photometric_data.luminous_flux)
            else:
                self.TxtTypeLuminousFlux.Text = u"3000"

        if hasattr(self, "TxtTypeLdtDetails") and self.TxtTypeLdtDetails:
            if type_vm.IsAssigned:
                p = type_vm.photometric_data
                self.TxtTypeLdtDetails.Text = u"LDT: {} | Leuchte: {} | Symmetrie: {} | Phi: {:.0f} lm".format(
                    type_vm.PhotometricFileShort,
                    p.luminaire_name or u"-",
                    p.symmetry,
                    p.luminous_flux
                )
            else:
                self.TxtTypeLdtDetails.Text = u"Status: Nicht zugewiesen (Synthetisches Ersatz-Downlight)"

        if hasattr(self, "TxtTypeDatasheetDetails") and self.TxtTypeDatasheetDetails:
            if getattr(type_vm, "HasDatasheet", False):
                self.TxtTypeDatasheetDetails.Text = u"Datenblatt: {}".format(type_vm.DatasheetFileShort)
            else:
                self.TxtTypeDatasheetDetails.Text = u"Datenblatt: Nicht hinterlegt"

    def OnAssignDatasheetClick(self, sender, e):
        """Picks a PDF or image datasheet and assigns it to the selected luminaire type for documentation."""
        try:
            selected_type_vm = self.DgProjectLuminaireTypes.SelectedItem if hasattr(self, "DgProjectLuminaireTypes") else None
            if not selected_type_vm:
                forms.alert(u"Bitte wählen Sie zuerst einen Leuchtentyp aus der Tabelle aus.", title=u"Kein Typ gewählt")
                return

            init_dir = self.ldt_library.project_datasheet_dir if os.path.isdir(self.ldt_library.project_datasheet_dir or u"") \
                else getattr(self, "storage_dir", cur_dir)
            filter_str = "Datenblätter (*.pdf;*.png;*.jpg;*.jpeg)|*.pdf;*.png;*.jpg;*.jpeg|PDF-Dateien (*.pdf)|*.pdf|Bilder (*.png;*.jpg;*.jpeg)|*.png;*.jpg;*.jpeg|Alle Dateien (*.*)|*.*"
            title_str = u"Datenblatt für '{} : {}' auswählen".format(selected_type_vm.FamilyName, selected_type_vm.TypeName)

            picked_file = forms.pick_file(
                files_filter=filter_str,
                init_dir=init_dir,
                title=title_str
            )

            if not picked_file:
                return

            # Safety check: if PDF, verify it can be read without crashing
            if picked_file.lower().endswith(".pdf"):
                try:
                    from core.pypdf2 import PdfFileReader
                    with open(picked_file, "rb") as test_f:
                        reader = PdfFileReader(test_f)
                        num_pages = reader.getNumPages()
                        if num_pages <= 0:
                            forms.alert(u"Die ausgewählte PDF-Datei enthält keine Seiten.", title=u"Ungültige PDF")
                            return
                except Exception as pdf_err:
                    forms.alert(
                        u"Die ausgewählte PDF-Datei konnte nicht gelesen werden:\n{}\n\n"
                        u"Möglicherweise ist die Datei beschädigt oder passwortgeschützt.".format(pdf_err),
                        title=u"PDF-Fehler"
                    )
                    return

            fam = selected_type_vm.FamilyName
            typ = selected_type_vm.TypeName
            picked_file = self.adopt_photometry_file(picked_file, "datasheet")

            selected_type_vm.DatasheetFile = picked_file
            selected_type_vm.datasheet_file = picked_file
            self.set_type_mapping(self.type_datasheet_mapping, fam, typ, picked_file)

            self.refresh_project_luminaire_grid(preserve_selection=True)
            self.update_selected_project_type_details(selected_type_vm)
            self._is_dirty = True
            self.save_cache()
            self.TxtStatus.Text = u"Datenblatt '{}' für '{} : {}' hinterlegt.".format(
                os.path.basename(picked_file), fam, typ
            )
        except Exception as ex:
            import traceback
            tb = traceback.format_exc()
            print("Fehler in OnAssignDatasheetClick:", ex, tb)
            forms.alert(u"Fehler beim Zuweisen des Datenblattes:\n{}".format(ex), title=u"Fehler")

    def OnClearDatasheetClick(self, sender, e):
        """Removes the assigned datasheet from the selected luminaire type."""
        try:
            selected_type_vm = self.DgProjectLuminaireTypes.SelectedItem if hasattr(self, "DgProjectLuminaireTypes") else None
            if not selected_type_vm:
                return

            fam = selected_type_vm.FamilyName
            typ = selected_type_vm.TypeName
            combo_key = u"{} : {}".format(fam, typ)

            self.type_datasheet_mapping.pop(typ, None)
            self.type_datasheet_mapping.pop(combo_key, None)
            selected_type_vm.DatasheetFile = u""
            selected_type_vm.datasheet_file = u""

            self.refresh_project_luminaire_grid(preserve_selection=True)
            self.update_selected_project_type_details(selected_type_vm)
            self._is_dirty = True
            self.save_cache()
            self.TxtStatus.Text = u"Datenblatt für '{} : {}' entfernt.".format(fam, typ)
        except Exception as ex:
            import traceback
            tb = traceback.format_exc()
            print("Fehler in OnClearDatasheetClick:", ex, tb)

    def OnProjectLuminaireGridDoubleClick(self, sender, e):
        """Double clicking a type opens the LDT file picker to quickly assign photometrics."""
        self.OnGlobalAssignLdtClick(sender, e)

    def OnGlobalAssignLdtClick(self, sender, e):
        """Picks an LDT file and assigns it to all luminaires of the selected type project-wide."""
        selected_type_vm = self.DgProjectLuminaireTypes.SelectedItem if hasattr(self, "DgProjectLuminaireTypes") else None
        if not selected_type_vm:
            forms.alert(u"Bitte wählen Sie zuerst einen Leuchtentyp aus der Tabelle aus.", title=u"Kein Typ gewählt")
            return

        ldt_path = forms.pick_file(
            files_filter=PHOTOMETRY_FILE_FILTER,
            init_dir=self.ldt_library.default_pick_dir(),
            title=u"LDT/IES-Datei für '{} : {}' auswählen".format(selected_type_vm.FamilyName, selected_type_vm.TypeName)
        )
        if not ldt_path:
            return

        try:
            photo = LDTParser.parse_file(ldt_path)
            ldt_path = self.adopt_photometry_file(ldt_path)
            self._apply_ldt_to_type(selected_type_vm, ldt_path, photo)
            forms.alert(
                u"LDT-Datei erfolgreich projektweit zugewiesen an:\n{} : {}\n\n"
                u"Datei: {}\n"
                u"Leuchtenname: {}\n"
                u"Lichtstrom: {:.0f} lm | Symmetrie: {}\n\n"
                u"→ Alle MEP-Räume und Leuchten dieses Typs wurden aktualisiert.".format(
                    selected_type_vm.FamilyName, selected_type_vm.TypeName,
                    os.path.basename(ldt_path), photo.luminaire_name,
                    photo.luminous_flux, photo.symmetry
                ),
                title=u"Photometrie global zugewiesen"
            )
        except Exception as ex:
            forms.alert(u"Fehler beim Parsen der LDT-Datei:\n{}".format(ex), title=u"Ungültige LDT-Datei")

    def _apply_ldt_to_type(self, type_vm, ldt_path, photo):
        """
        Updates type_vm, persists mapping in self.type_ldt_mapping,
        and propagates to all loaded room luminaires across the project.
        """
        fam = type_vm.FamilyName
        typ = type_vm.TypeName
        combo_key = u"{} : {}".format(fam, typ)

        type_vm.photometric_file = ldt_path
        type_vm.photometric_data = photo

        self.set_type_mapping(self.type_ldt_mapping, fam, typ, ldt_path)

        # Propagate to all loaded rooms in memory
        for r_vm in self.room_models:
            if r_vm.is_loaded and r_vm.luminaires:
                for lum in r_vm.luminaires:
                    if lum.type_name == typ or (lum.family_name == fam and lum.type_name == typ):
                        lum.photometric_data = photo
                        lum.photometric_file = ldt_path

        # Refresh active room luminaires grid if active
        if self.active_room_vm and self.active_room_vm.is_loaded:
            lum_obs = ObservableCollection[System.Object]()
            for lum in self.active_room_vm.luminaires:
                lum_obs.Add(LuminaireViewModel(lum, getattr(self.active_room_vm, "geometry", None)))
            self.DgLuminaires.ItemsSource = lum_obs

        self.refresh_project_luminaire_grid(preserve_selection=True)
        self.update_selected_project_type_details(type_vm)
        self._is_dirty = True
        self.save_cache()

    def OnGlobalClearLdtClick(self, sender, e):
        """Clears LDT assignment for the selected type, resetting to synthetic fallback."""
        selected_type_vm = self.DgProjectLuminaireTypes.SelectedItem if hasattr(self, "DgProjectLuminaireTypes") else None
        if not selected_type_vm:
            return

        fam = selected_type_vm.FamilyName
        typ = selected_type_vm.TypeName
        combo_key = u"{} : {}".format(fam, typ)

        self.type_ldt_mapping.pop(typ, None)
        self.type_ldt_mapping.pop(combo_key, None)

        selected_type_vm.photometric_file = u""
        selected_type_vm.photometric_data = None

        # Reset in all loaded rooms
        for r_vm in self.room_models:
            if r_vm.is_loaded and r_vm.luminaires:
                for lum in r_vm.luminaires:
                    if lum.type_name == typ or (lum.family_name == fam and lum.type_name == typ):
                        lum.photometric_file = None
                        lum.photometric_data = None
                        self.match_luminaire_photometric(lum)

        if self.active_room_vm and self.active_room_vm.is_loaded:
            lum_obs = ObservableCollection[System.Object]()
            for lum in self.active_room_vm.luminaires:
                lum_obs.Add(LuminaireViewModel(lum, getattr(self.active_room_vm, "geometry", None)))
            self.DgLuminaires.ItemsSource = lum_obs

        self.refresh_project_luminaire_grid(preserve_selection=True)
        self.update_selected_project_type_details(selected_type_vm)
        self._is_dirty = True
        self.save_cache()
        self.TxtStatus.Text = u"Zuordnung für '{} : {}' zurückgesetzt.".format(fam, typ)

    def OnSaveTypeFluxClick(self, sender, e):
        """Saves custom luminous flux override for the selected type."""
        selected_type_vm = self.DgProjectLuminaireTypes.SelectedItem if hasattr(self, "DgProjectLuminaireTypes") else None
        if not selected_type_vm:
            return

        flux_text = self.TxtTypeLuminousFlux.Text.strip() if hasattr(self, "TxtTypeLuminousFlux") else ""
        try:
            flux_val = float(flux_text.replace(",", "."))
            if flux_val <= 0:
                raise ValueError()
        except ValueError:
            forms.alert(u"Bitte geben Sie einen gültigen positiven Lichtstrom in Lumen ein (z. B. 3500).", title=u"Ungültiger Lichtstrom")
            return

        fam = selected_type_vm.FamilyName
        typ = selected_type_vm.TypeName
        combo_key = u"{} : {}".format(fam, typ)

        selected_type_vm.luminous_flux = flux_val
        self.type_flux_mapping[typ] = flux_val
        if fam:
            self.type_flux_mapping[combo_key] = flux_val

        # Propagate to all loaded rooms
        for r_vm in self.room_models:
            if r_vm.is_loaded and r_vm.luminaires:
                for lum in r_vm.luminaires:
                    if lum.type_name == typ or (lum.family_name == fam and lum.type_name == typ):
                        lum.luminous_flux = flux_val

        if self.active_room_vm and self.active_room_vm.is_loaded:
            lum_obs = ObservableCollection[System.Object]()
            for lum in self.active_room_vm.luminaires:
                lum_obs.Add(LuminaireViewModel(lum, getattr(self.active_room_vm, "geometry", None)))
            self.DgLuminaires.ItemsSource = lum_obs

        self.refresh_project_luminaire_grid(preserve_selection=True)
        self.update_selected_project_type_details(selected_type_vm)
        self._is_dirty = True
        self.save_cache()
        self.TxtStatus.Text = u"Lichtstrom für '{} : {}' auf {:.0f} lm gesetzt und gespeichert.".format(fam, typ, flux_val)

    def OnAutoMatchAllLdtClick(self, sender, e):
        """Automatically attempts to match LDT files from Demo/catalog for all types."""
        matched_count = 0
        matched_lines = []
        for vm in self.project_luminaire_types:
            if not vm.IsAssigned:
                cand_path, photo = self._try_auto_match_ldt(vm.FamilyName, vm.TypeName)
                if cand_path and photo:
                    cand_path = self.adopt_photometry_file(cand_path)
                    self._apply_ldt_to_type(vm, cand_path, photo)
                    matched_count += 1
                    matched_lines.append(u"{} : {}  →  {}".format(vm.FamilyName, vm.TypeName, os.path.basename(cand_path)))

        self.refresh_project_luminaire_grid(preserve_selection=True)
        self._is_dirty = True
        self.save_cache()
        if matched_count > 0:
            forms.alert(
                u"Vorschläge übernommen: {} Leuchtentyp(en) zugeordnet.\n\n{}\n\n"
                u"Bitte prüfen: Die Zuordnung erfolgt über den Namen und ist kein Nachweis, dass es "
                u"die richtige Leuchte ist.".format(matched_count, u"\n".join(matched_lines[:25])),
                title=u"Vorschläge suchen"
            )
        else:
            forms.alert(
                u"Keine weiteren passenden LDT-Dateien im Demo- oder Katalogordner gefunden.\nSie können LDT-Dateien über 'LDT/IES zuweisen…' hinterlegen.",
                title=u"Vorschläge suchen"
            )

    def OnShowTypeInModelClick(self, sender, e):
        """Selects an instance of the selected type in Revit and zooms to it."""
        selected_type_vm = self.DgProjectLuminaireTypes.SelectedItem if hasattr(self, "DgProjectLuminaireTypes") else None
        if not selected_type_vm:
            forms.alert(u"Bitte wählen Sie zuerst einen Leuchtentyp in der Tabelle aus.", title=u"Kein Typ gewählt")
            return

        elem_id = selected_type_vm.sample_element_id
        if not elem_id and self.all_fixtures_elements:
            for elem in self.all_fixtures_elements:
                fam, typ, _ = FixtureExtractor.extract_family_and_type(elem)
                if fam == selected_type_vm.FamilyName and typ == selected_type_vm.TypeName:
                    elem_id = elem.Id
                    selected_type_vm.sample_element_id = elem_id
                    break

        if not elem_id:
            forms.alert(u"Kein platziertes Exemplar dieses Typs im Modell auffindbar.", title=u"Nicht gefunden")
            return

        self.select_and_show(elem_id, u"Leuchtentyp '{} : {}' (Exemplar ID {}) in Revit ausgewählt.".format(
            selected_type_vm.FamilyName, selected_type_vm.TypeName, get_element_id_int(elem_id)))

    def OnScanProjectLuminairesClick(self, sender, e):
        """Forces a fresh re-scan of all fixtures across the entire model."""
        self.all_fixtures_elements = None
        self.cached_fixture_tuples = None
        CeilingFinder.reset()
        self.scan_project_luminaire_types()
        self.TxtStatus.Text = u"Projektweite Leuchten neu gescannt: {} Typ(en) erfasst.".format(len(self.project_luminaire_types))



    def OnExportPdf(self, sender, e):
        """Exports a direct DIN A4 PDF calculation report and opens it."""
        self._export_report_worker(export_pdf=True)

    def OnExportReport(self, sender, e):
        """Exports an HTML calculation report into the project's 'Lichtberechnung/Berichte' folder and opens it."""
        self._export_report_worker(export_pdf=False)

    def _export_report_worker(self, export_pdf=False):
        if not self.active_room_vm or not self.active_room_vm.result:
            forms.alert("Bitte führen Sie zuerst eine Berechnung für den Raum durch.", title="Kein Ergebnis")
            return

        result = self.active_room_vm.result

        # Save inside project 'Lichtberechnung/Berichte' subfolder
        reports_dir = os.path.join(getattr(self, "storage_dir", tempfile.gettempdir()), "Berichte")
        if not os.path.exists(reports_dir):
            try:
                os.makedirs(reports_dir)
            except Exception:
                reports_dir = tempfile.gettempdir()

        safe_room_num = re.sub(r'[^a-zA-Z0-9_-]', '_', result.room_number or "Raum")
        safe_room_name = re.sub(r'[^a-zA-Z0-9_-]', '_', result.room_name)
        base_name = "Lichtberechnung_{}_{}".format(safe_room_num, safe_room_name)
        report_file = os.path.join(reports_dir, "{}.html".format(base_name))
        pdf_file = os.path.join(reports_dir, "{}.pdf".format(base_name))

        try:
            proj_info = extract_project_information(self.doc)
            geom = getattr(self.active_room_vm, "geometry", None) if self.active_room_vm else getattr(result, "geometry", None)
            generate_html_report(result, project_info=proj_info, output_path=report_file, room_geometry=geom)

            if export_pdf:
                try:
                    out_pdf = export_html_to_pdf(report_file, pdf_file)
                    os.startfile(out_pdf)
                    self.TxtStatus.Text = u"DIN A4 PDF exportiert: {}".format(os.path.basename(out_pdf))
                except Exception as pdf_err:
                    os.startfile(report_file)
                    forms.alert(
                        u"PDF-Konvertierung nicht möglich ({}).\nHTML-Bericht wurde stattdessen geöffnet.".format(pdf_err),
                        title="PDF Hinweis"
                    )
            else:
                os.startfile(report_file)
                self.TxtStatus.Text = u"Bericht exportiert: {}".format(os.path.basename(report_file))

        except Exception as ex:
            forms.alert("Fehler beim Erzeugen des Berichts:\n{}".format(ex), title="Report Fehler")

    def _on_room_checked_changed(self, vm):
        """Called when a room is checked/unchecked in the room list."""
        self.refresh_multi_room_grid()

    def OnExportScopeChanged(self, sender, e):
        """Called when user changes export scope between All and Checked."""
        self.refresh_multi_room_grid()

    def refresh_multi_room_grid(self):
        """Refreshes DgMultiRoom ItemsSource and TxtMultiRoomSummary based on CboExportScope."""
        try:
            if not hasattr(self, "DgMultiRoom") or not self.DgMultiRoom:
                return

            only_checked = False
            if hasattr(self, "CboExportScope") and self.CboExportScope and self.CboExportScope.SelectedIndex == 1:
                only_checked = True

            all_calc_vms = [vm for vm in self.room_models if not vm.is_deactivated and vm.result]
            checked_calc_vms = [vm for vm in all_calc_vms if vm.IsSelected]

            # Update ComboBox items text dynamically if available
            try:
                if hasattr(self, "CboExportScope") and self.CboExportScope and self.CboExportScope.Items.Count >= 2:
                    self.CboExportScope.Items[0].Content = u"Alle berechneten Räume ({})".format(len(all_calc_vms))
                    self.CboExportScope.Items[1].Content = u"Nur angehakte Räume ({})".format(len(checked_calc_vms))
            except Exception:
                pass

            target_vms = checked_calc_vms if only_checked else all_calc_vms

            multi_room_obs = ObservableCollection[System.Object]()
            for vm in target_vms:
                multi_room_obs.Add(MultiRoomRowViewModel(vm.result))

            self.DgMultiRoom.ItemsSource = multi_room_obs

            scope_desc = u"nur angehakte Räume" if only_checked else u"alle berechneten Räume"
            if target_vms:
                met_count = sum(1 for vm in target_vms if getattr(vm.result, "norm_met", vm.result.target_met))
                self.TxtMultiRoomSummary.Text = u"{} Raum/Räume im Export-Umfang ({}) — {} erfüllt, {} nicht erfüllt.".format(
                    len(target_vms), scope_desc, met_count, len(target_vms) - met_count
                )
            else:
                if only_checked and all_calc_vms:
                    self.TxtMultiRoomSummary.Text = u"Keine berechneten Räume angehakt (0 von {}). Bitte gewünschte Räume in der linken Raumliste anhaken oder auf 'Alle berechneten Räume' umstellen.".format(len(all_calc_vms))
                else:
                    self.TxtMultiRoomSummary.Text = u"Noch keine Räume berechnet."
        except Exception as ex:
            log_warning(u"Fehler in refresh_multi_room_grid: {}".format(ex))

    def OnExportMultiRoomPdf(self, sender, e):
        """Exports a complete multi-room calculation documentation as a unified DIN A4 PDF."""
        self._export_multi_room_worker(export_pdf=True)

    def OnExportMultiRoomHtml(self, sender, e):
        """Exports a complete multi-room calculation documentation as HTML and opens it."""
        self._export_multi_room_worker(export_pdf=False)

    def _export_multi_room_worker(self, export_pdf=True):
        # 1. Gather all calculated room results based on selected export scope
        only_checked = False
        if hasattr(self, "CboExportScope") and self.CboExportScope and self.CboExportScope.SelectedIndex == 1:
            only_checked = True

        all_calc_vms = [vm for vm in self.room_models if not vm.is_deactivated and vm.result]
        target_vms = [vm for vm in all_calc_vms if vm.IsSelected] if only_checked else all_calc_vms
        calculated_results = [vm.result for vm in target_vms]

        if not calculated_results:
            if only_checked and all_calc_vms:
                forms.alert(
                    u"Im gewählten Export-Umfang 'Nur angehakte Räume' ist derzeit kein berechneter Raum angehakt.\n\n"
                    u"Bitte haken Sie die gewünschten Räume in der linken Raumliste an, oder stellen Sie den Umfang auf 'Alle berechneten Räume' um.",
                    title=u"Keine Räume ausgewählt"
                )
            else:
                forms.alert(
                    u"Es liegen noch keine Berechnungsergebnisse für aktive MEP-Räume vor.\n\n"
                    u"Bitte führen Sie zuerst eine Berechnung für die gewünschten Räume durch.",
                    title=u"Keine Berechnungsergebnisse"
                )
            return

        # 2. Storage directory and filenames
        reports_dir = os.path.join(getattr(self, "storage_dir", tempfile.gettempdir()), "Berichte")
        if not os.path.exists(reports_dir):
            try:
                os.makedirs(reports_dir)
            except Exception:
                reports_dir = tempfile.gettempdir()

        safe_proj_name = re.sub(r'[^a-zA-Z0-9_-]', '_', self.project_name or "Projekt")
        pdf_file = os.path.join(reports_dir, u"{}_Beleuchtungsberechnung.pdf".format(safe_proj_name))
        html_file = os.path.join(reports_dir, u"{}_Beleuchtungsberechnung.html".format(safe_proj_name))

        # 3. Export 3D view image for cover page (Bildexport im Revit-API-Kontext, PLAN.md 4.1)
        cover_view_name = None
        sel_view = None
        if hasattr(self, "CboCover3DView") and self.CboCover3DView and self.CboCover3DView.SelectedItem:
            sel_view = self.CboCover3DView.SelectedItem
            cover_view_name = getattr(sel_view, "Name", "")

        def _finish(cover_img_path, error=None):
            if error is not None:
                log_warning(u"Deckblattbild nicht exportiert: {}".format(error))
            self._write_multi_room_export(export_pdf, calculated_results, only_checked, cover_img_path,
                                          cover_view_name, pdf_file, html_file)

        if sel_view is None:
            _finish(None)
            return
        doc = self.doc
        self.TxtStatus.Text = u"Exportiere Deckblattbild der 3D-Ansicht '{}' ...".format(cover_view_name)
        self.revit_actions.run(lambda uiapp: export_view_to_image(doc, sel_view), _finish)

    def _write_multi_room_export(self, export_pdf, calculated_results, only_checked, cover_img_path,
                                 cover_view_name, pdf_file, html_file):
        proj_info = extract_project_information(self.doc)
        scope_str = u"angehakte Räume" if only_checked else u"Räume"

        try:
            if export_pdf:
                self.TxtStatus.Text = u"Erstelle mehrseitige Gesamt-PDF ({} {})...".format(len(calculated_results), scope_str)
                out_pdf = export_multi_room_pdf(
                    calculated_results,
                    project_info=proj_info,
                    cover_image_path=cover_img_path,
                    luminaire_datasheets=self.resolved_datasheet_mapping(),
                    cover_3d_view_name=cover_view_name,
                    pdf_path=pdf_file,
                    include_value_plan=bool(self.tool_settings.get("report_value_plan", True))
                )
                self.TxtStatus.Text = u"Gesamt-PDF erfolgreich exportiert: {}".format(os.path.basename(out_pdf))
                os.startfile(out_pdf)
            else:
                self.TxtStatus.Text = u"Erstelle Gesamtdokumentation HTML ({} {})...".format(len(calculated_results), scope_str)
                out_html, _ = generate_multi_room_html_report(
                    calculated_results,
                    project_info=proj_info,
                    cover_image_path=cover_img_path,
                    luminaire_datasheets=self.resolved_datasheet_mapping(),
                    cover_3d_view_name=cover_view_name,
                    output_path=html_file,
                    include_value_plan=bool(self.tool_settings.get("report_value_plan", True))
                )
                self.TxtStatus.Text = u"Gesamtdokumentation exportiert: {}".format(os.path.basename(html_file))
                os.startfile(html_file)
        except Exception as ex:
            import traceback
            tb = traceback.format_exc()
            print("Fehler beim Multi-Room-Export:", ex, tb)
            forms.alert(
                u"Fehler beim Erstellen der Gesamtdokumentation:\n{}\n\n{}".format(ex, tb),
                title=u"Export Fehler"
            )
            self.TxtStatus.Text = u"Fehler beim Export der Gesamtdokumentation: {}".format(ex)

# ==============================================================================
# ENTRYPOINT (MODELLOSES FENSTER)
# ==============================================================================

if "_active_window" not in globals():
    _active_window = None


def _reuse_open_window():
    """
    Brings the open window to the front if it belongs to the active model.
    An open window of another (or closed) model is saved and closed (PLAN.md 4.3).
    """
    global _active_window
    if _active_window is None:
        return False
    try:
        if _active_window.belongs_to(revit.doc):
            _active_window.Activate()
            if _active_window.WindowState == System.Windows.WindowState.Minimized:
                _active_window.WindowState = System.Windows.WindowState.Normal
            return True
        _active_window.Close()   # speichert die Projektdaten (OnWindowClosed)
    except Exception:
        pass
    _active_window = None
    return False


def main():
    global _active_window
    try:
        if not _reuse_open_window():
            _active_window = LichtberechnungWindow()
            _active_window.Show()
    except Exception as ex:
        _active_window = None
        log_error(u"Fehler beim Starten der Lichtberechnung: {}".format(ex), exc=ex)
        tb = traceback.format_exc()
        forms.alert("Fehler beim Starten der Lichtberechnung:\n{}\n\n{}".format(ex, tb), title="Fehler")


if __name__ == "__main__":
    main()
