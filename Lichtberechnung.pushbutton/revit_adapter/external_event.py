# -*- coding: utf-8 -*-
"""
revit_adapter/external_event.py
Führt Funktionen aus dem modelllosen Fenster im Revit-API-Kontext aus.

Ein modellloses pyRevit-Fenster darf Revit-Daten lesen, aber keine Transaktion
starten ("outside of API context"). Schreibvorgänge werden deshalb über ein
ExternalEvent an Revit übergeben; Revit ruft die Funktion auf, sobald es bereit ist.

RevitActionQueue muss im API-Kontext erzeugt werden (im Konstruktor des Fensters).
Ohne Revit (Tests) läuft die Funktion direkt.
"""

try:
    from Autodesk.Revit.UI import IExternalEventHandler, ExternalEvent
except Exception:  # Tests / kein Revit
    IExternalEventHandler = object
    ExternalEvent = None


class _ActionHandler(IExternalEventHandler):
    def __init__(self):
        self.pending = []

    def Execute(self, uiapp):
        while self.pending:
            func, on_done = self.pending.pop(0)
            result, error = None, None
            try:
                result = func(uiapp)
            except Exception as ex:
                error = ex
            if on_done is not None:
                try:
                    on_done(result, error)
                except Exception:
                    pass

    def GetName(self):
        return "Lichtberechnung"


class RevitActionQueue(object):
    def __init__(self):
        self._handler = _ActionHandler()
        self._event = None
        if ExternalEvent is not None:
            try:
                self._event = ExternalEvent.Create(self._handler)
            except Exception:
                self._event = None

    @property
    def is_deferred(self):
        return self._event is not None

    def run(self, func, on_done=None):
        """
        Runs func(uiapp) in the Revit API context and then on_done(result, error).
        Without an ExternalEvent both are called immediately (uiapp is None).
        """
        self._handler.pending.append((func, on_done))
        if self._event is not None:
            self._event.Raise()
        else:
            self._handler.Execute(None)

    def dispose(self):
        if self._event is not None:
            try:
                self._event.Dispose()
            except Exception:
                pass
            self._event = None
