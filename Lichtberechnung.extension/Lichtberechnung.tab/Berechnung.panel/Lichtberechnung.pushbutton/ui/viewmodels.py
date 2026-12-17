# -*- coding: utf-8 -*-
"""
WPF-compatible ViewModels for Lichtberechnung data binding.
Target environment: CPython 3.12 (pyRevit CEngines / Standard Engine).
"""

import os

try:
    import System
    from System.Windows.Media import Brushes
    _has_wpf = True
except Exception:
    class MockBrushes(object):
        LightGray = "LightGray"
        LightGreen = "LightGreen"
        LightCoral = "LightCoral"
        DarkSlateGray = "DarkSlateGray"
        DarkGreen = "DarkGreen"
        DarkRed = "DarkRed"
        Moccasin = "Moccasin"
        SaddleBrown = "SaddleBrown"
        LightYellow = "LightYellow"
        DarkGoldenrod = "DarkGoldenrod"
    Brushes = MockBrushes()

    class MockSystem(object):
        class Object(object):
            pass
    System = MockSystem()
    _has_wpf = False


from core.models import effective_light_point_z
from core.status import (
    room_status, status_label, failed_checks, result_warnings, ugr_value, all_requirements_met,
    STATUS_DEACTIVATED, STATUS_MISSING_TYPE, STATUS_NOT_CALCULATED, STATUS_OUTDATED,
    STATUS_MET, STATUS_NOT_MET
)


def _visible(flag):
    """WPF Visibility value (or plain string outside of Revit)."""
    if _has_wpf:
        from System.Windows import Visibility
        return Visibility.Visible if flag else Visibility.Collapsed
    return "Visible" if flag else "Collapsed"


class RoomCategoryItem(System.Object):
    """WPF-kompatibles Datenmodell für Übergeordnete Kategorie ComboBox."""
    def __init__(self, name, types_list=None):
        self._name = name
        self._types = types_list or []

    @property
    def Name(self):
        return self._name

    @property
    def Types(self):
        return self._types

    def __str__(self):
        return self._name


class RoomTypeItem(System.Object):
    """WPF-kompatibles Datenmodell für ComboBox (benötigt CLR-Properties)."""
    def __init__(self, data, category_name=u""):
        self._data = data
        self._category_name = category_name
        self._name = data.get("name", u"")
        self._target_lux = float(data.get("target_lux", 500.0))
        self._calc_height = float(data.get("calc_height", 0.75))
        self._maintenance_factor = float(data.get("maintenance_factor", 0.80))
        self._grid_spacing = float(data.get("grid_spacing", 0.50))
        self._wall_zone = float(data.get("wall_zone", 0.50))
        self._standard = data.get("standard", u"DIN EN 12464-1")
        self._target_u0 = float(data.get("target_u0", 0.60 if self._target_lux >= 500.0 else 0.40))
        self._display_name = u"{} ({} lx)".format(self._name, int(self._target_lux))

    @property
    def Name(self):
        return self._name

    @property
    def DisplayName(self):
        return self._display_name

    @property
    def TargetLux(self):
        return self._target_lux

    @property
    def TargetU0(self):
        return self._target_u0

    @property
    def CalcHeight(self):
        return self._calc_height

    @property
    def MaintenanceFactor(self):
        return self._maintenance_factor

    @property
    def GridSpacing(self):
        return self._grid_spacing

    @property
    def WallZone(self):
        return self._wall_zone

    @property
    def Standard(self):
        return self._standard

    @property
    def CategoryName(self):
        return self._category_name

    @property
    def Data(self):
        """Raw room type dict from room_types.json (incl. en_row, asr_row, keywords)."""
        return self._data

    def __str__(self):
        return self._display_name


