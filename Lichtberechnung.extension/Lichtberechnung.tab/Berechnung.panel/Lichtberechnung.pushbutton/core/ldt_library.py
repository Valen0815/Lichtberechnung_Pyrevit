# -*- coding: utf-8 -*-
"""
core/ldt_library.py
LDT/IES-Bibliothek (PLAN.md 3.3).

Problem vorher: Die Projektdatei speicherte absolute Pfade (z. B. C:\\Users\\...\\x.ldt).
Auf dem Rechner einer Kollegin oder nach dem Verschieben des Projekts fehlten die
Dateien, und die Räume wurden still mit dem Ersatz-Downlight gerechnet.

Jetzt:
- Zugewiesene Dateien werden (einstellbar) in den Projektordner kopiert:
  <Ordner der Zentraldatei>/Lichtberechnung/LDT/
- Gespeichert wird der Pfad relativ zum Projektordner (z. B. "LDT/x.ldt").
- Beim Laden wird ein Pfad aufgelöst: relativ zum Projektordner, absolut, sonst
  über den Dateinamen in Projektordner, Büro-Bibliothek(en) und Demo-Ordner.
- Optional liefert ein Typparameter der Leuchtenfamilie (z. B. "LDT-Datei") den
  Dateinamen; er wird genauso in den Bibliotheken gesucht.

Einstellungen des Tools in config/settings.json (siehe DEFAULT_SETTINGS), auch die
der Ergebnisparameter (PLAN.md 3.2).
Keine Revit-Abhängigkeiten, Python 2.7 / IronPython kompatibel.
"""

import io
import json
import os
import shutil
import filecmp

PHOTOMETRY_EXTENSIONS = (".ldt", ".ies")
PROJECT_LDT_SUBDIR = "LDT"
PROJECT_DATASHEET_SUBDIR = "Datenblaetter"
MAX_SEARCH_DEPTH = 4

DEFAULT_SETTINGS = {
    # Büro-Bibliotheken (z. B. Netzlaufwerk), werden zusätzlich zum Projektordner durchsucht
    "ldt_library_paths": [],
    # Zugewiesene LDT/IES-Dateien und Datenblätter in den Projektordner kopieren
    "copy_files_to_project": True,
    # Ergebnisparameter am MEP-Raum (PLAN.md 3.2), siehe core/result_parameters.py
    "result_parameters": {},
    # Nach "Berechnen" die Ergebnisse sofort in die Räume schreiben
    "write_results_after_calculation": False,
    "light_point_from_geometry": True,
    # Pendellänge abgehängter Leuchten (erster gefundener Parameter am Exemplar, sonst am Typ)
    "pendant_length_parameters": [u"Abstand zw. Leuchte u. Decke", u"Pendellänge", u"Abhängehöhe", u"LB_Pendellaenge"],
    # Deckenhöhe: Raumparameter (erster gefüllter) und Suche in Decken/Rohdecken des Modells und der Verknüpfungen
    "ceiling_height_parameters": [u"Lichte Raumhöhe", u"Deckenhöhe", u"LB_Deckenhoehe"],
    "ceiling_from_model": True,
    # Gesamtbericht: je Raum eine zusätzliche Seite mit der Wertegrafik
    "report_value_plan": True,
}


def load_tool_settings(tool_dir):
    """Reads config/settings.json; missing keys get DEFAULT_SETTINGS values."""
    settings = dict(DEFAULT_SETTINGS)
    # settings.json kommt mit dem Tool (Git), settings.local.json ist die eigene
    # Anpassung und wird bei Updates nicht überschrieben (PLAN.md 4.4).
    for name in ("settings.json", "settings.local.json"):
        path = os.path.join(tool_dir, "config", name)
        if not os.path.exists(path):
            continue
        try:
            with io.open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        for key, value in data.items():
            if isinstance(value, dict) and isinstance(settings.get(key), dict):
                merged = dict(settings[key])
                merged.update(value)
                settings[key] = merged
            else:
                settings[key] = value
    paths = settings.get("ldt_library_paths") or []
    if isinstance(paths, (str, type(u""))):
        paths = [paths]
    settings["ldt_library_paths"] = [os.path.expandvars(os.path.expanduser(p)) for p in paths if p]
    from .result_parameters import normalize_parameter_mapping
    settings["result_parameters"] = normalize_parameter_mapping(settings.get("result_parameters"))
    settings["write_results_after_calculation"] = bool(settings.get("write_results_after_calculation"))
    settings["light_point_from_geometry"] = bool(settings.get("light_point_from_geometry", True))
    settings["report_value_plan"] = bool(settings.get("report_value_plan", True))
    return settings


def _norm(path):
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def _is_inside(path, folder):
    if not path or not folder:
        return False
    p, f = _norm(path), _norm(folder)
    return p == f or p.startswith(f.rstrip(os.sep) + os.sep)


