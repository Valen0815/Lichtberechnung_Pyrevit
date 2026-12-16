# -*- coding: utf-8 -*-
"""
Calculation Engine for photometric point-by-point illuminance calculation.
Follows the fundamental inverse-square and cosine laws (CIE / DIN EN 12464-1).
Completely independent of Revit API. Target environment: CPython 3.12 (pyRevit CEngines / Standard Engine).
"""

import copy
import math
from .models import CalculationResult, CalculationPoint, CalculationSettings, effective_light_point_z
from .ceiling import resolve_ceiling_height, luminaires_above_ceiling
from .grid import generate_calculation_grid
from .ldt_parser import LDTParser
from .config import (DEFAULT_MF_ASSUMPTIONS, DEFAULT_EVALUATION_STANDARD,
                     DEFAULT_NORMATIVE_PROFILE, DEFAULT_WORK_POSTURE,
                     NORM_REQUIREMENTS_EN)
from .evaluator import evaluate_normative_compliance
from .evaluator_common import evaluate_secondary_area, compare_normative_profiles
from .evaluator_ev import calculate_ev_4directions
from .radiosity import RadiosityEngine, compute_radiosity_indirect_on_points
from .direct import calculate_direct_contribution
from .ugr import calculate_ugr
from .logger import log_warning

# [VERALTET - Re-Exports für externe Abwärtskompatibilität; bitte core.direct nutzen]
from .direct import (
    calculate_single_contribution,
    point_direct_illuminance,
    calculate_linear_luminaire_subsources
)


def _localize_room(room_geometry):
    """
    Returns (local_room, floor_z): a shallow copy of the room whose floor lies at z = 0.

    All sub-modules (grid, radiosity, UGR, wall/ceiling/task areas) work in a room
    coordinate system with the floor at z = 0 and the ceiling at z = room height.
    Revit delivers absolute world heights (level elevation + offset), so the
    calculation is performed in this local frame.
    """
    floor_z = float(getattr(room_geometry, "level_elevation", 0.0) or 0.0)
    local_room = copy.copy(room_geometry)
    local_room.level_elevation = 0.0
    return local_room, floor_z


def _localize_luminaires(luminaires, floor_z):
    """
    Returns shallow copies of the luminaires with z relative to the floor.
    The caller's luminaire objects are never modified by the calculation.
    """
    local = []
    for lum in luminaires or []:
        c = copy.copy(lum)
        c.z = effective_light_point_z(lum) - floor_z
        local.append(c)
    return local


