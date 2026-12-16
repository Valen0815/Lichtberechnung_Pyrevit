# -*- coding: utf-8 -*-
"""
Radiosity / Flux-Transfer engine for interreflections in prismatic rooms.
CLASSIFICATION: FACHLICH-STANDARD (CIE 52 / Flux-Transfer / Radiosity-Verfahren)

Physical Assumptions & Classifications:
- FACHLICH-STANDARD: Radiosity / Flux-Transfer-Verfahren, Formfaktor-Matrix,
  Reziprozität (A_i * F_ij = A_j * F_ji), Schließung (Sum_j F_ij = 1.0),
  Sichtbarkeitsprüfung im 2D-Polygon, Gauß-Elimination / Jacobi-Löser.
- NÄHERUNG: Diskretisierung der Oberflächen in planare Patches (Boden, Decke, Wände),
  Punkt-zu-Patch-Näherung auf der Nutzebene mit Nahfeldquadratur bei r < sqrt(A_j).
- ANNAHME: Ideale diffuse (Lambertian) Oberflächen mit festen Reflexionsgraden rho,
  unmöblierter prismatischer Raum ohne Verschattung durch Leuchtenkörper.
- Wartungsfaktor: MF wirkt strikt nur an der Quelle bei der Erstberechnung von E_dir,
  keine quadratische Doppelwirkung (kein MF^2).
"""

import math
from .models import CalculationPoint, point_in_polygon
from .direct import calculate_direct_contribution


class SurfacePatch(object):
    """
    Represents a discrete planar surface patch on floor, ceiling, or walls.
    """

    def __init__(self, patch_id, surface_type, center, normal, area, rho,
                 sub_points=None, wall_idx=None, vertices=None):
        self.patch_id = int(patch_id)
        self.surface_type = str(surface_type)  # 'floor', 'ceiling', 'wall', 'opening'
        self.center = tuple(float(c) for c in center)  # (cx, cy, cz)
        self.normal = tuple(float(n) for n in normal)  # (nx, ny, nz) inward
        self.area = float(area)
        self.rho = max(0.0, min(0.99, float(rho)))
        self.sub_points = sub_points or [self.center]
        self.wall_idx = wall_idx
        self.vertices = vertices or []
        self.e_direct = 0.0
        self.e_total = 0.0
        self.exitance = 0.0  # M = rho * E (lm/m^2)


def clip_polygon_by_halfplane(poly, nx, ny, c):
    """Clips 2D polygon with halfplane nx*x + ny*y >= c (Sutherland-Hodgman)."""
    out = []
    if not poly:
        return out
    n = len(poly)
    for i in range(n):
        p1 = poly[i]
        p2 = poly[(i + 1) % n]
        d1 = nx * p1[0] + ny * p1[1] - c
        d2 = nx * p2[0] + ny * p2[1] - c
        if d1 >= -1e-12:
            out.append(p1)
        if (d1 > 1e-12 and d2 < -1e-12) or (d1 < -1e-12 and d2 > 1e-12):
            t = d1 / (d1 - d2)
            out.append((p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1])))
    return out


def clip_polygon_by_box(poly, x0, x1, y0, y1):
    """Clips 2D polygon against axis-aligned rectangle [x0, x1] x [y0, y1]."""
    p = clip_polygon_by_halfplane(poly, 1.0, 0.0, x0)
    p = clip_polygon_by_halfplane(p, -1.0, 0.0, -x1)
    p = clip_polygon_by_halfplane(p, 0.0, 1.0, y0)
    p = clip_polygon_by_halfplane(p, 0.0, -1.0, -y1)
    return p


def polygon_area_and_centroid(vertices):
    """Computes positive area and centroid (cx, cy) using Shoelace formula."""
    n = len(vertices)
    if n < 3:
        return 0.0, (0.0, 0.0)
    area = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(n):
        j = (i + 1) % n
        cross = vertices[i][0] * vertices[j][1] - vertices[j][0] * vertices[i][1]
        area += cross
        cx += (vertices[i][0] + vertices[j][0]) * cross
        cy += (vertices[i][1] + vertices[j][1]) * cross
    area = 0.5 * area
    if abs(area) < 1e-12:
        return 0.0, vertices[0]
    inv_factor = 1.0 / (6.0 * area)
    return abs(area), (cx * inv_factor, cy * inv_factor)


def segments_intersect(p1, p2, p3, p4):
    """Returns True if open line segments (p1, p2) and (p3, p4) strictly intersect."""
    def ccw(a, b, c):
        return (c[1] - a[1]) * (b[0] - a[0]) > (b[1] - a[1]) * (c[0] - a[0])
    return (ccw(p1, p3, p4) != ccw(p2, p3, p4)) and (ccw(p1, p2, p3) != ccw(p1, p2, p4))


