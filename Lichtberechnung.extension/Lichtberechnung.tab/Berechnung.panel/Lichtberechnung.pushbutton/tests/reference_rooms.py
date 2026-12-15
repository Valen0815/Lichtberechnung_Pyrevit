# -*- coding: utf-8 -*-
"""
tests/reference_rooms.py
Zentrale Definitionen und Fabrikfunktionen für die normativen Referenzräume:
- Raum A (7.0 x 5.0 m, H = 2.80 m):
    * Bündig (z = 2.80 m, mounting='flush_ceiling')
    * Abgependelt (z = 2.70 m, mounting='suspended', 0.10 m unter Decke)
- Raum B (L-förmig 8.0 x 6.0 m, A = 39.0 m², H = 3.00 m, 6 Leuchten)
"""

import os
from core.models import RoomGeometry, Luminaire, CalculationSettings
from core.ldt_parser import LDTParser

# Basisverzeichnis für Demo-LDT-Dateien
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE_DIR = os.path.dirname(_TESTS_DIR)
DEMO_DIR = os.path.join(_BASE_DIR, "Demo")

LDT_OLEVEONF_PATH = os.path.join(DEMO_DIR, "OLEVEONF_12_B_22-68_16_ML-840_STAGE_1__TOC_7663140.ldt")
LDT_DOWNLIGHT_PATH = os.path.join(DEMO_DIR, "2005.2575.ldt")

# Polygongeometrien
POLY_ROOM_A = [(0.0, 0.0), (7.0, 0.0), (7.0, 5.0), (0.0, 5.0)]
POLY_ROOM_B = [(0.0, 0.0), (8.0, 0.0), (8.0, 3.0), (5.0, 3.0), (5.0, 6.0), (0.0, 6.0)]


def get_room_a(height=2.80):
    """Gibt das Raumgeometrie-Objekt für Raum A zurück."""
    return RoomGeometry(
        room_id="Room_A",
        name="Raum A",
        area=35.0,
        height=height,
        outer_boundary=list(POLY_ROOM_A)
    )


def get_room_a_luminaires_flush(ldt_path=None):
    """
    Gibt die 4 OleveonF Leuchten für Raum A (bündig montiert, z = 2.80 m) zurück.
    """
    path = ldt_path or LDT_OLEVEONF_PATH
    photo = LDTParser.parse_file(path) if os.path.exists(path) else None

    positions = [
        ("L1", 1.75, 1.25),
        ("L2", 5.25, 1.25),
        ("L3", 1.75, 3.75),
        ("L4", 5.25, 3.75),
    ]
    lums = []
    for lid, x, y in positions:
        lum = Luminaire(lid, "OleveonF", "1200", x, y, 2.80,
                        mounting="flush_ceiling", suspension_distance=0.0)
        if photo:
            lum.set_photometry(photo)
        lums.append(lum)
    return lums


def get_room_a_luminaires_suspended(ldt_path=None, z=2.70, suspension_distance=0.10):
    """
    Gibt die 4 OleveonF Leuchten für Raum A (abgependelt, z = 2.70 m, 10 cm Abstand) zurück.
    """
    path = ldt_path or LDT_OLEVEONF_PATH
    photo = LDTParser.parse_file(path) if os.path.exists(path) else None

    positions = [
        ("L1", 1.75, 1.25),
        ("L2", 5.25, 1.25),
        ("L3", 1.75, 3.75),
        ("L4", 5.25, 3.75),
    ]
    lums = []
    for lid, x, y in positions:
        lum = Luminaire(lid, "OleveonF", "1200", x, y, z,
                        mounting="suspended", suspension_distance=suspension_distance)
        if photo:
            lum.set_photometry(photo)
        lums.append(lum)
    return lums


def get_room_b(height=3.00):
    """Gibt das Raumgeometrie-Objekt für den L-förmigen Raum B zurück."""
    return RoomGeometry(
        room_id="Room_B",
        name="Raum B",
        area=39.0,
        height=height,
        outer_boundary=list(POLY_ROOM_B)
    )


def get_room_b_luminaires(ldt_path=None, z=3.00):
    """
    Gibt die 6 Downlights für Raum B (LB1 bis LB6) zurück.
    """
    path = ldt_path or LDT_DOWNLIGHT_PATH
    photo = LDTParser.parse_file(path) if os.path.exists(path) else None

    positions = [
        ("LB1", 2.0, 1.5),
        ("LB2", 4.0, 1.5),
        ("LB3", 6.0, 1.5),
        ("LB4", 2.0, 3.0),
        ("LB5", 2.0, 4.5),
        ("LB6", 4.0, 4.5),
    ]
    lums = []
    for lid, x, y in positions:
        lum = Luminaire(lid, "Downlight", "2005.2575", x, y, z,
                        mounting="flush_ceiling", suspension_distance=0.0)
        if photo:
            lum.set_photometry(photo)
        lums.append(lum)
    return lums


def get_standard_settings(maintenance_factor=0.80, calc_height=0.75,
                          wall_zone_offset=0.50, grid_spacing=0.50,
                          indirect_method="radiosity", n_rounding="nearest",
                          normative_profile="EN12464-1:2021", norm_table_row="34.2"):
    """Erzeugt ein CalculationSettings-Objekt mit Standard-Referenzparametern."""
    return CalculationSettings(
        maintenance_factor=maintenance_factor,
        calc_height=calc_height,
        wall_zone_offset=wall_zone_offset,
        grid_spacing=grid_spacing,
        include_interreflections=True,
        indirect_method=indirect_method,
        n_rounding=n_rounding,
        normative_profile=normative_profile,
        norm_table_row=norm_table_row,
        rho_ceiling=0.70,
        rho_walls=0.50,
        rho_floor=0.20
    )

