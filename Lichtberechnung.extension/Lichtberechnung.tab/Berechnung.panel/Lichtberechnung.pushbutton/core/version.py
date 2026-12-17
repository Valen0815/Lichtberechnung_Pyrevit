# -*- coding: utf-8 -*-
"""
core/version.py
Stand des Tools für Fenster, Log und Fehlermeldungen.

Kennung (Commit) und Datum werden ermittelt aus
  1. den Platzhaltern unten: GitHub ersetzt sie beim ZIP-Download (".gitattributes": export-subst),
  2. sonst dem Git-Ordner der Erweiterung (Installation über git clone bzw. pyRevit-Erweiterungen).
Reine Python-Logik ohne Revit-Abhängigkeit (IronPython 2.7 und CPython 3).
"""

import io
import os

TOOL_VERSION = u"1.1"

# Wird von "git archive" (GitHub-ZIP) ersetzt; im Git-Klon bleiben die Platzhalter stehen
_ARCHIVE_COMMIT = u"$Format:%h$"
_ARCHIVE_DATE = u"$Format:%cs$"


def _read(path):
    try:
        with io.open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return None


def _find_git_dir(start):
    d = os.path.abspath(start)
    for _ in range(12):
        g = os.path.join(d, ".git")
        if os.path.isdir(g):
            return g
        if os.path.isfile(g):
            # Worktree/Submodul: "gitdir: <pfad>"
            txt = _read(g) or u""
            if txt.startswith(u"gitdir:"):
                p = txt[len(u"gitdir:"):].strip()
                return p if os.path.isabs(p) else os.path.normpath(os.path.join(d, p))
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return None


def git_commit(start_dir):
    """Kurze Commit-Kennung aus dem Git-Ordner (ohne git-Programm) oder None."""
    g = _find_git_dir(start_dir)
    if not g:
        return None
    head = _read(os.path.join(g, "HEAD"))
    if not head:
        return None
    if not head.startswith(u"ref:"):
        return head[:7]
    ref = head[4:].strip()
    sha = _read(os.path.join(g, *ref.split(u"/")))
    if not sha:
        packed = _read(os.path.join(g, "packed-refs")) or u""
        for line in packed.splitlines():
            parts = line.strip().split(u" ")
            if len(parts) == 2 and parts[1] == ref:
                sha = parts[0]
                break
    return sha[:7] if sha else None


def version_info(start_dir=None):
    """(version, commit, datum) – commit und datum None, wenn unbekannt."""
    commit = _ARCHIVE_COMMIT if not _ARCHIVE_COMMIT.startswith(u"$") else None
    date = _ARCHIVE_DATE if not _ARCHIVE_DATE.startswith(u"$") else None
    if commit is None:
        commit = git_commit(start_dir or os.path.dirname(os.path.abspath(__file__)))
    return TOOL_VERSION, commit, date


def format_date(date):
    """'2026-12-17' -> '17.12.2026'; anderes unverändert."""
    if date and len(date) == 10 and date[4] == u"-" and date[7] == u"-":
        return u"{}.{}.{}".format(date[8:10], date[5:7], date[0:4])
    return date


def version_text(start_dir=None):
    """Anzeigetext, z. B. 'Stand 1.1 · 17.12.2026 · 1a2b3c4'."""
    version, commit, date = version_info(start_dir)
    parts = [u"Stand " + version]
    if date:
        parts.append(format_date(date))
    parts.append(commit or u"Kennung unbekannt")
    return u" · ".join(parts)