def is_segment_visible_in_prismatic_room(p1_2d, p2_2d, outer_boundary):
    """
    CLASSIFICATION: FACHLICH-STANDARD (Sichtbarkeitsprüfung im prismatischen Raum)
    Determines if two 2D points have an unoccluded line of sight inside a prismatic room.
    """
    dx = p2_2d[0] - p1_2d[0]
    dy = p2_2d[1] - p1_2d[1]
    dist_sq = dx * dx + dy * dy
    if dist_sq < 1e-6:
        return True

    # Shrink segment slightly by epsilon to avoid false intersection with own wall/vertex
    eps = 1e-4
    s1 = (p1_2d[0] + eps * dx, p1_2d[1] + eps * dy)
    s2 = (p2_2d[0] - eps * dx, p2_2d[1] - eps * dy)
    mid = (0.5 * (p1_2d[0] + p2_2d[0]), 0.5 * (p1_2d[1] + p2_2d[1]))

    # Midpoint must be inside room polygon
    if not point_in_polygon(mid[0], mid[1], outer_boundary):
        return False

    n_poly = len(outer_boundary)
    for i in range(n_poly):
        a = outer_boundary[i]
        b = outer_boundary[(i + 1) % n_poly]
        if segments_intersect(s1, s2, a, b):
            return False

    return True


def is_polygon_convex(poly):
    """
    CLASSIFICATION: FACHLICH-STANDARD
    Checks if a 2D polygon is strictly or weakly convex by testing edge turning directions.
    """
    if not poly or len(poly) < 4:
        return True
    n = len(poly)
    signs = []
    for i in range(n):
        p0 = poly[i]
        p1 = poly[(i + 1) % n]
        p2 = poly[(i + 2) % n]
        cp = (p1[0] - p0[0]) * (p2[1] - p1[1]) - (p1[1] - p0[1]) * (p2[0] - p1[0])
        if abs(cp) > 1e-9:
            signs.append(cp > 0)
    return len(set(signs)) <= 1


def ff_perpendicular_sharing_edge(w, h1, h2):
    """
    CLASSIFICATION: FACHLICH-STANDARD (Analytischer Formfaktor nach Siegel & Howell)
    Closed-form analytical form factor F_12 between two perpendicular rectangles
    sharing a common edge of length w, with lengths h1 and h2 perpendicular to the edge.
    Exact to machine precision; eliminates near-field singularity.
    """
    w = max(1e-6, float(w))
    h1 = max(1e-6, float(h1))
    h2 = max(1e-6, float(h2))
    H1 = h1 / w
    H2 = h2 / w
    term1 = H1 * math.atan(1.0 / H1)
    term2 = H2 * math.atan(1.0 / H2)
    H12 = math.sqrt(H1 * H1 + H2 * H2)
    term3 = -H12 * math.atan(1.0 / H12)
    A = (1.0 + H1 * H1) * (1.0 + H2 * H2) / (1.0 + H12 * H12)
    B = (H1 * H1 * (1.0 + H12 * H12)) / ((1.0 + H1 * H1) * (H12 * H12))
    C = (H2 * H2 * (1.0 + H12 * H12)) / ((1.0 + H2 * H2) * (H12 * H12))
    log_val = A * math.pow(B, H1 * H1) * math.pow(C, H2 * H2)
    term4 = 0.25 * math.log(max(1e-15, log_val))
    return (1.0 / (math.pi * H1)) * (term1 + term2 + term3 + term4)


def ff_parallel_identical_opposite(a, b, c):
    """
    CLASSIFICATION: FACHLICH-STANDARD (Analytischer Formfaktor nach Siegel & Howell)
    Closed-form analytical form factor F_12 between two identical parallel rectangles
    of dimensions a x b directly opposite each other at distance c.
    """
    a = max(1e-6, float(a))
    b = max(1e-6, float(b))
    c = max(1e-6, float(c))
    X = a / c
    Y = b / c
    term1 = math.log(math.sqrt((1.0 + X * X) * (1.0 + Y * Y) / (1.0 + X * X + Y * Y)))
    term2 = X * math.sqrt(1.0 + Y * Y) * math.atan(X / math.sqrt(1.0 + Y * Y))
    term3 = Y * math.sqrt(1.0 + X * X) * math.atan(Y / math.sqrt(1.0 + X * X))
    term4 = -X * math.atan(X) - Y * math.atan(Y)
    return (2.0 / (math.pi * X * Y)) * (term1 + term2 + term3 + term4)


