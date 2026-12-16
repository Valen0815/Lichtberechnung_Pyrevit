# -*- coding: utf-8 -*-
"""
core/serialization.py
Serialization and deserialization utilities for calculation points,
results, and cache structures.
Zero dependencies on Autodesk Revit API.
Target environment: CPython 3.12 (pyRevit CEngines / Standard Engine).
"""


def deserialize_calculation_points(raw_list, default_z=0.75):
    """
    Converts raw list/tuple or dict representations of points into CalculationPoint instances.
    Supports compact [x, y, lux, z, inside] lists and legacy dictionary formats.
    """
    from .models import CalculationPoint
    pts = []
    for pd in raw_list:
        if isinstance(pd, (list, tuple)):
            px = float(pd[0])
            py = float(pd[1])
            lux = float(pd[2])
            pz = float(pd[3]) if len(pd) > 3 else default_z
            inside = bool(pd[4]) if len(pd) > 4 else True
            cp = CalculationPoint(px, py, pz, is_inside=inside)
            cp.illuminance = lux
            cp.direct_illuminance = lux
            pts.append(cp)
        elif isinstance(pd, dict):
            cp = CalculationPoint(
                float(pd.get("x", 0.0)),
                float(pd.get("y", 0.0)),
                float(pd.get("z", default_z)),
                is_inside=bool(pd.get("inside", True))
            )
            lux = float(pd.get("lux", 0.0))
            cp.illuminance = lux
            cp.direct_illuminance = lux
            pts.append(cp)
    return pts


def calculation_result_to_dict(result):
    """
    Converts a CalculationResult instance into a JSON-serializable dictionary.
    """
    from .config import (
        DEFAULT_EVALUATION_STANDARD,
        DEFAULT_MAINTENANCE_FACTOR,
        DEFAULT_MF_ASSUMPTIONS
    )
    return {
        "room_id": result.room_id,
        "room_name": result.room_name,
        "room_number": result.room_number,
        "room_area": result.room_area,
        "em": round(result.em, 2),
        "em_direct": round(result.em_direct, 2),
        "em_indirect": round(result.em_indirect, 2),
        "emin": round(result.emin, 2),
        "emax": round(result.emax, 2),
        "u0": round(result.u0, 3),
        "target_u0": round(getattr(result, "target_u0", 0.40), 2),
        "em_met": getattr(result, "em_met", result.target_met),
        "u0_met": getattr(result, "u0_met", False),
        "norm_met": getattr(result, "norm_met", result.target_met),
        "points_count": result.points_count,
        "points_below_target": result.points_below_target,
        "percent_below_target": round(result.percent_below_target, 1),
        "target_met": result.target_met,
        "timestamp": result.timestamp,
        "settings": result.settings.to_dict() if result.settings else {},
        "luminaires_count": len(result.luminaires),
        "view_rotation_deg": result.view_rotation_deg,
        "view_flip_h": result.view_flip_h,
        "view_flip_v": result.view_flip_v,
        "evaluation_standard": getattr(result, "evaluation_standard", DEFAULT_EVALUATION_STANDARD),
        "f_m": getattr(result, "f_m", DEFAULT_MAINTENANCE_FACTOR),
        "f_m_assumptions": getattr(result, "f_m_assumptions", DEFAULT_MF_ASSUMPTIONS),
        "is_initial_value": getattr(result, "is_initial_value", False),
        "normative_profile": getattr(result, "normative_profile", "EN12464-1:2021"),
        "work_posture": getattr(result, "work_posture", "sitting"),
        "ev_results": getattr(result, "ev_results", None),
        "ugr": getattr(result, "ugr", None),
        "room_height": getattr(result, "room_height", None),
        "ceiling_source": getattr(result, "ceiling_source", None),
        "ceiling_label": getattr(result, "ceiling_label", None),
        "profile_comparison": getattr(result, "profile_comparison", None),
        "is_partial_area_lighting": getattr(result, "is_partial_area_lighting", False),
        "unassigned_upward_flux": getattr(result, "unassigned_upward_flux", 0.0),
        "unassigned_flux_details": getattr(result, "unassigned_flux_details", []),
        "evaluation_areas": {k: v.to_dict() if hasattr(v, "to_dict") else v for k, v in getattr(result, "evaluation_areas", {}).items()},
        "grid_info": getattr(result, "grid_info", {})
    }
