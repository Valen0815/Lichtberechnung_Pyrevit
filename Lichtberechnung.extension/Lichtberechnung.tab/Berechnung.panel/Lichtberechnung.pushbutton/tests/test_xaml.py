# -*- coding: utf-8 -*-
"""
tests/test_xaml.py
Prüft xaml.xaml ohne Revit/WPF (PLAN.md Phase 3):
- XML ist wohlgeformt (sonst öffnet sich das Fenster in Revit nicht)
- jedes Steuerelement, das script.py als self.<Name> anspricht, existiert als x:Name
  (Ausnahme: Zugriffe, die mit hasattr() abgesichert sind)
- jede {Binding X} in Listen/Tabellen gibt es im zugehörigen ViewModel
"""

import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from ui import viewmodels  # noqa: E402

XAML_PATH = os.path.join(parent_dir, "xaml.xaml")
SCRIPT_PATH = os.path.join(parent_dir, "script.py")
X_NS = "{http://schemas.microsoft.com/winfx/2006/xaml}"

# Liste/Tabelle -> ViewModel ihrer Zeilen
ITEM_VIEWMODELS = {
    "LstRooms": viewmodels.RoomViewModel,
    "DgLuminaires": viewmodels.LuminaireViewModel,
    "DgMultiRoom": viewmodels.MultiRoomRowViewModel,
    "DgProjectLuminaireTypes": viewmodels.ProjectLuminaireTypeViewModel,
}


def _read(path):
    with open(path, "rb") as f:
        return f.read().decode("utf-8")


class TestXaml(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.xaml = _read(XAML_PATH)
        cls.script = _read(SCRIPT_PATH)
        cls.root = ET.fromstring(cls.xaml.encode("utf-8"))
        cls.names = set(el.get(X_NS + "Name") for el in cls.root.iter() if el.get(X_NS + "Name"))

    def test_names_unique(self):
        all_names = re.findall(r'x:Name="(\w+)"', self.xaml)
        dupes = sorted(set(n for n in all_names if all_names.count(n) > 1))
        self.assertEqual(dupes, [])

    def test_controls_used_in_script_exist(self):
        methods = set(re.findall(r"^\s+def (\w+)\(", self.script, re.M))
        refs = set(re.findall(r"self\.([A-Z]\w+)", self.script))
        refs -= methods
        refs -= {"Closed", "Close", "Show", "Activate", "Activated", "Dispatcher", "Title", "Topmost",
                 "WindowState", "Owner", "Hide", "Visibility"}
        guarded = set(re.findall(r'hasattr\(self, "(\w+)"\)', self.script))
        missing = sorted(n for n in refs - self.names if n not in guarded)
        self.assertEqual(missing, [], "Steuerelemente fehlen in xaml.xaml: {}".format(missing))

    def test_event_handlers_exist(self):
        # self.BtnX.Click += self.OnY  -> OnY muss definiert sein
        methods = set(re.findall(r"^\s+def (\w+)\(", self.script, re.M))
        handlers = set(re.findall(r"\+= self\.(\w+)", self.script))
        self.assertEqual(sorted(handlers - methods), [])

    def test_item_bindings_exist_in_viewmodels(self):
        problems = []
        for el in self.root.iter():
            name = el.get(X_NS + "Name")
            vm_cls = ITEM_VIEWMODELS.get(name)
            if not vm_cls:
                continue
            for sub in el.iter():
                for attr, val in sub.attrib.items():
                    for path in re.findall(r"\{Binding\s+(?:Path=)?([A-Za-z_]\w*)", val):
                        if not hasattr(vm_cls, path):
                            problems.append("{}: {}.{}".format(name, vm_cls.__name__, path))
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