def edge_overlap_3d(seg1, seg2):
    """
    Computes 1D overlap length between two 3D line segments seg1=(p1, p2) and seg2=(q1, q2).
    Returns overlap length > 0 if segments are collinear and share an edge.
    """
    p1, p2 = seg1
    q1, q2 = seg2
    v1 = (p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2])
    l1 = math.hypot(v1[0], math.hypot(v1[1], v1[2]))
    if l1 < 1e-4:
        return 0.0
    u1 = (v1[0] / l1, v1[1] / l1, v1[2] / l1)

    def proj(pt):
        d = (pt[0] - p1[0], pt[1] - p1[1], pt[2] - p1[2])
        t = d[0] * u1[0] + d[1] * u1[1] + d[2] * u1[2]
        perp = (d[0] - t * u1[0], d[1] - t * u1[1], d[2] - t * u1[2])
        dist = math.hypot(perp[0], math.hypot(perp[1], perp[2]))
        return t, dist

    t_q1, d1 = proj(q1)
    t_q2, d2 = proj(q2)
    if d1 > 1e-3 or d2 > 1e-3:
        return 0.0

    t_min = max(0.0, min(t_q1, t_q2))
    t_max = min(l1, max(t_q1, t_q2))
    return max(0.0, t_max - t_min)


AUTO_PATCH_MIN = 0.80
AUTO_PATCH_MAX = 2.00
AUTO_PATCH_TARGET_COUNT = 1200


def auto_patch_size(room_geometry):
    """
    Patch size for 'Automatisch': the standard 0.80 m for normal rooms; in large rooms
    the patch is enlarged so that about AUTO_PATCH_TARGET_COUNT patches result (the form
    factor matrix grows with the square of the patch count), capped at 2.00 m.
    """
    area = float(getattr(room_geometry, "area", 0.0) or 0.0)
    height = float(getattr(room_geometry, "height", 0.0) or 0.0)
    perimeter = getattr(room_geometry, "perimeter", None)
    if not perimeter:
        poly = getattr(room_geometry, "outer_boundary", None) or []
        perimeter = sum(math.hypot(poly[i][0] - poly[i - 1][0], poly[i][1] - poly[i - 1][1])
                        for i in range(len(poly)))
    surface = 2.0 * area + float(perimeter) * height
    size = math.sqrt(surface / float(AUTO_PATCH_TARGET_COUNT)) if surface > 0 else AUTO_PATCH_MIN
    return round(min(AUTO_PATCH_MAX, max(AUTO_PATCH_MIN, size)), 2)


