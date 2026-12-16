# -*- coding: utf-8 -*-
"""
revit_adapter/ceiling_finder.py
Deckenhöhe eines Raums aus Revit (Quellen 2-4 aus core/ceiling.py):

  - Raumparameter (Namen in settings.json: ceiling_height_parameters), Länge, Text oder Zahl
  - Decken (OST_Ceilings) im eigenen Modell und in allen geladenen Verknüpfungen
  - Rohdecken (OST_Floors) im eigenen Modell und in allen geladenen Verknüpfungen

Für die Modellsuche wird an Stichpunkten im Raum eine senkrechte Linie mit der Geometrie der Decken
geschnitten (Solid.IntersectWithCurve, unabhängig von Ansichten und Sichtbarkeit). Je Stichpunkt zählt
die niedrigste Unterseite über 1,80 m; ausgewertet wird der Median (core.ceiling.ceiling_from_samples).
Verknüpfte Modelle werden über ihre Transformation in Projektkoordinaten umgerechnet.
"""

from core.ceiling import (parse_length_m, ceiling_from_samples, sample_points, is_plausible,
                          CEILING_MIN, CEILING_MAX)

FEET_TO_METERS = 0.3048

DEFAULT_PARAMETER_NAMES = [u"Lichte Raumhöhe", u"Deckenhöhe", u"LB_Deckenhoehe"]


def _corners(bb):
    for x in (bb.Min.X, bb.Max.X):
        for y in (bb.Min.Y, bb.Max.Y):
            for z in (bb.Min.Z, bb.Max.Z):
                yield x, y, z


