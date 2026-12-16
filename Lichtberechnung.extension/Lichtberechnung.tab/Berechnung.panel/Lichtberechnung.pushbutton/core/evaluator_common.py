# -*- coding: utf-8 -*-
"""
Common normative evaluation helpers, area metrics, and profile comparison.
"""

from .direct import calculate_direct_contribution
from .radiosity import compute_radiosity_indirect_on_points
from .evaluator_ev import calculate_ev_4directions


def evaluate_grid_compliance(result, profile):
    """
    Checks grid spacing and cell aspect ratio compliance (EN 12464-1:2021 5.4).
    """
    if profile and hasattr(profile, "last_grid_info") and profile.last_grid_info:
        result.grid_info = dict(profile.last_grid_info)
        cs = getattr(profile, "custom_spacing", None)
        if cs is not None and cs > 0.0:
            result.warnings.append(
                u"Eigenes Raster ({:.2f} m) statt Normraster nach EN 12464-1:2021 5.4: Emin und U0 sind nicht direkt "
                u"mit dem Normnachweis und anderen Programmen (z. B. DIALux) vergleichbar. Für den Nachweis das Raster "
                u"auf automatisch stellen.".format(cs)
            )
        if not profile.last_grid_info.get("delta_le_p", True):
            result.warnings.append(
                u"Hinweis nach EN 12464-1:2021 5.4: Rasterabstand Delta ({:.2f} m) ist größer als maximale Schrittweite p ({:.2f} m) infolge Rundung ('nearest').".format(
                    profile.last_grid_info.get("delta_y", profile.last_grid_info.get("delta_x", 0.0)),
                    profile.last_grid_info.get("p", 0.0)
                )
            )
        if not profile.last_grid_info.get("is_cell_ratio_compliant", True):
            result.warnings.append(
                u"Hinweis nach EN 12464-1:2021 5.4: Zellseitenverhältnis ({:.2f}) liegt außerhalb des zulässigen Bereichs 0.5 bis 2.0.".format(
                    profile.last_grid_info.get("cell_ratio", 1.0)
                )
            )


def evaluate_spacing_resonance(result, active_luminaires):
    """
    Checks luminaire spacing resonance with calculation grid (EN 12464-1:2021 5.4).
    """
    delta_x = result.grid_info.get("delta_x")
    delta_y = result.grid_info.get("delta_y")
    if delta_x and delta_y and len(active_luminaires) >= 2:
        dx_diffs = []
        dy_diffs = []
        for i in range(len(active_luminaires)):
            for j in range(i + 1, len(active_luminaires)):
                dx = abs(active_luminaires[i].x - active_luminaires[j].x)
                dy = abs(active_luminaires[i].y - active_luminaires[j].y)
                if dx > 0.10:
                    dx_diffs.append(dx)
                if dy > 0.10:
                    dy_diffs.append(dy)
        min_dx_lum = min(dx_diffs) if dx_diffs else None
        min_dy_lum = min(dy_diffs) if dy_diffs else None
        if min_dx_lum is not None and abs(min_dx_lum - delta_x) <= max(0.05, 0.05 * delta_x):
            sp_warn = u"Warnung nach EN 12464-1:2021 5.4: Rasterabstand Delta_x ({:.2f} m) stimmt mit Leuchtenabstand ({:.2f} m) überein (Resonanzgefahr). Rasterabstand sollte nicht mit Leuchtenabstand übereinstimmen.".format(delta_x, min_dx_lum)
            result.spacing_warnings.append(sp_warn)
            result.warnings.append(sp_warn)
        if min_dy_lum is not None and abs(min_dy_lum - delta_y) <= max(0.05, 0.05 * delta_y):
            sp_warn = u"Warnung nach EN 12464-1:2021 5.4: Rasterabstand Delta_y ({:.2f} m) stimmt mit Leuchtenabstand ({:.2f} m) überein (Resonanzgefahr). Rasterabstand sollte nicht mit Leuchtenabstand übereinstimmen.".format(delta_y, min_dy_lum)
            result.spacing_warnings.append(sp_warn)
            result.warnings.append(sp_warn)