class RoomViewModel(System.Object):
    """WPF-kompatibles Datenmodell für einen Raum in der Auswahlliste."""
    def __init__(self, element, room_id, name, number, area, target_lux, target_source):
        self.element = element
        self.space_elem = element
        self.room_id = str(room_id)
        self.Id = str(room_id)
        self.room_name = name or u"Raum"
        self.Name = self.room_name
        self.room_number = number or u""
        self.Number = self.room_number
        self.room_area = float(area) if area else 0.0
        self.target_lux = float(target_lux)
        self.target_source = target_source

        self.geometry = None
        self.luminaires = []
        self.is_loaded = False
        self.result = None
        self.cached_summary = None

        self.custom_settings = None
        self.custom_rotation_deg = 0
        self.custom_flip_h = False
        self.custom_flip_v = False
        self.saved_category_idx = None
        self.saved_subcategory_idx = None
        self.saved_category_name = None
        self.saved_subcategory_name = None
        self.is_deactivated = False
        self._is_selected = False
        self.room_type_name = None
        self.room_type_missing = False

    @property
    def IsSelected(self):
        return self._is_selected

    @IsSelected.setter
    def IsSelected(self, val):
        if self.is_deactivated:
            self._is_selected = False
        else:
            self._is_selected = bool(val)

    @property
    def IsDeactivated(self):
        return self.is_deactivated

    @IsDeactivated.setter
    def IsDeactivated(self, val):
        self.is_deactivated = bool(val)
        if self.is_deactivated:
            self._is_selected = False

    @property
    def IsCheckboxEnabled(self):
        return not self.is_deactivated

    @property
    def DisplayOpacity(self):
        return 0.40 if self.is_deactivated else 1.0

    @property
    def Area(self):
        return self.room_area

    @property
    def AreaStr(self):
        return u"{:.1f} m²".format(self.room_area)

    @property
    def TargetLuxStr(self):
        return u"Soll: {:.0f} lx".format(self.target_lux)

    @property
    def DisplayTitle(self):
        num = self.Number if self.Number else u"-"
        if self.is_deactivated:
            return u"⊘ {} - {}".format(num, self.Name)
        return u"{} - {}".format(num, self.Name)

    @property
    def RoomTypeLabel(self):
        if self.room_type_missing:
            return u"⚠ Raumtyp fehlt"
        return self.room_type_name or u""

    # ------------------------------------------------------------------
    # Status (PLAN.md 3.4 / 3.6): eine Definition für Liste, Übersicht, Bericht
    # ------------------------------------------------------------------
    @property
    def StatusCode(self):
        if self.result is None and self.cached_summary and not self.is_deactivated:
            summ = self.cached_summary.get("summary") or {}
            met = summ.get("all_met", self.cached_summary.get("norm_met", self.cached_summary.get("target_met", False)))
            return STATUS_MET if met else STATUS_NOT_MET
        return room_status(self.result, self.is_deactivated, self.room_type_missing)

    @property
    def StatusText(self):
        return status_label(self.StatusCode)

    @property
    def _em_value(self):
        if self.result is not None:
            return self.result.em
        if self.cached_summary:
            return self.cached_summary.get("em", 0.0)
        return None

    @property
    def DisplaySubtitle(self):
        parts = [u"{:.1f} m²".format(self.room_area)]
        if self.RoomTypeLabel:
            parts.append(self.RoomTypeLabel)
        em = self._em_value
        if em is not None:
            res_part = u"Em {:.0f} / {:.0f} lx".format(em, self.target_lux)
            if self.result is not None:
                res_part += u" · U0 {:.2f}".format(self.result.u0)
                ugr = ugr_value(self.result)
                if ugr is not None:
                    res_part += u" · UGR {:.1f}".format(ugr)
            parts.append(res_part)
        else:
            parts.append(u"Soll {:.0f} lx".format(self.target_lux))
        return u" | ".join(parts)

    @property
    def IssueLines(self):
        """Failed requirements first, then notes of the calculation."""
        if self.result is None or self.is_deactivated:
            return []
        lines = [u"✗ " + t for t in failed_checks(self.result)]
        lines += [u"⚠ " + w for w in result_warnings(self.result)]
        if getattr(self.result, "is_outdated", False):
            lines.insert(0, u"Veraltet: Raum, Leuchten oder Einstellungen wurden seit der Berechnung geändert.")
        return lines

    @property
    def DisplayIssues(self):
        if self.result is None or self.is_deactivated:
            return u""
        failed = failed_checks(self.result)
        notes = result_warnings(self.result)
        parts = []
        if failed:
            parts.append(u"✗ " + u"; ".join(failed))
        if notes:
            parts.append(u"⚠ {} Hinweis{}".format(len(notes), u"" if len(notes) == 1 else u"e"))
        return u"  ".join(parts)

    @property
    def IssuesVisibility(self):
        return _visible(bool(self.DisplayIssues))

    @property
    def IssuesTooltip(self):
        lines = self.IssueLines
        return u"\n".join(lines) if lines else None

    @property
    def _needs_room_type(self):
        return self.StatusCode == STATUS_MISSING_TYPE

    _BADGE_COLORS = {
        STATUS_DEACTIVATED: ("LightGray", "DarkSlateGray"),
        STATUS_MISSING_TYPE: ("Moccasin", "SaddleBrown"),
        STATUS_NOT_CALCULATED: ("LightGray", "DarkSlateGray"),
        STATUS_OUTDATED: ("LightYellow", "DarkGoldenrod"),
        STATUS_MET: ("LightGreen", "DarkGreen"),
        STATUS_NOT_MET: ("LightCoral", "DarkRed"),
    }

    @property
    def StatusBadgeBg(self):
        return getattr(Brushes, self._BADGE_COLORS.get(self.StatusCode, ("LightGray", "DarkSlateGray"))[0])

    @property
    def StatusBadgeColor(self):
        return self.StatusBadgeBg

    @property
    def StatusBadgeFg(self):
        return getattr(Brushes, self._BADGE_COLORS.get(self.StatusCode, ("LightGray", "DarkSlateGray"))[1])

    @property
    def StatusBadgeText(self):
        code = self.StatusCode
        em = self._em_value
        if code == STATUS_MET:
            return u"✓ {:.0f} lx".format(em or 0.0)
        if code == STATUS_NOT_MET:
            return u"✗ {:.0f} lx".format(em or 0.0)
        if code == STATUS_OUTDATED:
            return u"Veraltet"
        return status_label(code)

    @property
    def IsCalculated(self):
        return self.result is not None or self.cached_summary is not None