class CeilingFinder(object):
    """Sucht die Deckenhöhe; Kandidaten werden je Modell einmal gesammelt und zwischengespeichert."""

    HOST_DOC = None
    USE_MODEL = True
    PARAMETER_NAMES = list(DEFAULT_PARAMETER_NAMES)
    SAMPLES_PER_SIDE = 3

    _candidates = None
    _candidates_key = None

    @classmethod
    def configure(cls, doc, settings):
        cls.HOST_DOC = doc
        settings = settings or {}
        cls.USE_MODEL = bool(settings.get("ceiling_from_model", True))
        names = settings.get("ceiling_height_parameters")
        if isinstance(names, list):
            cls.PARAMETER_NAMES = [n for n in names if n]
        cls.reset()

    @classmethod
    def reset(cls):
        """Kandidaten neu sammeln (z. B. nach 'Aus Revit neu einlesen' oder neu geladenen Verknüpfungen)."""
        cls._candidates = None
        cls._candidates_key = None

    # ------------------------------------------------------------------ Raumparameter
    @classmethod
    def from_parameter(cls, space):
        try:
            from Autodesk.Revit.DB import StorageType
        except ImportError:
            return None, None
        for name in cls.PARAMETER_NAMES:
            try:
                p = space.LookupParameter(name)
            except Exception:
                p = None
            if p is None or not p.HasValue:
                continue
            v = None
            try:
                st = p.StorageType
                if st == StorageType.Double:
                    v = p.AsDouble() * FEET_TO_METERS
                    if not is_plausible(v):
                        # Zahlenparameter ohne Längeneinheit (z. B. 3000 für mm)
                        v = parse_length_m(p.AsDouble())
                elif st == StorageType.Integer:
                    v = parse_length_m(p.AsInteger())
                elif st == StorageType.String:
                    v = parse_length_m(p.AsString())
            except Exception:
                v = None
            if v is not None and is_plausible(v):
                return v, name
        return None, None

    # ------------------------------------------------------------------ Modell und Verknüpfungen
    @classmethod
    def _collect(cls, doc, tf, source, out):
        from Autodesk.Revit.DB import FilteredElementCollector, BuiltInCategory
        for cat, kind in ((BuiltInCategory.OST_Ceilings, "ceiling"), (BuiltInCategory.OST_Floors, "slab")):
            try:
                elems = FilteredElementCollector(doc).OfCategory(cat).WhereElementIsNotElementType().ToElements()
            except Exception:
                continue
            for e in elems:
                try:
                    bb = e.get_BoundingBox(None)
                except Exception:
                    bb = None
                if bb is None:
                    continue
                pts = [tf.OfPoint(_xyz(x, y, z)) if tf is not None else _xyz(x, y, z) for x, y, z in _corners(bb)]
                out.append({
                    "elem": e, "tf": tf, "inv": tf.Inverse if tf is not None else None,
                    "kind": kind, "source": source,
                    "x0": min(p.X for p in pts), "x1": max(p.X for p in pts),
                    "y0": min(p.Y for p in pts), "y1": max(p.Y for p in pts),
                    "z0": min(p.Z for p in pts), "z1": max(p.Z for p in pts),
                    "solids": None,
                })

    @classmethod
    def _get_candidates(cls):
        doc = cls.HOST_DOC
        if doc is None:
            return []
        key = u"{}|{}".format(getattr(doc, "PathName", u""), getattr(doc, "Title", u""))
        if cls._candidates is not None and cls._candidates_key == key:
            return cls._candidates
        cands = []
        try:
            cls._collect(doc, None, u"eigenem Modell", cands)
        except Exception:
            pass
        try:
            from Autodesk.Revit.DB import FilteredElementCollector, RevitLinkInstance
            for link in FilteredElementCollector(doc).OfClass(RevitLinkInstance).ToElements():
                try:
                    ldoc = link.GetLinkDocument()
                    if ldoc is None:
                        continue
                    cls._collect(ldoc, link.GetTotalTransform(), getattr(ldoc, "Title", u"Verknüpfung"), cands)
                except Exception:
                    continue
        except Exception:
            pass
        # von unten nach oben: die Suche je Stichpunkt endet an der ersten Rohdecke
        cands.sort(key=lambda c: c["z0"])
        cls._candidates = cands
        cls._candidates_key = key
        return cands

    @staticmethod
    def _solids(cand):
        if cand["solids"] is not None:
            return cand["solids"]
        from Autodesk.Revit.DB import Options, Solid, GeometryInstance
        solids = []
        try:
            opt = Options()
            opt.ComputeReferences = False
            geo = cand["elem"].get_Geometry(opt)
            stack = list(geo) if geo is not None else []
            while stack:
                g = stack.pop()
                if isinstance(g, Solid):
                    if g.Volume > 1e-9:
                        solids.append(g)
                elif isinstance(g, GeometryInstance):
                    try:
                        stack.extend(list(g.GetInstanceGeometry()))
                    except Exception:
                        pass
        except Exception:
            solids = []
        cand["solids"] = solids
        return solids

    @classmethod
    def _bottom_at(cls, cand, xf, yf, zlo, zhi):
        """Niedrigste Unterseite des Elements auf der Senkrechten (xf, yf) zwischen zlo und zhi (Fuß, Projekt)."""
        from Autodesk.Revit.DB import Line, SolidCurveIntersectionOptions
        p0, p1 = _xyz(xf, yf, zlo), _xyz(xf, yf, zhi)
        inv, tf = cand["inv"], cand["tf"]
        if inv is not None:
            p0, p1 = inv.OfPoint(p0), inv.OfPoint(p1)
        try:
            line = Line.CreateBound(p0, p1)
        except Exception:
            return None
        best = None
        for solid in cls._solids(cand):
            try:
                sci = solid.IntersectWithCurve(line, SolidCurveIntersectionOptions())
            except Exception:
                continue
            for i in range(sci.SegmentCount):
                seg = sci.GetCurveSegment(i)
                for k in (0, 1):
                    pt = seg.GetEndPoint(k)
                    z = tf.OfPoint(pt).Z if tf is not None else pt.Z
                    if best is None or z < best:
                        best = z
        return best

    @classmethod
    def from_model(cls, geom):
        """(höhe relativ zum Fußboden, quelle 'ceiling'|'slab', beschriftung) oder (None, None, None)."""
        cands = cls._get_candidates()
        if not cands:
            return None, None, None
        floor_ft = float(geom.level_elevation) / FEET_TO_METERS
        zlo = floor_ft + CEILING_MIN / FEET_TO_METERS
        zhi = floor_ft + CEILING_MAX / FEET_TO_METERS
        pts = sample_points(geom, cls.SAMPLES_PER_SIDE)
        ceiling_hits, slab_hits = [], []
        sources = {"ceiling": {}, "slab": {}}
        for (x, y) in pts:
            xf, yf = x / FEET_TO_METERS, y / FEET_TO_METERS
            best = {"ceiling": None, "slab": None}
            for c in cands:
                if c["z0"] > zhi:
                    break
                if best["slab"] is not None and c["z0"] > best["slab"][0]:
                    # alles Weitere liegt über der Rohdecke (Geschoss darüber)
                    break
                if not (c["x0"] <= xf <= c["x1"] and c["y0"] <= yf <= c["y1"]):
                    continue
                if c["z1"] < zlo:
                    continue
                z = cls._bottom_at(c, xf, yf, zlo, zhi)
                if z is None:
                    continue
                k = c["kind"]
                if best[k] is None or z < best[k][0]:
                    best[k] = (z, c["source"])
            for k, hits in (("ceiling", ceiling_hits), ("slab", slab_hits)):
                if best[k] is None:
                    hits.append(None)
                else:
                    hits.append(best[k][0] * FEET_TO_METERS - float(geom.level_elevation))
                    sources[k][best[k][1]] = sources[k].get(best[k][1], 0) + 1
        h, kind, coverage = ceiling_from_samples(ceiling_hits, slab_hits, len(pts))
        if h is None:
            return None, None, None
        src = max(sources[kind].items(), key=lambda kv: kv[1])[0] if sources[kind] else u"Modell"
        what = u"Decke" if kind == "ceiling" else u"Rohdecke"
        where = src if src == u"eigenem Modell" else u"„{}“".format(src)
        label = u"{} in {}".format(what, where)
        if coverage < 0.999:
            label += u", an {:.0f} % der Stichpunkte".format(coverage * 100.0)
        return h, kind, label

    @classmethod
    def apply(cls, space, geom):
        """Setzt geom.ceiling_height/ceiling_source/ceiling_label aus Raumparameter oder Modell."""
        try:
            v, name = cls.from_parameter(space)
            if v is not None:
                geom.ceiling_height, geom.ceiling_source = v, "parameter"
                geom.ceiling_label = u"Raumparameter „{}“".format(name)
                return geom
            if cls.USE_MODEL:
                h, kind, label = cls.from_model(geom)
                if h is not None:
                    geom.ceiling_height, geom.ceiling_source, geom.ceiling_label = h, kind, label
        except Exception:
            pass
        return geom


def _xyz(x, y, z):
    from Autodesk.Revit.DB import XYZ
    return XYZ(x, y, z)