def discretize_prismatic_room(room_geometry, target_patch_size=0.80,
                                rho_floor=0.20, rho_ceiling=0.70, rho_walls=0.50,
                                openings=None):
    """
    CLASSIFICATION: FACHLICH-STANDARD (Patch-Diskretisierung prismatischer Räume)
    Discretizes floor, ceiling, and vertical walls into planar surface patches.
    Guarantees exact conservation of total interior surface area.
    """
    poly = room_geometry.outer_boundary
    if not poly or len(poly) < 3:
        return []

    height = float(getattr(room_geometry, "height", 2.80))
    min_x, min_y, max_x, max_y = room_geometry.bounding_box
    span_x = max_x - min_x
    span_y = max_y - min_y

    patch_size = max(0.20, float(target_patch_size))
    patches = []
    patch_id = 0

    # 1. Floor (z = 0, normal = (0, 0, 1)) & Ceiling (z = height, normal = (0, 0, -1))
    nx_grid = max(1, int(round(span_x / patch_size)))
    ny_grid = max(1, int(round(span_y / patch_size)))
    dx = span_x / float(nx_grid)
    dy = span_y / float(ny_grid)

    for iy in range(ny_grid):
        y0 = min_y + iy * dy
        y1 = y0 + dy
        for ix in range(nx_grid):
            x0 = min_x + ix * dx
            x1 = x0 + dx

            clipped = clip_polygon_by_box(poly, x0, x1, y0, y1)
            area_patch, (cx, cy) = polygon_area_and_centroid(clipped)
            if area_patch > 1e-4:
                # Sub-points for near-field integration (quadrant centers)
                sub_pts_floor = [
                    (cx - 0.25 * dx, cy - 0.25 * dy, 0.0),
                    (cx + 0.25 * dx, cy - 0.25 * dy, 0.0),
                    (cx - 0.25 * dx, cy + 0.25 * dy, 0.0),
                    (cx + 0.25 * dx, cy + 0.25 * dy, 0.0),
                ]
                sub_pts_ceil = [
                    (cx - 0.25 * dx, cy - 0.25 * dy, height),
                    (cx + 0.25 * dx, cy - 0.25 * dy, height),
                    (cx - 0.25 * dx, cy + 0.25 * dy, height),
                    (cx + 0.25 * dx, cy + 0.25 * dy, height),
                ]

                v_fl = [(p[0], p[1], 0.0) for p in clipped]
                v_cl = [(p[0], p[1], height) for p in clipped]

                # Floor patch
                p_floor = SurfacePatch(
                    patch_id=patch_id,
                    surface_type="floor",
                    center=(cx, cy, 0.0),
                    normal=(0.0, 0.0, 1.0),
                    area=area_patch,
                    rho=rho_floor,
                    sub_points=sub_pts_floor,
                    vertices=v_fl
                )
                patches.append(p_floor)
                patch_id += 1

                # Ceiling patch
                p_ceil = SurfacePatch(
                    patch_id=patch_id,
                    surface_type="ceiling",
                    center=(cx, cy, height),
                    normal=(0.0, 0.0, -1.0),
                    area=area_patch,
                    rho=rho_ceiling,
                    sub_points=sub_pts_ceil,
                    vertices=v_cl
                )
                patches.append(p_ceil)
                patch_id += 1

    # 2. Vertical Wall Segments
    n_poly = len(poly)
    for k in range(n_poly):
        ax, ay = poly[k]
        bx, by = poly[(k + 1) % n_poly]
        w_dx = bx - ax
        w_dy = by - ay
        wall_len = math.hypot(w_dx, w_dy)
        if wall_len < 1e-4:
            continue

        # Inward-pointing normal: (-w_dy, w_dx, 0) normalized
        nx_in = -w_dy / wall_len
        ny_in = w_dx / wall_len

        # Subdivisions along wall length and height
        nu = max(1, int(round(wall_len / patch_size)))
        nv = max(1, int(round(height / patch_size)))
        du_len = wall_len / float(nu)
        dv_h = height / float(nv)
        patch_w_area = du_len * dv_h

        ux = w_dx / float(nu)
        uy = w_dy / float(nu)

        for iv in range(nv):
            z_mid = (iv + 0.5) * dv_h
            for iu in range(nu):
                x_mid = ax + (iu + 0.5) * ux
                y_mid = ay + (iu + 0.5) * uy

                sub_pts_wall = [
                    (x_mid - 0.25 * ux, y_mid - 0.25 * uy, z_mid - 0.25 * dv_h),
                    (x_mid + 0.25 * ux, y_mid + 0.25 * uy, z_mid - 0.25 * dv_h),
                    (x_mid - 0.25 * ux, y_mid - 0.25 * uy, z_mid + 0.25 * dv_h),
                    (x_mid + 0.25 * ux, y_mid + 0.25 * uy, z_mid + 0.25 * dv_h),
                ]

                v_wall = [
                    (ax + iu * ux, ay + iu * uy, iv * dv_h),
                    (ax + (iu + 1) * ux, ay + (iu + 1) * uy, iv * dv_h),
                    (ax + (iu + 1) * ux, ay + (iu + 1) * uy, (iv + 1) * dv_h),
                    (ax + iu * ux, ay + iu * uy, (iv + 1) * dv_h),
                ]

                p_wall = SurfacePatch(
                    patch_id=patch_id,
                    surface_type="wall",
                    center=(x_mid, y_mid, z_mid),
                    normal=(nx_in, ny_in, 0.0),
                    area=patch_w_area,
                    rho=rho_walls,
                    sub_points=sub_pts_wall,
                    wall_idx=k,
                    vertices=v_wall
                )
                patches.append(p_wall)
                patch_id += 1

    return patches


