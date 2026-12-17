# -*- coding: utf-8 -*-
"""
Revit Lighting Fixture extractor:
Reads positions, rotations, family, type, and luminous flux from Revit model.
Performs robust spatial and geometric assignment to MEP spaces with 3D Z-elevation bounds.
Transforms coordinates from Revit feet to SI meters.
"""

import math
import re
from core.models import Luminaire, compute_light_point_z, long_axis_from_extents
from core.logger import log_warning, log_info
from core.config import (
    FEET_TO_METERS, Z_FLOOR_TOLERANCE_LOWER, Z_CEILING_TOLERANCE_UPPER,
    KNOWN_FAMILY_LONG_AXIS_MAP, DEFAULT_FAMILY_LONG_AXIS
)
from revit_adapter.common import get_element_id_int


FLUX_PARAM_NAMES = [
    u"Lichtstrom",
    u"Bemessungslichtstrom",
    u"Initial Delivered Luminous Flux",
    u"Luminous Flux",
    u"Lampenlichtstrom",
    u"Lichtstrom (lm)",
    u"Lichtstrom initial"
]

PHOTOMETRIC_PARAM_NAMES = [
    u"Photometric Web File",
    u"Photometrische Datei",
    u"LDT-Datei",
    u"IES-Datei",
    u"Photometrie",
    u"Lichtstärkeverteilung"
]


LIGHT_SOURCE_CATEGORY_NAMES = (u"lichtquelle", u"lichtquellen", u"light source", u"light sources")


def geometry_extents(geo, is_excluded=None, _depth=0):
    """
    Ausdehnung (min_x, min_y, min_z, max_x, max_y, max_z) in Fuß der Körpergeometrie einer Familie:
    nur Volumenkörper mit Volumen und Netze. Linien, Punkte, leere Körper und alles, was
    is_excluded(obj) als auszuschließen meldet (die in Leuchtenfamilien integrierte Lichtquelle),
    bleiben außen vor. Duck-Typing statt Revit-Typen, damit die Funktion ohne Revit testbar ist.
    Gibt None zurück, wenn kein Körper gefunden wurde.
    """
    if geo is None or _depth > 8:
        return None
    lo = [None, None, None]
    hi = [None, None, None]

    def _add(p):
        for i, v in enumerate((p.X, p.Y, p.Z)):
            v = float(v)
            if lo[i] is None or v < lo[i]:
                lo[i] = v
            if hi[i] is None or v > hi[i]:
                hi[i] = v

    for g in geo:
        if g is None:
            continue
        try:
            if is_excluded is not None and is_excluded(g):
                continue
        except Exception:
            pass
        try:
            if hasattr(g, "GetInstanceGeometry"):
                sub = geometry_extents(g.GetInstanceGeometry(), is_excluded, _depth + 1)
                if sub is not None:
                    _add(_Pt(sub[0], sub[1], sub[2]))
                    _add(_Pt(sub[3], sub[4], sub[5]))
            elif hasattr(g, "Edges") and hasattr(g, "Volume"):
                if float(g.Volume) <= 1e-9:
                    continue
                for edge in g.Edges:
                    for p in edge.Tessellate():
                        _add(p)
            elif hasattr(g, "Vertices") and hasattr(g, "NumTriangles"):
                for p in g.Vertices:
                    _add(p)
        except Exception:
            continue
    if lo[0] is None:
        return None
    return (lo[0], lo[1], lo[2], hi[0], hi[1], hi[2])


class _Pt(object):
    def __init__(self, x, y, z):
        self.X, self.Y, self.Z = x, y, z


def is_light_source_geometry(obj, doc):
    """True, wenn das Geometrieobjekt zur Unterkategorie Lichtquelle (OST_LightingFixtureSource) gehört."""
    try:
        gid = getattr(obj, "GraphicsStyleId", None)
        if gid is None or doc is None:
            return False
        gs = doc.GetElement(gid)
        cat = getattr(gs, "GraphicsStyleCategory", None) if gs is not None else None
        while cat is not None:
            try:
                from Autodesk.Revit.DB import BuiltInCategory
                cid = getattr(cat, "Id", None)
                val = getattr(cid, "Value", None)
                if val is None:
                    val = getattr(cid, "IntegerValue", None)
                if val is not None and int(val) == int(BuiltInCategory.OST_LightingFixtureSource):
                    return True
            except Exception:
                pass
            if (getattr(cat, "Name", u"") or u"").strip().lower() in LIGHT_SOURCE_CATEGORY_NAMES:
                return True
            cat = getattr(cat, "Parent", None)
    except Exception:
        return False
    return False


