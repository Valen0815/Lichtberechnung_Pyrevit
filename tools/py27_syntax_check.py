# -*- coding: utf-8 -*-
"""
Prüft alle Python-Dateien des Tools gegen die Grammatik von Python 2.7
(pyRevit mit IronPython 2.7). Ausgenommen: tests/ und core/pypdf2/.

    pip install parso==0.7.1
    python tools/py27_syntax_check.py
"""
import io
import os
import sys

import parso

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DIR = os.path.join(ROOT, "Lichtberechnung.extension")


def main(dirs):
    grammar = parso.load_grammar(version="2.7")
    bad = 0
    for root in dirs:
        for dp, dn, fn in os.walk(root):
            parts = dp.split(os.sep)
            if "pypdf2" in parts or "__pycache__" in parts or "tests" in parts:
                continue
            for f in fn:
                if not f.endswith(".py"):
                    continue
                p = os.path.join(dp, f)
                with io.open(p, encoding="utf-8") as fh:
                    src = fh.read()
                for e in grammar.iter_errors(grammar.parse(src)):
                    bad += 1
                    print("%s:%d:%d %s" % (p, e.start_pos[0], e.start_pos[1], e.message))
    print("Python-2.7-Syntaxfehler: %d" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or [DEFAULT_DIR]))