def evaluate_reflectance_ranges(result, settings):
    """
    Checks whether room surface reflectances are within normative recommendations (EN 12464-1:2021 5.2.2).
    """
    rho_c = getattr(settings, "rho_ceiling", 0.70)
    if rho_c < 0.70 - 1e-4 or rho_c > 0.90 + 1e-4:
        ref_msg = u"Hinweis nach EN 12464-1:2021 5.2.2: Deckenreflexionsgrad rho_ceiling={:.2f} liegt außerhalb der Empfehlung (0.70 - 0.90).".format(rho_c)
        result.reflectance_warnings.append(ref_msg)
        result.warnings.append(ref_msg)
    rho_w = getattr(settings, "rho_walls", 0.50)
    if rho_w < 0.50 - 1e-4 or rho_w > 0.80 + 1e-4:
        ref_msg = u"Hinweis nach EN 12464-1:2021 5.2.2: Wandreflexionsgrad rho_walls={:.2f} liegt außerhalb der Empfehlung (0.50 - 0.80).".format(rho_w)
        result.reflectance_warnings.append(ref_msg)
        result.warnings.append(ref_msg)
    rho_f = getattr(settings, "rho_floor", 0.20)
    if rho_f < 0.20 - 1e-4 or rho_f > 0.60 + 1e-4:
        ref_msg = u"Hinweis nach EN 12464-1:2021 5.2.2: Bodenreflexionsgrad rho_floor={:.2f} liegt außerhalb der Empfehlung (0.20 - 0.60).".format(rho_f)
        result.reflectance_warnings.append(ref_msg)
        result.warnings.append(ref_msg)


def evaluate_secondary_area(area_points, active_luminaires, mf, patches,
                            room_geometry, include_inter, indirect_method, default_e_ind):
    """
    Calculates direct and indirect illuminance for secondary evaluation areas
    (surrounding band, background floor, ceiling, walls) and computes metrics.
    """
    if not area_points:
        return 0.0, 0.0, 0.0, 0.0, 0

    # Direct contribution
    for pt in area_points:
        pt_normal = getattr(pt, "normal", (0.0, 0.0, 1.0))
        for lum in active_luminaires:
            c = calculate_direct_contribution(pt, lum, normal=pt_normal, maintenance_factor=mf)
            if c > 0.0:
                pt.add_contribution(lum.id, c)

    # Indirect contribution
    if not include_inter or indirect_method == "none":
        for pt in area_points:
            pt.set_indirect_illuminance(0.0)
    elif patches and indirect_method == "radiosity":
        outer_poly = getattr(room_geometry, "outer_boundary", None)
        e_inds = compute_radiosity_indirect_on_points(area_points, patches, outer_poly)
        for pt, eind in zip(area_points, e_inds):
            pt.set_indirect_illuminance(eind)
    else:
        for pt in area_points:
            pt.set_indirect_illuminance(default_e_ind)

    vals = [p.illuminance for p in area_points]
    areas = [getattr(p, "cell_area", 1.0) for p in area_points]
    tot_a = sum(areas)
    if tot_a > 1e-6:
        em = sum(v * a for v, a in zip(vals, areas)) / tot_a
    else:
        em = sum(vals) / float(len(vals))
    emin = min(vals)
    emax = max(vals)
    u0 = (emin / em) if em > 1e-6 else 0.0
    return em, emin, emax, u0, len(area_points)