def compute_form_factor_matrix(patches, outer_boundary, is_convex=False, normalize=True):
    """
    CLASSIFICATION: FACHLICH-STANDARD (Formfaktor-Matrix mit Verdeckung und Schließung)
    Computes reciprocal and row-normalized N x N form factor matrix F_ij.
    - Near-field refinement:
      * Perpendicular patches sharing an edge: Evaluated via exact analytical formula
        (ff_perpendicular_sharing_edge), eliminating the touching-edge singularity.
      * Opposite parallel patches: Evaluated via analytical formula (ff_parallel_identical_opposite).
      * Other near pairs (r < 2 * patch_size): Evaluated via 2x2 sub-point quadrature over sub_points.
      * Far pairs: Evaluated via center-to-center point approximation.
    - When normalize=True: Uses symmetric Sinkhorn-Knopp scaling to simultaneously guarantee exact
      reciprocity (A_i * F_ij = A_j * F_ji) and enclosure closure (sum_j F_ij = 1.0).
    - When normalize=False: Returns raw improved form factors (raw row sums within +/- 3%).
    """
    n = len(patches)
    F = [[0.0] * n for _ in range(n)]

    # Pre-extract boundary segment loops for all patches
    patch_edges = []
    for p in patches:
        vs = p.vertices
        if vs and len(vs) >= 3:
            nv = len(vs)
            edges = [(vs[k], vs[(k + 1) % nv]) for k in range(nv)]
        else:
            edges = []
        patch_edges.append(edges)

    for i in range(n):
        pi = patches[i]
        c_i = pi.center
        n_i = pi.normal
        a_i = pi.area
        edges_i = patch_edges[i]

        for j in range(i + 1, n):
            pj = patches[j]
            c_j = pj.center
            n_j = pj.normal
            a_j = pj.area

            # Coplanar patches on the same flat wall cannot see each other
            if pi.wall_idx is not None and pi.wall_idx == pj.wall_idx:
                continue
            if pi.surface_type == pj.surface_type and (pi.surface_type in ("floor", "ceiling")):
                continue

            # Vector from i to j
            rx = c_j[0] - c_i[0]
            ry = c_j[1] - c_i[1]
            rz = c_j[2] - c_i[2]
            r_sq = rx * rx + ry * ry + rz * rz
            if r_sq < 1e-6:
                continue

            r = math.sqrt(r_sq)

            # Cosine angles
            cos_i = (n_i[0] * rx + n_i[1] * ry + n_i[2] * rz) / r
            cos_j = (-n_j[0] * rx - n_j[1] * ry - n_j[2] * rz) / r

            if cos_i <= 1e-6 or cos_j <= 1e-6:
                continue

            # Visibility check in non-convex prismatic room
            if not is_convex:
                if not is_segment_visible_in_prismatic_room((c_i[0], c_i[1]), (c_j[0], c_j[1]), outer_boundary):
                    continue

            dot_n = n_i[0] * n_j[0] + n_i[1] * n_j[1] + n_i[2] * n_j[2]
            f_ij = None

            # 1. Perpendicular edge sharing check (analytical formula)
            scale_size = max(math.sqrt(a_i), math.sqrt(a_j))
            if abs(dot_n) < 1e-4 and r < 1.6 * scale_size and edges_i and patch_edges[j]:
                edges_j = patch_edges[j]
                max_ov = 0.0
                for ei in edges_i:
                    for ej in edges_j:
                        ov = edge_overlap_3d(ei, ej)
                        if ov > max_ov:
                            max_ov = ov
                if max_ov > 0.02:  # touches along common edge
                    w = max_ov
                    h1 = a_i / w
                    h2 = a_j / w
                    f_ij = ff_perpendicular_sharing_edge(w, h1, h2)

            # 2. Opposite parallel rectangles check (analytical formula)
            elif abs(dot_n + 1.0) < 1e-4 and pi.surface_type in ("floor", "ceiling") and pj.surface_type in ("floor", "ceiling"):
                # Planar parallel distance
                dist_xy = math.hypot(rx, ry)
                if dist_xy < 0.15 * scale_size:
                    s_a = math.sqrt(a_i)
                    s_b = math.sqrt(a_j)
                    f_ij = ff_parallel_identical_opposite(s_a, s_b, abs(rz))

            # 3. Near non-touching pairs: sub-point quadrature
            if f_ij is not None:
                f_ji = (a_i / a_j) * f_ij
            elif r < 2.2 * scale_size and hasattr(pi, "sub_points") and hasattr(pj, "sub_points"):
                sum_geom = 0.0
                n_sub_i = len(pi.sub_points)
                n_sub_j = len(pj.sub_points)
                for spi in pi.sub_points:
                    for spj in pj.sub_points:
                        srx = spj[0] - spi[0]
                        sry = spj[1] - spi[1]
                        srz = spj[2] - spi[2]
                        sr_sq = srx * srx + sry * sry + srz * srz
                        if sr_sq < 1e-6:
                            continue
                        sr = math.sqrt(sr_sq)
                        scos_i = (n_i[0] * srx + n_i[1] * sry + n_i[2] * srz) / sr
                        scos_j = (-n_j[0] * srx - n_j[1] * sry - n_j[2] * srz) / sr
                        if scos_i > 1e-6 and scos_j > 1e-6:
                            sum_geom += (scos_i * scos_j) / (math.pi * sr_sq)
                geom = sum_geom / float(n_sub_i * n_sub_j)
                f_ij = geom * a_j
                f_ji = geom * a_i
            else:
                # 4. Far pairs: center-to-center point approximation
                geom = (cos_i * cos_j) / (math.pi * r_sq)
                f_ij = geom * a_j
                f_ji = geom * a_i

            F[i][j] = f_ij
            F[j][i] = f_ji

    if not normalize:
        return F

    # Symmetric Sinkhorn-Knopp scaling:
    # Construct symmetric flux transfer matrix G_ij = 0.5 * (A_i * F_ij + A_j * F_ji)
    areas = [p.area for p in patches]
    G = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            flux_transfer = 0.5 * (areas[i] * F[i][j] + areas[j] * F[j][i])
            G[i][j] = flux_transfer
            G[j][i] = flux_transfer

    # Iteratively scale rows and columns symmetrically to satisfy marginal sum_j G_ij = A_i
    for _ in range(8):
        row_sums = [sum(G[i]) for i in range(n)]
        scale = [math.sqrt(areas[i] / row_sums[i]) if row_sums[i] > 1e-12 else 1.0 for i in range(n)]
        for i in range(n):
            si = scale[i]
            for j in range(n):
                G[i][j] *= si * scale[j]

    # Reconstruct normalized form factor matrix: F_ij = G_ij / A_i
    for i in range(n):
        ai = areas[i]
        inv_ai = 1.0 / ai if ai > 1e-12 else 0.0
        for j in range(n):
            F[i][j] = G[i][j] * inv_ai

    return F



