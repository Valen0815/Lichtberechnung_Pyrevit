# -*- coding: utf-8 -*-
"""
core/direct.py
Direct point-source and linear sub-source photometric illuminance calculations.
Decoupled base module to eliminate circular dependency between engine and radiosity.
Target environment: CPython 3.12 (pyRevit CEngines / Standard Engine).
"""

import math


def calculate_direct_contribution(point, luminaire, normal=None, maintenance_factor=1.0,
                                  warn_callback=None):
    """
    CLASSIFICATION: FACHLICH-STANDARD (Punktquellenmodell nach Abstandsquadrat- und Kosinusgesetz)
    Calculates direct illuminance contribution (in Lux) from a single luminaire
    onto an arbitrary calculation point P = (px, py, pz) with surface normal n = (nx, ny, nz).

    Formula:
        d = P - L
        r = |d|
        d_local = R^T * d
        cos(theta) = n_unit . (-d) / r
        E = (I(C, gamma_local) * cos(theta) / r^2) * MF   (if cos(theta) > 0, else 0)

    :param point: CalculationPoint or object with x, y, z (and optional normal)
    :param luminaire: Luminaire instance with photometric_data
    :param normal: optional surface normal tuple (nx, ny, nz); defaults to point.normal or (0, 0, 1)
    :param maintenance_factor: Maintenance factor MF (e.g. 0.80)
    :param warn_callback: optional callable for diagnostic notifications
    :return: float illuminance in Lux (lx)
    """
    if not luminaire or not luminaire.has_photometric_data:
        return 0.0

    px, py, pz = point.x, point.y, point.z
    lx, ly, lz = luminaire.x, luminaire.y, luminaire.z

    dx = px - lx
    dy = py - ly
    dz = pz - lz
    r_sq = dx * dx + dy * dy + dz * dz
    if r_sq < 1e-8:
        # Singularity: Definiertes Verhalten: E = 0 bei r < 1e-4 m
        if warn_callback:
            warn_callback(u"Punktabstand r < 1e-4 m zur Leuchte {}: Definiertes Verhalten E = 0 lx.".format(luminaire.id))
        return 0.0

    r = math.sqrt(r_sq)

    # Surface normal vector
    if normal is not None:
        nx, ny, nz = normal
    elif hasattr(point, "normal") and point.normal:
        nx, ny, nz = point.normal
    else:
        nx, ny, nz = (0.0, 0.0, 1.0)

    n_len = math.sqrt(nx * nx + ny * ny + nz * nz)
    if n_len < 1e-8:
        nx, ny, nz = (0.0, 0.0, 1.0)
    else:
        nx, ny, nz = nx / n_len, ny / n_len, nz / n_len

    R = luminaire.get_rotation_matrix()
    mf = 1.0 if maintenance_factor is None else max(0.0, float(maintenance_factor))

    # Starkes Nahfeld (r < SUBSOURCE_TRIGGER x leuchtende Abmessung, z. B. Decke direkt über der Leuchte): Leuchte in
    # Teilquellen zerlegen (je Teilquelle r >= 5 x Teilquellenmaß), sonst Punktquelle wie bisher.
    # Leuchtende Länge entlang der lokalen y-Achse (C90-C270), Breite entlang x (C0-C180).
    length_m, width_m = luminous_dimensions(luminaire)
    n_l = n_w = 1
    if length_m > 1e-3 and r < SUBSOURCE_TRIGGER * length_m:
        n_l = min(MAX_SUBSOURCES_LENGTH, int(math.ceil(SUBSOURCE_FACTOR * length_m / r)))
    if width_m > 1e-3 and r < SUBSOURCE_TRIGGER * width_m:
        n_w = min(MAX_SUBSOURCES_WIDTH, int(math.ceil(SUBSOURCE_FACTOR * width_m / r)))

    if n_l == 1 and n_w == 1:
        illuminance = _point_source(px, py, pz, nx, ny, nz, lx, ly, lz, R, luminaire) * mf
    else:
        total = 0.0
        for i in range(n_l):
            oy = ((i + 0.5) / n_l - 0.5) * length_m
            for j in range(n_w):
                ox = ((j + 0.5) / n_w - 0.5) * width_m
                sx = lx + R[0][0] * ox + R[0][1] * oy
                sy = ly + R[1][0] * ox + R[1][1] * oy
                sz = lz + R[2][0] * ox + R[2][1] * oy
                total += _point_source(px, py, pz, nx, ny, nz, sx, sy, sz, R, luminaire)
        illuminance = total / float(n_l * n_w) * mf

    if illuminance <= 0.0:
        return 0.0

    # Plausibilitätsprüfung: Nahfeld, das auch die Teilquellen-Zerlegung nicht mehr auflöst
    if warn_callback and nearfield_unresolved(r, luminaire):
        warn_callback(u"Nahfeld-Warnung (NÄHERUNG): Abstand r ({:.2f} m) zu klein für die Teilquellen-Zerlegung".format(r))

    return max(0.0, illuminance)


