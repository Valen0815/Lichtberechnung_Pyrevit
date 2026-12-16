# -*- coding: utf-8 -*-
"""
Persistence and cache management for Lichtberechnung project data.
Saves room calculation results, user settings, and luminaire type mappings
directly next to the Revit model in a 'Lichtberechnung' directory.
Target environment: CPython 3.12 (pyRevit CEngines / Standard Engine).
"""

import os
import re
import json
import codecs
import hashlib
from core.logger import log_info
from core.models import effective_light_point_z
from core.ceiling import resolve_ceiling_height

try:
    import System
except Exception:
    System = None


def get_project_storage_info(doc, fallback_dir=None):
    """
    Determines the project directory and file path for storing calculation data.
    The data is stored in a dedicated folder 'Lichtberechnung' located directly next
    to the Revit Central File (Zentraldatei) or the local project file (.rvt).

    Returns (storage_dir, json_file_path, project_name)
    """
    proj_path = None
    if doc:
        # 1. Try worksharing central model path (Zentraldatei auf Server/Netzlaufwerk)
        try:
            if getattr(doc, "IsWorkshared", False):
                model_path = doc.GetWorksharingCentralModelPath()
                if model_path:
                    try:
                        from Autodesk.Revit import DB
                        user_path = DB.ModelPathUtils.ConvertModelPathToUserVisiblePath(model_path)
                    except Exception:
                        from pyrevit import DB
                        user_path = DB.ModelPathUtils.ConvertModelPathToUserVisiblePath(model_path)
                    if user_path and not user_path.lower().startswith("cloud:"):
                        proj_path = user_path
        except Exception:
            pass

        # 2. Try doc.PathName (local project file or non-workshared model)
        if not proj_path or not os.path.isabs(proj_path):
            try:
                p_name = getattr(doc, "PathName", "")
                if p_name and os.path.isabs(p_name):
                    proj_path = p_name
            except Exception:
                pass

    if proj_path and os.path.exists(os.path.dirname(proj_path)):
        base_dir = os.path.dirname(proj_path)
        storage_dir = os.path.join(base_dir, "Lichtberechnung")
        proj_name = os.path.splitext(os.path.basename(proj_path))[0]
    else:
        # Fallback if model is unsaved
        if fallback_dir:
            storage_dir = os.path.join(fallback_dir, "config", "Lichtberechnung")
        else:
            storage_dir = os.path.join(os.path.dirname(__file__), "..", "config", "Lichtberechnung")
        proj_name = getattr(doc, "Title", "Projekt") if doc else "Projekt"

    if not os.path.exists(storage_dir):
        try:
            os.makedirs(storage_dir)
        except Exception:
            pass

    safe_name = re.sub(r'[^a-zA-Z0-9_\-\.]', '_', proj_name)
    json_path = os.path.join(storage_dir, u"{}_Lichtberechnung.json".format(safe_name))
    return storage_dir, json_path, proj_name


