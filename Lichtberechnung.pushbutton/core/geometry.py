# -*- coding: utf-8 -*-
"""
Geometry utility module for 2D polygon and line segment mathematics.
Re-exports normative grid generation routines from core.grid for backward compatibility.
Target environment: CPython 3.12 (pyRevit CEngines / Standard Engine).
"""

import math


def polygon_area(vertices):
    """
    Computes the 2D area of a closed polygon using the Shoelace formula.
    Returns positive area in square meters.
    """
    n = len(vertices)
    if n < 3:
        return 0.0

    area = 0.0
    for i in range(n):
        j = (i + 1) % n
        area += vertices[i][0] * vertices[j][1]
        area -= vertices[j][0] * vertices[i][1]
    return abs(area) * 0.5


def distance_point_to_segment(px, py, ax, ay, bx, by):
    """
    Computes Euclidean distance from point (px, py) to line segment (ax, ay)-(bx, by).
    """
    dx = bx - ax
    dy = by - ay
    l2 = dx * dx + dy * dy
    if l2 < 1e-12:
        return math.hypot(px - ax, py - ay)

    # Project point onto segment, clamped to [0, 1]
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
    proj_x = ax + t * dx
    proj_y = ay + t * dy
    return math.hypot(px - proj_x, py - proj_y)


def min_distance_to_polygon_boundary(px, py, polygon):
    """
    Returns minimum distance from point (px, py) to the polygon boundary edges.
    """
    n = len(polygon)
    if n < 2:
        return 0.0

    min_dist = float("inf")
    for i in range(n):
        ax, ay = polygon[i]
        bx, by = polygon[(i + 1) % n]
        d = distance_point_to_segment(px, py, ax, ay, bx, by)
        if d < min_dist:
            min_dist = d
    return min_dist


def is_point_within_distance_to_segments(px, py, segments, threshold_dist):
    """
    Returns True immediately if point (px, py) is within threshold_dist to any segment.
    Uses squared distance comparison and early exit for high performance in CPython 3.12.
    """
    thresh_sq = threshold_dist * threshold_dist
    for ax, ay, bx, by, dx, dy, l2 in segments:
        # Quick bounding box reject for segment
        min_seg_x = ax if ax < bx else bx
        max_seg_x = bx if ax < bx else ax
        if px < min_seg_x - threshold_dist or px > max_seg_x + threshold_dist:
            continue
        min_seg_y = ay if ay < by else by
        max_seg_y = by if ay < by else ay
        if py < min_seg_y - threshold_dist or py > max_seg_y + threshold_dist:
            continue

        if l2 < 1e-12:
            d_sq = (px - ax) * (px - ax) + (py - ay) * (py - ay)
        else:
            t = ((px - ax) * dx + (py - ay) * dy) / l2
            if t <= 0.0:
                d_sq = (px - ax) * (px - ax) + (py - ay) * (py - ay)
            elif t >= 1.0:
                d_sq = (px - bx) * (px - bx) + (py - by) * (py - by)
            else:
                proj_x = ax + t * dx
                proj_y = ay + t * dy
                d_sq = (px - proj_x) * (px - proj_x) + (py - proj_y) * (py - proj_y)

        if d_sq < thresh_sq:
            return True
    return False


# [VERALTET - Re-Exports aus core.grid für externe Abwärtskompatibilität; bitte stattdessen direkt core.grid nutzen]
from .grid import (
    GridProfile,
    compute_room_min_dimension,
    generate_calculation_grid,
    generate_surrounding_area_points,
    parse_area_geometry,
    generate_area_points_from_geom,
    generate_background_area_points,
    generate_ceiling_points,
    generate_wall_points,
)

__all__ = [
    'polygon_area',
    'distance_point_to_segment',
    'min_distance_to_polygon_boundary',
    'is_point_within_distance_to_segments',
    'GridProfile',
    'compute_room_min_dimension',
    'generate_calculation_grid',
    'generate_surrounding_area_points',
    'parse_area_geometry',
    'generate_area_points_from_geom',
    'generate_background_area_points',
    'generate_ceiling_points',
    'generate_wall_points',
]
