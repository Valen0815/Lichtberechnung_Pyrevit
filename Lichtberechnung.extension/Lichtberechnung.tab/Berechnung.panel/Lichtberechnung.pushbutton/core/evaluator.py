# -*- coding: utf-8 -*-
"""
Normative Evaluator for lighting calculations (DIN EN 12464-1:2021 & ASR A3.4:2023).
Main orchestrator for normative evaluation.

Individual responsibilities are modularized in:
- core.evaluator_common: Shared compliance helpers, area metrics, and profile comparison.
- core.evaluator_ev: 4-direction vertical & cylindrical illuminance quadrature.
- core.evaluator_en: DIN EN 12464-1:2021 multi-area profile evaluation.
- core.evaluator_asr: ASR A3.4:2023 multi-area profile evaluation.
"""

from .evaluator_common import (
    evaluate_grid_compliance,
    evaluate_spacing_resonance,
    evaluate_reflectance_ranges,
    compare_normative_profiles
)
from .evaluator_en import evaluate_normative_areas_en
from .evaluator_asr import evaluate_normative_areas_asr


def evaluate_normative_compliance(result, room_geometry, active_luminaires, settings,
                                  mf, patches, include_inter, indirect_method, profile):
    """
    Main orchestrator for normative evaluation (grid checks, spacing resonance,
    reflectance checks, area evaluation per profile, and profile comparison).
    """
    # 1. Grid info & compliance checks (EN 12464-1:2021 5.4)
    evaluate_grid_compliance(result, profile)

    # 2. Luminaire spacing resonance check (EN 12464-1:2021 5.4)
    evaluate_spacing_resonance(result, active_luminaires)

    # 3. Reflectance range check (EN 12464-1:2021 5.2.2)
    evaluate_reflectance_ranges(result, settings)

    # 4. Multi-area calculation according to normative profile
    norm_profile = getattr(settings, "normative_profile", "EN12464-1:2021")
    if norm_profile == "ASR_A3.4":
        evaluate_normative_areas_asr(
            result, room_geometry, active_luminaires, settings,
            mf, patches, include_inter, indirect_method, profile
        )
    else:
        evaluate_normative_areas_en(
            result, room_geometry, active_luminaires, settings,
            mf, patches, include_inter, indirect_method, profile
        )

    # 5. Profilvergleich Option (EN 12464-1 vs ASR A3.4)
    if getattr(settings, "compare_profiles", False):
        result.profile_comparison = compare_normative_profiles(
            result, room_geometry, active_luminaires, mf, patches, include_inter, indirect_method
        )
