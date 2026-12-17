# -*- coding: utf-8 -*-
"""
Independent data models for photometric lighting calculations.
Zero dependencies on Autodesk Revit API.
Target environment: CPython 3.12 (pyRevit CEngines / Standard Engine).
"""

import math
import datetime
from .config import (
    DEFAULT_CALC_HEIGHT,
    DEFAULT_GRID_SPACING,
    DEFAULT_MAINTENANCE_FACTOR,
    DEFAULT_RHO_CEILING,
    DEFAULT_RHO_WALLS,
    DEFAULT_RHO_FLOOR,
    DEFAULT_TARGET_ILLUMINANCE,
    DEFAULT_TARGET_U0,
    DEFAULT_NORMATIVE_PROFILE,
    DEFAULT_EVALUATION_STANDARD,
    DEFAULT_N_ROUNDING,
    DEFAULT_EXCLUDE_BORDER_BAND,
    DEFAULT_WALL_ZONE_METHOD,
    DEFAULT_MF_ASSUMPTIONS,
    DEFAULT_NORM_TABLE_ROW,
    DEFAULT_ASR_TABLE_ROW,
    NORM_REQUIREMENTS_EN,
    NORM_REQUIREMENTS_ASR,
    DEFAULT_WORK_POSTURE,
    ASR_REFERENCE_PLANES
)


def point_in_polygon(x, y, polygon):
    """
    Ray-casting algorithm (even-odd rule) to check if a 2D point (x, y)
    lies inside a closed polygon defined by a sequence of (x, y) vertices.
    Works for convex, concave, and self-intersecting polygons.
    """
    n = len(polygon)
    if n < 3:
        return False

    inside = False
    p1x, p1y = polygon[0]
    for i in range(1, n + 1):
        p2x, p2y = polygon[i % n]
        if y > min(p1y, p2y):
            if y <= max(p1y, p2y):
                if x <= max(p1x, p2x):
                    if p1y != p2y:
                        xinters = (y - p1y) * (p2x - p1x) / float(p2y - p1y) + p1x
                    else:
                        xinters = p1x
                    if p1x == p2x or x <= xinters:
                        inside = not inside
        p1x, p1y = p2x, p2y
    return inside


class RoomGeometry(object):
    """
    Represents the physical 2D/3D geometry of an MEP space.
    All dimensions are in SI units (meters, square meters).
    """

    def __init__(self, room_id, name=u"Unbenannter Raum", number=u"", area=0.0, height=3.0,
                 outer_boundary=None, inner_boundaries=None,
                 level_elevation=0.0, level_name=u"", level_id=None):
        """
        :param room_id: Unique identifier (e.g. Revit ElementId or UUID)
        :param name: Room name (e.g. 'Büro 1.01')
        :param number: Room number (e.g. 'R1.01')
        :param area: Usable floor area in m²
        :param height: Clear ceiling / room height in meters
        :param outer_boundary: List of (x, y) vertices representing the outer boundary loop in meters
        :param inner_boundaries: List of boundary loops for interior openings / columns / courtyards
        :param level_elevation: Floor elevation in meters in world coordinates
        :param level_name: Name of the associated Revit Level
        :param level_id: Revit ElementId (int) of the Level
        """
        self.id = str(room_id)
        self.name = name or u"Unbenannter Raum"
        self.number = number or u""
        self.area = float(area) if area is not None else 0.0
        self.height = float(height) if height is not None else 2.80
        self.outer_boundary = [(float(p[0]), float(p[1])) for p in outer_boundary] if outer_boundary else []
        self.inner_boundaries = [
            [(float(p[0]), float(p[1])) for p in loop]
            for loop in (inner_boundaries or [])
        ]
        self.level_elevation = float(level_elevation) if level_elevation is not None else 0.0
        self.level_name = level_name or u""
        self.level_id = level_id
        # Deckenhöhe aus Revit (relativ zum Fußboden): Raumparameter, Decke oder Rohdecke im Modell
        # (core/ceiling.py). None = nicht ermittelt; dann gelten Leuchten bzw. height.
        self.ceiling_height = None
        self.ceiling_source = None
        self.ceiling_label = None
        self._bbox = None

    @property
    def bounding_box(self):
        """
        Returns (min_x, min_y, max_x, max_y) in meters.
        """
        if self._bbox is None:
            if not self.outer_boundary:
                self._bbox = (0.0, 0.0, 0.0, 0.0)
            else:
                xs = [p[0] for p in self.outer_boundary]
                ys = [p[1] for p in self.outer_boundary]
                self._bbox = (min(xs), min(ys), max(xs), max(ys))
        return self._bbox

    @property
    def perimeter(self):
        """Calculates total outer perimeter in meters."""
        if not self.outer_boundary or len(self.outer_boundary) < 2:
            return 4.0 * math.sqrt(max(1.0, self.area))
        perim = 0.0
        n = len(self.outer_boundary)
        for i in range(n):
            x1, y1 = self.outer_boundary[i]
            x2, y2 = self.outer_boundary[(i + 1) % n]
            perim += math.hypot(x2 - x1, y2 - y1)
        return perim

    def contains_point(self, x, y):
        """
        Tests whether point (x, y) is inside the room geometry:
        must be inside outer boundary and NOT inside any inner boundary hole.
        """
        bbox = self.bounding_box
        if x < bbox[0] or x > bbox[2] or y < bbox[1] or y > bbox[3]:
            return False

        if not point_in_polygon(x, y, self.outer_boundary):
            return False

        for hole in self.inner_boundaries:
            if point_in_polygon(x, y, hole):
                return False

        return True

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "number": self.number,
            "area": self.area,
            "height": self.height,
            "outer_boundary": self.outer_boundary,
            "inner_boundaries": self.inner_boundaries,
            "bounding_box": list(self.bounding_box),
            "ceiling_height": self.ceiling_height,
            "ceiling_source": self.ceiling_source,
            "ceiling_label": self.ceiling_label
        }


