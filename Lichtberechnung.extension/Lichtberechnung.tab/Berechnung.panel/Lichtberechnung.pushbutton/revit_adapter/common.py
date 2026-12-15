# -*- coding: utf-8 -*-
"""
Common Revit API utilities and version-independent helper functions.
Supports Revit 2020 through Revit 2025, 2026+.
"""


def get_element_id_int(elem_or_id):
    """
    Safely retrieves the integer / long ID across all Revit versions:
    - Revit 2024 / 2025 / 2026+: uses .Value (Int64)
    - Revit 2019 - 2023: uses .IntegerValue (Int32)
    - Fallbacks: direct integer or string conversion
    """
    if elem_or_id is None:
        return -1
    el_id = getattr(elem_or_id, "Id", elem_or_id)
    if hasattr(el_id, "Value"):
        try:
            return int(el_id.Value)
        except Exception:
            pass
    if hasattr(el_id, "IntegerValue"):
        try:
            return int(el_id.IntegerValue)
        except Exception:
            pass
    try:
        return int(str(el_id))
    except Exception:
        return -1


def extract_project_information(doc):
    """
    Extracts Project Information parameters from Revit doc.ProjectInformation:
    - Projektname (PROJECT_NAME or 'Projektname')
    - Projektnummer (PROJECT_NUMBER or 'Projektnummer')
    - Kunde_Anschrift-1 (or 'Kunde_Anschrift_1' or 'Kunde Anschrift 1')
    - Kunde_Anschrift-2 (or 'Kunde_Anschrift_2' or 'Kunde Anschrift 2')
    Returns a dict with cleaned unicode string values.
    """
    data = {
        "project_name": u"",
        "project_number": u"",
        "client_address_1": u"",
        "client_address_2": u""
    }
    if not doc:
        return data

    proj_info = None
    try:
        proj_info = getattr(doc, "ProjectInformation", None)
    except Exception:
        pass

    if not proj_info:
        return data

    def get_str(param):
        if not param:
            return u""
        try:
            s = param.AsString()
            if s and s.strip():
                return s.strip()
        except Exception:
            pass
        try:
            s = param.AsValueString()
            if s and s.strip():
                return s.strip()
        except Exception:
            pass
        return u""

    def find_param_value(elem, names):
        # 1. Exact LookupParameter
        for name in names:
            try:
                p = elem.LookupParameter(name)
                v = get_str(p)
                if v:
                    return v
            except Exception:
                pass

        # 2. BuiltInParameter checks
        try:
            from Autodesk.Revit import DB
            for name in names:
                if hasattr(DB.BuiltInParameter, name):
                    bip = getattr(DB.BuiltInParameter, name)
                    p = elem.get_Parameter(bip)
                    v = get_str(p)
                    if v:
                        return v
        except Exception:
            pass

        # 3. Fuzzy search through elem.Parameters
        normalized_targets = [n.lower().replace("_", "").replace("-", "").replace(" ", "") for n in names]
        try:
            params = getattr(elem, "Parameters", None)
            if params:
                for p in params:
                    if p and hasattr(p, "Definition") and p.Definition and hasattr(p.Definition, "Name"):
                        p_name = p.Definition.Name
                        norm_def = p_name.lower().replace("_", "").replace("-", "").replace(" ", "")
                        if norm_def in normalized_targets:
                            v = get_str(p)
                            if v:
                                return v
        except Exception:
            pass

        return u""

    data["project_name"] = find_param_value(proj_info, ["Projektname", "PROJECT_NAME", "Project Name"])
    data["project_number"] = find_param_value(proj_info, ["Projektnummer", "PROJECT_NUMBER", "Project Number"])
    data["client_address_1"] = find_param_value(proj_info, ["Kunde_Anschrift-1", "Kunde_Anschrift_1", "Kunde Anschrift 1", "Kunde_Anschrift 1", "CLIENT_NAME", "Client Name", "Bauherr", "Auftraggeber"])
    data["client_address_2"] = find_param_value(proj_info, ["Kunde_Anschrift-2", "Kunde_Anschrift_2", "Kunde Anschrift 2", "Kunde_Anschrift 2", "PROJECT_ADDRESS", "Project Address", "Anschrift", "Projektadresse"])
    data["author"] = find_param_value(proj_info, ["Verfasser", "Bearbeiter", "PROJECT_AUTHOR", "Author", "Drawn By", "Gezeichnet"])
    data["building_name"] = find_param_value(proj_info, ["Gebäudename", "PROJECT_BUILDING_NAME", "Building Name"])
    data["organization"] = find_param_value(proj_info, ["Organisation", "Firma", "PROJECT_ORGANIZATION_NAME", "Organization Name", "Unternehmensname"])
    data["project_status"] = find_param_value(proj_info, ["Projektstatus", "PROJECT_STATUS", "Project Status", "Status"])

    return data