class LdtLibrary(object):
    """Stores and resolves photometry and datasheet paths of one project."""

    def __init__(self, storage_dir, tool_dir, settings=None):
        self.storage_dir = storage_dir
        self.tool_dir = tool_dir
        self.settings = settings if settings is not None else load_tool_settings(tool_dir)
        self._index = None          # {basename.lower(): abs_path}
        self._missed = set()        # names not found since the last index build
        self._photometry_cache = {}  # {abs_path: (mtime, data)}

    # -- folders ------------------------------------------------------------
    @property
    def project_ldt_dir(self):
        return os.path.join(self.storage_dir, PROJECT_LDT_SUBDIR) if self.storage_dir else None

    @property
    def project_datasheet_dir(self):
        return os.path.join(self.storage_dir, PROJECT_DATASHEET_SUBDIR) if self.storage_dir else None

    def search_dirs(self):
        """Folders searched by file name, in order of priority."""
        dirs = []
        if self.storage_dir:
            dirs.append(self.storage_dir)
        dirs.extend(self.settings.get("ldt_library_paths") or [])
        if self.tool_dir:
            dirs.append(os.path.join(self.tool_dir, "Demo"))
        seen, out = set(), []
        for d in dirs:
            key = _norm(d)
            if key not in seen and os.path.isdir(d):
                seen.add(key)
                out.append(d)
        return out

    def default_pick_dir(self):
        """Start folder for the file dialog."""
        for d in [self.project_ldt_dir] + list(self.settings.get("ldt_library_paths") or []):
            if d and os.path.isdir(d):
                return d
        demo = os.path.join(self.tool_dir, "Demo") if self.tool_dir else None
        return demo if demo and os.path.isdir(demo) else self.tool_dir

    def invalidate(self):
        self._index = None
        self._missed = set()

    def _build_index(self):
        index = {}
        for root_dir in self.search_dirs():
            base_depth = root_dir.rstrip(os.sep).count(os.sep)
            for cur, subdirs, files in os.walk(root_dir):
                if cur.count(os.sep) - base_depth >= MAX_SEARCH_DEPTH:
                    del subdirs[:]
                for fname in files:
                    key = fname.lower()
                    if key not in index:
                        index[key] = os.path.join(cur, fname)
        self._index = index
        self._missed = set()
        return index

    def find_by_name(self, file_name):
        """Abs path of a file with this name in the search folders, or None."""
        if not file_name:
            return None
        name = os.path.basename(file_name.replace("\\", os.sep).replace("/", os.sep))
        key = name.lower()
        index = self._index if self._index is not None else self._build_index()
        hit = index.get(key)
        if hit and os.path.exists(hit):
            return hit
        if key in self._missed:
            return None
        # Index may be stale (file added in this session): search once more, then remember the miss
        index = self._build_index()
        hit = index.get(key)
        if hit and os.path.exists(hit):
            return hit
        self._missed.add(key)
        return None

    # -- store / resolve ----------------------------------------------------
    def to_stored(self, abs_path):
        """Path as written to the project file: relative to the project folder if possible."""
        if not abs_path:
            return u""
        if self.storage_dir and _is_inside(abs_path, self.storage_dir):
            rel = os.path.relpath(os.path.abspath(abs_path), os.path.abspath(self.storage_dir))
            return rel.replace(os.sep, "/")
        return abs_path

    def resolve(self, stored):
        """Absolute existing path for a stored path or file name, or None."""
        if not stored:
            return None
        stored = u"{}".format(stored).strip()
        candidates = []
        if os.path.isabs(stored):
            candidates.append(stored)
        elif self.storage_dir:
            candidates.append(os.path.join(self.storage_dir, stored.replace("/", os.sep)))
        for c in candidates:
            if os.path.exists(c):
                return c
        return self.find_by_name(stored)

    def adopt(self, abs_path, kind="ldt"):
        """
        Takes a file chosen by the user into the project: copies it into the project
        folder (if enabled and not already in the project or a library) and returns the
        absolute path to use. An identical file of the same name is reused; a different
        file of the same name gets a numbered name.
        """
        if not abs_path or not os.path.exists(abs_path):
            return abs_path
        if not self.settings.get("copy_files_to_project", True) or not self.storage_dir:
            return abs_path
        if _is_inside(abs_path, self.storage_dir):
            return abs_path
        for lib in self.settings.get("ldt_library_paths") or []:
            if _is_inside(abs_path, lib):
                return abs_path
        target_dir = self.project_datasheet_dir if kind == "datasheet" else self.project_ldt_dir
        try:
            if not os.path.isdir(target_dir):
                os.makedirs(target_dir)
            base, ext = os.path.splitext(os.path.basename(abs_path))
            target = os.path.join(target_dir, base + ext)
            n = 2
            while os.path.exists(target) and not filecmp.cmp(abs_path, target, shallow=False):
                target = os.path.join(target_dir, u"{}_{}{}".format(base, n, ext))
                n += 1
            if not os.path.exists(target):
                shutil.copy2(abs_path, target)
            self.invalidate()
            return target
        except Exception:
            return abs_path

    def migrate_mapping(self, mapping, kind="ldt"):
        """
        Converts a {type: path} mapping of an older project file: existing absolute
        files outside the project are adopted, paths are stored relative.
        Returns (new_mapping, changed_count).
        """
        out, changed = {}, 0
        for key, stored in (mapping or {}).items():
            new_val = stored
            if stored and os.path.isabs(stored) and os.path.exists(stored):
                new_val = self.to_stored(self.adopt(stored, kind))
            if new_val != stored:
                changed += 1
            out[key] = new_val
        return out, changed

    # -- photometry ---------------------------------------------------------
    def load_photometry(self, abs_path, parser):
        """Parsed photometry of a file; each file is parsed once (until it changes)."""
        try:
            mtime = os.path.getmtime(abs_path)
        except OSError:
            mtime = None
        cached = self._photometry_cache.get(abs_path)
        if cached and cached[0] == mtime:
            return cached[1]
        data = parser(abs_path)
        self._photometry_cache[abs_path] = (mtime, data)
        return data
