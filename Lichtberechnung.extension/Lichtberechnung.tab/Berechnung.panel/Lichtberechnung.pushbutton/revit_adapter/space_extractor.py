# -*- coding: utf-8 -*-
"""
Revit MEP Space extractor:
Reads actual boundary loops, openings/columns, area, height,
and extracts target illuminance parameters.
Converts all Revit coordinates (feet) to SI units (meters).
"""

import math
import re
from core.models import RoomGeometry
from core.geometry import polygon_area
from revit_adapter.common import get_element_id_int
from revit_adapter.ceiling_finder import CeilingFinder

FEET_TO_METERS = 0.3048
SQFT_TO_SQMETERS = 0.09290304

TARGET_ILLUMINANCE_PARAMS = [
    u"Soll-Beleuchtungsstärke",
    u"Sollbeleuchtungsstärke",
    u"Beleuchtungsstärke (Soll)",
    u"Zielbeleuchtungsstärke",
    u"Beleuchtungsstärke",
    u"Soll-Lux",
    u"E_soll",
    u"Target Illuminance",
    u"Design Illuminance",
    u"Illuminance"
]

# Revit stores illuminance internally in lm/ft² (footcandle): 1 fc = 10.7639 lx
LUX_PER_INTERNAL_UNIT = 1.0 / SQFT_TO_SQMETERS


def _parse_number(text):
    """Extracts the first number from a text like '500 lx' or '1.250,5'. Returns float or None."""
    if not text:
        return None
    m = re.search(r"[-+]?\d[\d.,]*", text)
    if not m:
        return None
    s = m.group(0)
    if "," in s and "." in s:
        # German thousands separator: 1.250,5 -> 1250.5
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _is_illuminance_parameter(param):
    """True if the parameter definition has the Revit data type 'Illuminance'."""
    try:
        from Autodesk.Revit.DB import SpecTypeId
    except ImportError:
        return False
    try:
        data_type = param.Definition.GetDataType()
        return data_type == SpecTypeId.Illuminance
    except Exception:
        return False


def _internal_to_lux(value):
    """Converts a Revit internal illuminance value (lm/ft²) to lux."""
    try:
        from Autodesk.Revit.DB import UnitUtils, UnitTypeId
        return float(UnitUtils.ConvertFromInternalUnits(value, UnitTypeId.Lux))
    except Exception:
        return float(value) * LUX_PER_INTERNAL_UNIT


def get_level_elevation_ft(level):
    """
    Level height in Revit internal coordinates (feet, relative to the internal origin).

    Level.Elevation refers to the elevation base of the level type (project base point
    or survey point / NN heights), whereas luminaire and boundary coordinates are
    internal coordinates. Level.ProjectElevation is always relative to the internal
    origin and therefore matches them.
    """
    try:
        return float(level.ProjectElevation)
    except Exception:
        return float(level.Elevation)


def read_illuminance_lux(param):
    """
    Reads an illuminance value in lux from a Revit parameter.
    - Text parameter: number is parsed ('500', '500 lx')
    - Integer parameter: value is taken as lux
    - Number parameter: value is taken as lux
    - Parameter of type 'Illuminance': internal unit lm/ft² is converted to lux
    Returns float > 0 or None.
    """
    if param is None or not getattr(param, "HasValue", False):
        return None

    storage = None
    try:
        storage = str(param.StorageType)
    except Exception:
        storage = None

    val = None
    if storage == "String":
        val = _parse_number(param.AsString())
    elif storage == "Integer":
        try:
            val = float(param.AsInteger())
        except Exception:
            val = None
    else:
        try:
            raw = param.AsDouble()
            val = float(raw) if raw is not None else None
        except Exception:
            val = None
        if val is not None and _is_illuminance_parameter(param):
            val = _internal_to_lux(val)
        if val is None or val <= 0.0:
            try:
                val = _parse_number(param.AsString())
            except Exception:
                val = None

    if val is None or val <= 0.0:
        return None
    return val