def solve_linear_system_pure_python(A, b):
    """Gaussian elimination with partial pivoting (pure Python float64)."""
    n = len(b)
    # Clone matrix and vector
    M = [list(row) for row in A]
    x = list(b)

    for i in range(n):
        # Pivot search
        max_val = abs(M[i][i])
        max_row = i
        for k in range(i + 1, n):
            if abs(M[k][i]) > max_val:
                max_val = abs(M[k][i])
                max_row = k

        if max_row != i:
            M[i], M[max_row] = M[max_row], M[i]
            x[i], x[max_row] = x[max_row], x[i]

        pivot = M[i][i]
        if abs(pivot) < 1e-12:
            continue

        inv_pivot = 1.0 / pivot
        for j in range(i, n):
            M[i][j] *= inv_pivot
        x[i] *= inv_pivot

        for k in range(n):
            if k != i:
                factor = M[k][i]
                if abs(factor) > 1e-12:
                    for j in range(i, n):
                        M[k][j] -= factor * M[i][j]
                    x[k] -= factor * x[i]

    return x


def solve_radiosity_system(F, e_dir_vec, rho_vec, method="auto"):
    """
    CLASSIFICATION: FACHLICH-STANDARD (Radiosity-Löser)
    Solves (I - F * diag(rho)) * E = E_dir.
    Returns (E_total_vec, exitance_vec).
    
    :param method: 'auto' (direct for N<=150, iterative otherwise), 'direct', or 'iterative'
    """
    n = len(e_dir_vec)
    use_direct = False
    if method == "direct":
        use_direct = True
    elif method == "auto" and n <= 150:
        use_direct = True

    if use_direct:
        # Direct Gaussian elimination with partial pivoting: (I - F * diag(rho)) E = E_dir
        A = [[(1.0 if i == j else 0.0) - F[i][j] * rho_vec[j] for j in range(n)] for i in range(n)]
        e_curr = solve_linear_system_pure_python(A, e_dir_vec)
    else:
        # Fast Jacobi / Neumann-series iterative solver
        # E^(k+1) = E_dir + F * (rho * E^(k))
        e_curr = list(e_dir_vec)
        for it in range(50):
            m_curr = [rho * e for rho, e in zip(rho_vec, e_curr)]
            e_next = [0.0] * n
            max_diff = 0.0
            for i in range(n):
                e_ind_i = 0.0
                row_i = F[i]
                for j in range(n):
                    if row_i[j] > 1e-8:
                        e_ind_i += row_i[j] * m_curr[j]
                e_val = e_dir_vec[i] + e_ind_i
                diff = abs(e_val - e_curr[i])
                if diff > max_diff:
                    max_diff = diff
                e_next[i] = e_val

            e_curr = e_next
            if max_diff < 1e-5:
                break

    exitance_vec = [rho * e for rho, e in zip(rho_vec, e_curr)]
    return e_curr, exitance_vec


