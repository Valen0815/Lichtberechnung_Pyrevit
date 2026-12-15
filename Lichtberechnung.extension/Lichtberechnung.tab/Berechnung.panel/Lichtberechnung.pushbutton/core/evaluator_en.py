# -*- coding: utf-8 -*-
"""
DIN EN 12464-1:2021 normative area compliance evaluation and cylindrical illuminance.
"""

from .models import (EvaluationAreaResult, get_surrounding_target_em)
from .grid import (generate_surrounding_area_points,
                   generate_background_area_points, generate_ceiling_points,
                   generate_wall_points, parse_area_geometry, generate_area_points_from_geom)
from .config import (DEFAULT_NORM_TABLE_ROW, NORM_REQUIREMENTS_EN)
from .evaluator_common import evaluate_secondary_area
from .evaluator_ev import calculate_ev_4directions
from .room_types import norm_row_label


def evaluate_normative_areas_en(result, room_geometry, active_luminaires, settings,
                                mf, patches, include_inter, indirect_method, profile):
    """
    Evaluates multi-area compliance and cylindrical illuminance according to EN 12464-1:2021.
    """
    w_offset = result.grid_info.get("wall_zone_offset", 0.50)
    step_approx = max(0.25, result.grid_info.get("delta_x", 0.50))
    task_geom = getattr(settings, "task_area_geometry", None) if settings else None
    surr_geom = getattr(settings, "surrounding_area_geometry", None) if settings else None
    bg_geom = getattr(settings, "background_area_geometry", None) if settings else None
    r_height = getattr(room_geometry, "height", 2.80)

    norm_row_key = getattr(settings, "norm_table_row", DEFAULT_NORM_TABLE_ROW) if settings else DEFAULT_NORM_TABLE_ROW
    table_row = NORM_REQUIREMENTS_EN.get(norm_row_key, NORM_REQUIREMENTS_EN.get(DEFAULT_NORM_TABLE_ROW, {}))
    row_label = norm_row_label(norm_row_key)
    target_em_task = getattr(settings, "target_illuminance", table_row.get("target_em", 500.0))
    target_u0_task = getattr(settings, "target_u0", table_row.get("target_u0", 0.60))
    target_em_wall = getattr(settings, "target_em_wall", table_row.get("target_em_wall", 150.0))
    target_em_ceiling = getattr(settings, "target_em_ceiling", table_row.get("target_em_ceiling", 100.0))

    # Area 1: Aufgaben-/Tätigkeitsbereich (5.3.3)
    if task_geom is not None:
        _, _, desc_t = parse_area_geometry(task_geom)
        pts_task = generate_area_points_from_geom(task_geom, calc_height=settings.calc_height, grid_step=step_approx)
        em_t, emin_t, emax_t, u0_t, cnt_t = evaluate_secondary_area(
            pts_task, active_luminaires, mf, patches, room_geometry, include_inter, indirect_method, result.em_indirect
        )
        result.evaluation_areas["task"] = EvaluationAreaResult(
            key="task",
            name=u"Aufgaben-/Tätigkeitsbereich",
            norm_ref=u"EN 12464-1:2021 5.3.3 ({})".format(row_label),
            height=settings.calc_height,
            em=em_t, emin=emin_t, emax=emax_t, u0=u0_t,
            target_em=target_em_task, target_u0=target_u0_task,
            points_count=cnt_t, is_proposal=False, omitted=False, geometry_desc=desc_t
        )
    else:
        pts_task = None
        result.evaluation_areas["task"] = EvaluationAreaResult(
            key="task",
            name=u"Aufgaben-/Tätigkeitsbereich",
            norm_ref=u"EN 12464-1:2021 5.3.3 ({})".format(row_label),
            height=settings.calc_height,
            em=result.em, emin=result.emin, emax=result.emax, u0=result.u0,
            target_em=target_em_task, target_u0=target_u0_task,
            points_count=result.points_count, is_proposal=True, omitted=False,
            geometry_desc=u"Gesamter Raum (abzgl. Randband {:.2f} m)".format(w_offset)
        )

    # Area 2: Unmittelbarer Umgebungsbereich (5.3.4, Tabelle 3)
    target_surr = get_surrounding_target_em(target_em_task)
    if surr_geom is not None:
        _, _, desc_s = parse_area_geometry(surr_geom)
        pts_surr = generate_area_points_from_geom(surr_geom, calc_height=settings.calc_height, grid_step=step_approx)
        em_s, emin_s, emax_s, u0_s, cnt_s = evaluate_secondary_area(
            pts_surr, active_luminaires, mf, patches, room_geometry, include_inter, indirect_method, result.em_indirect
        )
        result.evaluation_areas["surrounding"] = EvaluationAreaResult(
            key="surrounding",
            name=u"Unmittelbarer Umgebungsbereich",
            norm_ref="EN 12464-1:2021 5.3.4, Tabelle 3",
            height=settings.calc_height,
            em=em_s, emin=emin_s, emax=emax_s, u0=u0_s,
            target_em=target_surr, target_u0=0.40,
            points_count=cnt_s, is_proposal=False, omitted=False, geometry_desc=desc_s
        )
    else:
        pts_surr = generate_surrounding_area_points(room_geometry, wall_zone_offset=w_offset,
                                                    calc_height=settings.calc_height, grid_step=step_approx)
        em_s, emin_s, emax_s, u0_s, cnt_s = evaluate_secondary_area(
            pts_surr, active_luminaires, mf, patches, room_geometry, include_inter, indirect_method, result.em_indirect
        )
        result.evaluation_areas["surrounding"] = EvaluationAreaResult(
            key="surrounding",
            name=u"Unmittelbarer Umgebungsbereich",
            norm_ref="EN 12464-1:2021 5.3.4, Tabelle 3",
            height=settings.calc_height,
            em=em_s, emin=emin_s, emax=emax_s, u0=u0_s,
            target_em=target_surr, target_u0=0.40,
            points_count=cnt_s, is_proposal=True, omitted=False,
            geometry_desc=u"Randzone ({:.2f} m) als Umgebungsvorschlag".format(w_offset)
        )

    # Area 3: Hintergrundbereich (5.3.5)
    target_bg = round(target_surr / 3.0, 1)
    if bg_geom is not None:
        _, _, desc_b = parse_area_geometry(bg_geom)
        pts_bg = generate_area_points_from_geom(bg_geom, calc_height=0.0, grid_step=max(0.50, step_approx))
        em_b, emin_b, emax_b, u0_b, cnt_b = evaluate_secondary_area(
            pts_bg, active_luminaires, mf, patches, room_geometry, include_inter, indirect_method, result.em_indirect
        )
        result.evaluation_areas["background"] = EvaluationAreaResult(
            key="background",
            name=u"Hintergrundbereich",
            norm_ref="EN 12464-1:2021 5.3.5",
            height=0.0,
            em=em_b, emin=emin_b, emax=emax_b, u0=u0_b,
            target_em=target_bg, target_u0=0.10,
            points_count=cnt_b, is_proposal=False, omitted=False, geometry_desc=desc_b
        )
    else:
        if task_geom is None:
            result.evaluation_areas["background"] = EvaluationAreaResult(
                key="background",
                name=u"Hintergrundbereich",
                norm_ref="EN 12464-1:2021 5.3.5",
                height=0.0,
                em=0.0, emin=0.0, emax=0.0, u0=0.0,
                target_em=target_bg, target_u0=0.10,
                points_count=0, is_proposal=False, omitted=True,
                omitted_reason=u"Aufgabenfläche belegt gesamten Raum; Hintergrundbereich entfällt nach EN 12464-1 5.3.5",
                geometry_desc=u"Entfällt (vollflächiger Aufgabenbereich)"
            )
        else:
            pts_bg = generate_background_area_points(room_geometry, surrounding_geometry=surr_geom,
                                                     grid_step=max(0.50, step_approx), strip_width=3.0)
            if not pts_bg:
                result.evaluation_areas["background"] = EvaluationAreaResult(
                    key="background",
                    name=u"Hintergrundbereich",
                    norm_ref="EN 12464-1:2021 5.3.5",
                    height=0.0,
                    em=0.0, emin=0.0, emax=0.0, u0=0.0,
                    target_em=target_bg, target_u0=0.10,
                    points_count=0, is_proposal=True, omitted=True,
                    omitted_reason=u"Umgebungsbereich reicht bis an Raumgrenzen",
                    geometry_desc=u"Entfällt (keine Restfläche >= 3 m)"
                )
            else:
                em_b, emin_b, emax_b, u0_b, cnt_b = evaluate_secondary_area(
                    pts_bg, active_luminaires, mf, patches, room_geometry, include_inter, indirect_method, result.em_indirect
                )
                result.evaluation_areas["background"] = EvaluationAreaResult(
                    key="background",
                    name=u"Hintergrundbereich",
                    norm_ref="EN 12464-1:2021 5.3.5",
                    height=0.0,
                    em=em_b, emin=emin_b, emax=emax_b, u0=u0_b,
                    target_em=target_bg, target_u0=0.10,
                    points_count=cnt_b, is_proposal=True, omitted=False,
                    geometry_desc=u"Streifen >= 3.0 m angrenzend an Umgebungsbereich"
                )

    # Area 4: Decke (5.3.6)
    pts_ceil = generate_ceiling_points(room_geometry, r_height, wall_zone=0.50, grid_profile=profile)
    em_c, emin_c, emax_c, u0_c, cnt_c = evaluate_secondary_area(
        pts_ceil, active_luminaires, mf, patches, room_geometry, include_inter, indirect_method, result.em_indirect
    )
    result.evaluation_areas["ceiling"] = EvaluationAreaResult(
        key="ceiling",
        name=u"Decke",
        norm_ref=u"EN 12464-1:2021 5.3.6 ({})".format(row_label),
        height=r_height,
        em=em_c, emin=emin_c, emax=emax_c, u0=u0_c,
        target_em=target_em_ceiling, target_u0=0.10,
        points_count=cnt_c, is_proposal=False, omitted=False,
        geometry_desc=u"Deckenfläche (abzgl. Randstreifen 0.50 m)"
    )

    # Area 5: Wände (5.3.6)
    pts_walls = generate_wall_points(room_geometry, r_height, wall_zone=0.50, grid_profile=profile)
    em_w, emin_w, emax_w, u0_w, cnt_w = evaluate_secondary_area(
        pts_walls, active_luminaires, mf, patches, room_geometry, include_inter, indirect_method, result.em_indirect
    )
    result.evaluation_areas["walls"] = EvaluationAreaResult(
        key="walls",
        name=u"Wände",
        norm_ref=u"EN 12464-1:2021 5.3.6 ({})".format(row_label),
        height=None,
        em=em_w, emin=emin_w, emax=emax_w, u0=u0_w,
        target_em=target_em_wall, target_u0=0.10,
        points_count=cnt_w, is_proposal=False, omitted=False,
        geometry_desc=u"Wandflächen (Umfang, Randstreifen 0.50 m)"
    )

    # Area 6 / Normative Anforderung: Zylindrische Beleuchtungsstärke Em,z (EN 12464-1:2021 5.6.2 & Tab. 34.2)
    target_em_z = float(getattr(settings, "target_em_cylindrical", table_row.get("target_em_cylindrical", 150.0)))
    posture = getattr(settings, "work_posture", "sitting")
    z_z = 1.60 if posture == "standing" else 1.20
    pts_task_eval = pts_task if task_geom is not None else result.points
    ev_data_en = calculate_ev_4directions(
        pts_task_eval, active_luminaires, mf, z_z, patches,
        room_geometry, include_inter, indirect_method, result.em_indirect
    )
    em_z_val = ev_data_en.get("ev_mean", 0.0)
    result.em_cylindrical = em_z_val
    result.em_z_results = ev_data_en
    result.em_z_compliant = (em_z_val >= target_em_z - 1e-4) if target_em_z > 0 else True

    result.evaluation_areas["cylindrical"] = EvaluationAreaResult(
        key="cylindrical",
        name=u"Zylindrische Beleuchtungsstärke (Em,z)",
        norm_ref=u"EN 12464-1:2021 5.6.2 ({})".format(row_label),
        height=z_z,
        em=em_z_val, emin=ev_data_en.get("ev_min", 0.0), emax=ev_data_en.get("ev_max", 0.0),
        u0=(ev_data_en.get("ev_min", 0.0) / em_z_val) if em_z_val > 1e-6 else 0.0,
        target_em=target_em_z, target_u0=0.0,
        points_count=len(pts_task_eval), is_proposal=False, omitted=False,
        geometry_desc=u"Aufgabenbereich (4 Richtungen, z={:.2f} m)".format(z_z)
    )