class LuminaireViewModel(System.Object):
    """WPF-kompatibles Datenmodell für eine Leuchte in der Detailansicht."""
    def __init__(self, luminaire, room_geometry=None):
        self.luminaire = luminaire
        self.room_geometry = room_geometry

    @property
    def Id(self):
        return str(self.luminaire.id)

    @property
    def FamilyName(self):
        return self.luminaire.family_name

    @property
    def TypeName(self):
        return self.luminaire.type_name

    @property
    def DisplayName(self):
        return u"{} : {}".format(self.luminaire.family_name, self.luminaire.type_name)

    @property
    def FluxStr(self):
        flux = getattr(self.luminaire, "luminous_flux", None)
        if flux is not None:
            return u"{:.0f} lm".format(flux)
        return u"- lm"

    @property
    def LuminousFluxStr(self):
        return self.FluxStr

    @property
    def PhotometricFile(self):
        return self.PhotometricFileShort

    @property
    def PhotometricFileShort(self):
        if self.luminaire.photometric_file and os.path.exists(self.luminaire.photometric_file):
            return os.path.basename(self.luminaire.photometric_file)
        return u"Standard-Downlight (Ersatz)"

    @property
    def RotationStr(self):
        return u"{:.1f}°".format(self.luminaire.rotation)

    @property
    def HeightStr(self):
        z = effective_light_point_z(self.luminaire)
        if self.room_geometry and getattr(self.room_geometry, "level_elevation", None) is not None:
            rel_h = z - self.room_geometry.level_elevation
            return u"{:.2f} m".format(rel_h)
        return u"{:.2f} m".format(z)

    @property
    def InsertionHeightStr(self):
        ins = getattr(self.luminaire, "insertion_z", None)
        if ins is None:
            return u"–"
        if self.room_geometry and getattr(self.room_geometry, "level_elevation", None) is not None:
            ins = ins - self.room_geometry.level_elevation
        return u"{:.2f} m".format(ins)

    @property
    def LightPointTooltip(self):
        ins = getattr(self.luminaire, "insertion_z", None)
        if ins is None:
            return u"Lichtpunkt = Einfügepunkt der Familie"
        z = effective_light_point_z(self.luminaire)
        d = ins - z
        if abs(d) < 0.005:
            return u"Lichtpunkt = Einfügepunkt der Familie"
        if abs(z - self.luminaire.z) > 0.0005:
            p = getattr(self.luminaire, "pendant_length", None)
            if p and d > p + 0.0005:
                return (u"Lichtpunkt {:.3f} m unter dem Einfügepunkt (Pendelleuchte: Pendellänge {:.3f} m "
                        u"aus Revit + Leuchtenhöhe laut LDT)").format(d, p)
            return u"Lichtpunkt {:.3f} m unter dem Einfügepunkt (Anbauleuchte: Leuchtenhöhe laut LDT)".format(d)
        return u"Lichtpunkt {:.2f} m {} dem Einfügepunkt (Unter-/Oberkante der Leuchtengeometrie)".format(abs(d), u"unter" if d > 0 else u"über")

    @property
    def PositionStr(self):
        if self.room_geometry and getattr(self.room_geometry, "bounding_box", None):
            bbox = self.room_geometry.bounding_box
            min_x = bbox[0]
            min_y = bbox[1]
            rel_x = self.luminaire.x - min_x
            rel_y = self.luminaire.y - min_y
            rel_z = self.luminaire.z
            if getattr(self.room_geometry, "level_elevation", None) is not None:
                rel_z = self.luminaire.z - self.room_geometry.level_elevation
            return u"({:.2f}, {:.2f}, {:.2f}) m".format(rel_x, rel_y, rel_z)
        return u"({:.2f}, {:.2f}, {:.2f}) m".format(
            self.luminaire.x, self.luminaire.y, self.luminaire.z
        )

    @property
    def GlobalPositionStr(self):
        return u"({:.2f}, {:.2f}, {:.2f}) m".format(
            self.luminaire.x, self.luminaire.y, self.luminaire.z
        )

    @property
    def IsDisabled(self):
        return getattr(self.luminaire, "is_disabled", False)

    @property
    def DisplayOpacity(self):
        return 0.40 if self.IsDisabled else 1.0

    @property
    def StatusColor(self):
        if self.IsDisabled:
            return Brushes.LightGray
        return Brushes.LightGreen if self.luminaire.photometric_file else Brushes.LightGray

    @property
    def StatusFg(self):
        if self.IsDisabled:
            return Brushes.DarkSlateGray
        return Brushes.DarkGreen if self.luminaire.photometric_file else Brushes.DarkSlateGray

    @property
    def StatusText(self):
        if self.IsDisabled:
            return u"⊘ Deaktiviert"
        return u"LDT zugewiesen" if self.luminaire.photometric_file else u"Standard"