def export_view_to_image(doc, view, output_image_path=None, pixel_size=1920):
    """
    Exports a Revit View (View3D, FloorPlan, etc.) to a high-resolution PNG image.
    Uses DB.ImageExportOptions with ZoomFit.
    Returns the path to the exported image file, or None if failed.
    """
    if not doc or not view:
        return None

    try:
        import os
        import tempfile
        import shutil
        from pyrevit import DB

        if not output_image_path:
            v_id = get_element_id_int(view)
            output_image_path = os.path.join(tempfile.gettempdir(), "revit_cover_view_{}.png".format(v_id))

        base_file_path = os.path.normpath(os.path.splitext(output_image_path)[0])
        folder = os.path.dirname(output_image_path)
        base_name = os.path.basename(base_file_path)

        # Cleanup prior exported images matching prefix
        if os.path.isdir(folder):
            for fname in os.listdir(folder):
                if fname.startswith(base_name) and fname.lower().endswith(".png"):
                    try:
                        os.remove(os.path.join(folder, fname))
                    except Exception:
                        pass

        opts = DB.ImageExportOptions()
        opts.ExportRange = DB.ExportRange.SetOfViews
        try:
            from System.Collections.Generic import List
            v_ids = List[DB.ElementId]()
            v_ids.Add(view.Id)
            opts.SetViewsAndSheets(v_ids)
        except Exception:
            try:
                opts.SetViewsAndSheets([view.Id])
            except Exception:
                pass

        if hasattr(DB, "ZoomFitType") and hasattr(DB.ZoomFitType, "FitToPage"):
            opts.ZoomType = DB.ZoomFitType.FitToPage
        elif hasattr(DB, "ZoomFitType") and hasattr(DB.ZoomFitType, "ZoomFit"):
            opts.ZoomType = DB.ZoomFitType.ZoomFit
        opts.PixelSize = int(pixel_size)
        opts.ImageResolution = DB.ImageResolution.DPI_300
        opts.ShadowViewsFileType = DB.ImageFileType.PNG
        opts.HLRandWFViewsFileType = DB.ImageFileType.PNG
        opts.FilePath = base_file_path

        try:
            doc.ExportImage(opts)
        except Exception as ex_export:
            # Fallback: if view is active view in doc, try VisibleRegionOfCurrentView
            is_active = False
            try:
                if doc.ActiveView and getattr(doc.ActiveView, "Id", None) == getattr(view, "Id", None):
                    is_active = True
            except Exception:
                pass
            if is_active:
                opts.ExportRange = DB.ExportRange.VisibleRegionOfCurrentView
                doc.ExportImage(opts)
            else:
                raise ex_export

        if os.path.exists(output_image_path):
            return output_image_path

        # Search for file starting with base_file_path (Revit might append view name)
        if os.path.isdir(folder):
            for fname in os.listdir(folder):
                if fname.startswith(base_name) and fname.lower().endswith(".png"):
                    candidate = os.path.join(folder, fname)
                    if os.path.abspath(candidate) == os.path.abspath(output_image_path):
                        return output_image_path
                    try:
                        shutil.copyfile(candidate, output_image_path)
                        return output_image_path
                    except Exception:
                        return candidate
    except Exception as ex:
        try:
            from core.logger import log_warning
            v_name = getattr(view, "Name", "View")
            log_warning(u"Fehler beim Exportieren der Revit-Ansicht '{}' als Bild: {}".format(v_name, ex), exc=ex)
        except Exception:
            pass
        return None

    return None



def is_same_document(doc_a, doc_b):
    """True if both refer to the same open Revit document (PLAN.md 4.3)."""
    if doc_a is None or doc_b is None:
        return False
    if doc_a is doc_b:
        return True
    try:
        if doc_a.Equals(doc_b):
            return True
    except Exception:
        pass
    try:
        return (getattr(doc_a, "PathName", None) or None) == (getattr(doc_b, "PathName", None) or None) \
            and getattr(doc_a, "Title", None) == getattr(doc_b, "Title", None)
    except Exception:
        return False


def is_document_open(doc):
    """False if the document was closed (the window must not use it any more)."""
    if doc is None:
        return False
    try:
        return bool(doc.IsValidObject)
    except Exception:
        return False