# [VERALTET - Re-Export für externe Abwärtskompatibilität; bitte stattdessen direkt core.photometry nutzen]
from .photometry import PhotometricData


# Lichtpunkt aus der Leuchtengeometrie (Umgrenzungsrahmen der Revit-Familie)
LIGHT_POINT_MAX_GEOMETRY_HEIGHT = 2.5   # m; höhere Rahmen (z. B. Lichtkegel-Körper) werden nicht verwendet
LIGHT_POINT_MAX_ABOVE_INSERTION = 0.5   # m
LIGHT_POINT_MAX_BELOW_INSERTION = 2.5   # m

# Lichtpunkt von Anbauleuchten aus der Leuchtenhöhe der LDT (wie DIALux: Montagehöhe - Leuchtenhöhe).
USE_LDT_LIGHT_POINT = True
LDT_LIGHT_POINT_RECESSED_TOLERANCE = 0.02  # m; Unterkante am Einfügepunkt -> Einbauleuchte
LDT_LIGHT_POINT_PENDANT_MARGIN = 0.25   # m; Körper deutlich tiefer als die LDT-Leuchte -> abgehängt
LDT_LIGHT_POINT_MAX_HEIGHT = 0.5        # m; plausible Leuchtenhöhe aus der LDT


LONG_AXIS_MIN_RATIO = 1.3
LONG_AXIS_MIN_EXTENT = 0.05


def long_axis_from_extents(extent_x, extent_y, min_ratio=LONG_AXIS_MIN_RATIO):
    """
    Längsachse einer Leuchtenfamilie aus der Ausdehnung ihrer Geometrie in Familienkoordinaten (m).
    'X' oder 'Y', wenn eine Richtung deutlich länger ist (Verhältnis >= min_ratio), sonst None
    (quadratische/runde Leuchten oder keine verwertbare Geometrie).
    """
    try:
        ex = abs(float(extent_x))
        ey = abs(float(extent_y))
    except (TypeError, ValueError):
        return None
    if max(ex, ey) < LONG_AXIS_MIN_EXTENT:
        return None
    if ex >= min_ratio * ey:
        return "X"
    if ey >= min_ratio * ex:
        return "Y"
    return None


def compute_light_point_z(insertion_z, bbox_min_z, bbox_max_z, emit_downwards=True):
    """
    Lichtpunkthöhe (Mitte der leuchtenden Fläche): bei nach unten strahlenden Leuchten die Unterkante
    der Leuchtengeometrie, bei nach oben strahlenden die Oberkante. Unplausible Rahmen (fehlend, zu hoch,
    weit weg vom Einfügepunkt) -> Einfügepunkt. Gibt (z, quelle) zurück, quelle = "geometry" | "insertion".
    """
    if bbox_min_z is None or bbox_max_z is None:
        return insertion_z, "insertion"
    height = bbox_max_z - bbox_min_z
    if height <= 1e-6 or height > LIGHT_POINT_MAX_GEOMETRY_HEIGHT:
        return insertion_z, "insertion"
    cand = bbox_min_z if emit_downwards else bbox_max_z
    if cand > insertion_z + LIGHT_POINT_MAX_ABOVE_INSERTION or cand < insertion_z - LIGHT_POINT_MAX_BELOW_INSERTION:
        return insertion_z, "insertion"
    return cand, "geometry"


def effective_light_point_z(lum):
    """
    Lichtpunkthöhe, mit der gerechnet wird. Revit-Familien sind oft nur ungefähr modelliert (Platzhalter),
    die LDT beschreibt die gemessene Leuchte. Daher bestimmt die Familie nur Lage und Montageart, die
    Bauhöhe kommt aus der LDT:
    - Einbauleuchte (Unterkante am Einfügepunkt): Lichtpunkt aus der Geometrie (lum.z).
    - Pendelleuchte mit Pendellänge p aus Revit (lum.pendant_length), Einfügepunkt an der Decke
      (Unterkante mindestens p unter dem Einfügepunkt): Einfügepunkt - p - Leuchtenhöhe laut LDT.
    - Anbauleuchte (Unterkante höchstens LDT-Höhe + 25 cm unter dem Einfügepunkt; auch Familien, deren
      Einfügepunkt mit der Pendellänge mitwandert): Einfügepunkt - Leuchtenhöhe laut LDT.
    - sonst (abgehängt ohne Pendellänge), nach oben strahlende Leuchten und Leuchten ohne LDT-Höhe:
      Lichtpunkt aus der Geometrie.
    """
    z = float(lum.z)
    if not USE_LDT_LIGHT_POINT or not getattr(lum, "emit_downwards", True):
        return z
    ins = getattr(lum, "insertion_z", None)
    top = getattr(lum, "body_top_z", None)
    pd = getattr(lum, "photometric_data", None)
    # body_top_z ist nur gesetzt, wenn die Geometrie plausibel gelesen wurde
    if ins is None or top is None or pd is None or getattr(pd, "is_synthetic", False):
        return z
    h = float(getattr(pd, "luminaire_height", 0.0) or 0.0) / 1000.0
    if h <= 0.005 or h > LDT_LIGHT_POINT_MAX_HEIGHT:
        return z
    below = ins - z
    if below < LDT_LIGHT_POINT_RECESSED_TOLERANCE:
        return z
    p = getattr(lum, "pendant_length", None)
    if p is not None and p > 0.0 and below >= p + LDT_LIGHT_POINT_RECESSED_TOLERANCE:
        cand = ins - p - h
        if abs(cand - z) <= LDT_LIGHT_POINT_PENDANT_MARGIN:
            return cand
    if below <= h + LDT_LIGHT_POINT_PENDANT_MARGIN:
        return ins - h
    return z