class SpaceExtractor(object):
    """
    Extracts MEP spaces and converts them into pure RoomGeometry domain objects.
    """

    @classmethod
    def get_all_spaces(cls, doc):
        """
        Returns all placed MEP Spaces (and fallback Rooms) in the document.
        """
        try:
            from Autodesk.Revit.DB import (
                FilteredElementCollector, BuiltInCategory
            )
        except ImportError:
            return []

        spaces = []
        # 1. Primary: MEP Spaces (OST_MEPSpaces)
        collector_spaces = FilteredElementCollector(doc) \
            .OfCategory(BuiltInCategory.OST_MEPSpaces) \
            .WhereElementIsNotElementType() \
            .ToElements()

        for s in collector_spaces:
            if hasattr(s, "Area") and s.Area > 1e-4:
                spaces.append(s)

        # 2. Secondary fallback: Architectural Rooms (OST_Rooms) if no MEP spaces exist
        if not spaces:
            collector_rooms = FilteredElementCollector(doc) \
                .OfCategory(BuiltInCategory.OST_Rooms) \
                .WhereElementIsNotElementType() \
                .ToElements()
            for r in collector_rooms:
                if hasattr(r, "Area") and r.Area > 1e-4:
                    spaces.append(r)

        # 3. Tertiary fallback: Rooms from Linked Architectural Models (RevitLinkInstance)
        if not spaces:
            try:
                from Autodesk.Revit.DB import RevitLinkInstance
                link_instances = FilteredElementCollector(doc) \
                    .OfClass(RevitLinkInstance) \
                    .ToElements()
                for link in link_instances:
                    link_doc = link.GetLinkDocument()
                    if not link_doc:
                        continue
                    tf = link.GetTotalTransform()
                    link_rooms = FilteredElementCollector(link_doc) \
                        .OfCategory(BuiltInCategory.OST_Rooms) \
                        .WhereElementIsNotElementType() \
                        .ToElements()
                    for r in link_rooms:
                        if hasattr(r, "Area") and r.Area > 1e-4:
                            setattr(r, "_link_transform", tf)
                            spaces.append(r)
            except Exception:
                pass

        return spaces

    @classmethod
    def extract_target_illuminance(cls, space, room_type_presets=None):
        """
        Determines target illuminance following the priority:
        1. Existing Revit room parameter (Lux)
        2. Room Type preset
        3. Standard fallback (500 lx)

        Returns (target_lux, source_str)
        """
        # 1. Look for explicit Revit parameter
        for param_name in TARGET_ILLUMINANCE_PARAMS:
            param = space.LookupParameter(param_name)
            try:
                val = read_illuminance_lux(param)
            except Exception:
                val = None
            if val is not None:
                return val, u"Revit Room Parameter ('{}')".format(param_name)

        # 2. Match with room type preset by name
        room_name = space.LookupParameter(u"Name")
        room_name_str = room_name.AsString() if (room_name and room_name.AsString()) else u""

        if room_type_presets and room_name_str:
            name_lower = room_name_str.lower()
            for preset in room_type_presets:
                p_name = preset.get("name", u"").lower()
                if p_name in name_lower or (u"flur" in name_lower and u"flur" in p_name):
                    return float(preset.get("target_lux", 500.0)), u"Room Type Preset ('{}')".format(preset.get("name"))

        # 3. Standard fallback
        return 500.0, u"Standard-Vorgabe (Büro 500 lx)"

    @classmethod
    def extract_geometry(cls, space):
        """
        Extracts actual boundary loops (outer boundary and inner holes)
        and converts coordinates from feet to meters.

        :param space: Revit Space or Room element
        :return: RoomGeometry domain instance
        """
        try:
            from Autodesk.Revit.DB import SpatialElementBoundaryOptions
            opt = SpatialElementBoundaryOptions()
            boundary_loops = space.GetBoundarySegments(opt)
        except Exception:
            boundary_loops = None

        link_tf = getattr(space, "_link_transform", None)
        loops = []
        if boundary_loops:
            for seg_list in boundary_loops:
                loop_points = []
                for seg in seg_list:
                    curve = seg.GetCurve()
                    # Tessellate curve into points
                    pts = curve.Tessellate()
                    for pt in pts:
                        p_eval = link_tf.OfPoint(pt) if link_tf else pt
                        # Convert feet to meters
                        xm = p_eval.X * FEET_TO_METERS
                        ym = p_eval.Y * FEET_TO_METERS
                        # Avoid duplicates for consecutive points
                        if not loop_points or math.hypot(xm - loop_points[-1][0], ym - loop_points[-1][1]) > 1e-4:
                            loop_points.append((xm, ym))

                if len(loop_points) >= 3:
                    # Ensure first and last are not duplicated
                    if math.hypot(loop_points[0][0] - loop_points[-1][0], loop_points[0][1] - loop_points[-1][1]) < 1e-4:
                        loop_points.pop()
                    if len(loop_points) >= 3:
                        loops.append(loop_points)

        outer_boundary = []
        inner_boundaries = []

        if loops:
            # Sort loops by polygon area descending: largest loop is the outer boundary
            sorted_loops = sorted(loops, key=lambda l: polygon_area(l), reverse=True)
            outer_boundary = sorted_loops[0]
            inner_boundaries = sorted_loops[1:]
        else:
            # Fallback to BoundingBox if GetBoundarySegments returned empty
            bbox = space.get_BoundingBox(None)
            if bbox:
                min_pt = link_tf.OfPoint(bbox.Min) if link_tf else bbox.Min
                max_pt = link_tf.OfPoint(bbox.Max) if link_tf else bbox.Max
                x0 = min(min_pt.X, max_pt.X) * FEET_TO_METERS
                y0 = min(min_pt.Y, max_pt.Y) * FEET_TO_METERS
                x1 = max(min_pt.X, max_pt.X) * FEET_TO_METERS
                y1 = max(min_pt.Y, max_pt.Y) * FEET_TO_METERS
                outer_boundary = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]

        # Area
        area_m2 = 0.0
        if hasattr(space, "Area") and space.Area > 0.0:
            area_m2 = space.Area * SQFT_TO_SQMETERS
        if area_m2 <= 0.0 and outer_boundary:
            area_m2 = polygon_area(outer_boundary) - sum(polygon_area(h) for h in inner_boundaries)

        # Height and 3D BoundingBox
        bbox = None
        try:
            bbox = space.get_BoundingBox(None)
        except Exception:
            pass

        height_m = 2.80
        if hasattr(space, "UnboundedHeight") and space.UnboundedHeight > 0.0:
            height_m = space.UnboundedHeight * FEET_TO_METERS
        elif hasattr(space, "LimitOffset") and space.LimitOffset > 0.0:
            height_m = space.LimitOffset * FEET_TO_METERS
        elif bbox and bbox.Max.Z > bbox.Min.Z:
            height_m = (bbox.Max.Z - bbox.Min.Z) * FEET_TO_METERS

        # Level Elevation & Floor Elevation
        level_elevation_m = 0.0
        level_name = u""
        level_id_int = None
        try:
            level = getattr(space, "Level", None)
            if not level and hasattr(space, "LevelId") and space.LevelId:
                doc = getattr(space, "Document", None)
                if doc:
                    level = doc.GetElement(space.LevelId)
            if level:
                level_name = getattr(level, "Name", u"")
                if hasattr(level, "ProjectElevation") or hasattr(level, "Elevation"):
                    z_trans = link_tf.Origin.Z if link_tf else 0.0
                    level_elevation_m = (get_level_elevation_ft(level) + z_trans) * FEET_TO_METERS
                if hasattr(level, "Id") and level.Id:
                    level_id_int = get_element_id_int(level.Id)
        except Exception:
            pass

        if not level_id_int and hasattr(space, "LevelId") and space.LevelId:
            try:
                level_id_int = get_element_id_int(space.LevelId)
            except Exception:
                pass

        base_offset_m = 0.0
        try:
            bo = getattr(space, "BaseOffset", None)
            if bo:
                base_offset_m = bo * FEET_TO_METERS
        except Exception:
            pass

        nominal_floor = level_elevation_m + base_offset_m
        if level:
            floor_elevation = nominal_floor
            if bbox and (bbox.Max.Z * FEET_TO_METERS) > floor_elevation:
                height_m = max(1.0, (bbox.Max.Z * FEET_TO_METERS) - floor_elevation)
        elif bbox:
            floor_elevation = bbox.Min.Z * FEET_TO_METERS
            height_m = max(1.0, (bbox.Max.Z - bbox.Min.Z) * FEET_TO_METERS)
        else:
            floor_elevation = nominal_floor

        name_param = space.LookupParameter(u"Name")
        room_name = name_param.AsString() if (name_param and name_param.AsString()) else u"Raum"

        num_param = space.LookupParameter(u"Nummer") or space.LookupParameter(u"Number")
        room_number = num_param.AsString() if (num_param and num_param.AsString()) else str(get_element_id_int(space))

        geom = RoomGeometry(
            room_id=get_element_id_int(space),
            name=room_name,
            number=room_number,
            area=area_m2,
            height=height_m,
            outer_boundary=outer_boundary,
            inner_boundaries=inner_boundaries,
            level_elevation=floor_elevation,
            level_name=level_name,
            level_id=level_id_int
        )
        # Deckenhöhe aus Raumparameter oder Decke/Rohdecke im Modell bzw. in Verknüpfungen
        return CeilingFinder.apply(space, geom)
