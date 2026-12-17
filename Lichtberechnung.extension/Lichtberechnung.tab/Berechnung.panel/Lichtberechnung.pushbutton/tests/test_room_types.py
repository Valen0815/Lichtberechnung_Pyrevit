# -*- coding: utf-8 -*-
"""
tests/test_room_types.py
Phase 2 (PLAN.md): Normanforderungen je Raumtyp.
- Katalog konsistent (jede Raumtyp-Zeile existiert, Sollwert passt zur Normzeile)
- Zuordnung Raumname -> Raumtyp
- Anforderungen werden je Profil (EN 12464-1 / ASR A3.4) übernommen
- Engine bewertet Flure, WCs usw. nicht mehr gegen die Büro-Zeile
"""

import os
import sys
import unittest

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from core.config import NORM_REQUIREMENTS_EN, NORM_REQUIREMENTS_ASR
from core.models import CalculationSettings, RoomGeometry, Luminaire
from core.engine import LightingEngine
from core.ldt_parser import LDTParser
from core.room_types import (
    load_catalog, find_room_type, find_type_by_name, room_type_requirements,
    apply_room_type, settings_for_room_type, norm_row_label, normalize_name
)

CATALOG_PATH = os.path.join(parent_dir, "config", "room_types.json")


def _type(categories, name):
    for cat in categories:
        for rt in cat["types"]:
            if rt["name"] == name:
                return rt
    raise KeyError(name)