class LuminaireTypeGroupItem(System.Object):
    """Gruppierung von Leuchten nach Typ für bequeme Zuweisung."""
    def __init__(self, arg1, arg2=1, arg3=u"", arg4=None, arg5=None, arg6=None, **kwargs):
        # Unterstützt flexibel beide Aufrufvarianten:
        # 1. (type_name, count, family_name, sample_luminaire=None, sample_element_id=None)
        # 2. (key, family_name, type_name, count, sample_luminaire=None, sample_element_id=None)
        if isinstance(arg2, (int, float)) and (isinstance(arg3, (str, type(u""))) or arg3 is None):
            self.TypeName = str(arg1 or u"")
            self.Count = int(arg2)
            self.FamilyName = str(arg3 or u"")
            self.sample_luminaire = arg4
            self.SampleElementId = arg5
            self.Key = kwargs.get("key", u"{} : {}".format(self.FamilyName, self.TypeName))
        else:
            self.Key = str(arg1 or u"")
            self.FamilyName = str(arg2 or u"")
            self.TypeName = str(arg3 or u"")
            self.Count = int(arg4 or 1)
            self.sample_luminaire = arg5
            self.SampleElementId = arg6

    @property
    def DisplayName(self):
        if self.FamilyName and self.FamilyName != self.TypeName:
            return u"{} : {} ({}x)".format(self.FamilyName, self.TypeName, self.Count)
        return u"{} ({}x)".format(self.TypeName, self.Count)

    @property
    def LuminousFluxStr(self):
        if self.sample_luminaire and getattr(self.sample_luminaire, "luminous_flux", None) is not None:
            return u"{:.0f} lm".format(self.sample_luminaire.luminous_flux)
        return u"-"

    @property
    def PhotometricFileShort(self):
        if self.sample_luminaire and getattr(self.sample_luminaire, "photometric_file", None):
            if os.path.exists(self.sample_luminaire.photometric_file):
                return os.path.basename(self.sample_luminaire.photometric_file)
        return u"Standard-Downlight (Ersatz)"

    @property
    def StatusColor(self):
        if self.sample_luminaire and getattr(self.sample_luminaire, "photometric_file", None):
            return Brushes.LightGreen
        return Brushes.LightGray

    @property
    def StatusFg(self):
        if self.sample_luminaire and getattr(self.sample_luminaire, "photometric_file", None):
            return Brushes.DarkGreen
        return Brushes.DarkSlateGray

    @property
    def StatusText(self):
        if self.sample_luminaire and getattr(self.sample_luminaire, "photometric_file", None):
            return u"Zugewiesen"
        return u"Standard"