DEFAULT_PENDANT_PARAM_NAMES = [
    u"Abstand zw. Leuchte u. Decke",
    u"Pendellänge",
    u"Abhängehöhe",
    u"LB_Pendellaenge",
]


def _pendant_length_m(p):
    """Pendellänge in m aus einem Revit-Parameter (Länge intern in Fuß, sonst Zahl/Text in m oder mm)."""
    if p is None or not p.HasValue:
        return None
    try:
        from Autodesk.Revit.DB import StorageType
        st = p.StorageType
        if st == StorageType.Double:
            v = float(p.AsDouble()) * FEET_TO_METERS
            return v if 0.0 <= v <= 20.0 else None
        if st in (StorageType.String, StorageType.Integer):
            text = p.AsString() if st == StorageType.String else u"{}".format(p.AsInteger())
            m = re.match(r"^\s*(\d+(?:[.,]\d+)?)\s*(mm|cm|m)?", text or u"", re.IGNORECASE)
            if not m:
                return None
            v = float(m.group(1).replace(u",", u"."))
            unit = (m.group(2) or u"").lower()
            if unit == u"mm" or (unit == u"" and v >= 20.0):
                v /= 1000.0
            elif unit == u"cm":
                v /= 100.0
            return v if 0.0 <= v <= 20.0 else None
    except Exception:
        pass
    return None


