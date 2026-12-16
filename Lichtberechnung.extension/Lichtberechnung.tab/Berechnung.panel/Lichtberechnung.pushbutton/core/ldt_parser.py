# -*- coding: utf-8 -*-
"""
EULUMDAT (LDT) parser and photometric data validator.
Supports European standard photometric format with symmetry handling,
different line endings, comma/dot decimals, and multi-line candela streams.
"""

import os
from .photometry import PhotometricData


class LDTParseError(Exception):
    """Raised when an LDT file cannot be parsed or is invalid."""
    pass


def _clean_float(val_str):
    """Parses a float string supporting both '.' and ',' decimal separators."""
    if not val_str:
        return 0.0
    val_str = val_str.strip().replace(",", ".")
    try:
        return float(val_str)
    except ValueError:
        return 0.0


def _clean_int(val_str):
    """Parses an integer string safely."""
    if not val_str:
        return 0
    val_str = val_str.strip().replace(",", ".")
    try:
        return int(float(val_str))
    except ValueError:
        return 0


class LDTParser(object):
    """
    Parser for EULUMDAT (.ldt) luminaire distribution files.
    """

    @classmethod
    def parse_file(cls, file_path):
        """Parses an LDT file from disk (.ies files are routed to the IES parser)."""
        if os.path.splitext(file_path)[1].lower() == ".ies":
            from .ies_parser import IESParser, IESParseError
            try:
                return IESParser.parse_file(file_path)
            except IESParseError as ex:
                raise LDTParseError(u"{}".format(ex))
        if not os.path.exists(file_path):
            raise LDTParseError(u"LDT-Datei nicht gefunden: {}".format(file_path))

        content = None
        for enc in ["utf-8-sig", "utf-8", "cp1252", "latin-1", "iso-8859-1"]:
            try:
                with open(file_path, "rb") as f:
                    raw_bytes = f.read()
                content = raw_bytes.decode(enc)
                break
            except Exception:
                continue

        if content is None:
            # Fallback binary read with replacement
            try:
                with open(file_path, "rb") as f:
                    raw_bytes = f.read()
                content = raw_bytes.decode("latin-1", errors="replace")
            except Exception as read_ex:
                raise LDTParseError(u"LDT-Datei konnte nicht gelesen werden: {}".format(str(read_ex)))

        return cls.parse_string(content, file_path=file_path)

    @classmethod
    def parse_string(cls, content, file_path=u""):
        """
        Parses EULUMDAT string content.
        Uses a line-by-line header parser followed by a token stream for Candela values.
        """
        lines = [line.strip() for line in content.splitlines()]
        # Strip trailing empty lines
        while lines and not lines[-1]:
            lines.pop()

        if len(lines) < 26:
            raise LDTParseError(u"Ungültige LDT-Datei: Zu wenige Kopfzeilen (erwartet >= 26, erhalten {})".format(len(lines)))

        try:
            company_name = lines[0]
            ityp = _clean_int(lines[1])
            isym = _clean_int(lines[2])
            mc = _clean_int(lines[3])
            dc = _clean_float(lines[4])
            ng = _clean_int(lines[5])
            dg = _clean_float(lines[6])
            measurement_report = lines[7]
            luminaire_name = lines[8] or os.path.basename(file_path)
            luminaire_number = lines[9]
            file_name = lines[10]
            date_user = lines[11]

            length = _clean_float(lines[12])
            width = _clean_float(lines[13])
            height = _clean_float(lines[14])
            # EULUMDAT Spezifikation:
            # Zeilen 16-17: Leuchtende Länge und Breite (mm)
            # Zeilen 18-21: Höhen der leuchtenden Fläche C0, C90, C180, C270 (mm)
            luminous_length = _clean_float(lines[15])
            luminous_width = _clean_float(lines[16])
            luminous_height_c0 = _clean_float(lines[17]) if len(lines) > 17 else 0.0
            luminous_height_c90 = _clean_float(lines[18]) if len(lines) > 18 else 0.0
            luminous_height_c180 = _clean_float(lines[19]) if len(lines) > 19 else 0.0
            luminous_height_c270 = _clean_float(lines[20]) if len(lines) > 20 else 0.0
            luminous_height = luminous_height_c0

            # Zeilen 22-26: DFF, LORL, Umrechnungsfaktor, Tilt, Anzahl Lampensätze
            dff = _clean_float(lines[21])
            lorl = _clean_float(lines[22])
            conversion_factor = _clean_float(lines[23])
            if conversion_factor <= 0.0:
                conversion_factor = 1.0
            tilt = _clean_float(lines[24])
            raw_num_lamp_sets = _clean_int(lines[25])
            num_lamp_sets = abs(raw_num_lamp_sets)
            if num_lamp_sets <= 0:
                num_lamp_sets = 1

            # Absolute photometry rule (DIALux Support & AGi32):
            # Line 26 (lamp sets) = 1, Line 26a (number of lamps in set 1) is NEGATIVE (e.g. -1),
            # Line 26c = total luminaire flux.
            # Intensities in Field 30 are direct Candela (cd), NOT cd/klm.
            # The parser MUST check raw_lamps < 0 (Line 26a), NOT Line 26 < 0 and NOT flux < 0.
            is_absolute_cd = False
            current_line = 26
            total_luminous_flux = 0.0
            total_wattage = 0.0

            # Parse lamp sets (each has 6 lines or entries)
            for set_idx in range(num_lamp_sets):
                if current_line >= len(lines):
                    break
                raw_num_lamps = _clean_int(lines[current_line])
                if set_idx == 0 and raw_num_lamps < 0:
                    is_absolute_cd = True
                num_lamps = abs(raw_num_lamps)
                current_line += 1

                if current_line < len(lines):
                    lamp_type = lines[current_line]
                    current_line += 1

                if current_line < len(lines):
                    flux_per_set = _clean_float(lines[current_line])
                    # Note: Negative flux alone does NOT trigger absolute mode per spec
                    flux_per_set = abs(flux_per_set)
                    total_luminous_flux += flux_per_set
                    current_line += 1

                # Light color / temperature
                if current_line < len(lines):
                    current_line += 1
                # CRI
                if current_line < len(lines):
                    current_line += 1
                # Wattage
                if current_line < len(lines):
                    total_wattage += _clean_float(lines[current_line])
                    current_line += 1

            if total_luminous_flux <= 0.0:
                total_luminous_flux = 1000.0  # Safe standard fallback

            # -------------------------------------------------------------
            # Remaining tokens stream (DR, C angles, Gamma angles, Intensities)
            # -------------------------------------------------------------
            remaining_text = " ".join(lines[current_line:])
            tokens = remaining_text.split()
            token_idx = 0

            # 1. Direct Ratios (DR): 10 entries in standard EULUMDAT
            if len(tokens) >= 10:
                try:
                    tok_0 = _clean_float(tokens[0])
                    tok_10 = _clean_float(tokens[10]) if len(tokens) > 10 else -1.0
                    if (tok_10 == 0.0 and tok_0 != 0.0) or len(tokens) >= 10 + ng:
                        drs = [_clean_float(tokens[k]) for k in range(10)]
                        if all(0.0 <= d <= 3.0 for d in drs):
                            token_idx += 10
                except Exception:
                    pass

            # 2. C-plane angles
            c_all = []
            if token_idx + mc + ng <= len(tokens):
                for _ in range(mc):
                    c_all.append(_clean_float(tokens[token_idx]))
                    token_idx += 1
            elif dc > 0.0:
                for i in range(mc):
                    c_all.append(i * dc)
            else:
                c_all = [0.0]

            # 3. Gamma angles
            gamma_angles = []
            if token_idx + ng <= len(tokens):
                for _ in range(ng):
                    gamma_angles.append(_clean_float(tokens[token_idx]))
                    token_idx += 1
            elif dg > 0.0:
                for j in range(ng):
                    gamma_angles.append(j * dg)
            else:
                gamma_angles = [j * (90.0 / max(1, ng - 1)) for j in range(ng)] if ng > 1 else [0.0, 90.0]

            # 4. Active C-planes in intensity matrix according to symmetry class
            if isym == 1:
                c_active = [c_all[0]] if c_all else [0.0]
            elif isym == 4:
                c_active = [c for c in c_all if c <= 90.0 + 1e-4]
                if not c_active:
                    c_active = [c_all[0]] if c_all else [0.0]
            elif isym == 2:
                c_active = [c for c in c_all if c <= 180.0 + 1e-4]
                if not c_active:
                    c_active = c_all
            elif isym == 3:
                # EULUMDAT specification (Wikipedia / DIALux Knowledge Base):
                # Stored planes run from C270 over C0 to C90 (Mc1 = 3*Mc/4+1, Mc2 = Mc1 + Mc/2)
                # Sequence: C270, C285, ..., C345, C0, C15, ..., C90
                c_part_270 = [c for c in c_all if 270.0 - 1e-4 <= c < 360.0 - 1e-4]
                c_part_90 = [c for c in c_all if c <= 90.0 + 1e-4]
                if c_all and c_all[0] >= 270.0 - 1e-4:
                    c_active = [c for c in c_all if (c >= 270.0 - 1e-4 or c <= 90.0 + 1e-4)]
                else:
                    c_active = c_part_270 + c_part_90
                seen = set()
                c_dedup = []
                for c in c_active:
                    c_norm = 0.0 if abs(c - 360.0) < 1e-4 else c
                    if c_norm not in seen:
                        seen.add(c_norm)
                        c_dedup.append(c_norm)
                c_active = c_dedup if c_dedup else [270.0, 0.0, 90.0]
            else:
                c_active = c_all

            expected_active = len(c_active) * len(gamma_angles)
            expected_full = len(c_all) * len(gamma_angles)
            remaining_tokens = len(tokens) - token_idx

            if remaining_tokens >= expected_full and expected_full > expected_active:
                c_planes_to_read = c_all
            else:
                c_planes_to_read = c_active

            # 5. Read Candela matrix and validate
            intensity_matrix = {}
            for c_val in c_planes_to_read:
                for g_val in gamma_angles:
                    if token_idx < len(tokens):
                        val = _clean_float(tokens[token_idx])
                        token_idx += 1
                    else:
                        val = 0.0
                    intensity_matrix[(c_val, g_val)] = max(0.0, val)

            # Validation: check non-empty and sane values
            max_intensity = max(intensity_matrix.values()) if intensity_matrix else 0.0
            if max_intensity <= 0.0:
                try:
                    from core.logger import logger
                    logger.warning(u"LDT-Datei '{}' enthält ausschließlich Null-Intensitäten.".format(file_path))
                except Exception:
                    pass

            lorl_clamped = max(0.0, min(150.0, float(lorl))) if lorl else 100.0
            dff_clamped = max(0.0, min(100.0, float(dff))) if dff is not None else 100.0
            flux_clamped = max(10.0, float(total_luminous_flux)) if total_luminous_flux else 1000.0

            return PhotometricData(
                file_path=file_path,
                luminaire_name=luminaire_name,
                luminaire_number=luminaire_number,
                symmetry=isym,
                ityp=ityp,
                mc=mc,
                dc=dc,
                ng=len(gamma_angles),
                dg=dg,
                c_planes=c_planes_to_read,
                gamma_angles=gamma_angles,
                c_all=c_all,
                intensity_matrix=intensity_matrix,
                luminous_flux=flux_clamped,
                lorl=lorl_clamped,
                conversion_factor=conversion_factor,
                is_cd_per_klm=(not is_absolute_cd),
                dff=dff_clamped,
                wattage=total_wattage,
                luminaire_height=height,
                luminous_length=luminous_length,
                luminous_width=luminous_width,
                luminous_height=luminous_height,
                luminous_height_c0=luminous_height_c0,
                luminous_height_c90=luminous_height_c90,
                luminous_height_c180=luminous_height_c180,
                luminous_height_c270=luminous_height_c270
            )

        except Exception as ex:
            raise LDTParseError(u"Fehler beim Parsen der LDT-Datei '{}': {}".format(file_path, str(ex)))

    @classmethod
    def create_synthetic_downlight(cls, flux=3000.0, beam_angle=90.0, name=u"LED Downlight 3000lm"):
        """
        Creates a synthetic rotationally-symmetric downlight (Lambertian / Gaussian beam)
        for automated testing and fallback if no LDT file is provided.
        """
        gamma_angles = [float(g) for g in range(0, 95, 5)]  # 0, 5, 10 ... 90
        c_planes = [0.0]
        import math
        sigma = (beam_angle / 2.0) / 1.1774
        i_matrix = {}
        for g in gamma_angles:
            # Cosine factor ensures strict zero at 90 deg (ceiling plane cutoff)
            cos_factor = max(0.0, math.cos(math.radians(g)))
            gauss_factor = math.exp(-0.5 * (g / sigma) ** 2) if sigma > 0 else 1.0
            factor = cos_factor * gauss_factor
            cd_per_klm = 380.0 * factor
            i_matrix[(0.0, g)] = cd_per_klm

        synthetic = PhotometricData(
            file_path=u"synthetic_downlight.ldt",
            luminaire_name=name,
            symmetry=1,
            mc=1,
            dc=0.0,
            ng=len(gamma_angles),
            dg=5.0,
            c_planes=c_planes,
            gamma_angles=gamma_angles,
            intensity_matrix=i_matrix,
            luminous_flux=flux,
            lorl=100.0,
            conversion_factor=1.0,
            is_cd_per_klm=True,
            dff=100.0
        )
        # Kennzeichnung: Ersatzphotometrie, keine Herstellerdaten (nicht nachweisfaehig)
        synthetic.is_synthetic = True
        return synthetic