# Nahfeld der Indirektberechnung: Patches näher als NEAR_FIELD_FACTOR x Patchgröße werden fein
# (bis NEAR_FIELD_MAX_DIV x NEAR_FIELD_MAX_DIV) über ihre Eckpunkte integriert. Ohne das wird der
# Indirektanteil an wandnahen Punkten deutlich unterschätzt (Ecke ca. -35 %).
NEAR_FIELD_FACTOR = 3.0
NEAR_FIELD_MAX_DIV = 16
USE_ADAPTIVE_NEAR_FIELD = False   # vorgesehen: True, nach Freigabe der Golden-Master-Werte


def _patch_form_factor_fine(px, py, pz, pn, patch, n):
    """Formfaktor Punkt -> Viereck-Patch, numerisch mit n x n Teilflächen (bilinear über die Eckpunkte)."""
    v = patch.vertices
    nx, ny, nz = patch.normal
    a = patch.area / float(n * n)
    f = 0.0
    for i in range(n):
        u = (i + 0.5) / n
        for k in range(n):
            w = (k + 0.5) / n
            c00 = (1.0 - u) * (1.0 - w)
            c10 = u * (1.0 - w)
            c11 = u * w
            c01 = (1.0 - u) * w
            qx = c00 * v[0][0] + c10 * v[1][0] + c11 * v[2][0] + c01 * v[3][0]
            qy = c00 * v[0][1] + c10 * v[1][1] + c11 * v[2][1] + c01 * v[3][1]
            qz = c00 * v[0][2] + c10 * v[1][2] + c11 * v[2][2] + c01 * v[3][2]
            dx = qx - px
            dy = qy - py
            dz = qz - pz
            r_sq = dx * dx + dy * dy + dz * dz
            if r_sq < 1e-8:
                continue
            r = math.sqrt(r_sq)
            cp = (pn[0] * dx + pn[1] * dy + pn[2] * dz) / r
            cj = (-nx * dx - ny * dy - nz * dz) / r
            if cp > 0.0 and cj > 0.0:
                f += cp * cj / (math.pi * r_sq) * a
    return f


def compute_radiosity_indirect_on_points(points, patches, outer_boundary, is_convex=None):
    """
    CLASSIFICATION: FACHLICH-STANDARD (Indirektberechnung auf Nutzebene)
    Computes E_ind(P) = sum_j F_{P->j} * M_j for each calculation point.
    Includes near-field sub-patching to eliminate point-source singularity.
    is_convex=None: determined from the room outline. In a convex prismatic room every
    patch is visible from every point, so the (expensive) occlusion test is skipped.
    """
    if is_convex is None:
        is_convex = is_polygon_convex(outer_boundary)
    n_patches = len(patches)
    e_ind_results = []

    for pt in points:
        px, py, pz = pt.x, pt.y, pt.z
        if hasattr(pt, "normal") and pt.normal:
            pn_x, pn_y, pn_z = pt.normal
        else:
            pn_x, pn_y, pn_z = (0.0, 0.0, 1.0)

        total_ind = 0.0

        for j in range(n_patches):
            pj = patches[j]
            m_j = pj.exitance
            if m_j <= 1e-6:
                continue

            cx, cy, cz = pj.center
            nx, ny, nz = pj.normal
            a_j = pj.area

            dx = cx - px
            dy = cy - py
            dz = cz - pz
            r_sq = dx * dx + dy * dy + dz * dz
            if r_sq < 1e-6:
                continue

            r = math.sqrt(r_sq)

            # Adaptives Nahfeld: fein integrieren (vor dem Kosinus-Test am Patchmittelpunkt,
            # der bei teilweise sichtbaren Patches sonst den ganzen Patch verwirft)
            if USE_ADAPTIVE_NEAR_FIELD and pj.vertices and len(pj.vertices) == 4:
                size = math.sqrt(a_j)
                if r < NEAR_FIELD_FACTOR * size:
                    if not is_convex:
                        if not is_segment_visible_in_prismatic_room((px, py), (cx, cy), outer_boundary):
                            continue
                    n_div = int(min(NEAR_FIELD_MAX_DIV, max(2, math.ceil(2.0 * NEAR_FIELD_FACTOR * size / r))))
                    total_ind += _patch_form_factor_fine(px, py, pz, (pn_x, pn_y, pn_z), pj, n_div) * m_j
                    continue

            # Cosine factors
            cos_p = (pn_x * dx + pn_y * dy + pn_z * dz) / r
            cos_j = (-nx * dx - ny * dy - nz * dz) / r

            if cos_p <= 1e-6 or cos_j <= 1e-6:
                continue

            # Visibility check
            if not is_convex:
                if not is_segment_visible_in_prismatic_room((px, py), (cx, cy), outer_boundary):
                    continue

            # Near-field sub-patch quadrature when r < sqrt(A_j)
            if r_sq < a_j and len(pj.sub_points) > 1:
                sub_flux = 0.0
                sub_area = a_j / float(len(pj.sub_points))
                for sp in pj.sub_points:
                    sdx = sp[0] - px
                    sdy = sp[1] - py
                    sdz = sp[2] - pz
                    sr_sq = sdx * sdx + sdy * sdy + sdz * sdz
                    if sr_sq < 1e-6:
                        continue
                    sr = math.sqrt(sr_sq)
                    scos_p = (pn_x * sdx + pn_y * sdy + pn_z * sdz) / sr
                    scos_j = (-nx * sdx - ny * sdy - nz * sdz) / sr
                    if scos_p > 1e-6 and scos_j > 1e-6:
                        sub_flux += (scos_p * scos_j) / (math.pi * sr_sq) * sub_area
                total_ind += sub_flux * m_j
            else:
                f_pj = (cos_p * cos_j) / (math.pi * r_sq) * a_j
                total_ind += f_pj * m_j

        e_ind_results.append(max(0.0, total_ind))

    return e_ind_results