class TestCatalog(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.cats = load_catalog(CATALOG_PATH)

    def test_every_type_has_existing_requirement_rows(self):
        count = 0
        for cat in self.cats:
            for rt in cat["types"]:
                count += 1
                self.assertIn(rt.get("en_row"), NORM_REQUIREMENTS_EN, rt["name"])
                if rt.get("asr_row"):
                    self.assertIn(rt["asr_row"], NORM_REQUIREMENTS_ASR, rt["name"])
                row = NORM_REQUIREMENTS_EN[rt["en_row"]]
                self.assertAlmostEqual(row["target_em"], rt["target_lux"], msg=rt["name"])
        self.assertEqual(count, 69)

    def test_requirement_rows_complete(self):
        for key, row in NORM_REQUIREMENTS_EN.items():
            for field in ("name", "target_em", "target_u0", "target_em_wall",
                          "target_em_ceiling", "target_em_cylindrical", "ra"):
                self.assertIn(field, row, u"{}: {}".format(key, field))
            self.assertTrue(0.0 < row["target_u0"] <= 1.0, key)


class TestMatching(unittest.TestCase):

    CASES = [
        (u"Büro 2.01", u"Schreiben, Lesen, Datenverarbeitung (Standard-Büro)"),
        (u"BÜRO", u"Schreiben, Lesen, Datenverarbeitung (Standard-Büro)"),
        (u"Sekretariat", u"Schreiben, Lesen, Datenverarbeitung (Standard-Büro)"),
        (u"Besprechungsraum", u"Konferenz- und Besprechungsräume"),
        (u"Herren-WC", u"Garderoben, Waschräume & Toiletten/WC"),
        (u"WC D", u"Garderoben, Waschräume & Toiletten/WC"),
        (u"Umkleide Damen", u"Garderoben, Waschräume & Toiletten/WC"),
        (u"Flur 1.OG", u"Verkehrsflächen und Flure"),
        (u"Gang", u"Verkehrsflächen und Flure"),
        (u"Treppenhaus TH1", u"Treppen, Rolltreppen, Fahrbänder"),
        (u"Foyer", u"Eingangshallen"),
        (u"Eingangshalle", u"Eingangshallen"),
        (u"Teeküche", u"Kantinen & Teeküchen"),
        (u"Grossküche", u"Großküchen & Gastronomieküchen"),
        (u"Klassenzimmer 5a", u"Unterrichtsräume (Grund- u. weiterführende Schulen)"),
        (u"Physik Fachraum", u"Übungsräume und Laboratorien"),
        (u"Lehrerzimmer", u"Lehrerzimmer"),
        (u"Bibliothek", u"Bibliotheken - Lesebereiche"),
        (u"Sporthalle", u"Sporthallen & Gymnastikräume"),
        (u"Technikzentrale", u"Technikräume / Schaltgeräteräume"),
        (u"HAR", u"Technikräume / Schaltgeräteräume"),
        (u"Serverraum", u"Technikräume / Schaltgeräteräume"),
        (u"ELT UV 2", u"Technikräume / Schaltgeräteräume"),
        (u"Lager", u"Vorrats- und Lagerräume"),
        (u"Hochregallager", u"Regallager - Fahrwege mit Personenverkehr"),
        (u"Putzraum", u"Vorrats- und Lagerräume"),
        (u"Patientenzimmer 3", u"Bettenzimmer - Allgemeinbeleuchtung"),
        (u"OP-Saal 2", u"Operationsräume (Umfeld)"),
        (u"Werkstatt", u"Handarbeitsräume & Lehrwerkstätten"),
        (u"Tischlerei", u"Holzbearbeitung - Hobelbank & Zusammenbau"),
        (u"Tiefgarage", u"Fahrwege & Parkflächen"),
        (u"Pausenraum", u"Pausenräume"),
        (u"Erste-Hilfe-Raum", u"Sanitätsräume & Med. Betreuung"),
    ]

    @classmethod
    def setUpClass(cls):
        cls.cats = load_catalog(CATALOG_PATH)

    def test_typical_room_names(self):
        for room_name, expected in self.CASES:
            hit = find_room_type(room_name, self.cats)
            self.assertIsNotNone(hit, room_name)
            got = self.cats[hit[0]]["types"][hit[1]]["name"]
            self.assertEqual(got, expected, u"{} -> {}".format(room_name, got))

    def test_unknown_names_are_not_guessed(self):
        for name in (u"Raum 123", u"", None, u"R 0.01", u"Thema"):
            self.assertIsNone(find_room_type(name, self.cats), name)

    def test_short_keywords_need_whole_word(self):
        # 'th' (Treppenhaus) darf nicht in 'Thema' oder 'Mathe' treffen, 'har' nicht in 'Harz'
        self.assertIsNone(find_room_type(u"Mathe", self.cats))
        self.assertIsNone(find_room_type(u"Harzlager", [{"types": [{"name": "x", "keywords": ["har"]}]}]))

    def test_find_by_stored_name(self):
        hit = find_type_by_name(self.cats, u"Büros & Verwaltung", u"Archive")
        self.assertEqual(self.cats[hit[0]]["types"][hit[1]]["name"], u"Archive")
        self.assertIsNone(find_type_by_name(self.cats, u"Gibt es nicht", u"Archive"))

    def test_normalize(self):
        self.assertEqual(normalize_name(u"Herren-WC 1.01"), u" herren wc 1 01 ")
        self.assertEqual(normalize_name(u"Großküche"), u" grosskueche ")


class TestRequirements(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.cats = load_catalog(CATALOG_PATH)
        cls.flur = _type(cls.cats, u"Verkehrsflächen und Flure")
        cls.buero = _type(cls.cats, u"Schreiben, Lesen, Datenverarbeitung (Standard-Büro)")
        cls.werkstatt = _type(cls.cats, u"Werkstatt - Schweißen & Grobbearbeitung")

    def test_corridor_en(self):
        req = room_type_requirements(self.flur, "EN12464-1:2021")
        self.assertEqual(req["norm_table_row"], "VERK.FLUR")
        self.assertAlmostEqual(req["target_illuminance"], 100.0)
        self.assertAlmostEqual(req["target_u0"], 0.40)
        self.assertAlmostEqual(req["target_em_wall"], 50.0)
        self.assertAlmostEqual(req["target_em_ceiling"], 30.0)
        self.assertTrue(req["requirements_verified"])
        self.assertEqual(norm_row_label("VERK.FLUR"), u"Tab. 9.1")

    def test_rows_without_norm_values_stay_proposals(self):
        # Restaurants: DIN EN 12464-1 legt keine Beleuchtungsstärke fest
        req = room_type_requirements(_type(self.cats, u"Restaurants & Speiseräume"), "EN12464-1:2021")
        self.assertFalse(req["requirements_verified"])
        self.assertAlmostEqual(req["target_em_wall"], 0.0)

    def test_checked_rows_match_norm_tables(self):
        # Stichproben aus DIN EN 12464-1:2021 (Wiedergabe TRILUX 2022 / AMEV 2023)
        cases = [
            (u"Unterrichtsräume (Grund- u. weiterführende Schulen)", 500.0, 0.60, 150.0, 100.0),
            (u"Technikräume / Schaltgeräteräume", 200.0, 0.40, 50.0, 30.0),
            (u"Treppen, Rolltreppen, Fahrbänder", 100.0, 0.40, 50.0, 30.0),
            (u"Ablegen, Kopieren, Büro-Verkehrszonen", 300.0, 0.40, 100.0, 75.0),
        ]
        for name, em, u0, wall, ceiling in cases:
            req = room_type_requirements(_type(self.cats, name), "EN12464-1:2021")
            self.assertAlmostEqual(req["target_illuminance"], em, msg=name)
            self.assertAlmostEqual(req["target_u0"], u0, msg=name)
            self.assertAlmostEqual(req["target_em_wall"], wall, msg=name)
            self.assertAlmostEqual(req["target_em_ceiling"], ceiling, msg=name)
            self.assertTrue(req["requirements_verified"], msg=name)

    def test_corridor_asr_uses_asr_target(self):
        req = room_type_requirements(self.flur, "ASR_A3.4")
        self.assertEqual(req["norm_table_row"], "1.1")
        self.assertAlmostEqual(req["target_illuminance"], 50.0)

    def test_office_rows_from_original_table_are_verified(self):
        req = room_type_requirements(self.buero, "EN12464-1:2021")
        self.assertEqual(req["norm_table_row"], "34.2")
        self.assertTrue(req["requirements_verified"])
        self.assertAlmostEqual(req["target_em_wall"], 150.0)
        self.assertEqual(norm_row_label("34.2"), u"Tab. 34.2")

    def test_type_without_asr_row_falls_back(self):
        req = room_type_requirements(self.werkstatt, "ASR_A3.4")
        self.assertEqual(req["norm_table_row"], "ALLG")
        self.assertAlmostEqual(req["target_illuminance"], 300.0)
        self.assertAlmostEqual(req["target_ev"], 0.0)

    def test_apply_replaces_stale_office_values(self):
        stale = CalculationSettings(norm_table_row="34.2", target_illuminance=100.0, target_u0=0.55)
        s = apply_room_type(stale, self.flur, keep_user_targets=True)
        self.assertEqual(s.norm_table_row, "VERK.FLUR")
        self.assertAlmostEqual(s.target_em_wall, 50.0)
        self.assertAlmostEqual(s.target_em_cylindrical, 50.0)
        # vom Nutzer editierbare Werte bleiben
        self.assertAlmostEqual(s.target_illuminance, 100.0)
        self.assertAlmostEqual(s.target_u0, 0.55)

    def test_settings_for_room_type(self):
        base = CalculationSettings(maintenance_factor=0.67, indirect_method="radiosity", target_patch_size=0.40)
        s = settings_for_room_type(base, self.flur)
        self.assertAlmostEqual(s.calc_height, 0.0)
        self.assertAlmostEqual(s.maintenance_factor, 0.80)
        self.assertAlmostEqual(s.target_patch_size, 0.40)
        self.assertAlmostEqual(s.target_illuminance, 100.0)
        self.assertEqual(s.room_type, self.flur["name"])

    def test_settings_for_room_type_drops_own_ceiling_height(self):
        # Die eigene Deckenhöhe des aktiven Raums darf nicht auf andere Räume übergehen
        base = CalculationSettings(ceiling_height=2.60)
        s = settings_for_room_type(base, self.flur)
        self.assertIsNone(s.ceiling_height)
        kept = apply_room_type(base, self.flur, keep_user_targets=True)
        self.assertAlmostEqual(kept.ceiling_height, 2.60)


class TestSettingsRoundTrip(unittest.TestCase):

    def test_explicit_target_wins_over_table(self):
        s = CalculationSettings(norm_table_row="34.1", target_illuminance=500.0)
        self.assertAlmostEqual(s.target_illuminance, 500.0)
        s2 = CalculationSettings(norm_table_row="34.1")
        self.assertAlmostEqual(s2.target_illuminance, 300.0)

    def test_clone_keeps_grid_mode_and_verification(self):
        auto = CalculationSettings(grid_spacing=0.50)
        auto.grid_profile.custom_spacing = None
        fixed = CalculationSettings(grid_spacing=0.50)
        fixed.grid_profile.custom_spacing = 0.50
        self.assertIsNone(auto.clone().grid_profile.custom_spacing)
        self.assertAlmostEqual(fixed.clone().grid_profile.custom_spacing, 0.50)
        s = CalculationSettings(requirements_verified=False)
        self.assertFalse(CalculationSettings.from_dict(s.to_dict()).requirements_verified)
        self.assertTrue(CalculationSettings.from_dict({"calc_height": 0.75}).requirements_verified)


class TestEngineUsesRoomTypeRequirements(unittest.TestCase):

    def _calc(self, room_type_name):
        cats = load_catalog(CATALOG_PATH)
        rt = _type(cats, room_type_name)
        room = RoomGeometry("R", u"Raum", "1", 24.0, 2.8, [(0, 0), (8, 0), (8, 3), (0, 3)])
        photo = LDTParser.create_synthetic_downlight(flux=2000.0)
        lums = []
        for i, x in enumerate((2.0, 6.0)):
            l = Luminaire("L%d" % i, "F", "T", x, 1.5, 2.8)
            l.set_photometry(photo)
            lums.append(l)
        s = settings_for_room_type(CalculationSettings(), rt)
        return LightingEngine.calculate(room, lums, s)

    def test_corridor_evaluated_against_corridor_row(self):
        res = self._calc(u"Verkehrsflächen und Flure")
        self.assertAlmostEqual(res.evaluation_areas["walls"].target_em, 50.0)
        self.assertAlmostEqual(res.evaluation_areas["ceiling"].target_em, 30.0)
        self.assertAlmostEqual(res.evaluation_areas["task"].target_u0, 0.40)
        self.assertIn(u"Tab. 9.1", res.evaluation_areas["walls"].norm_ref)
        if res.ugr and res.ugr.get("available"):
            self.assertAlmostEqual(res.ugr.get("limit"), 28.0)
        from core.report import room_type_html
        self.assertTrue(res.requirements_verified)
        self.assertNotIn(u"noch nicht gegen den Normtext", room_type_html(res, u"Flur"))
        # ungeprüfte Vorschlagswerte: Vermerk am Ergebnis (Normkarte, Bericht), kein Hinweis je Raum
        res = self._calc(u"Restaurants & Speiseräume")
        self.assertFalse(res.requirements_verified)
        self.assertFalse(any(u"Vorschlagswerte" in w for w in res.warnings))
        self.assertIn(u"noch nicht gegen den Normtext", room_type_html(res, u"Restaurant"))

    def test_office_without_review_warning(self):
        res = self._calc(u"Schreiben, Lesen, Datenverarbeitung (Standard-Büro)")
        self.assertAlmostEqual(res.evaluation_areas["walls"].target_em, 150.0)
        self.assertIn(u"Tab. 34.2", res.evaluation_areas["walls"].norm_ref)
        self.assertTrue(res.requirements_verified)
        from core.report import room_type_html
        self.assertNotIn(u"noch nicht gegen den Normtext", room_type_html(res, u"Büro"))


if __name__ == "__main__":
    unittest.main()
