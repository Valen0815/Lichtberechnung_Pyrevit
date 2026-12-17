# -*- coding: utf-8 -*-
"""
ASR A3.4:2023 normative area compliance evaluation and vertical illuminance.
"""

from .models import EvaluationAreaResult
from .grid import (generate_calculation_grid, generate_surrounding_area_points,
               generate_ceiling_points, generate_wall_points,
               parse_area_geometry, generate_area_points_from_geom)
from .config import (DEFAULT_ASR_TABLE_ROW, NORM_REQUIREMENTS_ASR,
                     ASR_REFERENCE_PLANES)
from .evaluator_common import evaluate_secondary_area
from .evaluator_ev import calculate_ev_4directions
from .room_types import norm_row_label


def evaluate_normative_areas_asr(result, room_geometry, active_luminaires, settings,
                                 mf, patches, include_inter, indirect_method, profile):
    """
    Evaluates multi-area compliance and vertical illuminance according to ASR A3.4:2023.
    """
    w_offset = result.grid_info.get("wall_zone_offset", 0.50)
    step_approx = max(0.25, result.grid_info.get("delta_x", 0.50))
    task_geom = getattr(settings, "task_area_geometry", None) if settings else None
    surr_geom = getattr(settings, "surrounding_area_geometry", None) if settings else None
    r_height = getattr(room_geometry, "height", 2.80)

    norm_row_key = getattr(settings, "norm_table_row", DEFAULT_ASR_TABLE_ROW) if settings else DEFAULT_ASR_TABLE_ROW
    table_row = NORM_REQUIREMENTS_ASR.get(norm_row_key, NORM_REQUIREMENTS_ASR.get(DEFAULT_ASR_TABLE_ROW, {}))
    row_label = norm_row_label(norm_row_key, "ASR_A3.4")
    target_em_task = getattr(settings, "target_illuminance", table_row.get("target_em", 500.0))
    is_partial = getattr(settings, "is_partial_area_lighting", False)
    if is_partial:
        target_em_task = max(500.0, target_em_task)

    # Area 1: Arbeitsplatzbereich (ASR A3.4 6.2 Abs. 3: Emin >= 0.6 * Em & Anhang 3)
    target_u0_task = 0.60
    if task_geom is not None:
        _, _, desc_t = parse_area_geometry(task_geom)
        pts_task = generate_area_points_from_geom(task_geom, calc_height=settings.calc_height, grid_step=step_approx)
        em_t, emin_t, emax_t, u0_t, cnt_t = evaluate_secondary_area(
            pts_task, active_luminaires, mf, patches, room_geometry, include_inter, indirect_method, result.em_indirect
        )
        task_res = EvaluationAreaResult(
            key="task",
            name=u"Bereich des Arbeitsplatzes",
            norm_ref=u"ASR A3.4 6.2 Abs. 3 & Anhang 3 ({})".format(row_label),
            height=settings.calc_height,
            em=em_t, emin=emin_t, emax=emax_t, u0=u0_t,
            target_em=target_em_task, target_u0=target_u0_task,
            points_count=cnt_t, is_proposal=False, omitted=False, geometry_desc=desc_t
        )
    else:
        task_res = EvaluationAreaResult(
            key="task",
            name=u"Bereich des Arbeitsplatzes",
            norm_ref=u"ASR A3.4 6.2 Abs. 3 & Anhang 3 ({})".format(row_label),
            height=settings.calc_height,
            em=result.em, emin=result.emin, emax=result.emax, u0=result.u0,
            target_em=target_em_task, target_u0=target_u0_task,
            points_count=result.points_count, is_proposal=True, omitted=False,
            geometry_desc=u"Gesamter Raum (abzgl. Randband {:.2f} m)".format(w_offset)
        )

    # Teilflächenbeleuchtung Prüfung (ASR A3.4 6.2 Abs. 6: kein Einzelwert < 300 lx UND Em >= 500 lx)
    if is_partial:
        if task_res.emin < 300.0 - 1e-4:
            task_res.is_compliant = False
            result.warnings.append(
                u"Warnung nach ASR A3.4 6.2 Abs. 6: Bei Teilflächenbeleuchtung darf kein Einzelwert 300 lx unterschreiten (Emin={:.1f} lx).".format(task_res.emin)
            )
    result.evaluation_areas["task"] = task_res

    # ASR 6.2 Abs. 3 Satz 2: "Der niedrigste Wert darf nicht im Bereich der Hauptsehaufgabe liegen"
    result.main_task_check = {
        "rule": u"ASR A3.4 6.2 Abs. 3 Satz 2: Niedrigster Wert außerhalb Hauptsehaufgabe",
        "status": u"nicht prüfbar (Hauptsehaufgabe nicht separat definiert)"
    }

    # Area 2: Umgebungsbereich / Raumbezogene Beleuchtung
    if target_em_task >= 500.0:
        target_surr = 300.0
    elif target_em_task >= 300.0:
        target_surr = 200.0
    else:
        target_surr = target_em_task
    target_u0_surr = 0.50

    # Variante 1: Raumbezogene Beleuchtung auf gesamtem Raum (ASR A3.4 6.2 Abs. 4).
    # Randstreifen wie bei der Nutzebene: Wandnahe Punkte ohne Sehaufgabe bleiben unberücksichtigt
    # (wie DIALux und AMEV "Beleuchtung" 3.3.1; vom Nutzer so festgelegt).
    pts_room = generate_calculation_grid(
        room_geometry,
        grid_spacing=settings.grid_spacing,
        calc_height=settings.calc_height,
        wall_zone_offset=w_offset,
        grid_profile=profile
    )
    em_sr, emin_sr, emax_sr, u0_sr, cnt_sr = evaluate_secondary_area(
        pts_room, active_luminaires, mf, patches, room_geometry, include_inter, indirect_method, result.em_indirect
    )
    result.evaluation_areas["surrounding_room"] = EvaluationAreaResult(
        key="surrounding_room",
        name=u"Raumbezogene Beleuchtung (gesamter Raum)",
        norm_ref="ASR A3.4 6.2 Abs. 4",
        height=settings.calc_height,
        em=em_sr, emin=emin_sr, emax=emax_sr, u0=u0_sr,
        target_em=target_surr, target_u0=target_u0_surr,
        points_count=cnt_sr, is_proposal=False, omitted=False,
        geometry_desc=u"Gesamte Grundfläche abzgl. Randzone der Nutzebene (w = {:.2f} m)".format(w_offset)
    )

    # Variante 2: Umgebungsbereich bei Teilfläche / Randband (ASR A3.4 6.2 Abs. 5)
    if surr_geom is not None:
        _, _, desc_s = parse_area_geometry(surr_geom)
        pts_surr = generate_area_points_from_geom(surr_geom, calc_height=settings.calc_height, grid_step=step_approx)
        em_s, emin_s, emax_s, u0_s, cnt_s = evaluate_secondary_area(
            pts_surr, active_luminaires, mf, patches, room_geometry, include_inter, indirect_method, result.em_indirect
        )
        result.evaluation_areas["surrounding"] = EvaluationAreaResult(
            key="surrounding",
            name=u"Umgebungsbereich (Teilfläche)",
            norm_ref="ASR A3.4 6.2 Abs. 5",
            height=settings.calc_height,
            em=em_s, emin=emin_s, emax=emax_s, u0=u0_s,
            target_em=target_surr, target_u0=target_u0_surr,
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
            name=u"Umgebungsbereich (Randband Vorschlag)",
            norm_ref="ASR A3.4 6.2 Abs. 5",
            height=settings.calc_height,
            em=em_s, emin=emin_s, emax=emax_s, u0=u0_s,
            target_em=target_surr, target_u0=target_u0_surr,
            points_count=cnt_s, is_proposal=True, omitted=False,
            geometry_desc=u"Randzone ({:.2f} m) als Umgebungsvorschlag (ANNAHME)".format(w_offset)
        )

    # Area 3: Hintergrundbereich (in ASR A3.4 nicht definiert -> entfällt)
    result.evaluation_areas["background"] = EvaluationAreaResult(
        key="background",
        name=u"Hintergrundbereich",
        norm_ref="ASR A3.4",
        height=0.0,
        em=0.0, emin=0.0, emax=0.0, u0=0.0,
        target_em=0.0, target_u0=0.0,
        points_count=0, is_proposal=False, omitted=True,
        omitted_reason=u"In ASR A3.4 nicht definiert (entfällt)",
        geometry_desc=u"Entfällt in ASR A3.4"
    )

    # Area 4: Decke (in ASR A3.4 rein informativ)
    pts_ceil = generate_ceiling_points(room_geometry, r_height, wall_zone=0.50, grid_profile=profile)
    em_c, emin_c, emax_c, u0_c, cnt_c = evaluate_secondary_area(
        pts_ceil, active_luminaires, mf, patches, room_geometry, include_inter, indirect_method, result.em_indirect
    )
    result.evaluation_areas["ceiling"] = EvaluationAreaResult(
        key="ceiling",
        name=u"Decke",
        norm_ref="ASR A3.4 (rein informativ)",
        height=r_height,
        em=em_c, emin=emin_c, emax=emax_c, u0=u0_c,
        target_em=0.0, target_u0=0.0,
        points_count=cnt_c, is_proposal=True, omitted=False,
        geometry_desc=u"Deckenfläche (informativ)"
    )

    # Area 5: Wände (in ASR A3.4 rein informativ)
    pts_walls = generate_wall_points(room_geometry, r_height, wall_zone=0.50, grid_profile=profile)
    em_w, emin_w, emax_w, u0_w, cnt_w = evaluate_secondary_area(
        pts_walls, active_luminaires, mf, patches, room_geometry, include_inter, indirect_method, result.em_indirect
    )
    result.evaluation_areas["walls"] = EvaluationAreaResult(
        key="walls",
        name=u"Wände",
        norm_ref="ASR A3.4 (rein informativ)",
        height=None,
        em=em_w, emin=emin_w, emax=emax_w, u0=u0_w,
        target_em=0.0, target_u0=0.0,
        points_count=cnt_w, is_proposal=True, omitted=False,
        geometry_desc=u"Wandflächen (informativ)"
    )

    # Vertikale Beleuchtungsstärke Ev an 4 orthogonalen Blickrichtungen (ASR 6.2 Abs. 7 & Anhang 3)
    posture = getattr(settings, "work_posture", "sitting")
    ref_plane = ASR_REFERENCE_PLANES.get(posture, {})
    ref_z_v = ref_plane.get("ev")
    target_ev = float(getattr(settings, "target_ev", table_row.get("target_ev") or 0.0))

    if ref_z_v is None or posture == "traffic":
        ev_dict = {
            "directions": {},
            "ev_mean": 0.0,
            "target_ev": None,
            "work_posture": posture,
            "height": None,
            "is_compliant": True,
            "status": u"nicht festgelegt nach Tab. 1"
        }
        result.ev_results = ev_dict
    else:
        z_v = float(getattr(settings, "eval_height_v", ref_z_v))
        ev_dict = calculate_ev_4directions(
            result.points, active_luminaires, mf, z_v, patches, room_geometry, include_inter, indirect_method, result.em_indirect
        )
        ev_dict["target_ev"] = target_ev
        ev_dict["work_posture"] = posture
        ev_dict["height"] = z_v
        ev_dict["is_compliant"] = (ev_dict["ev_mean"] >= target_ev) if target_ev > 0 else True
        result.ev_results = ev_dict
        if target_ev > 0 and not ev_dict["is_compliant"]:
            result.warnings.append(
                u"Warnung nach ASR A3.4 Anhang 3 (Bemerkungen): Mittlere vertikale Beleuchtungsstärke Ev={:.1f} lx unterschreitet Sollwert von {:.1f} lx.".format(
                    ev_dict["ev_mean"], target_ev
                )
            )