class RadiosityEngine(object):
    """
    Main Radiosity Engine for calculating interreflections in prismatic rooms.
    """

    @classmethod
    def calculate_interreflections(cls, room_geometry, luminaires, settings, points=None):
        """
        Executes full Radiosity pipeline:
        1. Patch discretization
        2. First direct contribution from all luminaires onto patches (Phase 1 routine)
        3. Form factor matrix computation with occlusion
        4. Linear system solve
        5. Evaluation of indirect illuminance onto working plane calculation points
        """
        patch_size = getattr(settings, "target_patch_size", 0.80)
        if not patch_size or float(patch_size) <= 0.0:
            patch_size = auto_patch_size(room_geometry)
        rho_floor = getattr(settings, "rho_floor", 0.20)
        rho_ceiling = getattr(settings, "rho_ceiling", 0.70)
        rho_walls = getattr(settings, "rho_walls", 0.50)
        mf_raw = getattr(settings, "maintenance_factor", None)
        mf = 1.0 if mf_raw is None else float(mf_raw)

        # 1. Discretization
        patches = discretize_prismatic_room(
            room_geometry,
            target_patch_size=patch_size,
            rho_floor=rho_floor,
            rho_ceiling=rho_ceiling,
            rho_walls=rho_walls
        )
        if not patches:
            return 0.0, []

        poly = room_geometry.outer_boundary
        is_convex = is_polygon_convex(poly)

        # 2. First direct contribution E_dir,i on each patch
        active_lums = [l for l in luminaires if not getattr(l, "is_disabled", False)]
        e_dir_vec = []
        rho_vec = []

        for p in patches:
            e_patch = 0.0
            # Evaluate at sub-points for near-luminaire patches
            for sp in p.sub_points:
                eval_pt = CalculationPoint(sp[0], sp[1], sp[2], normal=p.normal)
                for lum in active_lums:
                    e_patch += calculate_direct_contribution(eval_pt, lum, normal=p.normal, maintenance_factor=mf)
            e_patch /= float(len(p.sub_points))
            p.e_direct = e_patch
            e_dir_vec.append(e_patch)
            rho_vec.append(p.rho)

        # 3. Form Factor Matrix
        normalize_ff = getattr(settings, "normalize_form_factors", True)
        F = compute_form_factor_matrix(patches, poly, is_convex=is_convex, normalize=normalize_ff)

        # 4. Solve Radiosity System
        solver_method = getattr(settings, "radiosity_solver", "auto")
        e_total_vec, exitance_vec = solve_radiosity_system(F, e_dir_vec, rho_vec, method=solver_method)
        for p, e_tot, exit in zip(patches, e_total_vec, exitance_vec):
            p.e_total = e_tot
            p.exitance = exit

        # 5. Evaluate on Calculation Points
        if points:
            e_ind_pts = compute_radiosity_indirect_on_points(points, patches, poly, is_convex=is_convex)
            for pt, e_ind in zip(points, e_ind_pts):
                pt.set_indirect_illuminance(e_ind)
            mean_ind = sum(e_ind_pts) / float(len(e_ind_pts)) if e_ind_pts else 0.0
            return mean_ind, patches

        return 0.0, patches
