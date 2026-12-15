# -*- coding: utf-8 -*-
"""
Vertical and cylindrical illuminance calculation (DIN EN 12464-1:2021 5.6.2 & ASR A3.4:2023 6.2 Abs. 7).
"""

from .models import CalculationPoint
from .direct import calculate_direct_contribution
from .radiosity import compute_radiosity_indirect_on_points


def calculate_ev_4directions(points, active_luminaires, mf, z_v, patches,
                             room_geometry, include_inter, indirect_method, default_e_ind):
    """
    CLASSIFICATION: NORMATIV (ASR A3.4:2023 6.2 Abs. 7 & Anhang 3 / EN 12464-1:2021 5.6.2)
    STATUS: VERIFIZIERT
    Berechnet die vertikale Beleuchtungsstärke Ev auf Auswertungshöhe z_v
    in 4 orthogonalen horizontalen Blickrichtungen (0° = +X, 90° = +Y, 180° = -X, 270° = -Y).
    Dient zugleich als 4-Richtungs-Quadratur der zylindrischen Beleuchtungsstärke Em,z.
    """
    directions = {
        "0_deg": {"name": "0° (+X)", "normal": (1.0, 0.0, 0.0)},
        "90_deg": {"name": "90° (+Y)", "normal": (0.0, 1.0, 0.0)},
        "180_deg": {"name": "180° (-X)", "normal": (-1.0, 0.0, 0.0)},
        "270_deg": {"name": "270° (-Y)", "normal": (0.0, -1.0, 0.0)}
    }

    dir_results = {}
    all_em = []
    all_vals = []
    outer_poly = getattr(room_geometry, "outer_boundary", None) if room_geometry else None

    for d_key, d_info in sorted(directions.items()):
        nx, ny, nz = d_info["normal"]
        pts_v = [CalculationPoint(p.x, p.y, z_v, normal=(nx, ny, nz)) for p in points]

        # Direct component
        for pt in pts_v:
            for lum in active_luminaires:
                c = calculate_direct_contribution(pt, lum, normal=(nx, ny, nz), maintenance_factor=mf)
                if c > 0.0:
                    pt.add_contribution(lum.id, c)

        # Indirect component
        if not include_inter or indirect_method == "none":
            for pt in pts_v:
                pt.set_indirect_illuminance(0.0)
        elif patches and indirect_method == "radiosity":
            e_inds = compute_radiosity_indirect_on_points(pts_v, patches, outer_poly)
            for pt, eind in zip(pts_v, e_inds):
                pt.set_indirect_illuminance(eind)
        else:
            for pt in pts_v:
                pt.set_indirect_illuminance(default_e_ind * 0.5)

        vals = [p.illuminance for p in pts_v]
        em = sum(vals) / float(len(vals)) if vals else 0.0
        emin = min(vals) if vals else 0.0
        emax = max(vals) if vals else 0.0
        u0 = (emin / em) if em > 1e-6 else 0.0

        dir_results[d_key] = {
            "direction": d_info["name"],
            "em": round(em, 2),
            "emin": round(emin, 2),
            "emax": round(emax, 2),
            "u0": round(u0, 3),
            "points_count": len(pts_v)
        }
        all_em.append(em)
        all_vals.extend(vals)

    ev_mean = sum(all_em) / float(len(all_em)) if all_em else 0.0
    ev_min = min(all_vals) if all_vals else 0.0
    ev_max = max(all_vals) if all_vals else 0.0

    return {
        "directions": dir_results,
        "ev_mean": round(ev_mean, 2),
        "ev_min": round(ev_min, 2),
        "ev_max": round(ev_max, 2)
    }

