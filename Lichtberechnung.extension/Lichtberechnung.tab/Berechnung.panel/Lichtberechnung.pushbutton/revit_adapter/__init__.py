# -*- coding: utf-8 -*-
"""
Revit Adapter package: reads MEP spaces, actual boundary loops,
parameters, luminaires, transforms coordinates from feet to meters,
and constructs clean domain models.
Fully compatible with Revit 2020 through Revit 2025, 2026+.
"""

try:
    from revit_adapter.common import get_element_id_int
except Exception:
    def get_element_id_int(elem_or_id):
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

__all__ = ["get_element_id_int"]