def compare_normative_profiles(result, room_geometry, active_luminaires, mf,
                               patches, include_inter, indirect_method):
    """
    CLASSIFICATION: NORMATIV / INFORMATIV (Gegenüberstellung EN 12464-1:2021 vs. ASR A3.4:2023)
    STATUS: VERIFIZIERT
    Vergleicht Kennwerte der Beleuchtung zwischen EN 12464-1 (Tab. 34 Ref. 34.2)
    und ASR A3.4 (Anhang 3 Ref. 4.2).
    """
    task_area = result.evaluation_areas.get("task")
    surr_area = result.evaluation_areas.get("surrounding")
    bg_area = result.evaluation_areas.get("background")
    ceil_area = result.evaluation_areas.get("ceiling")
    wall_area = result.evaluation_areas.get("walls")

    task_em = task_area.em if task_area else result.em
    task_emin = task_area.emin if task_area else result.emin
    task_u0 = task_area.u0 if task_area else result.u0

    surr_em = surr_area.em if surr_area else 0.0
    surr_emin = surr_area.emin if surr_area else 0.0
    surr_u0 = surr_area.u0 if surr_area else 0.0

    bg_em = bg_area.em if bg_area and not bg_area.omitted else 0.0
    bg_u0 = bg_area.u0 if bg_area and not bg_area.omitted else 0.0

    ceil_em = ceil_area.em if ceil_area and not ceil_area.omitted else 0.0
    ceil_u0 = ceil_area.u0 if ceil_area and not ceil_area.omitted else 0.0

    wall_em = wall_area.em if wall_area and not wall_area.omitted else 0.0
    wall_u0 = wall_area.u0 if wall_area and not wall_area.omitted else 0.0

    # Zylindrische Beleuchtungsstärke Em,z (EN 12464-1:2021 5.6.2 & Tab. 34.2)
    # und vertikale Beleuchtungsstärke Ev (ASR A3.4 6.2 Abs. 7 & Anhang 3)
    posture = getattr(result, "work_posture", "sitting")
    z_v = 1.60 if posture == "standing" else 1.20

    cyl_area = result.evaluation_areas.get("cylindrical")
    if cyl_area:
        em_z_val = cyl_area.em
    elif getattr(result, "em_cylindrical", None) is not None:
        em_z_val = result.em_cylindrical
    elif result.ev_results and "ev_mean" in result.ev_results and result.ev_results["ev_mean"] > 0:
        em_z_val = result.ev_results["ev_mean"]
    else:
        ev_data = calculate_ev_4directions(
            result.points, active_luminaires, mf, z_v, patches,
            room_geometry, include_inter, indirect_method, result.em_indirect
        )
        em_z_val = ev_data.get("ev_mean", 0.0)

    ev_val = em_z_val
    target_em_z = 150.0  # EN Tab. 34.2 normative Anforderung nach 5.6.2
    target_ev = 175.0    # ASR Anhang 3 Ref. 4.2 (ANNAHME)

    en_task_ok = (task_em >= 500.0 - 1e-4) and (task_u0 >= 0.60 - 1e-4)
    en_surr_ok = (surr_em >= 300.0 - 1e-4) and (surr_u0 >= 0.40 - 1e-4)
    en_bg_ok = (bg_em >= 100.0 - 1e-4) and (bg_u0 >= 0.10 - 1e-4) if bg_area and not bg_area.omitted else True
    en_ceil_ok = (ceil_em >= 100.0 - 1e-4) and (ceil_u0 >= 0.10 - 1e-4) if ceil_area else True
    en_wall_ok = (wall_em >= 150.0 - 1e-4) and (wall_u0 >= 0.10 - 1e-4) if wall_area else True
    en_z_ok = (em_z_val >= target_em_z - 1e-4)
    en_all_ok = en_task_ok and en_surr_ok and en_bg_ok and en_ceil_ok and en_wall_ok and en_z_ok

    asr_task_ok = (task_em >= 500.0 - 1e-4) and (task_emin >= 0.60 * task_em - 1e-4)
    asr_surr_ok = (surr_em >= 300.0 - 1e-4) and (surr_emin >= 0.50 * surr_em - 1e-4)
    asr_ev_ok = (ev_val >= target_ev - 1e-4)
    asr_all_ok = asr_task_ok and asr_surr_ok and asr_ev_ok

    return {
        "profiles": ["EN 12464-1:2021", "ASR A3.4:2023"],
        "reference_en": "Tabelle 34, Zeile 34.2 (Schreiben, Tippen, Datenverarbeitung)",
        "reference_asr": "Anhang 3, Zeile 4.2 (Schreiben, Lesen, Datenverarbeitung)",
        "en_all_compliant": en_all_ok,
        "asr_all_compliant": asr_all_ok,
        "table": [
            {
                "area": u"Bereich des Arbeitsplatzes / Teilfläche",
                "actual": u"Em={:.1f} lx, Emin={:.1f} lx, U0={:.3f}".format(task_em, task_emin, task_u0),
                "en_12464": u"Em >= 500 lx, U0 >= 0.60",
                "en_compliant": en_task_ok,
                "asr_a3_4": u"Em >= 500 lx, Emin >= 0.6*Em (U0 >= 0.60)",
                "asr_compliant": asr_task_ok
            },
            {
                "area": u"Unmittelbarer Umgebungsbereich",
                "actual": u"Em={:.1f} lx, Emin={:.1f} lx, U0={:.3f}".format(surr_em, surr_emin, surr_u0),
                "en_12464": u"Em >= 300 lx, U0 >= 0.40",
                "en_compliant": en_surr_ok,
                "asr_a3_4": u"Em >= 300 lx, Emin >= 0.5*Em (U0 >= 0.50)",
                "asr_compliant": asr_surr_ok
            },
            {
                "area": u"Hintergrundbereich",
                "actual": u"Em={:.1f} lx, U0={:.3f}".format(bg_em, bg_u0) if bg_area and not bg_area.omitted else u"Entfällt",
                "en_12464": u"Em >= 100 lx, U0 >= 0.10",
                "en_compliant": en_bg_ok,
                "asr_a3_4": u"Entfällt (nicht definiert)",
                "asr_compliant": True
            },
            {
                "area": u"Decke",
                "actual": u"Em={:.1f} lx, U0={:.3f}".format(ceil_em, ceil_u0),
                "en_12464": u"Em >= 100 lx, U0 >= 0.10",
                "en_compliant": en_ceil_ok,
                "asr_a3_4": u"Informativ (kein Grenzwert)",
                "asr_compliant": True
            },
            {
                "area": u"Wände",
                "actual": u"Em={:.1f} lx, U0={:.3f}".format(wall_em, wall_u0),
                "en_12464": u"Em >= 150 lx, U0 >= 0.10",
                "en_compliant": en_wall_ok,
                "asr_a3_4": u"Informativ (kein Grenzwert)",
                "asr_compliant": True
            },
            {
                "area": u"Zylindrische Beleuchtungsstärke Em,z / Ev",
                "actual": u"Em,z / Ev,mean = {:.1f} lx (4 Richtungen, z={:.2f} m)".format(ev_val, z_v),
                "en_12464": u"Em,z >= 150 lx (5.6.2 Anforderung)",
                "en_compliant": en_z_ok,
                "asr_a3_4": u"Ev >= 175 lx (6.2 Abs. 7, Anhang 3 Bemerkung [ANNAHME])",
                "asr_compliant": asr_ev_ok
            }
        ],
        "differences": [
            u"ASR A3.4 fordert für den Umgebungsbereich nach 6.2 Abs. 5 eine Gleichmäßigkeit von Emin >= 0,5 * Em bzw. U0 >= 0.50 (EN 12464-1 5.3.4: U0 >= 0.40).",
            u"ASR A3.4 definiert keinen Hintergrundbereich (entfällt nach ASR vollständig).",
            u"ASR A3.4 stuft Decken- und Wandbeleuchtungsstärken als rein informativ ein (keine normative Grenzwertprüfung).",
            u"EN 12464-1 fordert nach 5.6.2 (Tab. 34.2) eine zylindrische Beleuchtungsstärke Em,z >= 150 lx als normative Anforderung (nicht nur Empfehlung).",
            u"ASR A3.4 fordert nach Anhang 3 (Ref. 4.2, ANNAHME) eine mittlere vertikale Beleuchtungsstärke Ev >= 175 lx in 4 orthogonalen Blickrichtungen auf Bezugshöhe nach Tab. 1 (1.20 m sitzend / 1.60 m stehend)."
        ]
    }