# Teilquellen-Zerlegung im Nahfeld (je Teilquelle gilt wieder etwa r >= 5 x Teilquellenmaß)
SUBSOURCE_FACTOR = 5.0
# Zerlegung ab r < SUBSOURCE_TRIGGER x Leuchtenmaß; 0.0 = aus (reine Punktquelle). Mit 5.0 (= SUBSOURCE_FACTOR)
# gilt das photometrische Grenzabstandskriterium r >= 5 x Quellenmaß überall (für die ganze Leuchte oder je Teilquelle).
SUBSOURCE_TRIGGER = 5.0  # Teilquellen bis zum 5-fachen Leuchtenmaß (Kriterium Abstand >= 5 x Quellenmaß)
MAX_SUBSOURCES_LENGTH = 32
MAX_SUBSOURCES_WIDTH = 8


def nearfield_unresolved(r, luminaire):
    """
    True, wenn am Abstand r (m) das Kriterium r >= 5 x Quellenmaß weder für die ganze Leuchte noch für ihre
    Teilquellen erfüllt ist (Zerlegung ausgeschaltet bzw. auf MAX_SUBSOURCES_* begrenzt).
    """
    length_m, width_m = luminous_dimensions(luminaire)
    if r <= 1e-9:
        return length_m > 1e-3 or width_m > 1e-3
    for dim, n_max in ((length_m, MAX_SUBSOURCES_LENGTH), (width_m, MAX_SUBSOURCES_WIDTH)):
        if dim <= 1e-3 or r >= SUBSOURCE_FACTOR * dim:
            continue
        if r >= SUBSOURCE_TRIGGER * dim:
            return True  # keine Zerlegung bei diesem Abstand
        if int(math.ceil(SUBSOURCE_FACTOR * dim / r)) > n_max:
            return True
    return False


def luminous_dimensions(luminaire):
    """Leuchtende Länge und Breite in m (Revit-Werte vor LDT-Werten, wie check_point_source_validity)."""
    length = getattr(luminaire, "luminous_length", None)
    width = getattr(luminaire, "luminous_width", None)
    if length is not None or width is not None:
        return (length or 0.0) / 1000.0, (width or 0.0) / 1000.0
    pd = getattr(luminaire, "photometric_data", None)
    if pd is None:
        return 0.0, 0.0
    return (getattr(pd, "luminous_length", 0.0) or 0.0) / 1000.0, (getattr(pd, "luminous_width", 0.0) or 0.0) / 1000.0


def _point_source(px, py, pz, nx, ny, nz, lx, ly, lz, R, luminaire):
    """Beleuchtungsstärke (ohne Wartungsfaktor) einer Punktquelle an (lx, ly, lz) mit Lichtstärkeverteilung der Leuchte."""
    dx = px - lx
    dy = py - ly
    dz = pz - lz
    r_sq = dx * dx + dy * dy + dz * dz
    if r_sq < 1e-8:
        return 0.0
    r = math.sqrt(r_sq)
    # Angle of incidence theta: cos(theta) = n . (-d) / r
    cos_theta = (-nx * dx - ny * dy - nz * dz) / r
    if cos_theta <= 0.0:
        return 0.0
    # Local direction vector d_local = R^T * d (R has columns u_x, u_y, u_z)
    dl_x = R[0][0] * dx + R[1][0] * dy + R[2][0] * dz
    dl_y = R[0][1] * dx + R[1][1] * dy + R[2][1] * dz
    dl_z = R[0][2] * dx + R[1][2] * dy + R[2][2] * dz
    # Beam axis (nadir, gamma = 0) is along -u_z
    cos_gamma = max(-1.0, min(1.0, -dl_z / r))
    gamma_deg = math.degrees(math.acos(cos_gamma))
    c_local = math.degrees(math.atan2(dl_y, dl_x)) % 360.0
    if c_local < 0:
        c_local += 360.0
    intensity = luminaire.photometric_data.get_intensity(c_local, gamma_deg, target_flux=luminaire.luminous_flux)
    if intensity <= 0.0:
        return 0.0
    return intensity * cos_theta / r_sq