class Luminaire(object):
    """
    Represents an installed lighting fixture with position, orientation,
    flux, and assigned photometric data.
    """

    def __init__(self, luminaire_id=None, family_name=u"", type_name=u"",
                 x=0.0, y=0.0, z=2.80, rotation=0.0, tilt=0.0,
                 luminous_flux=None, photometric_file=u"",
                 photometric_data=None, type_id=None, emit_downwards=True,
                 is_disabled=False, id=None, rotation_matrix=None,
                 luminous_length=None, luminous_width=None,
                 family_long_axis="Y",
                 mounting="flush_ceiling",
                 suspension_distance=None):
        actual_id = luminaire_id if luminaire_id is not None else id
        self.id = str(actual_id) if actual_id is not None else u""
        self.family_name = family_name
        self.type_name = type_name
        self.x = float(x)
        self.y = float(y)
        self.z = float(z)
        self.rotation = float(rotation) % 360.0
        self.tilt = float(tilt)
        self.luminous_flux = float(luminous_flux) if luminous_flux is not None else None
        self.photometric_file = photometric_file
        self.photometric_data = photometric_data
        self.type_id = str(type_id) if type_id is not None else u""
        self.emit_downwards = bool(emit_downwards)
        self.is_disabled = bool(is_disabled)
        self.rotation_matrix = rotation_matrix
        self.luminous_length = float(luminous_length) if luminous_length is not None else None
        self.luminous_width = float(luminous_width) if luminous_width is not None else None
        self.family_long_axis = str(family_long_axis or "Y").upper()
        self.mounting = str(mounting or "flush_ceiling").lower()
        self.suspension_distance = float(suspension_distance) if suspension_distance is not None else 0.0
        # Einfügepunkt der Revit-Familie (nur Anzeige); z ist der Lichtpunkt
        self.insertion_z = None
        # Oberkante der Leuchtengeometrie (für den Lichtpunkt aus der LDT-Leuchtenhöhe)
        self.body_top_z = None
        # Pendellänge aus Revit (m), z. B. "Abstand zw. Leuchte u. Decke"; None = unbekannt
        self.pendant_length = None


    @property
    def has_photometric_data(self):
        return self.photometric_data is not None

    def set_photometric_data(self, data):
        self.photometric_data = data

    def set_photometry(self, data):
        self.photometric_data = data

    def get_rotation_matrix(self):
        """
        CLASSIFICATION: FACHLICH-STANDARD (3D-Rotationsmatrix)
        Returns the 3x3 orientation matrix R = [u_x, u_y, u_z] where columns are local basis vectors in world coordinates.
        Convention:
        - When R = Identity:
          - Local u_x (C0) points towards World +X
          - Local u_y (C90) points towards World +Y
          - Local u_z points towards World +Z (Nadir/beam center is -u_z, pointing straight down towards World -Z).
        - If rotation_matrix is explicitly set (e.g. from Revit BasisX, BasisY, BasisZ), returns that matrix.
        - Otherwise, constructs R = Rz(yaw) * Ry(tilt).
        """
        if self.rotation_matrix is not None:
            return self.rotation_matrix

        psi = math.radians(self.rotation)
        beta = math.radians(self.tilt)

        cos_p = math.cos(psi)
        sin_p = math.sin(psi)
        cos_b = math.cos(beta)
        sin_b = math.sin(beta)

        # R = Rz(psi) * Ry(beta)
        r00 = cos_p * cos_b
        r01 = -sin_p
        r02 = cos_p * sin_b

        r10 = sin_p * cos_b
        r11 = cos_p
        r12 = sin_p * sin_b

        r20 = -sin_b
        r21 = 0.0
        r22 = cos_b

        return (
            (r00, r01, r02),
            (r10, r11, r12),
            (r20, r21, r22)
        )

    def check_point_source_validity(self, point, factor=5.0):
        """
        CLASSIFICATION: NÄHERUNG (Faustregel Punktquellen-Grenzabstand)
        Plausibility check for point-source approximation:
        Verifies if distance r >= factor * d_max, where d_max is the maximum luminous dimension.
        Returns (is_valid: bool, ratio: float). Does not alter calculations.
        """
        if isinstance(point, (int, float)):
            r = float(point)
        else:
            dx = point.x - self.x
            dy = point.y - self.y
            dz = point.z - self.z
            r = math.sqrt(dx * dx + dy * dy + dz * dz)
        d_max = 0.0
        if self.luminous_length is not None or self.luminous_width is not None:
            d_max = max(self.luminous_length or 0.0, self.luminous_width or 0.0) / 1000.0
        elif self.photometric_data:
            l_m = getattr(self.photometric_data, "luminous_length", 0.0) / 1000.0
            w_m = getattr(self.photometric_data, "luminous_width", 0.0) / 1000.0
            d_max = max(l_m, w_m)
        if d_max <= 1e-3:
            return True, float("inf")
        ratio = r / d_max
        return (ratio >= factor), ratio

    def to_dict(self):
        return {
            "id": self.id,
            "family_name": self.family_name,
            "type_name": self.type_name,
            "x": self.x,
            "y": self.y,
            "z": self.z,
            "rotation": self.rotation,
            "tilt": self.tilt,
            "luminous_flux": self.luminous_flux,
            "photometric_file": self.photometric_file,
            "has_photometrics": self.has_photometric_data,
            "is_disabled": self.is_disabled,
            "mounting": self.mounting,
            "suspension_distance": self.suspension_distance
        }