class FixtureExtractor(object):
    # Lichtpunkt aus der Unterkante der Leuchtengeometrie statt aus dem Einfügepunkt (settings: light_point_from_geometry)
    USE_GEOMETRY_LIGHT_POINT = True
    # Parameter mit der Pendellänge (settings: pendant_length_parameters)
    PENDANT_PARAM_NAMES = list(DEFAULT_PENDANT_PARAM_NAMES)
    # Längsachse je Familientyp aus der Geometrie (Cache, wird beim Neueinlesen geleert)
    _GEOMETRY_AXIS_CACHE = {}
    """
    Extracts Lighting Fixtures (OST_LightingFixtures) and maps them into Luminaire models.
    """

    @classmethod
    def get_all_fixtures(cls, doc):
        """Returns all placed Lighting Fixture instances in the document."""
        cls._GEOMETRY_AXIS_CACHE = {}
        try:
            from Autodesk.Revit.DB import FilteredElementCollector, BuiltInCategory
            collector = FilteredElementCollector(doc) \
                .OfCategory(BuiltInCategory.OST_LightingFixtures) \
                .WhereElementIsNotElementType() \
                .ToElements()
            return list(collector)
        except Exception:
            return []

    @classmethod
    def extract_family_and_type(cls, elem):
        """
        Extracts Family name and Familientyp (Type name) reliably.
        Priority:
        1. elem.Symbol.Family.Name & elem.Symbol.Name (canonical Revit API for FamilyInstance)
        2. doc.GetElement(elem.GetTypeId()) Name & Family.Name / FamilyName
        3. elem.Name (for FamilyInstance, Name returns Type name)
        4. BuiltInParameters & LookupParameters
        """
        family_name = u""
        type_name = u""
        type_id_int = None

        # --- TIER 1: Direct elem.Symbol (FamilySymbol on FamilyInstance) ---
        try:
            sym = getattr(elem, "Symbol", None)
            if sym:
                # 1a. Family Name via sym.Family.Name
                try:
                    fam_obj = getattr(sym, "Family", None)
                    if fam_obj:
                        f_name = getattr(fam_obj, "Name", None)
                        if f_name:
                            val = u"{}".format(f_name).strip()
                            if val:
                                family_name = val
                except Exception:
                    pass

                # 1b. Fallback Family Name via sym.FamilyName
                if not family_name:
                    try:
                        f_name = getattr(sym, "FamilyName", None)
                        if f_name:
                            val = u"{}".format(f_name).strip()
                            if val and val not in (u"Leuchten", u"Lighting Fixtures"):
                                family_name = val
                    except Exception:
                        pass

                # 1c. Type Name via sym.Name
                try:
                    t_name = getattr(sym, "Name", None)
                    if t_name:
                        val = u"{}".format(t_name).strip()
                        if val and val not in (u"Typ", u"Type"):
                            type_name = val
                except Exception:
                    pass

                # 1d. Type Element ID
                try:
                    if hasattr(sym, "Id") and sym.Id:
                        type_id_int = get_element_id_int(sym.Id)
                except Exception:
                    pass
        except Exception:
            pass

        # --- TIER 2: Via elem.GetTypeId() -> doc.GetElement(type_id) ---
        try:
            if hasattr(elem, "GetTypeId"):
                t_id = elem.GetTypeId()
                t_id_val = get_element_id_int(t_id)
                if t_id and t_id_val != -1:
                    if type_id_int is None:
                        type_id_int = t_id_val
                    doc = getattr(elem, "Document", None)
                    if doc:
                        type_el = doc.GetElement(t_id)
                        if type_el:
                            # Type Name
                            if not type_name or type_name in (u"Typ", u"Type"):
                                try:
                                    t_name = getattr(type_el, "Name", None)
                                    if t_name:
                                        val = u"{}".format(t_name).strip()
                                        if val and val not in (u"Typ", u"Type"):
                                            type_name = val
                                except Exception:
                                    pass

                            # Family Name via type_el.Family.Name
                            if not family_name:
                                try:
                                    fam_obj = getattr(type_el, "Family", None)
                                    if fam_obj:
                                        f_name = getattr(fam_obj, "Name", None)
                                        if f_name:
                                            val = u"{}".format(f_name).strip()
                                            if val:
                                                family_name = val
                                except Exception:
                                    pass

                            # Family Name via type_el.FamilyName
                            if not family_name:
                                try:
                                    f_name = getattr(type_el, "FamilyName", None)
                                    if f_name:
                                        val = u"{}".format(f_name).strip()
                                        if val and val not in (u"Leuchten", u"Lighting Fixtures"):
                                            family_name = val
                                except Exception:
                                    pass
        except Exception:
            pass

        # --- TIER 3: Fallback on elem.Name (for FamilyInstance in Revit DB, elem.Name IS the Type name!) ---
        if not type_name or type_name in (u"Typ", u"Type"):
            try:
                el_name = getattr(elem, "Name", None)
                if el_name:
                    val = u"{}".format(el_name).strip()
                    if val and val not in (u"Typ", u"Type"):
                        type_name = val
            except Exception:
                pass

        # --- TIER 4: Parameter inspections ---
        if not family_name or not type_name or type_name in (u"Typ", u"Type"):
            try:
                from Autodesk.Revit.DB import BuiltInParameter
                # Family BuiltInParameters
                if not family_name:
                    for bip in [
                        getattr(BuiltInParameter, "SYMBOL_FAMILY_NAME_PARAM", None),
                        getattr(BuiltInParameter, "ELEM_FAMILY_PARAM", None),
                    ]:
                        if bip is not None:
                            try:
                                p = elem.get_Parameter(bip)
                                if p and p.AsString():
                                    val = u"{}".format(p.AsString()).strip()
                                    if val and val not in (u"Leuchten", u"Lighting Fixtures"):
                                        family_name = val
                                        break
                            except Exception:
                                pass

                # Type BuiltInParameters
                if not type_name or type_name in (u"Typ", u"Type"):
                    for bip in [
                        getattr(BuiltInParameter, "SYMBOL_NAME_PARAM", None),
                        getattr(BuiltInParameter, "ELEM_TYPE_PARAM", None),
                    ]:
                        if bip is not None:
                            try:
                                p = elem.get_Parameter(bip)
                                if p and p.AsString():
                                    val = u"{}".format(p.AsString()).strip()
                                    if val and val not in (u"Typ", u"Type"):
                                        type_name = val
                                        break
                            except Exception:
                                pass
            except Exception:
                pass

        # --- TIER 5: Fallbacks if completely unspecified ---
        if not family_name:
            family_name = u"Leuchtenfamilie"
        if not type_name:
            type_name = u"Standard-Typ"

        return family_name, type_name, type_id_int

    @classmethod
    def geometry_long_axis(cls, elem, type_key=None):
        """
        Längsachse ('X'/'Y') aus der Geometrie der Familie in Familienkoordinaten, sonst None.
        1. Symbolgeometrie (GeometryInstance.GetSymbolGeometry) - unabhängig von der Drehung.
        2. Ersatz: achsparalleler Umgrenzungsrahmen, wenn die Leuchte achsparallel steht.
        """
        key = None
        if type_key is not None:
            try:
                key = u"{}|{}".format(getattr(getattr(elem, "Document", None), "Title", u""), type_key)
            except Exception:
                key = None
        if key is not None and key in cls._GEOMETRY_AXIS_CACHE:
            return cls._GEOMETRY_AXIS_CACHE[key]
        axis = None
        try:
            from Autodesk.Revit.DB import Options, GeometryInstance
            geo = elem.get_Geometry(Options())
            if geo is not None:
                for g in geo:
                    if isinstance(g, GeometryInstance):
                        sg = g.GetSymbolGeometry()
                        # Körpergeometrie ohne integrierte Lichtquelle, sonst Rahmen der Symbolgeometrie
                        doc = getattr(elem, "Document", None)
                        ext = geometry_extents(sg, lambda o: is_light_source_geometry(o, doc))
                        if ext is not None:
                            axis = long_axis_from_extents((ext[3] - ext[0]) * FEET_TO_METERS,
                                                          (ext[4] - ext[1]) * FEET_TO_METERS)
                        else:
                            bb = sg.GetBoundingBox() if sg is not None else None
                            if bb is not None:
                                axis = long_axis_from_extents((bb.Max.X - bb.Min.X) * FEET_TO_METERS,
                                                              (bb.Max.Y - bb.Min.Y) * FEET_TO_METERS)
                        break
        except Exception:
            axis = None
        if key is not None:
            cls._GEOMETRY_AXIS_CACHE[key] = axis
        if axis is None:
            # Ersatz über den Umgrenzungsrahmen (nur bei achsparalleler Leuchte eindeutig)
            try:
                bb = elem.get_BoundingBox(None)
                tf = elem.GetTransform()
                if bb is not None and tf is not None:
                    wx = (bb.Max.X - bb.Min.X) * FEET_TO_METERS
                    wy = (bb.Max.Y - bb.Min.Y) * FEET_TO_METERS
                    bxx = abs(float(tf.BasisX.X))
                    bxy = abs(float(tf.BasisX.Y))
                    if bxx > 0.996:
                        axis = long_axis_from_extents(wx, wy)
                    elif bxy > 0.996:
                        axis = long_axis_from_extents(wy, wx)
            except Exception:
                axis = None
        return axis

    @classmethod
    def extract_luminaire(cls, elem, family_long_axis_map=None, warnings_collector=None):
        """
        Extracts position, rotation, family, type, and photometric metadata from a Revit fixture.
        Returns Luminaire domain instance.
        """
        try:
            from Autodesk.Revit.DB import LocationPoint
        except ImportError:
            LocationPoint = None

        elem_id = get_element_id_int(elem)

        # Extract Family and Familientyp
        family_name, type_name, type_id_int = cls.extract_family_and_type(elem)

        # Determine family_long_axis ("X" or "Y")
        long_axis = None
        # 1. Parameter inspection on instance or type
        for param_candidate in [u"FamilyLongAxis", u"Längsachse", u"family_long_axis", u"Laengsachse"]:
            p = elem.LookupParameter(param_candidate) if hasattr(elem, "LookupParameter") else None
            if p and p.HasValue:
                s_val = p.AsString()
                if s_val and s_val.strip().upper() in (u"X", u"Y"):
                    long_axis = s_val.strip().upper()
                    break
            if hasattr(elem, "Symbol") and elem.Symbol and hasattr(elem.Symbol, "LookupParameter"):
                p_sym = elem.Symbol.LookupParameter(param_candidate)
                if p_sym and p_sym.HasValue:
                    s_val = p_sym.AsString()
                    if s_val and s_val.strip().upper() in (u"X", u"Y"):
                        long_axis = s_val.strip().upper()
                        break

        # 2. Configurable mapping inspection
        if long_axis is None:
            active_map = KNOWN_FAMILY_LONG_AXIS_MAP.copy()
            if family_long_axis_map:
                active_map.update(family_long_axis_map)
            fam_lower = family_name.lower()
            typ_lower = type_name.lower()
            for k_fam, axis_val in active_map.items():
                if k_fam.lower() in fam_lower or k_fam.lower() in typ_lower:
                    long_axis = str(axis_val).upper()
                    break

        # 3. Längere Seite der Familiengeometrie (Familienkoordinaten)
        if long_axis is None:
            long_axis = cls.geometry_long_axis(elem, type_id_int)

        # 4. Default fallback with diagnostic warning for unknown families
        if long_axis is None:
            long_axis = DEFAULT_FAMILY_LONG_AXIS  # "Y"
            warn_msg = u"Warnung: Leuchtenfamilie '{}' hat unbekannte Längsachsen-Ausrichtung. Es wird Standard '{}' angenommen.".format(
                family_name, long_axis
            )
            log_warning(warn_msg)
            if warnings_collector is not None:
                warnings_collector.append(warn_msg)

        # Position and Rotation
        x_m = 0.0
        y_m = 0.0
        z_m = 2.80
        rot_deg = 0.0

        loc = elem.Location
        if loc:
            if hasattr(loc, "Point") and loc.Point:
                pt = loc.Point
                x_m = pt.X * FEET_TO_METERS
                y_m = pt.Y * FEET_TO_METERS
                z_m = pt.Z * FEET_TO_METERS

            if hasattr(loc, "Rotation"):
                try:
                    rot_deg = math.degrees(float(loc.Rotation)) % 360.0
                except Exception:
                    rot_deg = 0.0

        # CLASSIFICATION: NORMATIV / FACHLICH-STANDARD (Achskonvention)
        # Achskonvention Revit vs. EULUMDAT:
        # - In EULUMDAT (Ityp 2) liegt die Leuchtenlängsachse auf C90-C270 (lokales +Y), die Querachse auf C0-C180 (+X).
        # - Für die OleveonF-Familie liegt die Leuchtenlänge (1257 mm) entlang der Familien-Y-Achse, die Breite (102 mm) auf X.
        #   Mit C0 = +X und C90 = +Y ist bei family_long_axis == "Y" KEIN Versatz nötig (direkte 1:1 Abbildung).
        # - Bei Familien mit Längsachse auf X (family_long_axis == "X") liegt die Länge auf Revit BasisX.
        #   Um BasisX (Länge) auf lokales u_y (C90) abzubilden, wird um -90° gedreht (u_y = BasisX, u_x = -BasisY).
        rot_matrix = None
        if hasattr(elem, "GetTransform"):
            try:
                tf = elem.GetTransform()
                if tf and hasattr(tf, "BasisX"):
                    bx = (float(tf.BasisX.X), float(tf.BasisX.Y), float(getattr(tf.BasisX, "Z", 0.0)))
                    norm = math.hypot(bx[0], bx[1])
                    if norm > 1e-4:
                        rot_deg = math.degrees(math.atan2(bx[1], bx[0])) % 360.0
                    if hasattr(tf, "BasisY") and hasattr(tf, "BasisZ"):
                        by = (float(tf.BasisY.X), float(tf.BasisY.Y), float(tf.BasisY.Z))
                        bz = (float(tf.BasisZ.X), float(tf.BasisZ.Y), float(tf.BasisZ.Z))

                        # CLASSIFICATION: NORMATIV / FACHLICH-STANDARD (Decken- und flächenbasierte Leuchten)
                        # Im photometrischen Modell zeigt Nadir (Hauptabstrahlrichtung gamma=0) entlang -u_z.
                        # Damit das Licht in den Raum nach unten (-Z) strahlt, muss u_z im Weltkoordinatensystem nach oben (+Z) weisen.
                        # Bei flächenbasierten Deckenleuchten in Revit (Face-Hosted an Deckenunterseite) zeigt Revit BasisZ nach unten (Z < 0).
                        # In diesem Fall wird die Z-Achse invertiert und die Orientierung rechtshändig gehalten (det(R) = +1).
                        if bz[2] < -0.1:
                            adj_bz = (-bz[0], -bz[1], -bz[2])
                            if long_axis == "X":
                                rot_matrix = (by, bx, adj_bz)
                            else:
                                adj_by = (-by[0], -by[1], -by[2])
                                rot_matrix = (bx, adj_by, adj_bz)
                        else:
                            if long_axis == "X":
                                # Rotate 90°: Revit BasisX (length) -> local u_y (C90), -BasisY -> local u_x (C0)
                                rot_matrix = ((-by[0], -by[1], -by[2]), bx, bz)
                            else:
                                # Long axis Y: Revit axes match EULUMDAT directly
                                rot_matrix = (bx, by, bz)
                        # Oben stehen die lokalen Achsen (u_x, u_y, u_z) zeilenweise. Luminaire.get_rotation_matrix()
                        # erwartet sie spaltenweise (R = [u_x u_y u_z], Welt = R * lokal) -> transponieren.
                        # Ohne diesen Schritt würden schräg gedrehte Leuchten gespiegelt (-Winkel) gerechnet.
                        rot_matrix = tuple(tuple(rot_matrix[j][i] for j in range(3)) for i in range(3))
            except Exception:
                pass

        if long_axis == "X":
            rot_deg = (rot_deg - 90.0) % 360.0

        # Luminous Flux (search instance then type parameters, with robust string fallback)
        def _get_flux(p):
            if not p or not p.HasValue:
                return None
            try:
                v = p.AsDouble()
                if v is not None and v > 0.0:
                    return float(v)
            except Exception:
                pass
            try:
                s = p.AsString() or p.AsValueString()
                if s:
                    cleaned = re.sub(r"[^\d,\.]", "", s).replace(",", ".")
                    if cleaned:
                        cv = float(cleaned)
                        if cv > 0.0:
                            return cv
            except Exception:
                pass
            return None

        flux_val = None
        for p_name in FLUX_PARAM_NAMES:
            p = elem.LookupParameter(p_name) if hasattr(elem, "LookupParameter") else None
            flux_val = _get_flux(p)
            if flux_val is not None:
                break

        if flux_val is None and hasattr(elem, "Symbol") and elem.Symbol and hasattr(elem.Symbol, "LookupParameter"):
            for p_name in FLUX_PARAM_NAMES:
                p = elem.Symbol.LookupParameter(p_name)
                flux_val = _get_flux(p)
                if flux_val is not None:
                    break

        # Photometric file name (search instance then type)
        photo_file = u""
        for p_name in PHOTOMETRIC_PARAM_NAMES:
            p = elem.LookupParameter(p_name) if hasattr(elem, "LookupParameter") else None
            if p and p.HasValue:
                val = p.AsString()
                if val and val.strip():
                    photo_file = val.strip()
                    break

        if not photo_file and hasattr(elem, "Symbol") and elem.Symbol and hasattr(elem.Symbol, "LookupParameter"):
            for p_name in PHOTOMETRIC_PARAM_NAMES:
                p = elem.Symbol.LookupParameter(p_name)
                if p and p.HasValue:
                    val = p.AsString()
                    if val and val.strip():
                        photo_file = val.strip()
                        break

        # Emission direction
        emit_downwards = True
        try:
            facing = getattr(elem, "FacingOrientation", None)
            if facing and hasattr(facing, "Z") and facing.Z > 0.7:
                emit_downwards = False
        except Exception:
            pass

        # Lichtpunkt: Unter- bzw. Oberkante der Leuchtengeometrie (unabhängig vom Einfügepunkt der Familie)
        insertion_z = z_m
        body_top = None
        if cls.USE_GEOMETRY_LIGHT_POINT:
            bmin = bmax = None
            # Körpergeometrie ohne Lichtquelle: Leuchtenfamilien enthalten oft eine Lichtquelle
            # (Lichtkegel), die weit unter den Leuchtenkörper reicht und im Umgrenzungsrahmen steckt.
            try:
                from Autodesk.Revit.DB import Options
                opt = Options()
                try:
                    from Autodesk.Revit.DB import ViewDetailLevel
                    opt.DetailLevel = ViewDetailLevel.Fine
                except Exception:
                    pass
                doc = getattr(elem, "Document", None)
                ext = geometry_extents(elem.get_Geometry(opt), lambda o: is_light_source_geometry(o, doc))
                if ext is not None:
                    bmin = ext[2] * FEET_TO_METERS
                    bmax = ext[5] * FEET_TO_METERS
            except Exception:
                bmin = bmax = None
            try:
                bb = elem.get_BoundingBox(None) if bmin is None else None
                if bb is not None:
                    oz = 0.0
                    try:
                        if bb.Transform is not None:
                            oz = float(bb.Transform.Origin.Z)
                    except Exception:
                        oz = 0.0
                    bmin = (float(bb.Min.Z) + oz) * FEET_TO_METERS
                    bmax = (float(bb.Max.Z) + oz) * FEET_TO_METERS
            except Exception:
                bmin = bmax = None
            z_m, _src = compute_light_point_z(insertion_z, bmin, bmax, emit_downwards)
            body_top = bmax if _src == "geometry" else None

        lum = Luminaire(
            luminaire_id=elem_id,
            family_name=family_name,
            type_name=type_name,
            x=x_m,
            y=y_m,
            z=z_m,
            rotation=rot_deg,
            luminous_flux=flux_val,
            photometric_file=photo_file,
            type_id=type_id_int,
            emit_downwards=emit_downwards,
            rotation_matrix=rot_matrix,
            family_long_axis=long_axis
        )
        lum.insertion_z = insertion_z
        lum.body_top_z = body_top if cls.USE_GEOMETRY_LIGHT_POINT else None
        # Pendellänge (Exemplar vor Typ); nur für den Lichtpunkt abgehängter Leuchten
        for owner in (elem, getattr(elem, "Symbol", None)):
            if owner is None or not hasattr(owner, "LookupParameter") or lum.pendant_length is not None:
                continue
            for p_name in cls.PENDANT_PARAM_NAMES:
                try:
                    v = _pendant_length_m(owner.LookupParameter(p_name))
                except Exception:
                    v = None
                if v is not None:
                    lum.pendant_length = v
                    break
        return lum

    @classmethod
    def prepare_fixtures_cache(cls, doc, all_fixtures=None, family_long_axis_map=None, warnings_collector=None):
        """
        Pre-extracts (elem, lum) tuples for all valid fixtures in the document.
        Filters out demolished elements and secondary design options once (Item 15).
        Returns a list of tuples: [(elem, lum), ...]
        """
        if all_fixtures is None:
            all_fixtures = cls.get_all_fixtures(doc)

        cached_fixtures = []
        for elem in all_fixtures:
            # 0a. Demolished filter
            try:
                from Autodesk.Revit.DB import BuiltInParameter
                p_demo = elem.get_Parameter(BuiltInParameter.PHASE_DEMOLISHED)
                if p_demo and p_demo.AsElementId():
                    if get_element_id_int(p_demo.AsElementId()) != -1:
                        continue
            except Exception:
                pass

            # 0b. Secondary Design Option filter
            try:
                do = getattr(elem, "DesignOption", None)
                if do and hasattr(do, "IsPrimary") and not do.IsPrimary:
                    continue
            except Exception:
                pass

            try:
                lum = cls.extract_luminaire(elem, family_long_axis_map=family_long_axis_map,
                                            warnings_collector=warnings_collector)
                if lum:
                    cached_fixtures.append((elem, lum))
            except Exception as ex:
                log_warning(u"Leuchte konnte nicht extrahiert werden: {}".format(ex))
                continue

        log_info(u"FixtureExtractor: {} Leuchten vorab gecacht.".format(len(cached_fixtures)))
        return cached_fixtures

    @classmethod
    def get_fixtures_for_room(cls, doc, room_geometry, all_fixtures=None,
                              family_long_axis_map=None, warnings_collector=None):

        """
        Finds all lighting fixtures that belong to the specified room.
        Supports both raw Revit elements and pre-extracted (elem, lum) cache tuples in all_fixtures.
        Applies strict physical 3D Z-elevation bounds:
        - floor_z = room_geometry.level_elevation
        - ceil_z = floor_z + room_geometry.height
        - z_min = floor_z - 0.08 m
        - z_max = ceil_z + 0.35 m
        """
        if all_fixtures is None:
            all_fixtures = cls.get_all_fixtures(doc)

        room_id_int = int(room_geometry.id)
        room_luminaires = []

        floor_z = getattr(room_geometry, "level_elevation", 0.0)
        h = getattr(room_geometry, "height", 3.00)
        if not h or h <= 0.5:
            h = 3.00
        ceil_z = floor_z + h
        z_min = floor_z - Z_FLOOR_TOLERANCE_LOWER
        z_max = ceil_z + Z_CEILING_TOLERANCE_UPPER

        space_elem = None
        if doc and hasattr(doc, "GetElement"):
            try:
                from Autodesk.Revit.DB import ElementId
                space_elem = doc.GetElement(ElementId(room_id_int))
            except Exception:
                space_elem = None

        for item in all_fixtures:
            if isinstance(item, tuple) and len(item) == 2:
                elem, lum = item
            else:
                elem = item
                # 0a. Demolished filter
                try:
                    from Autodesk.Revit.DB import BuiltInParameter
                    p_demo = elem.get_Parameter(BuiltInParameter.PHASE_DEMOLISHED)
                    if p_demo and p_demo.AsElementId():
                        if get_element_id_int(p_demo.AsElementId()) != -1:
                            continue
                except Exception:
                    pass

                # 0b. Secondary Design Option filter
                try:
                    do = getattr(elem, "DesignOption", None)
                    if do and hasattr(do, "IsPrimary") and not do.IsPrimary:
                        continue
                except Exception:
                    pass

                try:
                    lum = cls.extract_luminaire(elem, family_long_axis_map=family_long_axis_map,
                                                warnings_collector=warnings_collector)
                except Exception:
                    continue


            # Hard gatekeeper: Luminaire MUST be physically inside the 3D vertical envelope of this room!
            if lum.z < z_min or lum.z > z_max:
                continue

            assigned = False

            # 1. Native Space check (Revit MEP spatial assignment)
            sp = getattr(elem, "Space", None)
            sp_id = get_element_id_int(sp) if sp else None
            if sp_id is not None and sp_id > 0:
                if sp_id == room_id_int:
                    assigned = True
                else:
                    # Fixture explicitly belongs to another space in model
                    continue

            # 1b. Phase-aware Space check
            if not assigned and sp_id is None and doc and hasattr(elem, "get_Space"):
                try:
                    for phase in doc.Phases:
                        p_sp = elem.get_Space(phase)
                        if p_sp:
                            p_sp_id = get_element_id_int(p_sp)
                            if p_sp_id == room_id_int:
                                assigned = True
                                break
                            elif p_sp_id > 0:
                                sp_id = p_sp_id
                                break
                except Exception:
                    pass
                if not assigned and sp_id is not None and sp_id > 0:
                    continue

            # 2. Native Room check (Revit architectural room assignment)
            if not assigned:
                rm = getattr(elem, "Room", None)
                rm_id = get_element_id_int(rm) if rm else None
                if rm_id is not None and rm_id > 0:
                    if rm_id == room_id_int:
                        assigned = True
                    else:
                        continue

            # 2b. Phase-aware Room check
            if not assigned and doc and hasattr(elem, "get_Room"):
                try:
                    for phase in doc.Phases:
                        p_rm = elem.get_Room(phase)
                        if p_rm:
                            p_rm_id = get_element_id_int(p_rm)
                            if p_rm_id == room_id_int:
                                assigned = True
                                break
                            elif p_rm_id > 0:
                                rm_id = p_rm_id
                                break
                except Exception:
                    pass
                if not assigned and rm_id is not None and rm_id > 0:
                    continue

            # 3. 3D spatial solid containment (IsPointInSpace / IsPointInRoom) (Item 2)
            if not assigned and space_elem is not None:
                try:
                    from Autodesk.Revit.DB import XYZ
                    pt_xyz = XYZ(lum.x / FEET_TO_METERS, lum.y / FEET_TO_METERS, lum.z / FEET_TO_METERS)
                    if hasattr(space_elem, "IsPointInSpace") and space_elem.IsPointInSpace(pt_xyz):
                        assigned = True
                    elif hasattr(space_elem, "IsPointInRoom") and space_elem.IsPointInRoom(pt_xyz):
                        assigned = True
                    else:
                        # Test slightly below ceiling in case origin sits directly on top boundary plane
                        mid_z_ft = (floor_z + min(1.5, h * 0.5)) / FEET_TO_METERS
                        pt_mid = XYZ(lum.x / FEET_TO_METERS, lum.y / FEET_TO_METERS, mid_z_ft)
                        if hasattr(space_elem, "IsPointInSpace") and space_elem.IsPointInSpace(pt_mid):
                            assigned = True
                        elif hasattr(space_elem, "IsPointInRoom") and space_elem.IsPointInRoom(pt_mid):
                            assigned = True
                except Exception:
                    pass

            # 4. Robust Geometric point-in-polygon check (lum.z already verified by gatekeeper)
            if not assigned:
                if room_geometry.contains_point(lum.x, lum.y):
                    assigned = True

            if assigned:
                room_luminaires.append(lum)

        return room_luminaires