class LightingEngine(object):
    """
    Orchestrates grid generation, photometric evaluation for all luminaires,
    and statistical result computation.
    """

    @classmethod
    def calculate(cls, room_geometry, luminaires, settings=None, progress_callback=None):
        """
        Executes complete photometric calculation for a room.

        The input objects are not modified. Internally the calculation runs in the
        room coordinate system (floor at z = 0); points and luminaires of the
        returned result are given in world coordinates again.

        :param room_geometry: RoomGeometry instance
        :param luminaires: list of Luminaire instances
        :param settings: CalculationSettings instance (or default if None)
        :param progress_callback: optional callable fn(percent_int, message_str)
        :return: CalculationResult instance
        """
        if settings is None:
            settings = CalculationSettings()

        world_room = room_geometry
        # Deckenhöhe (manuell > Raumparameter > Decke/Rohdecke im Modell > Leuchten > Revit-Raum)
        ceiling_h, ceiling_src, ceiling_label = resolve_ceiling_height(
            world_room, luminaires, getattr(settings, "ceiling_height", None))
        room_geometry, floor_z = _localize_room(world_room)
        room_geometry.height = ceiling_h
        luminaires = _localize_luminaires(luminaires, floor_z)

        if progress_callback:
            progress_callback(10, u"Berechnungsraster wird erzeugt...")

        # 1. Generate calculation grid on the working plane
        profile = getattr(settings, "grid_profile", None)
        points = generate_calculation_grid(
            room_geometry,
            grid_spacing=settings.grid_spacing,
            calc_height=settings.calc_height,
            wall_zone_offset=settings.wall_zone_offset,
            grid_profile=profile
        )

        if not points:
            # Fallback if room has no valid points (e.g. tiny room or large spacing)
            min_x, min_y, max_x, max_y = room_geometry.bounding_box
            cx = (min_x + max_x) * 0.5
            cy = (min_y + max_y) * 0.5
            points = [CalculationPoint(cx, cy, settings.calc_height, is_inside=True)]

        if progress_callback:
            progress_callback(25, u"{} Berechnungspunkte ermittelt. Photometrie prüfen...".format(len(points)))

        # 2. Check and prepare luminaire photometrics (excluding disabled fixtures)
        active_luminaires = []
        has_synthetic = False
        synthetic_count = 0
        synthetic_types = []
        room_h = float(getattr(room_geometry, "height", 2.80)) if room_geometry else 2.80

        for lum in luminaires:
            if getattr(lum, "is_disabled", False):
                continue
            if not lum.has_photometric_data:
                # Use synthetic downlight fallback if no photometric file was linked
                lum.photometric_data = LDTParser.create_synthetic_downlight(
                    flux=lum.luminous_flux or 3000.0,
                    name=u"Fallback: " + (lum.type_name or u"Leuchte")
                )
            if getattr(lum.photometric_data, "is_synthetic", False):
                # Ersatzphotometrie (hier erzeugt oder bereits in der UI zugewiesen)
                has_synthetic = True
                synthetic_count += 1
                label = u"{} : {}".format(lum.family_name or u"?", lum.type_name or u"?")
                if not lum.luminous_flux:
                    label += u" (kein Lichtstrom, 3000 lm angenommen)"
                if label not in synthetic_types:
                    synthetic_types.append(label)
            # If luminaire is marked suspended with suspension_distance and placed at ceiling:
            if getattr(lum, "mounting", "flush_ceiling") == "suspended":
                s_dist = getattr(lum, "suspension_distance", 0.0)
                if s_dist > 0.0 and lum.z >= room_h - 1e-4:
                    lum.z = room_h - s_dist
            active_luminaires.append(lum)

        # 3. Point-by-point direct calculation
        if getattr(settings, "maintenance_factor", None) is None:
            mf = 1.0
            is_initial = True
        else:
            mf = float(settings.maintenance_factor)
            is_initial = False

        num_points = len(points)
        diag_warnings = []

        # Quantify upward flux and check mounting / ceiling clearance (Phase 2j Punkt 1)
        total_unassigned_flux_mf = 0.0
        unassigned_details = []

        for lum in active_luminaires:
            dist_to_ceiling = room_h - lum.z
            upward_frac = 0.0
            if lum.has_photometric_data:
                dff_val = getattr(lum.photometric_data, "dff", 100.0)
                upward_frac = max(0.0, (100.0 - dff_val) / 100.0)

            nom_flux = lum.luminous_flux or (lum.photometric_data.luminous_flux if lum.has_photometric_data else 1000.0)
            upward_flux_nom = nom_flux * upward_frac
            upward_flux_mf = upward_flux_nom * mf

            is_unassigned = (getattr(lum, "mounting", "flush_ceiling") == "flush_ceiling") or (dist_to_ceiling < 0.01)
            if is_unassigned and upward_frac > 0.0:
                total_unassigned_flux_mf += upward_flux_mf
                unassigned_details.append({
                    "luminaire_id": lum.id,
                    "luminaire_type": lum.type_name,
                    "luminous_flux_nominal": nom_flux,
                    "luminous_flux_with_mf": nom_flux * mf,
                    "upward_fraction_pct": upward_frac * 100.0,
                    "unassigned_flux_nominal": upward_flux_nom,
                    "unassigned_flux_with_mf": upward_flux_mf,
                    "mounting": getattr(lum, "mounting", "flush_ceiling"),
                    "dist_to_ceiling": dist_to_ceiling
                })

            if dist_to_ceiling < 0.01 and upward_frac > 0.01:
                warn_msg = (
                    u"Warnung: Leuchte '{}' ({}) liegt weniger als 0.01 m unter der Decke (Abstand {:.3f} m) "
                    u"bei einem Aufwärtslichtanteil von {:.2f} %. "
                    u"Der Aufwärtslichtanteil ({:.1f} lm bei f_m={:.2f}) wird auf der Deckenebene nicht verteilt (mounting='{}')."
                ).format(lum.id, lum.type_name, dist_to_ceiling, upward_frac * 100.0, upward_flux_mf, mf, getattr(lum, "mounting", "flush_ceiling"))
                diag_warnings.append(warn_msg)

        def _warn_collector(msg):
            # Nahfeld-Hinweise je Punkt werden unten zu einer Meldung je Raum zusammengefasst
            if msg.startswith(u"Nahfeld-Warnung"):
                return
            if msg not in diag_warnings:
                diag_warnings.append(msg)

        near_points = 0
        near_min_r = None
        near_lums = set()
        for idx, pt in enumerate(points):
            pt_normal = getattr(pt, "normal", (0.0, 0.0, 1.0))
            pt_near = False
            for lum in active_luminaires:
                contrib = calculate_direct_contribution(
                    pt, lum, normal=pt_normal, maintenance_factor=mf, warn_callback=_warn_collector
                )
                if contrib > 0.0:
                    pt.add_contribution(lum.id, contrib)
                    valid, _ratio = lum.check_point_source_validity(pt)
                    if not valid:
                        pt_near = True
                        near_lums.add(lum.id)
                        r_near = math.sqrt((pt.x - lum.x) ** 2 + (pt.y - lum.y) ** 2 + (pt.z - lum.z) ** 2)
                        if near_min_r is None or r_near < near_min_r:
                            near_min_r = r_near
            if pt_near:
                near_points += 1

            if progress_callback and (idx % max(1, num_points // 10) == 0 or idx == num_points - 1):
                pct = 30 + int(60.0 * (idx + 1) / float(num_points))
                progress_callback(pct, u"Berechne Punkt {} von {}...".format(idx + 1, num_points))

        if near_points > 0:
            diag_warnings.append(
                u"Hinweis (Näherung): An {} von {} Rasterpunkten ist der Abstand zu einer Leuchte kleiner als das 5-fache "
                u"ihrer größten leuchtenden Abmessung ({} Leuchte(n), kleinster Abstand {:.2f} m). "
                u"Die Punktquellen-Näherung ist dort ungenauer.".format(near_points, num_points, len(near_lums), near_min_r))

        # 3b. Calculate diffuse indirect illuminance from room interreflections
        include_inter = getattr(settings, "include_interreflections", True)
        indirect_method = getattr(settings, "indirect_method", "radiosity")
        patches = []
        if not include_inter:
            for pt in points:
                pt.set_indirect_illuminance(0.0)
        elif indirect_method == "legacy_split_flux":
            e_indirect = cls.calculate_indirect_indirect_illuminance(room_geometry, active_luminaires, settings) if hasattr(cls, "calculate_indirect_indirect_illuminance") else cls.calculate_indirect_illuminance(room_geometry, active_luminaires, settings)
            for pt in points:
                pt.set_indirect_illuminance(e_indirect)
        else:
            # Radiosity / Flux-Transfer engine (FACHLICH-STANDARD)
            if progress_callback:
                progress_callback(85, u"Berechne Interreflexionen (Radiosity / Flux-Transfer)...")
            _mean_ind, patches = RadiosityEngine.calculate_interreflections(
                room_geometry, active_luminaires, settings, points
            )

        if progress_callback:
            progress_callback(95, u"Berechne statistische Kennwerte (Em, Emin, Emax, U0)...")

        # 4. Result evaluation
        result = CalculationResult(room_geometry, settings, active_luminaires, points)
        result.ceiling_source = ceiling_src
        result.ceiling_label = ceiling_label
        above = luminaires_above_ceiling(active_luminaires, ceiling_h)
        if above:
            result.warnings.append(
                u"{} Leuchte(n) liegen über der Deckenhöhe {:.2f} m ({}), höchste um {:.2f} m. Modell bzw. "
                u"Deckenhöhe prüfen.".format(len(above), ceiling_h, ceiling_label,
                                           max(l.z for l in above) - ceiling_h))
        result.patch_count = len(patches)
        result.radiosity_patches = patches
        result.indirect_method = indirect_method if include_inter else "none"
        result.has_synthetic_fallback = has_synthetic
        result.evaluation_standard = getattr(settings, "evaluation_standard", DEFAULT_EVALUATION_STANDARD)
        result.normative_profile = getattr(settings, "normative_profile", DEFAULT_NORMATIVE_PROFILE)
        result.work_posture = getattr(settings, "work_posture", DEFAULT_WORK_POSTURE)
        result.is_initial_value = is_initial
        if is_initial:
            result.warnings.append(
                u"Berechnung ohne Wartungsfaktor erfolgt als Neuwert (E_i). Für normativen Nachweis ist ein Wartungsfaktor f_m anzugeben."
            )
        result.f_m = mf if not is_initial else None
        result.f_m_assumptions = getattr(settings, "mf_assumptions", DEFAULT_MF_ASSUMPTIONS)
        result.unassigned_upward_flux = total_unassigned_flux_mf
        result.unassigned_flux_details = unassigned_details


        # 4a-d. Normative evaluation and multi-area compliance
        evaluate_normative_compliance(
            result, room_geometry, active_luminaires, settings,
            mf, patches, include_inter, indirect_method, profile
        )

        # 4e. Blendungsbewertung UGR (CIE 117 / EN 12464-1 4.6)
        try:
            _nrow = getattr(settings, "norm_table_row", None)
            _prof = getattr(settings, "normative_profile", "EN12464-1:2021")
            _req = NORM_REQUIREMENTS_EN.get(_nrow, {}) if _prof != "ASR_A3.4" else {}
            result.ugr = calculate_ugr(
                room_geometry, active_luminaires, settings, mf, patches, include_inter,
                indirect_method, result.em_indirect, limit=_req.get("rug_l")
            )
            if result.ugr.get("available") and result.ugr.get("met") is False:
                result.warnings.append(
                    u"UGR-Grenzwert überschritten: UGR_max = {:.1f} > UGR_L = {:.0f}.".format(
                        result.ugr["max"], result.ugr["limit"])
                )
        except Exception as ex:
            log_warning(u"UGR-Berechnung fehlgeschlagen: {}".format(ex))
            result.ugr = {"available": False, "notes": [u"UGR-Berechnung fehlgeschlagen: {}".format(ex)]}

        if has_synthetic:
            result.verification_valid = False
            result.synthetic_luminaire_types = list(synthetic_types)
            result.warnings.insert(0,
                u"NICHT NACHWEISFÄHIG: Für {} Leuchte(n) liegt keine LDT/IES-Datei vor. Es wurde eine "
                u"synthetische Ersatz-Lichtverteilung verwendet (Lichtstrom ggf. pauschal 3000 lm). "
                u"Betroffene Typen: {}. Das Ergebnis ist nur eine Grobabschätzung.".format(
                    synthetic_count, u"; ".join(synthetic_types))
            )
        result.requirements_verified = bool(getattr(settings, "requirements_verified", True))
        if not result.requirements_verified:
            result.warnings.append(
                u"Anforderungswerte für Raumtyp '{}' sind Vorschlagswerte und noch nicht gegen den "
                u"Normtext geprüft (data/requirements_en_12464_1_2021.json, 'verified').".format(
                    getattr(settings, "room_type", u""))
            )
        for dw in diag_warnings:
            result.warnings.append(dw)

        # 5. Back to world coordinates (heights relative to the floor -> absolute)
        cls._restore_world_frame(result, world_room, floor_z)

        if progress_callback:
            progress_callback(100, u"Berechnung abgeschlossen.")

        return result

    @staticmethod
    def _restore_world_frame(result, world_room, floor_z):
        """
        Re-anchors a result computed in the local room frame to world coordinates:
        working-plane points and luminaires get their absolute height back and the
        result references the original room geometry (with its level elevation).
        Radiosity patches and secondary evaluation areas stay in the room frame.
        """
        if abs(floor_z) > 1e-9:
            for pt in result.points:
                pt.z += floor_z
            for lum in result.luminaires:
                lum.z += floor_z
        # Weltgeometrie mit der verwendeten Deckenhöhe (Bericht und Speicherung zeigen diese Höhe)
        world = world_room
        used_h = getattr(result, "room_height", world_room.height)
        if abs(float(used_h) - float(world_room.height)) > 1e-9:
            world = copy.copy(world_room)
            world.height = used_h
        result.geometry = world
        result.room_geometry = world
        result.level_elevation = floor_z

    @classmethod
    def _evaluate_secondary_area(cls, *args, **kwargs):
        return evaluate_secondary_area(*args, **kwargs)

    @classmethod
    def _calculate_ev_4directions(cls, *args, **kwargs):
        return calculate_ev_4directions(*args, **kwargs)

    @classmethod
    def _compare_normative_profiles(cls, *args, **kwargs):
        return compare_normative_profiles(*args, **kwargs)

    @classmethod
    def calculate_indirect_illuminance(cls, room_geometry, luminaires, settings):
        """
        CLASSIFICATION: NÄHERUNG (CIE 52 / Sumpner Split-Flux-Verfahren für ideal diffusen Raum)
        Calculates diffuse indirect illuminance (E_ind) resulting from room surface
        interreflections according to the CIE / LiTG Split-Flux method.
        
        Considers floor area, ceiling area, wall area, surface reflectances
        (rho_ceiling, rho_walls, rho_floor), luminaire flux, and maintenance factor.
        """
        if not getattr(settings, "include_interreflections", True):
            return 0.0

        area_floor = max(1.0, float(room_geometry.area))
        area_ceiling = area_floor
        height = max(1.0, float(getattr(room_geometry, "height", 2.80)))
        perim = getattr(room_geometry, "perimeter", 4.0 * math.sqrt(area_floor))
        area_walls = max(1.0, perim * height)

        area_total = area_floor + area_ceiling + area_walls

        # Reflectances (clamped between 0.0 and 0.95)
        rho_c = max(0.0, min(0.95, float(getattr(settings, "rho_ceiling", 0.70))))
        rho_w = max(0.0, min(0.95, float(getattr(settings, "rho_walls", 0.50))))
        rho_f = max(0.0, min(0.95, float(getattr(settings, "rho_floor", 0.20))))

        # Weighted average room reflectance (mittlerer Raumreflexionsgrad)
        rho_bar = (rho_c * area_ceiling + rho_w * area_walls + rho_f * area_floor) / area_total
        rho_bar = max(0.05, min(0.95, rho_bar))

        mf = max(0.1, float(getattr(settings, "maintenance_factor", 0.80)))

        # Sum of luminous fluxes and downward fractions
        total_downward_flux = 0.0
        total_upward_flux = 0.0

        for lum in luminaires:
            flux = lum.luminous_flux
            if flux is None or flux <= 0.0:
                if lum.has_photometric_data and lum.photometric_data.luminous_flux:
                    flux = lum.photometric_data.luminous_flux
                else:
                    flux = 3000.0

            # Downward fraction (DFF)
            if lum.has_photometric_data and hasattr(lum.photometric_data, "dff") and lum.photometric_data.dff is not None:
                dff_raw = float(lum.photometric_data.dff)
                dff = max(0.0, min(1.0, dff_raw / 100.0 if dff_raw > 1.0 else dff_raw))
            else:
                dff = 0.95
                if lum.has_photometric_data:
                    gamma_max = lum.photometric_data.gamma_angles[-1] if lum.photometric_data.gamma_angles else 90.0
                    if gamma_max <= 90.0 + 1e-3:
                        dff = 1.0
                    else:
                        dff = 0.90

            if not lum.emit_downwards:
                dff = 0.0

            total_downward_flux += flux * dff * mf
            total_upward_flux += flux * (1.0 - dff) * mf

        # Direct light fraction that hits floor vs walls
        k_room = area_floor / max(1.0, height * (perim * 0.25))
        dr = max(0.35, min(0.85, 0.40 + 0.15 * math.log(max(0.5, k_room) + 1.0)))

        flux_on_floor = total_downward_flux * dr
        flux_on_walls = total_downward_flux * (1.0 - dr)
        flux_on_ceiling = total_upward_flux

        # First-reflected flux from primary room boundaries (Erstreflektierter Lichtstrom)
        phi_1 = (flux_on_floor * rho_f) + (flux_on_walls * rho_w) + (flux_on_ceiling * rho_c)

        # CIE / Sumpner interreflection formula
        e_indirect = phi_1 / (area_total * (1.0 - rho_bar))

        return max(0.0, e_indirect)