class CalculationPoint(object):
    """
    A single evaluation point on the calculation plane.
    Supports general 3D surface normal and cell area weighting.
    """

    def __init__(self, x, y, z=0.75, is_inside=True, calc_height=0.75,
                 normal=(0.0, 0.0, 1.0), cell_area=0.0):
        self.x = float(x)
        self.y = float(y)
        self.z = float(z)
        self.is_inside = bool(is_inside)
        self.calc_height = float(calc_height)
        self.normal = tuple(float(n) for n in normal) if normal else (0.0, 0.0, 1.0)
        self.cell_area = float(cell_area)
        self.illuminance = 0.0  # Total Lux (lx)
        self.direct_illuminance = 0.0
        self.indirect_illuminance = 0.0
        self.contributions = []  # List of tuples: (luminaire_id, lux_value)

    @property
    def e_direct(self):
        return self.direct_illuminance

    def add_contribution(self, luminaire_id, lux):
        lux_val = max(0.0, float(lux))
        self.direct_illuminance += lux_val
        self.illuminance += lux_val
        self.contributions.append((str(luminaire_id), lux_val))

    def set_indirect_illuminance(self, lux):
        self.indirect_illuminance = max(0.0, float(lux))
        self.illuminance = self.direct_illuminance + self.indirect_illuminance

    def to_dict(self):
        return {
            "x": round(self.x, 3),
            "y": round(self.y, 3),
            "z": round(self.z, 3),
            "illuminance": round(self.illuminance, 2),
            "direct_illuminance": round(self.direct_illuminance, 2),
            "indirect_illuminance": round(self.indirect_illuminance, 2),
            "is_inside": self.is_inside,
            "cell_area": round(self.cell_area, 4)
        }


def get_surrounding_target_em(task_em):
    """
    CLASSIFICATION: NORMATIV (EN 12464-1:2021 Tabelle 3)
    Ermittelt die geforderte mittlere Beleuchtungsstärke für den unmittelbaren
    Umgebungsbereich in Abhängigkeit der Anforderung des Aufgaben-/Tätigkeitsbereichs:
      Em(Task) >= 750 lx -> 500 lx
      Em(Task) >= 500 lx -> 300 lx
      Em(Task) >= 300 lx -> 200 lx
      Em(Task) >= 200 lx -> 150 lx
      Em(Task) <  200 lx -> Em(Task)
    """
    t = float(task_em)
    if t >= 750.0:
        return 500.0
    elif t >= 500.0:
        return 300.0
    elif t >= 300.0:
        return 200.0
    elif t >= 200.0:
        return 150.0
    else:
        return t


class EvaluationAreaResult(object):
    """
    CLASSIFICATION: NORMATIV (EN 12464-1:2021 Abschnitte 5.3.3 bis 5.3.6)
    Kapselt die Berechnungsergebnisse für einen normativen Bewertungsbereich:
    - Aufgaben-/Tätigkeitsbereich (5.3.3)
    - Unmittelbarer Umgebungsbereich (5.3.4, Tabelle 3)
    - Hintergrundbereich (5.3.5, 1/3 des Umgebungswertes)
    - Decke (5.3.6)
    - Wände (5.3.6)
    """

    def __init__(self, key, name, norm_ref, height=None,
                 em=0.0, emin=0.0, emax=0.0, u0=0.0,
                 target_em=0.0, target_u0=0.0, points_count=0,
                 is_proposal=False, omitted=False, omitted_reason=u"",
                 geometry_desc=u""):
        self.key = str(key)
        self.name = u"{}".format(name)
        self.norm_ref = str(norm_ref)
        self.height = float(height) if height is not None else None
        self.em = float(em)
        self.emin = float(emin)
        self.emax = float(emax)
        self.u0 = float(u0)
        self.target_em = float(target_em)
        self.target_u0 = float(target_u0)
        self.points_count = int(points_count)
        self.is_proposal = bool(is_proposal)
        self.omitted = bool(omitted)
        self.omitted_reason = u"{}".format(omitted_reason) if omitted_reason else u""
        self.geometry_desc = u"{}".format(geometry_desc) if geometry_desc else u""
        if self.omitted:
            self.em_met = True
            self.u0_met = True
            self.is_compliant = True
        else:
            self.em_met = (self.em >= self.target_em) if self.target_em > 0.0 else True
            self.u0_met = (self.u0 >= self.target_u0) if self.target_u0 > 0.0 else True
            self.is_compliant = self.em_met and self.u0_met

    def to_dict(self):
        return {
            "key": self.key,
            "name": self.name,
            "norm_ref": self.norm_ref,
            "height": self.height,
            "em": round(self.em, 2),
            "emin": round(self.emin, 2),
            "emax": round(self.emax, 2),
            "u0": round(self.u0, 3),
            "target_em": round(self.target_em, 1),
            "target_u0": round(self.target_u0, 2),
            "points_count": self.points_count,
            "em_met": self.em_met,
            "u0_met": self.u0_met,
            "is_compliant": self.is_compliant,
            "is_proposal": self.is_proposal,
            "omitted": self.omitted,
            "omitted_reason": self.omitted_reason,
            "geometry_desc": self.geometry_desc
        }


# [VERALTET - Re-Export für externe Abwärtskompatibilität; bitte stattdessen direkt core.grid nutzen]
from .grid import GridProfile


