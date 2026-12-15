# -*- coding: utf-8 -*-
"""
core/config.py
Centralized configuration, engineering tolerances, and normative defaults for Lichtberechnung.
Target environment: CPython 3.12 (pyRevit CEngines / Standard Engine).
"""

# ==============================================================================
# 1. UNIT CONVERSION CONSTANTS (Revit Imperial -> SI Metric)
# ==============================================================================
FEET_TO_METERS = 0.3048
SQFT_TO_SQMETERS = FEET_TO_METERS * FEET_TO_METERS


# ==============================================================================
# 2. REVIT ADAPTER & SPATIAL GEOMETRY TOLERANCES
# ==============================================================================
# Vertical detection window relative to room boundaries:
# Lower bound: fixtures mounted slightly recessed or floor-embedded
Z_FLOOR_TOLERANCE_LOWER = 0.08   # meters (e.g. 8 cm below nominal floor)

# Upper bound: fixtures recessed into false ceiling / plenum
Z_CEILING_TOLERANCE_UPPER = 0.35  # meters (e.g. 35 cm above clear ceiling)


# ==============================================================================
# 3. PHOTOMETRIC CALCULATION GRID SETTINGS (EN 12464-1:2021 Abschnitt 5.4)
# ==============================================================================
# Standard normative version and authority
DEFAULT_NORMATIVE_PROFILE = "EN12464-1:2021"  # "EN12464-1:2021" (Default) oder "ASR_A3.4"
DEFAULT_EVALUATION_STANDARD = "EN 12464-1:2021"
DEFAULT_NORM_VERSION = "EN 12464-1:2021"

# Standard height of working/evaluation plane above finished floor (m)
DEFAULT_CALC_HEIGHT = 0.75

# Default horizontal grid spacing (m)
DEFAULT_GRID_SPACING = 0.50

# Minimum allowed grid spacing to prevent combinatorial explosion (m)
MIN_GRID_SPACING = 0.20

# Absolute cap on maximum evaluation points per room (prevents Revit UI freeze)
MAX_GRID_POINTS_CAP = 5000

# Standard wall zone offset (m) where evaluation points are excluded (EN 12464-1:2021 5.4)
# Randband w = min(0.15 * kleinste_abmessung, 0.5 m)
DEFAULT_WALL_ZONE_OFFSET = 0.50
DEFAULT_EXCLUDE_BORDER_BAND = True  # "kann ausgeschlossen werden"
DEFAULT_N_ROUNDING = "up"            # Standard: "up" (konservativ, Delta <= p); "nearest" wählbar
DEFAULT_WALL_ZONE_METHOD = "bounding_box"  # "bounding_box" (ANNAHME) oder "leg_width" (Schenkelbreite)

# ASR A3.4 (Mai 2023) Bezugsebenen nach Abschnitt 9.3 Abs. 5 Tabelle 1:
DEFAULT_WORK_POSTURE = "sitting"  # "sitting", "standing", "traffic"
ASR_REFERENCE_PLANES = {
    "sitting": {"eh": 0.75, "ev": 1.20, "label": u"Sitzende Tätigkeit (Eh=0,75 m, Ev=1,20 m)"},
    "standing": {"eh": 0.85, "ev": 1.60, "label": u"Stehende Tätigkeit (Eh=0,85 m, Ev=1,60 m)"},
    "traffic": {"eh": 0.20, "ev": None, "label": u"Verkehrswege (Eh=0,20 m, Ev: nicht festgelegt)"}
}


# ==============================================================================
# 4. NORMATIVE DEFAULTS & COEFFICIENTS OF REFLECTION (EN 12464-1:2021 5.2.2)
# ==============================================================================
# Standard maintenance factor (Wartungsfaktor f_m / MF nach EN 12464-1:2021 6.3 Gl. 3 / ISO/CIE TS 22012)
# Pflichteingabe für Wartungswert-Nachweis. Ohne f_m erfolgt Ausweis als Neuwert (E_i).
DEFAULT_MAINTENANCE_FACTOR = None
DEFAULT_MF_ASSUMPTIONS = (
    u"f_m ist Planungseingabe nach ISO/CIE TS 22012 (Normtext liegt nicht vor). "
    u"Ohne Angabe von f_m erfolgt die Berechnung ausdrücklich als Neuwert (E_i) ohne Alterungsreserve."
)