def load_project_cache(cache_file_path, storage_dir=None, legacy_file=None):
    """
    Loads cached room calculation results, user settings, and type-to-LDT mappings.
    Checks:
    1. Primary cache file path (<Project>_Lichtberechnung.json)
    2. Standardized alias 'Lichtberechnung_Projektdaten.json' in storage_dir
    3. Legacy cache file in extension config

    Returns:
        (type_ldt_mapping, type_flux_mapping, rooms_cache, loaded, need_migration_save, disabled_luminaire_types, type_datasheet_mapping, cover_3d_view)
    """
    loaded = False
    need_migration_save = False
    type_ldt_mapping = {}
    type_flux_mapping = {}
    type_datasheet_mapping = {}
    cover_3d_view = {}
    disabled_luminaire_types = []
    calculation_cache = {}

    # 1. Try project storage file
    if cache_file_path and os.path.exists(cache_file_path):
        try:
            with codecs.open(cache_file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                type_ldt_mapping = data.get("type_ldt_mapping", {})
                type_flux_mapping = data.get("type_flux_mapping", {})
                type_datasheet_mapping = data.get("type_datasheet_mapping", {})
                cover_3d_view = data.get("cover_3d_view", {})
                disabled_luminaire_types = data.get("disabled_luminaire_types", [])
                calculation_cache = data.get("rooms", {})
                loaded = True
        except Exception:
            pass

    # 2. Check for standardized alias 'Lichtberechnung_Projektdaten.json'
    if not loaded and storage_dir and os.path.isdir(storage_dir):
        alias_file = os.path.join(storage_dir, "Lichtberechnung_Projektdaten.json")
        if os.path.exists(alias_file):
            try:
                with codecs.open(alias_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    type_ldt_mapping = data.get("type_ldt_mapping", {})
                    type_flux_mapping = data.get("type_flux_mapping", {})
                    type_datasheet_mapping = data.get("type_datasheet_mapping", {})
                    cover_3d_view = data.get("cover_3d_view", {})
                    disabled_luminaire_types = data.get("disabled_luminaire_types", [])
                    calculation_cache = data.get("rooms", {})
                    loaded = True
            except Exception:
                pass

    # 3. Migration fallback: read legacy cache
    if not loaded and legacy_file and os.path.exists(legacy_file):
        try:
            with codecs.open(legacy_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                type_ldt_mapping = data.get("type_ldt_mapping", {})
                type_flux_mapping = data.get("type_flux_mapping", {})
                type_datasheet_mapping = data.get("type_datasheet_mapping", {})
                cover_3d_view = data.get("cover_3d_view", {})
                disabled_luminaire_types = data.get("disabled_luminaire_types", [])
                calculation_cache = data.get("rooms", {})
                loaded = True
                need_migration_save = True
        except Exception:
            pass

    # Clean stale placeholder entries (failed old calculation with 0.0 lux and no points)
    if calculation_cache and isinstance(calculation_cache, dict):
        for rid in list(calculation_cache.keys()):
            rentry = calculation_cache[rid]
            if isinstance(rentry, dict):
                r_em = rentry.get("em")
                r_res = rentry.get("result")
                r_pts = rentry.get("points") or (r_res.get("points") if isinstance(r_res, dict) else None)
                if "timestamp" in rentry and r_em is not None and r_em <= 0.0 and not r_pts and not rentry.get("custom_settings") and not r_res:
                    calculation_cache.pop(rid, None)

    return type_ldt_mapping, type_flux_mapping, calculation_cache, loaded, need_migration_save, disabled_luminaire_types, type_datasheet_mapping, cover_3d_view


# Einstellungen, die das Rechenergebnis oder die Bewertung beeinflussen
FINGERPRINT_SETTINGS = (
    "target_illuminance", "target_u0", "calc_height", "grid_spacing",
    "maintenance_factor", "rho_ceiling", "rho_walls", "rho_floor", "wall_zone_offset",
    "exclude_border_band", "include_interreflections", "indirect_method", "target_patch_size",
    "room_type", "norm_table_row", "normative_profile", "work_posture", "compare_profiles",
    "target_em_wall", "target_em_ceiling", "target_em_cylindrical",
)
FINGERPRINT_VERSION = "3"


def _fp_value(v):
    if isinstance(v, float):
        return "{:.4f}".format(v)
    return u"{}".format(v)


def compute_room_fingerprint(room_geometry, luminaires, settings=None):
    """
    Deterministic fingerprint of everything a room result depends on: room boundary and
    height, luminaire position / orientation / mounting / photometry, and the settings
    that change calculation or evaluation. A stored result whose fingerprint differs from
    the current state is shown as 'veraltet'.
    """
    components = [FINGERPRINT_VERSION]

    if room_geometry:
        components.append("{:.2f}".format(getattr(room_geometry, "area", 0.0) or 0.0))
        _ch, _src, _lbl = resolve_ceiling_height(room_geometry, luminaires,
                                                 getattr(settings, "ceiling_height", None) if settings else None)
        components.append("{:.3f}".format(_ch or 0.0))
        components.append("{:.3f}".format(getattr(room_geometry, "level_elevation", 0.0) or 0.0))
        poly = getattr(room_geometry, "outer_boundary", []) or []
        components.append(str(len(poly)))
        for pt in poly:
            components.append("{:.3f},{:.3f}".format(pt[0], pt[1]))
        for hole in getattr(room_geometry, "inner_boundaries", None) or []:
            components.append("H{}".format(len(hole)))
            for pt in hole:
                components.append("{:.3f},{:.3f}".format(pt[0], pt[1]))

    if luminaires:
        sorted_lums = sorted(luminaires, key=lambda l: str(getattr(l, "id", "")))
        for lum in sorted_lums:
            if getattr(lum, "is_disabled", False):
                continue
            components.append(str(getattr(lum, "id", "")))
            components.append("{:.3f},{:.3f},{:.3f}".format(lum.x, lum.y, effective_light_point_z(lum)))
            components.append(u"{}".format(getattr(lum, "family_name", "")))
            components.append(u"{}".format(getattr(lum, "type_name", "")))
            components.append(_fp_value(getattr(lum, "luminous_flux", 0.0)))
            # nur der Dateiname: der Pfad ist je Rechner verschieden (Laufwerk, Benutzerordner)
            components.append(os.path.basename(u"{}".format(getattr(lum, "photometric_file", "") or "")))
            photo = getattr(lum, "photometric_data", None)
            components.append(_fp_value(getattr(photo, "luminous_flux", None)) if photo is not None else "-")
            components.append(_fp_value(float(getattr(lum, "rotation", 0.0) or 0.0)))
            components.append(_fp_value(float(getattr(lum, "tilt", 0.0) or 0.0)))
            components.append(u"{}".format(getattr(lum, "mounting", "")))
            components.append(_fp_value(float(getattr(lum, "suspension_distance", 0.0) or 0.0)))
            matrix = getattr(lum, "rotation_matrix", None)
            if matrix is not None:
                try:
                    components.append(";".join("{:.3f}".format(float(v)) for row in matrix for v in row))
                except Exception:
                    components.append(u"{}".format(matrix))

    if settings:
        for key in FINGERPRINT_SETTINGS:
            components.append(u"{}={}".format(key, _fp_value(getattr(settings, key, None))))
        grid_profile = getattr(settings, "grid_profile", None)
        if grid_profile is not None:
            components.append(u"gcs={}".format(_fp_value(getattr(grid_profile, "custom_spacing", None))))

    raw_str = u"|".join(components)
    try:
        return hashlib.md5(raw_str.encode("utf-8")).hexdigest()[:12]
    except Exception:
        return str(abs(hash(raw_str)))[:12]


def serialize_room_vm(vm):
    """
    Converts a RoomViewModel into a clean JSON-serializable dictionary.
    Guarantees no circular references exist.
    Stores calculation points in high-efficiency compact format.
    """
    s_id = str(vm.Id)
    room_entry = {
        "id": s_id,
        "name": vm.Name,
        "number": vm.Number,
        "area": vm.room_area,
        "target_lux": vm.target_lux,
        "target_source": vm.target_source,
        "is_deactivated": bool(getattr(vm, "is_deactivated", False))
    }

    # Norm category indices & names
    if getattr(vm, "saved_category_idx", None) is not None:
        room_entry["saved_category_idx"] = vm.saved_category_idx
    if getattr(vm, "saved_subcategory_idx", None) is not None:
        room_entry["saved_subcategory_idx"] = vm.saved_subcategory_idx
    if getattr(vm, "saved_category_name", None):
        room_entry["saved_category_name"] = vm.saved_category_name
    if getattr(vm, "saved_subcategory_name", None):
        room_entry["saved_subcategory_name"] = vm.saved_subcategory_name

    # Custom calculation settings
    if getattr(vm, "custom_settings", None):
        room_entry["custom_settings"] = vm.custom_settings.to_dict()
    elif vm.result and getattr(vm.result, "settings", None):
        room_entry["custom_settings"] = vm.result.settings.to_dict()

    # Full calculation result
    if vm.result:
        raw_pts = getattr(vm.result, "_raw_points", None)
        if raw_pts is not None and getattr(vm.result, "_points", None) is None:
            # We already have raw points, serialize as compact array if not already
            points_data = []
            for p in raw_pts:
                if isinstance(p, (list, tuple)):
                    pz = round(p[3] if len(p) > 3 else 0.75, 3)
                    points_data.append([round(p[0], 3), round(p[1], 3), round(p[2], 1), pz])
                elif isinstance(p, dict):
                    points_data.append([
                        round(p.get("x", 0.0), 3),
                        round(p.get("y", 0.0), 3),
                        round(p.get("lux", 0.0), 1),
                        round(p.get("z", 0.75), 3)
                    ])
        else:
            points_data = [
                [round(p.x, 3), round(p.y, 3), round(p.illuminance, 1), round(p.z, 3)]
                for p in vm.result.points if getattr(p, "is_inside", True)
            ]

        r_geom = getattr(vm.result, "room_geometry", None)
        floor_elev = round(getattr(r_geom, "level_elevation", 0.0), 3) if r_geom else 0.0
        r_h = round(getattr(r_geom, "height", 2.80), 3) if r_geom else 2.80
        r_ceiling_label = getattr(vm.result, "ceiling_label", None)

        res_dict = {
            "level_elevation": floor_elev,
            "room_height": r_h,
            "ceiling_source": getattr(vm.result, "ceiling_source", None),
            "ceiling_label": r_ceiling_label,
            "em": round(vm.result.em, 2),
            "em_direct": round(getattr(vm.result, "em_direct", vm.result.em), 2),
            "em_indirect": round(getattr(vm.result, "em_indirect", 0.0), 2),
            "emin": round(vm.result.emin, 2),
            "emax": round(vm.result.emax, 2),
            "u0": round(vm.result.u0, 3),
            "points_count": vm.result.points_count,
            "points_below_target": vm.result.points_below_target,
            "percent_below_target": round(vm.result.percent_below_target, 1),
            "target_met": vm.result.target_met,
            "timestamp": vm.result.timestamp,
            "view_rotation_deg": getattr(vm.result, "view_rotation_deg", 0),
            "view_flip_h": getattr(vm.result, "view_flip_h", False),
            "view_flip_v": getattr(vm.result, "view_flip_v", False),
            "points": points_data,
            "luminaires": [
                {
                    "id": lum.id,
                    "family": lum.family_name,
                    "type": lum.type_name,
                    "x": round(lum.x, 3),
                    "y": round(lum.y, 3),
                    "z": round(lum.z, 3),
                    "rotation": round(lum.rotation, 1),
                    "flux": lum.luminous_flux,
                    "file": lum.photometric_file
                }
                for lum in getattr(vm.result, "luminaires", [])
            ]
        }
        fp = getattr(vm.result, "model_fingerprint", None)
        if not fp:
            fp = compute_room_fingerprint(
                getattr(vm.result, "room_geometry", None) or getattr(vm, "geometry", None),
                getattr(vm.result, "luminaires", None) or getattr(vm, "luminaires", None),
                getattr(vm.result, "settings", None) or getattr(vm, "custom_settings", None)
            )
        res_dict["model_fingerprint"] = fp
        try:
            from core.status import result_summary
            res_dict["summary"] = result_summary(vm.result)
        except Exception as ex:
            log_info(u"Bewertung für Raum {} nicht gespeichert: {}".format(s_id, ex))
        room_entry["model_fingerprint"] = fp
        room_entry["result"] = res_dict
        room_entry["em"] = res_dict["em"]
        room_entry["emin"] = res_dict["emin"]
        room_entry["emax"] = res_dict["emax"]
        room_entry["u0"] = res_dict["u0"]
        room_entry["target_met"] = res_dict["target_met"]
        room_entry["timestamp"] = res_dict["timestamp"]
        room_entry["luminaires"] = res_dict["luminaires"]
        room_entry["level_elevation"] = res_dict["level_elevation"]
        room_entry["room_height"] = res_dict["room_height"]
    elif vm.cached_summary and isinstance(vm.cached_summary, dict):
        c_em = vm.cached_summary.get("em", 0.0)
        c_pts = vm.cached_summary.get("points") or (vm.cached_summary.get("result", {}).get("points") if isinstance(vm.cached_summary.get("result"), dict) else None)
        if c_em > 0.0 or c_pts:
            for k in ["em", "em_direct", "em_indirect", "emin", "emax", "u0", "target_met", "timestamp",
                      "points_count", "points_below_target", "percent_below_target", "view_rotation_deg",
                      "view_flip_h", "view_flip_v", "model_fingerprint"]:
                if k in vm.cached_summary:
                    room_entry[k] = vm.cached_summary[k]
            if "result" in vm.cached_summary and isinstance(vm.cached_summary["result"], dict) and "result" not in room_entry:
                room_entry["result"] = vm.cached_summary["result"]

    return s_id, room_entry


# ------------------------------------------------------------------------------
# Zusammenführen beim Speichern (PLAN.md 4.2, Zentralmodell mit mehreren Personen)
#
# Die Projektdatei liegt neben der Zentraldatei und wird von allen Personen
# geschrieben. Früher überschrieb jedes Speichern die ganze Datei mit dem eigenen
# Stand; Ergebnisse, die eine Kollegin inzwischen gespeichert hatte, gingen verloren.
#
# Jetzt (3-Wege-Vergleich): Beim Laden wird der Stand gemerkt ("base"). Beim
# Speichern wird die Datei neu gelesen; pro Raum und pro Zuordnung gilt:
# selbst geändert -> eigener Stand, sonst der Stand in der Datei.
# ------------------------------------------------------------------------------

MAPPING_KEYS = ("type_ldt_mapping", "type_flux_mapping", "type_datasheet_mapping")


def _settings_dict(settings):
    if settings is None:
        return None
    try:
        return settings.to_dict()
    except Exception:
        return None


def room_state_key(vm):
    """
    Short key of what a person can change on a room: deactivation, target,
    room type, settings and the time of the last calculation. Equal keys mean
    "not changed in this session".
    """
    result = getattr(vm, "result", None)
    settings = getattr(vm, "custom_settings", None) or getattr(result, "settings", None)
    if result is not None:
        ts = getattr(result, "timestamp", None)
    else:
        ts = (getattr(vm, "cached_summary", None) or {}).get("timestamp")
    target = getattr(vm, "target_lux", None)
    try:
        target = round(float(target), 3)
    except (TypeError, ValueError):
        pass
    state = [
        bool(getattr(vm, "is_deactivated", False)),
        target,
        getattr(vm, "saved_subcategory_name", None),
        _settings_dict(settings),
        ts or None,
    ]
    return json.dumps(state, sort_keys=True, default=str)


def make_cache_base(mappings, disabled_types, cover_view, room_ids):
    """Snapshot of the project file as loaded (mappings, list, cover view, room ids)."""
    base = {"room_keys": {}, "room_ids": set(str(r) for r in (room_ids or []))}
    for key in MAPPING_KEYS:
        base[key] = dict((mappings or {}).get(key) or {})
    base["disabled_luminaire_types"] = sorted(disabled_types or [])
    base["cover_3d_view"] = dict(cover_view or {})
    return base


def remember_room_states(base, room_models):
    """
    Stores the state key of each room (call right after loading the rooms).
    Not for rooms taken over from another file (track_rooms False): they are
    written completely at the next save.
    """
    if base is None or not base.get("track_rooms", True):
        return
    for vm in room_models or []:
        base["room_keys"][str(vm.Id)] = room_state_key(vm)
        base["room_ids"].add(str(vm.Id))


def merge_mapping(base, ours, disk):
    """Per key: own change wins (incl. removal), otherwise the file."""
    base, ours, disk = base or {}, ours or {}, disk or {}
    merged = dict(disk)
    for key in set(base) | set(ours):
        if ours.get(key) != base.get(key):
            if key in ours:
                merged[key] = ours[key]
            else:
                merged.pop(key, None)
    return merged


def merge_list(base, ours, disk):
    base, ours, disk = set(base or []), set(ours or []), set(disk or [])
    return sorted((disk | (ours - base)) - (base - ours))


def read_cache_file(cache_file_path):
    if not cache_file_path or not os.path.exists(cache_file_path):
        return {}
    try:
        with codecs.open(cache_file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception as ex:
        log_info(u"Projektdatei zum Zusammenführen nicht lesbar: {}".format(ex))
        return {}


def _merge_into(cache_data, base, room_models, disk, valid_room_ids):
    """Fills cache_data (own state) merged with disk. Returns (report, next_base)."""
    report = {"rooms_written": 0, "rooms_from_others": [], "rooms_removed": 0}
    disk_rooms = disk.get("rooms") if isinstance(disk.get("rooms"), dict) else {}

    for key in MAPPING_KEYS:
        cache_data[key] = merge_mapping(base.get(key), cache_data.get(key), disk.get(key))
    cache_data["disabled_luminaire_types"] = merge_list(
        base.get("disabled_luminaire_types"), cache_data.get("disabled_luminaire_types"),
        disk.get("disabled_luminaire_types"))
    if cache_data.get("cover_3d_view") == base.get("cover_3d_view") and "cover_3d_view" in disk:
        cache_data["cover_3d_view"] = dict(disk.get("cover_3d_view") or {})

    rooms = {}
    for r_id, r_data in disk_rooms.items():
        if isinstance(r_data, dict):
            entry = dict(r_data)
            entry.pop("cached_summary", None)
            rooms[str(r_id)] = entry

    next_keys = dict(base.get("room_keys") or {})
    current_ids = set()
    for vm in room_models:
        s_id = str(vm.Id)
        current_ids.add(s_id)
        key = room_state_key(vm)
        base_key = base["room_keys"].get(s_id)
        if base_key is not None and key == base_key:
            # Nicht selbst geändert: Stand der Datei behalten (ggf. von anderen aktualisiert)
            stamps = base.get("disk_room_stamps")
            if stamps is not None and s_id in disk_rooms and stamps.get(s_id) != _room_stamp(disk_rooms[s_id]):
                report["rooms_from_others"].append(s_id)
            continue
        _, entry = serialize_room_vm(vm)
        prev = rooms.get(s_id, {})
        prev.update(entry)
        rooms[s_id] = prev
        next_keys[s_id] = key
        report["rooms_written"] += 1

    # Gelöschte Räume entfernen: nur Räume, die man selbst kannte und die nicht mehr
    # im Modell sind. Neue Räume anderer (noch nicht synchronisiert) bleiben erhalten.
    if valid_room_ids is not None:
        current_ids |= set(str(r) for r in valid_room_ids)
    known = set(base.get("room_ids") or set())
    for r_id in list(rooms.keys()):
        if r_id in known and r_id not in current_ids:
            rooms.pop(r_id, None)
            next_keys.pop(r_id, None)
            report["rooms_removed"] += 1
            log_info(u"Verwaisten Raum ID {} aus Cache bereinigt.".format(r_id))

    cache_data["rooms"] = rooms
    next_base = make_cache_base(
        dict((k, cache_data[k]) for k in MAPPING_KEYS),
        cache_data["disabled_luminaire_types"], cache_data["cover_3d_view"],
        current_ids | (known & set(rooms)))
    next_base["room_keys"] = next_keys
    next_base["disk_room_stamps"] = dict((r_id, _room_stamp(e)) for r_id, e in rooms.items())
    return report, next_base


def _room_stamp(entry):
    """Changes whenever a room entry in the file was rewritten with new content."""
    if not isinstance(entry, dict):
        return None
    res = entry.get("result") if isinstance(entry.get("result"), dict) else {}
    return json.dumps([entry.get("timestamp") or res.get("timestamp"), entry.get("custom_settings"),
                       entry.get("saved_subcategory_name"), entry.get("is_deactivated"),
                       entry.get("target_lux")], sort_keys=True, default=str)


def disk_room_stamps(rooms_cache):
    return dict((str(r_id), _room_stamp(e)) for r_id, e in (rooms_cache or {}).items())


def save_project_cache(cache_file_path, project_name, doc_path, type_ldt_mapping, type_flux_mapping,
                       room_models, existing_cache=None, disabled_luminaire_types=None,
                       type_datasheet_mapping=None, cover_3d_view=None, valid_room_ids=None,
                       base=None, merge_report=None):
    """
    Persists room calculation results, custom settings, type-to-LDT mappings, datasheets, and cover 3D view.
    Writes locally to %TEMP% first, then uses fast binary transfer to target path to eliminate network share latency.
    Returns the new rooms cache dictionary.

    base (make_cache_base/remember_room_states): the file is read again and merged,
    so that changes saved by other people in the meantime are kept (PLAN.md 4.2).
    merge_report (dict) receives "data", "base" (snapshot for the next save),
    "rooms_written", "rooms_from_others" and "rooms_removed".
    """
    if not cache_file_path:
        return {}

    storage_dir = os.path.dirname(cache_file_path)
    if not os.path.exists(storage_dir):
        try:
            os.makedirs(storage_dir)
        except Exception:
            pass

    if System and hasattr(System, "DateTime"):
        now_str = System.DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss")
    else:
        import datetime
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    cache_data = {
        "format_version": "2.0",
        "project_name": project_name or "Revit Modell",
        "model_file": doc_path or "",
        "last_saved": now_str,
        "type_ldt_mapping": dict(type_ldt_mapping or {}),
        "type_flux_mapping": dict(type_flux_mapping or {}),
        "type_datasheet_mapping": dict(type_datasheet_mapping or {}),
        "cover_3d_view": dict(cover_3d_view or {}),
        "disabled_luminaire_types": list(disabled_luminaire_types or []),
        "rooms": {}
    }

    disk = read_cache_file(cache_file_path) if base is not None else {}
    if base is not None and disk:
        report, next_base = _merge_into(cache_data, base, room_models, disk, valid_room_ids)
    else:
        # Keine Datei zum Zusammenführen (erstes Speichern, Übernahme aus alter Datei):
        # eigener Stand vollständig.
        # Preserve any already cached rooms from disk (clean copy, remove any circular refs)
        if isinstance(existing_cache, dict):
            for r_id, r_data in existing_cache.items():
                if isinstance(r_data, dict):
                    clean_entry = dict(r_data)
                    clean_entry.pop("cached_summary", None)
                    cache_data["rooms"][str(r_id)] = clean_entry

        # Update with room models
        for vm in room_models:
            s_id, room_entry = serialize_room_vm(vm)
            prev = cache_data["rooms"].get(s_id, {})
            prev.pop("cached_summary", None)
            prev.update(room_entry)
            cache_data["rooms"][s_id] = prev

        # Item 18: Purge orphaned rooms that no longer exist in the model
        if valid_room_ids is not None:
            valid_set = set(str(rid) for rid in valid_room_ids)
            for r_id in list(cache_data["rooms"].keys()):
                if r_id not in valid_set:
                    cache_data["rooms"].pop(r_id, None)
                    log_info(u"Verwaisten Raum ID {} aus Cache bereinigt.".format(r_id))
        report = {"rooms_written": len(room_models), "rooms_from_others": [], "rooms_removed": 0}
        next_base = None
        if base is not None:
            next_base = make_cache_base(
                dict((k, cache_data[k]) for k in MAPPING_KEYS), cache_data["disabled_luminaire_types"],
                cache_data["cover_3d_view"], cache_data["rooms"].keys())
            remember_room_states(next_base, room_models)
            next_base["disk_room_stamps"] = disk_room_stamps(cache_data["rooms"])
    if merge_report is not None:
        merge_report.update(report)
        merge_report["base"] = next_base
        merge_report["data"] = cache_data

    # Write locally to fast temporary storage first to bypass network share latency
    import tempfile
    import shutil

    temp_fd, local_temp = tempfile.mkstemp(prefix="lichtcalc_", suffix=".json")
    os.close(temp_fd)

    with codecs.open(local_temp, "w", encoding="utf-8") as f:
        json.dump(cache_data, f, ensure_ascii=False, separators=(',', ':'))

    temp_save = cache_file_path + ".tmp"
    try:
        shutil.copyfile(local_temp, temp_save)
    except Exception:
        with codecs.open(temp_save, "w", encoding="utf-8") as f:
            json.dump(cache_data, f, ensure_ascii=False, separators=(',', ':'))
    finally:
        if os.path.exists(local_temp):
            try:
                os.remove(local_temp)
            except Exception:
                pass

    # Item 17: Backup-Rotation before overwriting
    if os.path.exists(cache_file_path):
        try:
            bak_path = cache_file_path + ".bak"
            shutil.copyfile(cache_file_path, bak_path)
        except Exception:
            pass
        try:
            os.remove(cache_file_path)
        except Exception:
            pass
    try:
        os.rename(temp_save, cache_file_path)
    except Exception:
        try:
            shutil.move(temp_save, cache_file_path)
        except Exception:
            pass

    return cache_data["rooms"]