class ProjectLuminaireTypeViewModel(System.Object):
    """WPF-kompatibles ViewModel für einen projektweiten Leuchtentyp."""
    def __init__(self, family_name, type_name, instance_count, sample_element_id=None,
                 luminous_flux=3000.0, photometric_file="", photometric_data=None,
                 is_disabled=False, on_changed_callback=None, datasheet_file=""):
        self.family_name = family_name
        self.type_name = type_name
        self.instance_count = instance_count
        self.sample_element_id = sample_element_id
        self.luminous_flux = luminous_flux
        self.photometric_file = photometric_file
        self.photometric_data = photometric_data
        self.is_disabled = bool(is_disabled)
        self.on_changed_callback = on_changed_callback
        self.datasheet_file = datasheet_file or ""

    @property
    def DatasheetFile(self):
        return self.datasheet_file

    @DatasheetFile.setter
    def DatasheetFile(self, val):
        self.datasheet_file = val or ""

    @property
    def DatasheetFileShort(self):
        if self.datasheet_file and os.path.exists(self.datasheet_file):
            return os.path.basename(self.datasheet_file)
        return u"– Kein Datenblatt –"

    @property
    def HasDatasheet(self):
        return bool(self.datasheet_file and os.path.exists(self.datasheet_file))

    @property
    def IsDisabled(self):
        return self.is_disabled

    @IsDisabled.setter
    def IsDisabled(self, val):
        self.is_disabled = bool(val)
        if self.on_changed_callback:
            try:
                self.on_changed_callback(self)
            except Exception:
                pass

    @property
    def IsActiveForCalculation(self):
        return not self.is_disabled

    @IsActiveForCalculation.setter
    def IsActiveForCalculation(self, val):
        self.IsDisabled = not bool(val)

    @property
    def DisplayOpacity(self):
        return 0.40 if self.is_disabled else 1.0

    @property
    def Key(self):
        return u"{} : {}".format(self.family_name, self.type_name)

    @property
    def FamilyName(self):
        return self.family_name

    @property
    def TypeName(self):
        return self.type_name

    @property
    def DisplayName(self):
        return u"{} : {}".format(self.family_name, self.type_name)

    @property
    def CountStr(self):
        return u"{}x".format(self.instance_count)

    @property
    def FluxStr(self):
        return u"{:.0f} lm".format(self.luminous_flux)

    @property
    def IsAssigned(self):
        return bool(self.photometric_file and os.path.exists(self.photometric_file))

    @property
    def StatusText(self):
        if self.is_disabled:
            return u"⊘ Deaktiviert"
        return u"✓ Zugewiesen" if self.IsAssigned else u"⚠ Keine LDT"

    @property
    def StatusColor(self):
        if self.is_disabled:
            return Brushes.LightGray
        return Brushes.LightGreen if self.IsAssigned else Brushes.LightGray

    @property
    def StatusBg(self):
        return self.StatusColor

    @property
    def StatusFg(self):
        if self.is_disabled:
            return Brushes.DarkSlateGray
        return Brushes.DarkGreen if self.IsAssigned else Brushes.DarkSlateGray

    @property
    def PhotometricFileShort(self):
        if self.photometric_file and os.path.exists(self.photometric_file):
            return os.path.basename(self.photometric_file)
        return u"Standard-Downlight (Ersatz)"

    @property
    def LdtLuminaireName(self):
        if self.photometric_data and getattr(self.photometric_data, "luminaire_name", None):
            return self.photometric_data.luminaire_name
        return u"-"


