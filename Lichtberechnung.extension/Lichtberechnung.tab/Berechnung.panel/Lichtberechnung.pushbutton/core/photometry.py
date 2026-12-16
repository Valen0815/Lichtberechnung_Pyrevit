# -*- coding: utf-8 -*-
"""
core/photometry.py
Photometric data structures, symmetry folding, 2D angular interpolation,
and spherical luminous flux integration.
Zero dependencies on Autodesk Revit API.
Target environment: CPython 3.12 (pyRevit CEngines / Standard Engine).
"""

import math
import bisect


class PhotometricData(object):
    """
    Encapsulates parsed photometric distribution data (e.g. from EULUMDAT / LDT).
    Includes C-planes, Gamma angles, intensity matrices, symmetry handling,
    and 2D angular interpolation.
    """

    def __init__(self, file_path=u"", luminaire_name=u"", symmetry=0,
                 mc=1, dc=0.0, ng=1, dg=0.0,
                 c_planes=None, gamma_angles=None,
                 intensity_matrix=None,
                 luminous_flux=1000.0, lorl=100.0, conversion_factor=1.0,
                 is_cd_per_klm=True, dff=100.0,
                 luminous_length=0.0, luminous_width=0.0, luminous_height=0.0,
                 ityp=1, wattage=0.0, c_all=None, luminaire_number=u"",
                 luminous_height_c0=0.0, luminous_height_c90=0.0,
                 luminous_height_c180=0.0, luminous_height_c270=0.0,
                 longitudinal_c_plane=90.0, luminaire_height=0.0):
        """
        :param symmetry: 0=no symmetry, 1=rotational (axis), 2=plane C0-C180,
                         3=plane C90-C270, 4=quadrant C0-C90
        :param c_planes: list of C angles in degrees [c0, c1, ...]
        :param gamma_angles: list of Gamma angles in degrees [g0, g1, ...]
        :param intensity_matrix: dict mapping (c_angle, gamma_angle) -> float intensity
        :param luminous_flux: rated lamp flux in lumens
        :param lorl: light output ratio in percent (e.g. 100.0)
        :param conversion_factor: multiplication factor
        :param is_cd_per_klm: True if intensities are given in cd/klm (standard LDT)
        :param dff: downward flux fraction in percent (e.g. 100.0)
        :param luminous_length: luminous length in mm
        :param luminous_width: luminous width in mm
        :param luminous_height: luminous height in mm
        :param luminaire_height: Höhe des Leuchtenkörpers in mm (LDT Zeile 15); Abstand Montagepunkt - Lichtpunkt
        :param ityp: luminaire type (1=point, 2=linear, 3=other)
        :param wattage: total electrical power in W
        :param c_all: full list of C-angles defined in header (e.g. 360 entries)
        :param luminaire_number: luminaire identification number from line 10
        :param longitudinal_c_plane: C-plane corresponding to luminaire longitudinal axis (default 90.0).
               CLASSIFICATION: ANNAHME (zu verifizieren) - In Ityp 2 (linear luminaires),
               longitudinal axis corresponds to C90-C270 plane by convention (EN 13032-1, Rayfront manual).
        """
        self.file_path = file_path
        self.luminaire_name = luminaire_name
        self.luminaire_number = luminaire_number
        self.ityp = int(ityp)
        self.symmetry = int(symmetry)
        self.isym = self.symmetry
        self.mc = int(mc)
        self.dc = float(dc)
        self.ng = int(ng)
        self.dg = float(dg)
        self.c_planes = [float(c) for c in (c_planes or [])]
        self.gamma_angles = [float(g) for g in (gamma_angles or [])]
        self.c_all = [float(c) for c in (c_all or [])] if c_all else list(self.c_planes)
        self.intensity_matrix = intensity_matrix or {}
        self.luminous_flux = float(luminous_flux) if luminous_flux else 1000.0
        self.lorl = float(lorl) if lorl else 100.0
        self.wattage = float(wattage)
        self.conversion_factor = float(conversion_factor) if conversion_factor else 1.0
        self.is_cd_per_klm = bool(is_cd_per_klm)
        self.dff = float(dff) if dff is not None else 100.0
        self.luminous_length = float(luminous_length)
        self.luminous_width = float(luminous_width)
        self.luminous_height = float(luminous_height)
        self.luminaire_height = float(luminaire_height or 0.0)
        # Leuchtende Seitenhöhen je C-Ebene (LDT). Nur wenn keine einzige angegeben ist (z. B. IES mit
        # einer Gesamthöhe), gilt luminous_height für alle vier Seiten. Eine explizite 0 bleibt 0.
        if any([luminous_height_c0, luminous_height_c90, luminous_height_c180, luminous_height_c270]):
            self.luminous_height_c0 = float(luminous_height_c0 or 0.0)
            self.luminous_height_c90 = float(luminous_height_c90 or 0.0)
            self.luminous_height_c180 = float(luminous_height_c180 or 0.0)
            self.luminous_height_c270 = float(luminous_height_c270 or 0.0)
        else:
            self.luminous_height_c0 = self.luminous_height_c90 = float(luminous_height or 0.0)
            self.luminous_height_c180 = self.luminous_height_c270 = float(luminous_height or 0.0)
        self.longitudinal_c_plane = float(longitudinal_c_plane)
        self.max_gamma = self.gamma_angles[-1] if self.gamma_angles else 90.0
        self.cos_max_gamma = math.cos(math.radians(min(90.0, self.max_gamma))) if self.max_gamma < 90.0 else 0.0

    @property
    def datenebenen(self):
        """Number of active photometric data planes in the candela matrix."""
        return len(self.c_planes)

    @property
    def datenwerte(self):
        """Total number of candela values in the photometric data matrix."""
        return len(self.intensity_matrix)

    def fold_c_angle(self, c_deg):
        """
        Folds azimuth angle C into the defined symmetry domain of this photometrics.
        Returns the folded C angle in degrees.
        """
        c = c_deg % 360.0
        if c < 0:
            c += 360.0

        if self.symmetry == 1:
            # Rotational symmetry around vertical axis (only C0)
            return 0.0

        elif self.symmetry == 2:
            # Symmetry to plane C0-C180 (C-planes defined from 0 to 180)
            if c > 180.0:
                c = 360.0 - c
            return c

        elif self.symmetry == 3:
            # Symmetry to plane C90-C270 (C-planes defined from 270 over 0 to 90)
            # The unmeasured symmetric half is (90, 270).
            # Quadrant 2 (90, 180]: mirror across C90-C270 is 180 - c in [0, 90]
            # Quadrant 3 (180, 270): mirror across C90-C270 is 540 - c in [270, 360)
            if 90.0 + 1e-4 < c <= 180.0:
                c = 180.0 - c
            elif 180.0 < c < 270.0 - 1e-4:
                c = 540.0 - c
            return c

        elif self.symmetry == 4:
            # Quadrant symmetry to planes C0-C180 and C90-C270 (C-planes defined from 0 to 90)
            if 90.0 < c <= 180.0:
                c = 180.0 - c
            elif 180.0 < c <= 270.0:
                c = c - 180.0
            elif c > 270.0:
                c = 360.0 - c
            return c

        # Symmetry 0: no symmetry (0 to 360)
        return c

    def get_intensity(self, c_deg, gamma_deg, target_flux=None):
        """
        Returns luminous intensity in Candela (cd) in direction (C, Gamma).
        Performs symmetry folding and bilinear interpolation on the 2D grid.
        Scales according to luminous flux.
        """
        if not self.gamma_angles or not self.intensity_matrix:
            return 0.0

        # Gamma must be >= 0
        gamma = max(0.0, float(gamma_deg))
        # If gamma is beyond the maximum defined gamma (e.g. > 90° for downward-only luminaire),
        # return 0.0 if not upper hemisphere (with small tolerance for float precision)
        if gamma > self.gamma_angles[-1] + 1e-4:
            return 0.0
        if gamma > self.gamma_angles[-1]:
            gamma = self.gamma_angles[-1]

        folded_c = self.fold_c_angle(c_deg)

        # 1. Interpolate Gamma indices
        g_idx1, g_idx2, g_t = self._find_bracket(gamma, self.gamma_angles)
        g1 = self.gamma_angles[g_idx1]
        g2 = self.gamma_angles[g_idx2]

        # 2. Interpolate C indices
        if len(self.c_planes) <= 1 or self.symmetry == 1:
            # Axis symmetric
            c_val = self.c_planes[0] if self.c_planes else 0.0
            raw_i1 = self.intensity_matrix.get((c_val, g1), 0.0)
            raw_i2 = self.intensity_matrix.get((c_val, g2), 0.0)
            raw_intensity = raw_i1 + g_t * (raw_i2 - raw_i1)
        else:
            is_cyclic = (self.symmetry == 0)
            c_idx1, c_idx2, c_t = self._find_bracket_c(folded_c, self.c_planes, is_cyclic=is_cyclic, symmetry=self.symmetry)
            c1 = self.c_planes[c_idx1]
            c2 = self.c_planes[c_idx2]

            # 4 grid corners
            q11 = self._get_matrix_val(c1, g1)
            q12 = self._get_matrix_val(c1, g2)
            q21 = self._get_matrix_val(c2, g1)
            q22 = self._get_matrix_val(c2, g2)

            # Bilinear interpolation
            r1 = q11 + g_t * (q12 - q11)
            r2 = q21 + g_t * (q22 - q21)
            raw_intensity = r1 + c_t * (r2 - r1)

        # Convert raw intensity to Candela (cd)
        # Ein vorgegebener Lichtstrom ist der Leuchtenlichtstrom (Datenblattwert);
        # die cd/klm-Werte beziehen sich auf den Lampenlichtstrom = Leuchtenlichtstrom / LOR.
        if target_flux is not None and target_flux > 0:
            lor = (self.lorl or 100.0) / 100.0
            flux = float(target_flux) / lor if lor > 0 else float(target_flux)
        else:
            flux = self.luminous_flux
        if self.is_cd_per_klm:
            candela = raw_intensity * self.conversion_factor * (flux / 1000.0)
        else:
            candela = raw_intensity * self.conversion_factor

        return max(0.0, candela)

    def integrate_luminous_flux(self, target_flux=None, gamma_max=None):
        """
        CLASSIFICATION: FACHLICH-STANDARD (Kugelintegral mit sin(gamma)*dgamma*dC Gewichtung)
        Integrates luminous intensity I(C, gamma) over the sphere using non-uniform
        trapezoidal integration with sin(gamma) * dgamma * dC weighting.
        If gamma_max is provided (e.g. 90.0), integrates only up to gamma_max (e.g. downward flux).
        Returns the total emitted luminous flux in lumens (lm).
        """
        if not self.gamma_angles or not self.intensity_matrix:
            return 0.0

        g_list = [g for g in self.gamma_angles if (gamma_max is None or g <= gamma_max + 1e-4)]
        if len(g_list) < 2:
            return 0.0
        sym = self.symmetry

        # Rotational symmetry (sym == 1 or single C plane):
        if sym == 1 or len(self.c_planes) <= 1:
            total_flux = 0.0
            for j in range(len(g_list) - 1):
                g1_deg, g2_deg = g_list[j], g_list[j + 1]
                g1, g2 = math.radians(g1_deg), math.radians(g2_deg)
                dg = g2 - g1
                i1 = self.get_intensity(0.0, g1_deg, target_flux=target_flux)
                i2 = self.get_intensity(0.0, g2_deg, target_flux=target_flux)
                total_flux += 2.0 * math.pi * 0.5 * (i1 * math.sin(g1) + i2 * math.sin(g2)) * dg
            return max(0.0, total_flux)

        # Multi-plane symmetry:
        if sym == 4:
            c_domain = [c for c in self.c_planes if c <= 90.0 + 1e-4]
            if not c_domain:
                c_domain = [0.0, 90.0]
            mult_c = 4.0
        elif sym == 2:
            c_domain = [c for c in self.c_planes if c <= 180.0 + 1e-4]
            if not c_domain:
                c_domain = [0.0, 180.0]
            mult_c = 2.0
        elif sym == 3:
            c_domain = [c for c in self.c_planes if c >= 270.0 - 1e-4 or c <= 90.0 + 1e-4]
            if not c_domain:
                c_domain = [270.0, 0.0, 90.0]
            mult_c = 2.0
        else:
            c_domain = list(self.c_planes)
            if c_domain[-1] < 360.0 - 1e-4:
                c_domain.append(360.0)
            mult_c = 1.0

        total_flux = 0.0
        for i in range(len(c_domain) - 1):
            c1_deg, c2_deg = c_domain[i], c_domain[i + 1]
            diff_deg = c2_deg - c1_deg
            if diff_deg < 0:
                diff_deg += 360.0
            dc = math.radians(diff_deg)
            for j in range(len(g_list) - 1):
                g1_deg, g2_deg = g_list[j], g_list[j + 1]
                g1, g2 = math.radians(g1_deg), math.radians(g2_deg)
                dg = g2 - g1
                f11 = self.get_intensity(c1_deg, g1_deg, target_flux=target_flux) * math.sin(g1)
                f12 = self.get_intensity(c1_deg, g2_deg, target_flux=target_flux) * math.sin(g2)
                f21 = self.get_intensity(c2_deg, g1_deg, target_flux=target_flux) * math.sin(g1)
                f22 = self.get_intensity(c2_deg, g2_deg, target_flux=target_flux) * math.sin(g2)
                cell_int = 0.25 * (f11 + f12 + f21 + f22) * dc * dg
                total_flux += cell_int * mult_c

        return max(0.0, total_flux)

    def get_flux_comparison(self, target_flux=None):
        """
        Computes and compares all luminous flux variants:
        - lamp_flux: Nominal lamp set flux from LDT header
        - luminaire_flux: lamp_flux * (LORL / 100.0)
        - integrated_flux: Photometric integral over full sphere in lm
        - user_flux: Optional user-override flux
        - deviation_pct: Deviation of integrated flux relative to luminaire flux
        """
        lamp_flux = float(self.luminous_flux)
        lorl_pct = float(self.lorl)
        lum_flux = lamp_flux * (lorl_pct / 100.0)
        int_flux = self.integrate_luminous_flux(target_flux=target_flux)
        ref_flux = lum_flux if lum_flux > 0 else lamp_flux
        dev = ((int_flux - ref_flux) / ref_flux * 100.0) if ref_flux > 0 else 0.0
        return {
            "lamp_flux": lamp_flux,
            "lorl": lorl_pct,
            "luminaire_flux": lum_flux,
            "integrated_flux": int_flux,
            "user_flux": target_flux,
            "deviation_pct": dev
        }

    @staticmethod
    def _find_bracket(val, arr):
        """Find indices (i1, i2) and interpolation parameter t in [0, 1] using binary search."""
        n = len(arr)
        if n <= 1 or val <= arr[0]:
            return 0, 0, 0.0
        if val >= arr[-1]:
            return n - 1, n - 1, 0.0

        idx = bisect.bisect_right(arr, val) - 1
        idx = max(0, min(n - 2, idx))
        span = arr[idx + 1] - arr[idx]
        t = (val - arr[idx]) / span if span > 1e-9 else 0.0
        return idx, idx + 1, t

    def _get_matrix_val(self, c, g):
        val = self.intensity_matrix.get((c, g))
        if val is not None:
            return val
        if abs(c - 360.0) < 1e-4:
            return self.intensity_matrix.get((0.0, g), 0.0)
        if abs(c - 0.0) < 1e-4:
            return self.intensity_matrix.get((360.0, g), 0.0)
        return 0.0

    @staticmethod
    def _find_bracket_c(val, c_planes, is_cyclic=False, symmetry=0):
        """
        Find indices for C-planes using binary search.
        Supports cyclic wrapping for Isym=0 and shifted domain [-90, +90] for Isym=3.
        """
        n = len(c_planes)
        if n <= 1:
            return 0, 0, 0.0

        if symmetry == 3:
            # Shift angles >= 180 by -360.0 so planes run monotonically in [-90, +90]
            c_shifted = [c - 360.0 if c >= 180.0 else c for c in c_planes]
            val_shift = val - 360.0 if val >= 180.0 else val
            if val_shift <= c_shifted[0]:
                return 0, 0, 0.0
            if val_shift >= c_shifted[-1]:
                return n - 1, n - 1, 0.0
            idx = bisect.bisect_right(c_shifted, val_shift) - 1
            idx = max(0, min(n - 2, idx))
            span = c_shifted[idx + 1] - c_shifted[idx]
            t = (val_shift - c_shifted[idx]) / span if span > 1e-9 else 0.0
            return idx, idx + 1, t

        if is_cyclic and c_planes[-1] < 360.0 - 1e-4:
            if val >= c_planes[-1]:
                span = (360.0 - c_planes[-1]) + c_planes[0]
                t = (val - c_planes[-1]) / span if span > 1e-9 else 0.0
                return n - 1, 0, t
            if val <= c_planes[0]:
                span = (360.0 - c_planes[-1]) + c_planes[0]
                t = (val + 360.0 - c_planes[-1]) / span if span > 1e-9 else 0.0
                return n - 1, 0, t

        if val <= c_planes[0]:
            return 0, 0, 0.0
        if val >= c_planes[-1]:
            return n - 1, n - 1, 0.0

        idx = bisect.bisect_right(c_planes, val) - 1
        idx = max(0, min(n - 2, idx))
        span = c_planes[idx + 1] - c_planes[idx]
        t = (val - c_planes[idx]) / span if span > 1e-9 else 0.0
        return idx, idx + 1, t