def calculate_single_contribution(point, luminaire, maintenance_factor=1.0):
    """
    CLASSIFICATION: FACHLICH-STANDARD
    Backward-compatible wrapper for direct illuminance onto a horizontal plane.
    """
    return calculate_direct_contribution(point, luminaire, normal=(0.0, 0.0, 1.0),
                                         maintenance_factor=maintenance_factor)


# Alias for analytical verification and backward compatibility
point_direct_illuminance = calculate_single_contribution


def calculate_linear_luminaire_subsources(photometric_data, n_subsources=1,
                                          px=0.0, py=0.0, pz=0.75,
                                          lum_x=0.0, lum_y=0.0, lum_z=3.0,
                                          target_flux=None, maintenance_factor=1.0,
                                          axis='C90'):
    """
    CLASSIFICATION: FACHLICH-STANDARD / NÄHERUNG (Teilquellenzerlegung von Langfeldleuchten)
    STATUS: VERIFIZIERT (durch Konvergenzstudie N=1..16 gegen Konvergenzniveau N=16)
    Decomposes a linear luminaire along its longitudinal axis (C90-C270 direction, default Y-axis)
    into N point sub-sources to evaluate direct illuminance in the photometric near field.
    Hinweis: Dient als informative Vergleichsanalyse; kein Eingriff in den Standard-Rechenkern.

    :param photometric_data: PhotometricData instance (with luminous_length in mm)
    :param n_subsources: Number of sub-sources N (e.g. 1, 4, 8, 16)
    :param px, py, pz: Coordinates of evaluation point in meters
    :param lum_x, lum_y, lum_z: Center coordinates of luminaire in meters
    :param target_flux: Nominal flux in lumens (defaults to photometric_data.luminous_flux)
    :param maintenance_factor: Maintenance factor MF (defaults to 1.0)
    :param axis: 'C90' (default, Y-axis) or 'C0' (X-axis)
    :return: Direct illuminance in Lux (lx)
    """
    if not photometric_data or not photometric_data.intensity_matrix:
        return 0.0

    n = max(1, int(n_subsources))
    l_lum = float(photometric_data.luminous_length) / 1000.0  # mm to meters
    flux = float(target_flux) if target_flux is not None else float(photometric_data.luminous_flux)
    h = lum_z - pz

    if h <= 0.0:
        return 0.0

    if l_lum <= 0.0 or n == 1:
        # Punktquellen-Näherung (N=1)
        dx = px - lum_x
        dy = py - lum_y
        dist_sq = dx * dx + dy * dy + h * h
        dist = math.sqrt(dist_sq)
        cos_gamma = h / dist
        gamma_deg = math.degrees(math.acos(max(0.0, min(1.0, cos_gamma))))
        c_deg = math.degrees(math.atan2(dy, dx)) % 360.0
        intensity = photometric_data.get_intensity(c_deg, gamma_deg, target_flux=flux)
        e = (intensity * h) / (dist_sq * dist) * float(maintenance_factor)
        return max(0.0, e)

    # Teilquellenzerlegung: Aufteilung der leuchtenden Länge in N Abschnitte
    seg_len = l_lum / float(n)
    total_e = 0.0

    for k in range(n):
        offset = -(l_lum / 2.0) + (k + 0.5) * seg_len
        if axis in ('C0', 'X', 'world_x', 'World-X', 'world_X'):
            xk = lum_x + offset
            yk = lum_y
            dx = px - xk
            dy = py - yk
            # Long axis along World-X (C90=X, C0=Y): local C0 is along Y, local C90 is along X
            c_deg = math.degrees(math.atan2(dx, dy)) % 360.0
        else:
            # Default C90 (Y-Achse): Leuchtenlängsachse entlang World-Y (C90=Y, C0=X)
            xk = lum_x
            yk = lum_y + offset
            dx = px - xk
            dy = py - yk
            c_deg = math.degrees(math.atan2(dy, dx)) % 360.0

        dist_sq = dx * dx + dy * dy + h * h
        dist = math.sqrt(dist_sq)
        cos_gamma = h / dist
        gamma_deg = math.degrees(math.acos(max(0.0, min(1.0, cos_gamma))))

        i_sub = (photometric_data.get_intensity(c_deg, gamma_deg, target_flux=flux) / float(n))
        e_sub = (i_sub * h) / (dist_sq * dist) * float(maintenance_factor)
        total_e += e_sub

    return max(0.0, total_e)

