# -*- coding: utf-8 -*-
"""
tests/test_ldt_library.py
PLAN.md 3.3: LDT-Dateien relativ zum Projektordner speichern, über den Dateinamen
wiederfinden, in den Projektordner übernehmen, jede Datei nur einmal einlesen.
"""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from core.ldt_library import LdtLibrary, load_tool_settings

DEMO_LDT = os.path.join(parent_dir, "Demo", "35470.ldt")


class TestLdtLibrary(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.project = os.path.join(self.tmp, "Server", "Projekt", "Lichtberechnung")
        self.office_lib = os.path.join(self.tmp, "Buero", "LDT-Bibliothek", "Hersteller")
        self.downloads = os.path.join(self.tmp, "Downloads")
        for d in (self.project, self.office_lib, self.downloads):
            os.makedirs(d)
        self.tool = os.path.join(self.tmp, "tool")
        os.makedirs(os.path.join(self.tool, "Demo"))
        self.settings = {"ldt_library_paths": [os.path.dirname(self.office_lib)], "copy_files_to_project": True}

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _file(self, folder, name, content=b"LDT"):
        path = os.path.join(folder, name)
        with open(path, "wb") as f:
            f.write(content)
        return path

    def test_adopt_copies_into_project_and_stores_relative(self):
        lib = LdtLibrary(self.project, self.tool, self.settings)
        src = self._file(self.downloads, "Downlight.ldt")
        adopted = lib.adopt(src)
        self.assertEqual(os.path.dirname(adopted), os.path.join(self.project, "LDT"))
        self.assertEqual(lib.to_stored(adopted), "LDT/Downlight.ldt")
        self.assertEqual(lib.resolve("LDT/Downlight.ldt"), adopted)

    def test_project_moved_to_other_location(self):
        lib = LdtLibrary(self.project, self.tool, self.settings)
        stored = lib.to_stored(lib.adopt(self._file(self.downloads, "A.ldt")))
        moved = os.path.join(self.tmp, "Archiv", "Lichtberechnung")
        shutil.copytree(self.project, moved)
        lib2 = LdtLibrary(moved, self.tool, self.settings)
        self.assertEqual(lib2.resolve(stored), os.path.join(moved, "LDT", "A.ldt"))

    def test_missing_absolute_path_found_by_name_in_office_library(self):
        in_lib = self._file(self.office_lib, "Panel_4000.ldt")
        lib = LdtLibrary(self.project, self.tool, self.settings)
        self.assertEqual(lib.resolve(r"C:\Users\kollege\Desktop\Panel_4000.ldt"), in_lib)
        self.assertEqual(lib.resolve(u"panel_4000.LDT"), in_lib)  # Typparameter, andere Schreibweise
        self.assertIsNone(lib.resolve(u"Gibtsnicht.ldt"))

    def test_missing_name_does_not_rescan_every_time(self):
        lib = LdtLibrary(self.project, self.tool, self.settings)
        builds = []
        original = lib._build_index

        def counting():
            builds.append(1)
            return original()
        lib._build_index = counting
        for _ in range(5):
            self.assertIsNone(lib.find_by_name(u"fehlt.ldt"))
        self.assertLessEqual(len(builds), 2)
        new_file = self._file(self.office_lib, "fehlt.ldt")
        lib.invalidate()
        self.assertEqual(lib.find_by_name(u"fehlt.ldt"), new_file)

    def test_library_files_are_not_copied(self):
        in_lib = self._file(self.office_lib, "Lib.ldt")
        lib = LdtLibrary(self.project, self.tool, self.settings)
        self.assertEqual(lib.adopt(in_lib), in_lib)

    def test_same_name_identical_reused_different_renamed(self):
        lib = LdtLibrary(self.project, self.tool, self.settings)
        first = lib.adopt(self._file(self.downloads, "X.ldt", b"one"))
        other_dir = os.path.join(self.tmp, "Other")
        os.makedirs(other_dir)
        same = lib.adopt(self._file(other_dir, "X.ldt", b"one"))
        diff = lib.adopt(self._file(self.downloads, "X.ldt", b"two"))
        self.assertEqual(first, same)
        self.assertEqual(os.path.basename(diff), "X_2.ldt")

    def test_copy_disabled_keeps_path(self):
        lib = LdtLibrary(self.project, self.tool, {"ldt_library_paths": [], "copy_files_to_project": False})
        src = self._file(self.downloads, "Keep.ldt")
        self.assertEqual(lib.adopt(src), src)
        self.assertEqual(lib.to_stored(src), src)

    def test_migrate_old_absolute_mapping(self):
        lib = LdtLibrary(self.project, self.tool, self.settings)
        src = self._file(self.downloads, "Alt.ldt")
        mapping = {u"Typ A": src, u"Fam : Typ A": src, u"Typ B": r"Z:\weg\fehlt.ldt", u"Typ C": "LDT/Alt.ldt"}
        new, changed = lib.migrate_mapping(mapping)
        self.assertEqual(new[u"Typ A"], "LDT/Alt.ldt")
        self.assertEqual(new[u"Typ B"], r"Z:\weg\fehlt.ldt")  # nicht vorhanden: unverändert
        self.assertEqual(new[u"Typ C"], "LDT/Alt.ldt")
        self.assertEqual(changed, 2)

    def test_photometry_parsed_once(self):
        lib = LdtLibrary(self.project, self.tool, self.settings)
        path = self._file(self.downloads, "P.ldt")
        calls = []

        def parser(p):
            calls.append(p)
            return object()
        a = lib.load_photometry(path, parser)
        b = lib.load_photometry(path, parser)
        self.assertIs(a, b)
        self.assertEqual(len(calls), 1)

    def test_settings_file(self):
        os.makedirs(os.path.join(self.tool, "config"))
        with io.open(os.path.join(self.tool, "config", "settings.json"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"ldt_library_paths": r"\\server\LDT", "copy_files_to_project": False}))
        s = load_tool_settings(self.tool)
        self.assertEqual(s["ldt_library_paths"], [r"\\server\LDT"])
        self.assertFalse(s["copy_files_to_project"])
        self.assertTrue(load_tool_settings(self.tmp)["copy_files_to_project"])

    def test_shipped_settings_valid(self):
        s = load_tool_settings(parent_dir)
        self.assertEqual(s["ldt_library_paths"], [])
        self.assertTrue(s["copy_files_to_project"])


if __name__ == "__main__":
    unittest.main()


class TestLocalSettings(unittest.TestCase):

    def test_local_file_overrides_and_merges(self):
        import tempfile, shutil, json as _json
        tmp = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(tmp, "config"))
            with open(os.path.join(tmp, "config", "settings.json"), "w", encoding="utf-8") as f:
                _json.dump({"ldt_library_paths": ["A"], "result_parameters": {"em": "LB_Em", "ugr": "LB_UGR"}}, f)
            with open(os.path.join(tmp, "config", "settings.local.json"), "w", encoding="utf-8") as f:
                _json.dump({"ldt_library_paths": ["B"], "result_parameters": {"ugr": "Blendung"}}, f)
            s = load_tool_settings(tmp)
            self.assertEqual(s["ldt_library_paths"], ["B"])
            self.assertEqual(s["result_parameters"]["em"], "LB_Em")
            self.assertEqual(s["result_parameters"]["ugr"], "Blendung")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