class MultiRoomRowViewModel(System.Object):
    """ViewModel für Zeilen in der Multi-Room Gesamtübersicht."""
    def __init__(self, result):
        self.result = result

    @property
    def RoomNumber(self):
        return self.result.room_number

    @property
    def RoomName(self):
        return self.result.room_name

    @property
    def AreaStr(self):
        return u"{:.2f}".format(self.result.room_area)

    @property
    def LumsCount(self):
        return str(len(self.result.luminaires))

    @property
    def TargetStr(self):
        return u"{:.0f}".format(self.result.settings.target_illuminance)

    @property
    def EmStr(self):
        return u"{:.1f}".format(self.result.em)

    @property
    def EminStr(self):
        return u"{:.1f}".format(self.result.emin)

    @property
    def EmaxStr(self):
        return u"{:.1f}".format(self.result.emax)

    @property
    def U0Str(self):
        return u"{:.3f}".format(self.result.u0)

    @property
    def TargetU0Str(self):
        t_u0 = getattr(self.result, "target_u0", getattr(self.result.settings, "target_u0", 0.60) if self.result.settings else 0.60)
        return u"{:.2f}".format(t_u0 or 0.60)

    @property
    def CeilingEmStr(self):
        return u"{:.1f}".format(getattr(self.result, "em_ceiling", 0.0) or 0.0)

    @property
    def WallsEmStr(self):
        return u"{:.1f}".format(getattr(self.result, "em_walls", 0.0) or 0.0)

    @property
    def CylindricalEmStr(self):
        return u"{:.1f}".format(getattr(self.result, "em_cylindrical", 0.0) or 0.0)

    @property
    def RoomTypeStr(self):
        return getattr(getattr(self.result, "settings", None), "room_type", None) or u""

    @property
    def UgrStr(self):
        ugr = ugr_value(self.result)
        return u"{:.1f}".format(ugr) if ugr is not None else u"–"

    @property
    def NormComplianceStr(self):
        return u"Konform" if all_requirements_met(self.result) else u"Nicht konform"

    @property
    def StatusCode(self):
        return room_status(self.result)

    @property
    def StatusStr(self):
        code = self.StatusCode
        failed = failed_checks(self.result)
        if code == STATUS_NOT_MET and failed:
            return u"✗ " + u"; ".join(failed)
        if code == STATUS_MET:
            return u"✓ Erfüllt"
        return status_label(code)

    @property
    def IssuesStr(self):
        notes = result_warnings(self.result)
        return u"\n".join(notes)

    @property
    def IssuesCountStr(self):
        n = len(result_warnings(self.result))
        return str(n) if n else u""



# ------------------------------------------------------------------------------
# Arbeitsablauf (PLAN.md 3.1): Status der drei Schritte
# ------------------------------------------------------------------------------

ROOM_FILTERS = ("all", "not_met", "outdated", "missing_type", "not_calculated", "with_notes")


def room_matches_filter(room_vm, filter_key):
    """Room list filter by status (CboRoomFilter)."""
    if not filter_key or filter_key == "all":
        return True
    code = room_vm.StatusCode
    if filter_key == "not_met":
        return code == STATUS_NOT_MET
    if filter_key == "outdated":
        return code == STATUS_OUTDATED
    if filter_key == "missing_type":
        return code == STATUS_MISSING_TYPE or (room_vm.room_type_missing and not room_vm.is_deactivated)
    if filter_key == "not_calculated":
        return code in (STATUS_NOT_CALCULATED, STATUS_MISSING_TYPE)
    if filter_key == "with_notes":
        return bool(room_vm.result is not None and result_warnings(room_vm.result))
    return True


def step_status_texts(room_vms, luminaire_type_vms):
    """
    Texts for the three workflow steps:
    (1) luminaire types without photometry, (2) rooms without room type, (3) results.
    """
    types = [t for t in (luminaire_type_vms or []) if not getattr(t, "is_disabled", False)]
    missing_ldt = [t for t in types if not t.IsAssigned]
    if not types:
        step1 = u"Keine Leuchten im Modell gefunden"
    elif missing_ldt:
        step1 = u"{} Typen · ⚠ {} ohne LDT (Ersatz-Downlight)".format(len(types), len(missing_ldt))
    else:
        step1 = u"{} Typen · ✓ alle mit LDT".format(len(types))

    rooms = [r for r in (room_vms or []) if not r.is_deactivated]
    missing_type = [r for r in rooms if r.room_type_missing]
    if missing_type:
        step2 = u"{} Räume · ⚠ {} ohne Raumtyp".format(len(rooms), len(missing_type))
    else:
        step2 = u"{} Räume · ✓ alle mit Raumtyp".format(len(rooms))

    counts = {}
    for r in rooms:
        code = r.StatusCode
        counts[code] = counts.get(code, 0) + 1
    parts = []
    if counts.get(STATUS_MET):
        parts.append(u"✓ {} erfüllt".format(counts[STATUS_MET]))
    if counts.get(STATUS_NOT_MET):
        parts.append(u"✗ {} nicht erfüllt".format(counts[STATUS_NOT_MET]))
    if counts.get(STATUS_OUTDATED):
        parts.append(u"{} veraltet".format(counts[STATUS_OUTDATED]))
    open_count = counts.get(STATUS_NOT_CALCULATED, 0) + counts.get(STATUS_MISSING_TYPE, 0)
    if open_count:
        parts.append(u"{} offen".format(open_count))
    step3 = u" · ".join(parts) if parts else u"Noch nichts berechnet"
    return step1, step2, step3