# Empfohlene Reflexionsgrade nach EN 12464-1:2021 Abschnitt 5.2.2:
# Decke: 0.7 - 0.9, Wände: 0.5 - 0.8, Boden: 0.2 - 0.6, Klarglas: 0.1
# Die Defaults entsprechen der "unteren Grenze der Empfehlung"
DEFAULT_RHO_CEILING = 0.70  # Untere Grenze der Empfehlung (0.7 - 0.9)
DEFAULT_RHO_WALLS = 0.50    # Untere Grenze der Empfehlung (0.5 - 0.8)
DEFAULT_RHO_FLOOR = 0.20    # Untere Grenze der Empfehlung (0.2 - 0.6)
DEFAULT_RHO_CLEAR_GLASS = 0.10  # Klarglas nach 5.2.2 (z.B. für Fensteröffnungen)

RHO_RECOMMENDED_RANGES = {
    "ceiling": (0.70, 0.90),
    "walls": (0.50, 0.80),
    "floor": (0.20, 0.60),
    "glass": (0.10, 0.10)
}

# Standard default maintained illuminance (lx)
DEFAULT_TARGET_ILLUMINANCE = 500.0

# Standard minimum uniformity requirement U0 = Emin / Em (EN 12464-1:2021)
DEFAULT_TARGET_U0 = 0.40

# Datendateien für normative Anforderungen (extern geladen)
import io
import os
import json

def _load_req_json(rel_filename):
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    full_p = os.path.join(base_dir, "data", rel_filename)
    if os.path.exists(full_p):
        try:
            # io.open: IronPython 2.7 kennt kein encoding-Argument bei open()
            with io.open(full_p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

_EN_REQ_DATA = _load_req_json("requirements_en_12464_1_2021.json")
_ASR_REQ_DATA = _load_req_json("requirements_asr_a3_4_2023.json")

NORM_REQUIREMENTS_EN = _EN_REQ_DATA.get("rows", {
    "34.2": {
        "ref": "34.2",
        "name": u"Büro - Schreiben, Tippen, Lesen, Datenverarbeitung",
        "target_em": 500.0,
        "target_u0": 0.60,
        "target_em_wall": 150.0,
        "target_em_ceiling": 100.0,
        "target_em_cylindrical": 150.0,
        "target_u0_wall": 0.10,
        "target_u0_ceiling": 0.10,
        "rug_l": 19.0,
        "ra": 80.0
    },
    "34.1": {
        "ref": "34.1",
        "name": u"Büro - Ablage, Kopieren, Verkehrsflächen",
        "target_em": 300.0,
        "target_u0": 0.40,
        "target_em_wall": 100.0,
        "target_em_ceiling": 50.0,
        "target_em_cylindrical": 100.0,
        "target_u0_wall": 0.10,
        "target_u0_ceiling": 0.10,
        "rug_l": 19.0,
        "ra": 80.0
    }
})

NORM_REQUIREMENTS_ASR = _ASR_REQ_DATA.get("rows", {
    "4.2": {
        "ref": "4.2",
        "category": "4 Büros und büroähnliche Arbeitsbereiche",
        "name": u"Schreiben, Lesen, Datenverarbeitung",
        "target_em": 500.0,
        "min_ra": 80.0,
        "target_ev": 175.0,
        "remarks": u"Ēv ≥ 175 lx",
        "norm_source": "ASR A3.4 Anhang 3"
    },
    "4.1": {
        "ref": "4.1",
        "category": "4 Büros und büroähnliche Arbeitsbereiche",
        "name": u"Ablegen, Kopieren",
        "target_em": 300.0,
        "min_ra": 80.0,
        "target_ev": None,
        "remarks": "",
        "norm_source": "ASR A3.4 Anhang 3"
    }
})

NORM_TABLE_ROWS = NORM_REQUIREMENTS_EN
DEFAULT_NORM_TABLE_ROW = "34.2"
DEFAULT_ASR_TABLE_ROW = "4.2"


# ==============================================================================
# 5. REVIT FAMILY AXIS ORIENTATION (Längsachse / Long Axis Convention)
# ==============================================================================
# In Revit families, long axis can lie on Family Y (e.g. OleveonF: 1257 mm on Y, 102 mm on X)
# or Family X.
# In EULUMDAT (Ityp 2), length is in C90-C270 plane (local Y).
# With C0 = +X and C90 = +Y:
# - If family_long_axis == "Y": Revit axes match EULUMDAT directly (no 90° rotation needed).
# - If family_long_axis == "X": Revit BasisX (length) is rotated 90° to align with local C90 (Y).
DEFAULT_FAMILY_LONG_AXIS = "Y"

# Mapping of known families (lowercased) to their canonical long axis orientation
KNOWN_FAMILY_LONG_AXIS_MAP = {
    "oleveon": "Y",
    "oleveonf": "Y",
    "fidesca": "Y",
}