class CalculationSettings(object):
    """
    Configuration parameters for photometric calculation.
    """

    def __init__(self, calc_height=None, grid_spacing=DEFAULT_GRID_SPACING,
                 maintenance_factor=DEFAULT_MAINTENANCE_FACTOR,
                 rho_ceiling=DEFAULT_RHO_CEILING, rho_walls=DEFAULT_RHO_WALLS, rho_floor=DEFAULT_RHO_FLOOR,
                 target_illuminance=None,
                 target_source="Room Type Preset",
                 room_type="Büro",
                 wall_zone_offset=None,
                 include_interreflections=True,
                 target_u0=None,
                 grid_profile=None,
                 indirect_method="radiosity",
                 target_patch_size=0.80,
                 flux_reference="lamp",
                 radiosity_solver="auto",
                 normalize_form_factors=True,
                 evaluation_standard=DEFAULT_EVALUATION_STANDARD,
                 normative_profile=DEFAULT_NORMATIVE_PROFILE,
                 work_posture=DEFAULT_WORK_POSTURE,
                 n_rounding=DEFAULT_N_ROUNDING,
                 exclude_border_band=DEFAULT_EXCLUDE_BORDER_BAND,
                 wall_zone_method=DEFAULT_WALL_ZONE_METHOD,
                 mf_assumptions=DEFAULT_MF_ASSUMPTIONS,
                 norm_table_row=None,
                 task_area_geometry=None,
                 surrounding_area_geometry=None,
                 background_area_geometry=None,
                 target_em_wall=None,
                 target_em_ceiling=None,
                 target_em_cylindrical=None,
                 compare_profiles=False,
                 is_partial_area_lighting=False,
                 target_ev=None,
                 requirements_verified=True,
                 ceiling_height=None):
        self.normative_profile = str(normative_profile or DEFAULT_NORMATIVE_PROFILE)
        self.work_posture = str(work_posture or DEFAULT_WORK_POSTURE).lower()
        plane_info = ASR_REFERENCE_PLANES.get(self.work_posture, ASR_REFERENCE_PLANES["sitting"])
        default_h = plane_info["eh"] if self.normative_profile == "ASR_A3.4" else DEFAULT_CALC_HEIGHT
        self.calc_height = float(calc_height if calc_height is not None else default_h)
        self.eval_height_v = float(plane_info["ev"]) if plane_info.get("ev") is not None else None
        self.grid_spacing = float(grid_spacing)
        self.maintenance_factor = float(maintenance_factor) if maintenance_factor is not None else None
        self.is_initial_value = (self.maintenance_factor is None)
        self.rho_ceiling = float(rho_ceiling)
        self.rho_walls = float(rho_walls)
        self.rho_floor = float(rho_floor)
        self.target_source = str(target_source)
        self.room_type = str(room_type)
        self.wall_zone_offset = float(wall_zone_offset) if wall_zone_offset is not None else None
        self.include_interreflections = bool(include_interreflections)

        if self.normative_profile == "ASR_A3.4":
            self.norm_table_row = str(norm_table_row or DEFAULT_ASR_TABLE_ROW)
            table_row = NORM_REQUIREMENTS_ASR.get(self.norm_table_row, NORM_REQUIREMENTS_ASR.get(DEFAULT_ASR_TABLE_ROW, {}))
            self.target_ev = float(target_ev if target_ev is not None else (table_row.get("target_ev") or 0.0))
        else:
            self.norm_table_row = str(norm_table_row or DEFAULT_NORM_TABLE_ROW)
            table_row = NORM_REQUIREMENTS_EN.get(self.norm_table_row, NORM_REQUIREMENTS_EN.get(DEFAULT_NORM_TABLE_ROW, {}))
            self.target_ev = float(target_ev if target_ev is not None else 0.0)

        # Ein ausdrücklich angegebener Sollwert hat Vorrang vor dem Tabellenwert
        if target_illuminance is not None:
            self.target_illuminance = float(target_illuminance)
        else:
            self.target_illuminance = float(table_row.get("target_em") or DEFAULT_TARGET_ILLUMINANCE)

        if target_u0 is not None:
            self.target_u0 = float(target_u0)
        else:
            self.target_u0 = float(table_row.get("target_u0", DEFAULT_TARGET_U0))

        self.task_area_geometry = task_area_geometry
        self.surrounding_area_geometry = surrounding_area_geometry
        self.background_area_geometry = background_area_geometry
        self.target_em_wall = float(target_em_wall if target_em_wall is not None else table_row.get("target_em_wall", 150.0))
        self.target_em_ceiling = float(target_em_ceiling if target_em_ceiling is not None else table_row.get("target_em_ceiling", 100.0))
        self.target_em_cylindrical = float(target_em_cylindrical if target_em_cylindrical is not None else table_row.get("target_em_cylindrical", 150.0))
        self.evaluation_standard = str(evaluation_standard)
        self.n_rounding = str(n_rounding).lower()
        self.exclude_border_band = bool(exclude_border_band)
        self.wall_zone_method = str(wall_zone_method)
        self.mf_assumptions = str(mf_assumptions)
        self.compare_profiles = bool(compare_profiles)
        self.is_partial_area_lighting = bool(is_partial_area_lighting)
        # False: Anforderungswerte des Raumtyps sind Vorschlagswerte (nicht gegen Normtext geprüft)
        self.requirements_verified = bool(requirements_verified)
        # Eigene Deckenhöhe des Raums in m (None = automatisch, siehe core/ceiling.py)
        self.ceiling_height = float(ceiling_height) if ceiling_height not in (None, "") else None

        self.grid_profile = grid_profile or GridProfile(
            norm_version=self.normative_profile,
            wall_zone_offset=self.wall_zone_offset,
            custom_spacing=self.grid_spacing if self.grid_spacing != DEFAULT_GRID_SPACING else None,
            n_rounding=self.n_rounding,
            exclude_border_band=self.exclude_border_band,
            wall_zone_method=self.wall_zone_method
        )
        self.indirect_method = str(indirect_method)  # 'radiosity' or 'legacy_split_flux'
        self.target_patch_size = float(target_patch_size)
        self.flux_reference = str(flux_reference)  # 'lamp' or 'luminaire'
        self.radiosity_solver = str(radiosity_solver)
        self.normalize_form_factors = bool(normalize_form_factors)

    def to_dict(self):
        return {
            "calc_height": self.calc_height,
            "grid_spacing": self.grid_spacing,
            "maintenance_factor": self.maintenance_factor,
            "is_initial_value": self.is_initial_value,
            "rho_ceiling": self.rho_ceiling,
            "rho_walls": self.rho_walls,
            "rho_floor": self.rho_floor,
            "target_illuminance": self.target_illuminance,
            "target_source": self.target_source,
            "room_type": self.room_type,
            "wall_zone_offset": self.wall_zone_offset,
            "include_interreflections": self.include_interreflections,
            "target_u0": self.target_u0,
            "indirect_method": self.indirect_method,
            "target_patch_size": self.target_patch_size,
            "flux_reference": self.flux_reference,
            "radiosity_solver": self.radiosity_solver,
            "normalize_form_factors": self.normalize_form_factors,
            "evaluation_standard": self.evaluation_standard,
            "normative_profile": self.normative_profile,
            "work_posture": self.work_posture,
            "eval_height_v": self.eval_height_v,
            "n_rounding": self.n_rounding,
            "exclude_border_band": self.exclude_border_band,
            "wall_zone_method": self.wall_zone_method,
            "mf_assumptions": self.mf_assumptions,
            "norm_table_row": self.norm_table_row,
            "target_em_wall": self.target_em_wall,
            "target_em_ceiling": self.target_em_ceiling,
            "target_em_cylindrical": self.target_em_cylindrical,
            "target_ev": self.target_ev,
            "compare_profiles": self.compare_profiles,
            "is_partial_area_lighting": self.is_partial_area_lighting,
            "task_area_geometry": self.task_area_geometry,
            "surrounding_area_geometry": self.surrounding_area_geometry,
            "background_area_geometry": self.background_area_geometry,
            "requirements_verified": self.requirements_verified,
            "ceiling_height": self.ceiling_height,
            "grid_custom_spacing": getattr(self.grid_profile, "custom_spacing", None) if self.grid_profile else None
        }

    @classmethod
    def from_dict(cls, data):
        """
        Reconstructs a CalculationSettings instance from a dictionary.
        Safely handles missing keys, legacy formats, and type conversions.
        """
        if not data or not isinstance(data, dict):
            return cls()

        obj = cls(
            calc_height=data.get("calc_height"),
            grid_spacing=data.get("grid_spacing", DEFAULT_GRID_SPACING),
            maintenance_factor=data.get("maintenance_factor", DEFAULT_MAINTENANCE_FACTOR),
            rho_ceiling=data.get("rho_ceiling", DEFAULT_RHO_CEILING),
            rho_walls=data.get("rho_walls", DEFAULT_RHO_WALLS),
            rho_floor=data.get("rho_floor", DEFAULT_RHO_FLOOR),
            target_illuminance=data.get("target_illuminance"),
            target_source=data.get("target_source", "Room Type Preset"),
            room_type=data.get("room_type", "Büro"),
            wall_zone_offset=data.get("wall_zone_offset"),
            include_interreflections=data.get("include_interreflections", True),
            target_u0=data.get("target_u0"),
            indirect_method=data.get("indirect_method", "radiosity"),
            target_patch_size=data.get("target_patch_size", 0.80),
            flux_reference=data.get("flux_reference", "lamp"),
            radiosity_solver=data.get("radiosity_solver", "auto"),
            normalize_form_factors=data.get("normalize_form_factors", True),
            evaluation_standard=data.get("evaluation_standard", DEFAULT_EVALUATION_STANDARD),
            normative_profile=data.get("normative_profile", DEFAULT_NORMATIVE_PROFILE),
            work_posture=data.get("work_posture", DEFAULT_WORK_POSTURE),
            n_rounding=data.get("n_rounding", DEFAULT_N_ROUNDING),
            exclude_border_band=data.get("exclude_border_band", DEFAULT_EXCLUDE_BORDER_BAND),
            wall_zone_method=data.get("wall_zone_method", DEFAULT_WALL_ZONE_METHOD),
            mf_assumptions=data.get("mf_assumptions", DEFAULT_MF_ASSUMPTIONS),
            norm_table_row=data.get("norm_table_row"),
            task_area_geometry=data.get("task_area_geometry"),
            surrounding_area_geometry=data.get("surrounding_area_geometry"),
            background_area_geometry=data.get("background_area_geometry"),
            target_em_wall=data.get("target_em_wall"),
            target_em_ceiling=data.get("target_em_ceiling"),
            target_em_cylindrical=data.get("target_em_cylindrical"),
            compare_profiles=data.get("compare_profiles", False),
            is_partial_area_lighting=data.get("is_partial_area_lighting", False),
            target_ev=data.get("target_ev"),
            requirements_verified=data.get("requirements_verified", True),
            ceiling_height=data.get("ceiling_height")
        )

        # Rasterweite: fest (Zahl) oder automatisch nach EN 12464-1 (None)
        if "grid_custom_spacing" in data and obj.grid_profile is not None:
            cs = data.get("grid_custom_spacing")
            obj.grid_profile.custom_spacing = float(cs) if cs is not None else None

        # Explicitly restore exact numerical targets and flags if present in data
        if "target_illuminance" in data and data["target_illuminance"] is not None:
            obj.target_illuminance = float(data["target_illuminance"])
        if "target_u0" in data and data["target_u0"] is not None:
            obj.target_u0 = float(data["target_u0"])
        if "eval_height_v" in data and data["eval_height_v"] is not None:
            obj.eval_height_v = float(data["eval_height_v"])
        if "is_initial_value" in data and data["is_initial_value"] is not None:
            obj.is_initial_value = bool(data["is_initial_value"])

        return obj

    def clone(self, **overrides):
        """
        Creates a copy of the settings with optional parameter overrides.
        """
        d = self.to_dict()
        d.update(overrides)
        return CalculationSettings.from_dict(d)



