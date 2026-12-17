# -*- coding: utf-8 -*-
"""Standanzeige: Kennung aus GitHub-ZIP (export-subst) oder Git-Ordner."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core.version as V


class TestVersion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._c, self._d = V._ARCHIVE_COMMIT, V._ARCHIVE_DATE

    def tearDown(self):
        V._ARCHIVE_COMMIT, V._ARCHIVE_DATE = self._c, self._d
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _git(self, head, ref_file=None, packed=None):
        g = os.path.join(self.tmp, ".git")
        os.makedirs(os.path.join(g, "refs", "heads", "claude"))
        with open(os.path.join(g, "HEAD"), "w") as f:
            f.write(head + "\n")
        if ref_file:
            with open(os.path.join(g, "refs", "heads", "claude", "x"), "w") as f:
                f.write(ref_file + "\n")
        if packed:
            with open(os.path.join(g, "packed-refs"), "w") as f:
                f.write("# pack-refs with: peeled fully-peeled sorted\n" + packed + "\n")
        sub = os.path.join(self.tmp, "a", "b")
        if not os.path.isdir(sub):
            os.makedirs(sub)
        return sub

    def test_archive_placeholders_replaced(self):
        V._ARCHIVE_COMMIT, V._ARCHIVE_DATE = u"1a2b3c4", u"2026-12-17"
        self.assertEqual(V.version_text(self.tmp), u"Stand {} · 17.12.2026 · 1a2b3c4".format(V.TOOL_VERSION))

    def test_git_branch_ref(self):
        sub = self._git("ref: refs/heads/claude/x", ref_file="abcdef1234567890")
        self.assertEqual(V.git_commit(sub), u"abcdef1")
        self.assertEqual(V.version_text(sub), u"Stand {} · abcdef1".format(V.TOOL_VERSION))

    def test_git_packed_ref_and_detached(self):
        sub = self._git("ref: refs/heads/main", packed="0123456789abcdef refs/heads/main")
        self.assertEqual(V.git_commit(sub), u"0123456")
        shutil.rmtree(os.path.join(self.tmp, ".git"))
        sub = self._git("fedcba9876543210")
        self.assertEqual(V.git_commit(sub), u"fedcba9")

    def test_unknown(self):
        self.assertIsNone(V.git_commit(self.tmp))
        self.assertTrue(V.version_text(self.tmp).endswith(u"Kennung unbekannt"))

    def test_matches_repository_head(self):
        here = os.path.dirname(os.path.abspath(__file__))
        try:
            head = subprocess.check_output(["git", "rev-parse", "--short=7", "HEAD"], cwd=here).decode().strip()
        except Exception:
            self.skipTest("kein git")
        self.assertEqual(V.git_commit(here), head)

    def test_placeholders_untouched_in_repository(self):
        # export-subst darf nur im ZIP greifen; im Repository stehen die Platzhalter
        self.assertTrue(self._c.startswith(u"$Format:"))
        self.assertTrue(self._d.startswith(u"$Format:"))


if __name__ == "__main__":
    unittest.main()
