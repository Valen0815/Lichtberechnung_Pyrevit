# -*- coding: utf-8 -*-
"""
Core module for Lichtberechnung (photometric lighting calculation engine).
Completely independent of the Autodesk Revit API.
Target environment: CPython 3.12 (pyRevit CEngines / Standard Engine).
"""

from core.storage import (
    get_project_storage_info, load_project_cache, save_project_cache, serialize_room_vm
)