class CalculationResult(object):
    """
    Encapsulates all results, statistical metrics, points, and settings of a calculation.
    """

    def __init__(self, room_geometry, settings=None, luminaires=None, points=None, raw_points=None, compute_stats=True):
        if isinstance(room_geometry, str):
            self.room_id = room_geometry
            self.room_name = room_geometry
            self.room_number = ""
            self.room_area = 0.0
            self.geometry = None
            self.room_geometry = None
        else:
            self.geometry = room_geometry
            self.room_geometry = room_geometry
            self.room_id = room_geometry.id if room_geometry else ""
            self.room_name = room_geometry.name if room_geometry else ""
            self.room_number = room_geometry.number if room_geometry else ""
            self.room_area = room_geometry.area if room_geometry else 0.0
        self.level_elevation = getattr(room_geometry, "level_elevation", 0.0) if room_geometry else 0.0
        self.bounding_box = getattr(room_geometry, "bounding_box", None) if room_geometry else None
        self.room_height = getattr(room_geometry, "height", 2.80) if room_geometry else 2.80
        self.settings = settings
        self.luminaires = luminaires or []
        self._points = points
        self._raw_points = raw_points

        self.em = 0.0
        self.em_direct = 0.0
        self.em_indirect = 0.0
        self.emin = 0.0
        self.emax = 0.0
        self.u0 = 0.0
        self.points_count = 0
        self.points_below_target = 0
        self.percent_below_target = 0.0
        self.target_met = False
        self.timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.view_rotation_deg = 0
        self.view_flip_h = False
        self.view_flip_v = False
        self.has_synthetic_fallback = False
        self.synthetic_luminaire_types = []
        self.verification_valid = True
        self.warnings = []
        self.model_fingerprint = None
        self.is_outdated = False
        self.target_u0 = getattr(settings, "target_u0", 0.40) if settings else 0.40
        self.em_met = False
        self.u0_met = False
        self.norm_met = False
        self.patch_count = 0
        self.radiosity_patches = []
        self.indirect_method = getattr(settings, "indirect_method", "radiosity") if settings else "radiosity"
        self.flux_reference = getattr(settings, "flux_reference", "lamp") if settings else "lamp"
        self.evaluation_standard = getattr(settings, "evaluation_standard", DEFAULT_EVALUATION_STANDARD) if settings else DEFAULT_EVALUATION_STANDARD
        self.f_m = getattr(settings, "maintenance_factor", DEFAULT_MAINTENANCE_FACTOR) if settings else DEFAULT_MAINTENANCE_FACTOR
        self.f_m_assumptions = getattr(settings, "mf_assumptions", DEFAULT_MF_ASSUMPTIONS) if settings else DEFAULT_MF_ASSUMPTIONS
        self.norm_table_row = getattr(settings, "norm_table_row", DEFAULT_NORM_TABLE_ROW) if settings else DEFAULT_NORM_TABLE_ROW
        self.target_em_wall = getattr(settings, "target_em_wall", 150.0) if settings else 150.0
        self.target_em_ceiling = getattr(settings, "target_em_ceiling", 100.0) if settings else 100.0
        self.target_em_cylindrical = getattr(settings, "target_em_cylindrical", 150.0) if settings else 150.0
        self.is_initial_value = getattr(settings, "is_initial_value", False) if settings else False
        self.normative_profile = getattr(settings, "normative_profile", "EN12464-1:2021") if settings else "EN12464-1:2021"
        self.work_posture = getattr(settings, "work_posture", "sitting") if settings else "sitting"
        self.ev_results = None
        self.ugr = None
        self.profile_comparison = None
        self.is_partial_area_lighting = getattr(settings, "is_partial_area_lighting", False) if settings else False
        self.evaluation_areas = {}
        self.grid_info = {}
        self.unassigned_upward_flux = 0.0
        self.unassigned_flux_details = []
        self.reflectance_warnings = []
        self.spacing_warnings = []

        if compute_stats:
            self.compute_statistics()

    @property
    def points(self):
        """Returns the calculation points, deserializing them lazily if needed."""
        if self._points is None:
            if self._raw_points:
                h = getattr(self.settings, "calc_height", 0.75) if self.settings else 0.75
                self._points = self._deserialize_points(self._raw_points, default_z=h)
            else:
                self._points = []
        return self._points

    @points.setter
    def points(self, value):
        self._points = value
        self._raw_points = None

    @staticmethod
    def _deserialize_points(raw_list, default_z=0.75):
        """Converts raw list/dict points into CalculationPoint instances."""
        from .serialization import deserialize_calculation_points
        return deserialize_calculation_points(raw_list, default_z=default_z)

    def compute_statistics(self):
        """Computes statistical metrics (Em, Emin, Emax, U0, compliance)."""
        valid_points = [p for p in self.points if p.is_inside]
        self.points_count = len(valid_points)

        if not valid_points:
            self.em = 0.0
            self.em_direct = 0.0
            self.em_indirect = 0.0
            self.emin = 0.0
            self.emax = 0.0
            self.u0 = 0.0
            self.points_below_target = 0
            self.percent_below_target = 0.0
            self.target_met = False
            return

        values = [p.illuminance for p in valid_points]
        areas = [getattr(p, "cell_area", 0.0) for p in valid_points]
        total_area = sum(areas)

        if total_area > 1e-6:
            # Flächengewichteter Mittelwert (FACHLICH-STANDARD)
            self.em = sum(v * a for v, a in zip(values, areas)) / total_area
        else:
            # Ungewichtetes arithmetisches Mittel
            total_lux = sum(values)
            self.em = total_lux / float(self.points_count)

        self.emin = min(values)
        self.emax = max(values)
        self.u0 = (self.emin / self.em) if self.em > 1e-6 else 0.0

        dir_values = [getattr(p, "direct_illuminance", p.illuminance) for p in valid_points]
        ind_values = [getattr(p, "indirect_illuminance", 0.0) for p in valid_points]

        if total_area > 1e-6:
            self.em_direct = sum(v * a for v, a in zip(dir_values, areas)) / total_area
            self.em_indirect = sum(v * a for v, a in zip(ind_values, areas)) / total_area
        else:
            self.em_direct = sum(dir_values) / float(self.points_count)
            self.em_indirect = sum(ind_values) / float(self.points_count)

        target = self.settings.target_illuminance if self.settings else 500.0
        target_u0 = getattr(self.settings, "target_u0", 0.40) if self.settings else 0.40
        self.target_u0 = target_u0
        below = [v for v in values if v < target]
        self.points_below_target = len(below)
        self.percent_below_target = (float(self.points_below_target) / self.points_count) * 100.0
        self.em_met = (self.em >= target)
        self.u0_met = (self.u0 >= target_u0)
        self.target_met = (self.em >= target)
        self.norm_met = self.em_met and self.u0_met

        return {
            "e_mean": self.em,
            "e_min": self.emin,
            "e_max": self.emax,
            "u0": self.u0,
            "e_mean_direct": self.em_direct,
            "e_mean_indirect": self.em_indirect,
            "points_count": self.points_count,
            "norm_met": self.norm_met
        }

    def to_dict(self):
        from .serialization import calculation_result_to_dict
        return calculation_result_to_dict(self)

    def get_relative_luminaire_coords(self, luminaire):
        """Returns relative (x, y, z) coordinates for a luminaire inside the room."""
        floor_z = getattr(self, "level_elevation", 0.0)
        r_bbox = getattr(self, "bounding_box", None)
        min_x = r_bbox[0] if r_bbox else 0.0
        min_y = r_bbox[1] if r_bbox else 0.0
        rel_x = luminaire.x - min_x
        rel_y = luminaire.y - min_y
        rel_z = max(0.0, luminaire.z - floor_z)
        return rel_x, rel_y, rel_z

    @property
    def em_ceiling(self):
        """Returns calculated Em for ceiling secondary evaluation area."""
        if getattr(self, "_cached_em_ceiling", None) is not None:
            return float(self._cached_em_ceiling)
        if hasattr(self, "evaluation_areas") and "ceiling" in self.evaluation_areas:
            val = getattr(self.evaluation_areas["ceiling"], "em", 0.0)
            return float(val) if val is not None else 0.0
        return 0.0

    @em_ceiling.setter
    def em_ceiling(self, value):
        f_val = float(value) if value is not None else 0.0
        self._cached_em_ceiling = f_val
        if hasattr(self, "evaluation_areas") and "ceiling" in self.evaluation_areas:
            self.evaluation_areas["ceiling"].em = f_val

    @property
    def em_walls(self):
        """Returns calculated Em for walls secondary evaluation area."""
        if getattr(self, "_cached_em_walls", None) is not None:
            return float(self._cached_em_walls)
        if hasattr(self, "evaluation_areas") and "walls" in self.evaluation_areas:
            val = getattr(self.evaluation_areas["walls"], "em", 0.0)
            return float(val) if val is not None else 0.0
        return 0.0

    @em_walls.setter
    def em_walls(self, value):
        f_val = float(value) if value is not None else 0.0
        self._cached_em_walls = f_val
        if hasattr(self, "evaluation_areas") and "walls" in self.evaluation_areas:
            self.evaluation_areas["walls"].em = f_val

    @property
    def em_cylindrical(self):
        """Returns calculated Em for cylindrical illuminance area (EN 12464-1 5.6.2)."""
        if getattr(self, "_cached_em_cylindrical", None) is not None:
            return float(self._cached_em_cylindrical)
        if hasattr(self, "evaluation_areas") and "cylindrical" in self.evaluation_areas:
            val = getattr(self.evaluation_areas["cylindrical"], "em", 0.0)
            return float(val) if val is not None else 0.0
        return 0.0

    @em_cylindrical.setter
    def em_cylindrical(self, value):
        f_val = float(value) if value is not None else 0.0
        self._cached_em_cylindrical = f_val
        if hasattr(self, "evaluation_areas") and "cylindrical" in self.evaluation_areas:
            self.evaluation_areas["cylindrical"].em = f_val



