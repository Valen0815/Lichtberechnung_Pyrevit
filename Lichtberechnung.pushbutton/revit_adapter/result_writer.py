# -*- coding: utf-8 -*-
"""
revit_adapter/result_writer.py
Schreibt Berechnungsergebnisse als Parameter in MEP-Räume (PLAN.md 3.2).

- Parameter werden nur geschrieben, nicht angelegt (Zentralmodell: Projektparameter
  legt der BIM-Koordinator an, siehe config/Lichtberechnung_SharedParameters.txt).
- Räume, die eine andere Person ausgeliehen hat, werden übersprungen und gemeldet.
- Fehlende oder schreibgeschützte Parameter werden gesammelt gemeldet.
- Beleuchtungsstärke-Parameter werden in Revits interne Einheit umgerechnet;
  Zahl- und Textparameter bekommen den Wert in lx bzw. als Text.

Muss im Revit-API-Kontext laufen (ExternalEvent, siehe revit_adapter/external_event.py).
"""

from core.result_parameters import KIND_LUX, KIND_TEXT, format_text_value

TRANSACTION_NAME = u"Lichtberechnung: Ergebnisse schreiben"


class WriteReport(object):
    def __init__(self):
        self.rooms_written = 0
        self.values_written = 0
        self.missing_parameters = {}   # name -> Anzahl Räume
        self.read_only_parameters = {}  # name -> Anzahl Räume
        self.owned_by_others = []      # Raumbezeichnungen
        self.errors = []               # Texte

    def _count(self, bucket, name):
        bucket[name] = bucket.get(name, 0) + 1

    @property
    def ok(self):
        return not (self.missing_parameters or self.read_only_parameters or self.owned_by_others or self.errors)

    def message_lines(self):
        lines = [u"{} Räume aktualisiert ({} Werte).".format(self.rooms_written, self.values_written)]
        if self.missing_parameters:
            lines.append(u"")
            lines.append(u"Parameter fehlen im Projekt (bitte als Projektparameter für MEP-Räume anlegen, "
                         u"z. B. aus config/Lichtberechnung_SharedParameters.txt):")
            for name in sorted(self.missing_parameters):
                lines.append(u"  - {}".format(name))
        if self.read_only_parameters:
            lines.append(u"")
            lines.append(u"Schreibgeschützt oder falscher Parametertyp:")
            for name in sorted(self.read_only_parameters):
                lines.append(u"  - {}".format(name))
        if self.owned_by_others:
            lines.append(u"")
            lines.append(u"Von anderen Personen ausgeliehen (nicht geschrieben):")
            for label in self.owned_by_others[:20]:
                lines.append(u"  - {}".format(label))
            if len(self.owned_by_others) > 20:
                lines.append(u"  … und {} weitere".format(len(self.owned_by_others) - 20))
        if self.errors:
            lines.append(u"")
            lines.append(u"Fehler:")
            for text in self.errors[:10]:
                lines.append(u"  - {}".format(text))
        return lines


def _is_illuminance(param, DB):
    try:
        spec = param.Definition.GetDataType()
        return spec == DB.SpecTypeId.Illuminance
    except Exception:
        return False


def set_parameter_value(param, kind, value, DB):
    """
    Sets one parameter according to its storage type. Returns True on success.
    None clears text parameters and leaves number parameters unchanged.
    """
    if param is None or param.IsReadOnly:
        return False
    st = param.StorageType
    if st == DB.StorageType.String:
        return bool(param.Set(format_text_value(kind, value)))
    if value is None:
        return True
    if kind == KIND_TEXT:
        return False
    num = float(value)
    if st == DB.StorageType.Double:
        if kind == KIND_LUX and _is_illuminance(param, DB):
            num = DB.UnitUtils.ConvertToInternalUnits(num, DB.UnitTypeId.Lux)
        return bool(param.Set(num))
    if st == DB.StorageType.Integer:
        return bool(param.Set(int(round(num))))
    return False


def _owned_by_other_user(doc, element, DB):
    try:
        if not doc.IsWorkshared:
            return False
        status = DB.WorksharingUtils.GetCheckoutStatus(doc, element.Id)
        return status == DB.CheckoutStatus.OwnedByOtherUser
    except Exception:
        return False


def write_room_results(doc, entries, DB):
    """
    entries: list of (element, label, [(param_name, kind, value), ...]).
    Runs one transaction for all rooms. Returns a WriteReport.
    """
    report = WriteReport()
    t = DB.Transaction(doc, TRANSACTION_NAME)
    t.Start()
    try:
        for element, label, assignments in entries:
            if element is None or not getattr(element, "IsValidObject", True):
                report.errors.append(u"{}: Raum nicht mehr im Modell".format(label))
                continue
            if _owned_by_other_user(doc, element, DB):
                report.owned_by_others.append(label)
                continue
            written = 0
            for name, kind, value in assignments:
                param = element.LookupParameter(name)
                if param is None:
                    report._count(report.missing_parameters, name)
                    continue
                try:
                    if set_parameter_value(param, kind, value, DB):
                        written += 1
                    else:
                        report._count(report.read_only_parameters, name)
                except Exception as ex:
                    report.errors.append(u"{} / {}: {}".format(label, name, ex))
            if written:
                report.rooms_written += 1
                report.values_written += written
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return report
