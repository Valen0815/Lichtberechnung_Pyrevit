# -*- coding: utf-8 -*-
import math
import os
import sys
import tempfile
import unittest

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from core.ies_parser import IESParser, IESParseError
from core.ldt_parser import LDTParser, LDTParseError
from core.models import Luminaire, CalculationPoint
from core.direct import calculate_direct_contribution


def ies(n_lamps=1, lumens=1000.0, mult=1.0, v=(0, 45, 90), h=(0,), cd=None, ptype=1, units=2,
        w=0.6, l=0.6, ht=0.0, tilt="TILT=NONE", header=u"IESNA:LM-63-2002\n[TEST] T1\n[LUMINAIRE] Testleuchte\n"):
    cd = cd or [[1000.0, 707.0, 0.0]] * len(h)
    out = [header.rstrip("\n"), tilt]
    out.append("{} {} {} {} {} {} {} {} {} {}".format(n_lamps, lumens, mult, len(v), len(h), ptype, units, w, l, ht))
    out.append("1.0 1.0 30")
    out.append(" ".join(str(x) for x in v))
    out.append(" ".join(str(x) for x in h))
    for row in cd:
        out.append(" ".join(str(x) for x in row))
    return "\n".join(out) + "\n"


class TestIES(unittest.TestCase):

    def test_rotational_symmetric_and_flux_scaling(self):
        pd = IESParser.parse_string(ies())
        self.assertEqual(pd.symmetry, 1)
        self.assertAlmostEqual(pd.luminous_flux, 1000.0)
        self.assertAlmostEqual(pd.get_intensity(0.0, 0.0), 1000.0, places=6)
        self.assertAlmostEqual(pd.get_intensity(123.0, 45.0), 707.0, places=6)
        # Skalierung ueber Lichtstrom wie bei LDT
        self.assertAlmostEqual(pd.get_intensity(0.0, 0.0, target_flux=2000.0), 2000.0, places=6)
        self.assertEqual(pd.get_intensity(0.0, 120.0), 0.0)   # unterhalb 90 Grad nur Abwaertslicht
        self.assertAlmostEqual(pd.dff, 100.0, places=3)
        self.assertEqual(pd.luminaire_name, u"Testleuchte")
        self.assertAlmostEqual(pd.luminous_length, 600.0)

    def test_multiplier_and_lamp_count_normalisation(self):
        # 2 Lampen a 1000 lm => 2000 lm; Candela 1000 * Multiplikator 2 => 2000 cd bei 2000 lm => 1000 cd/klm
        pd = IESParser.parse_string(ies(n_lamps=2, lumens=1000.0, mult=2.0))
        self.assertAlmostEqual(pd.luminous_flux, 2000.0)
        self.assertAlmostEqual(pd.get_intensity(0.0, 0.0), 2000.0, places=6)          # bei Nennlichtstrom
        self.assertAlmostEqual(pd.get_intensity(0.0, 0.0, target_flux=1000.0), 1000.0, places=6)

    def test_quadrant_symmetry_is_mirrored(self):
        rows = [[1000.0, 500.0, 0.0], [800.0, 400.0, 0.0], [600.0, 300.0, 0.0]]
        pd = IESParser.parse_string(ies(h=(0, 45, 90), cd=rows))
        for c_src in (45.0,):
            ref = pd.get_intensity(c_src, 45.0)
            for c in (180.0 - c_src, 180.0 + c_src, 360.0 - c_src):
                self.assertAlmostEqual(pd.get_intensity(c, 45.0), ref, places=6)
        self.assertAlmostEqual(pd.get_intensity(0.0, 45.0), 500.0, places=6)
        self.assertAlmostEqual(pd.get_intensity(90.0, 45.0), 300.0, places=6)
        self.assertAlmostEqual(pd.get_intensity(270.0, 45.0), 300.0, places=6)

    def test_bilateral_0_180(self):
        rows = [[1000.0, 500.0, 0.0], [900.0, 450.0, 0.0], [700.0, 350.0, 0.0]]
        pd = IESParser.parse_string(ies(h=(0, 90, 180), cd=rows))
        self.assertAlmostEqual(pd.get_intensity(90.0, 0.0), 900.0, places=6)
        self.assertAlmostEqual(pd.get_intensity(270.0, 0.0), 900.0, places=6)
        self.assertAlmostEqual(pd.get_intensity(180.0, 0.0), 700.0, places=6)

    def test_bilateral_90_270(self):
        rows = [[900.0, 450.0, 0.0], [1000.0, 500.0, 0.0], [700.0, 350.0, 0.0]]
        pd = IESParser.parse_string(ies(h=(90, 180, 270), cd=rows))
        self.assertAlmostEqual(pd.get_intensity(90.0, 0.0), 900.0, places=6)
        self.assertAlmostEqual(pd.get_intensity(270.0, 0.0), 700.0, places=6)
        # Spiegelung an der Ebene C90-C270: C=0 entspricht C=180
        self.assertAlmostEqual(pd.get_intensity(0.0, 0.0), 1000.0, places=6)

    def test_absolute_photometry_integrates_flux(self):
        # Kugelstrahler 100 cd ueber gamma 0..180 => 4*pi*100 lm
        pd = IESParser.parse_string(ies(lumens=-1, v=(0, 90, 180), cd=[[100.0, 100.0, 100.0]]))
        self.assertAlmostEqual(pd.luminous_flux, 4.0 * math.pi * 100.0, delta=0.5)
        self.assertAlmostEqual(pd.get_intensity(0.0, 30.0), 100.0, delta=0.1)   # Nennlichtstrom => absolute cd
        self.assertAlmostEqual(pd.dff, 50.0, delta=0.5)

    def test_uplight_only_has_no_downward_intensity(self):
        pd = IESParser.parse_string(ies(v=(90, 135, 180), cd=[[500.0, 400.0, 300.0]]))
        self.assertEqual(pd.get_intensity(0.0, 45.0), 0.0)
        self.assertAlmostEqual(pd.get_intensity(0.0, 135.0), 400.0, places=6)
        self.assertLess(pd.dff, 5.0)

    def test_units_circle_and_tilt_include(self):
        pd = IESParser.parse_string(ies(units=1, w=-1.0, l=-1.0))      # Fuss, rund: Durchmesser 304.8 mm
        self.assertAlmostEqual(pd.luminous_length, 304.8)
        self.assertEqual(pd.luminous_width, 0.0)
        tilt = "TILT=INCLUDE\n1\n2\n0 90\n1.0 0.5"
        pd2 = IESParser.parse_string(ies(tilt=tilt))
        self.assertAlmostEqual(pd2.get_intensity(0.0, 0.0), 1000.0, places=6)

    def test_rejects_type_b_and_garbage(self):
        with self.assertRaises(IESParseError):
            IESParser.parse_string(ies(ptype=2))
        with self.assertRaises(IESParseError):
            IESParser.parse_string("kein ies")
        with self.assertRaises(IESParseError):
            IESParser.parse_string(ies().rsplit("\n", 2)[0])     # Candela-Tabelle abgeschnitten

    def test_ldt_parser_dispatches_by_extension(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.IES")
            with open(p, "w", encoding="utf-8") as f:
                f.write(ies())
            pd = LDTParser.parse_file(p)
            self.assertAlmostEqual(pd.get_intensity(0.0, 0.0), 1000.0, places=6)
            bad = os.path.join(d, "b.ies")
            with open(bad, "w") as f:
                f.write("unsinn")
            with self.assertRaises(LDTParseError):
                LDTParser.parse_file(bad)

    def test_direct_illuminance_with_ies_and_tilted_luminaire(self):
        pd = IESParser.parse_string(ies())
        # nach unten: E = I / h^2 = 1000 / 4
        # leuchtende Abmessung 0: reine Punktquelle (sonst Teilquellen-Zerlegung im Nahfeld)
        lum = Luminaire("L", "F", "T", x=0.0, y=0.0, z=2.0, photometric_data=pd, luminous_flux=1000.0,
                        luminous_length=0.0, luminous_width=0.0)
        e = calculate_direct_contribution(CalculationPoint(0.0, 0.0, 0.0), lum, normal=(0, 0, 1))
        self.assertAlmostEqual(e, 250.0, places=6)
        # 90 Grad geneigt: Strahlachse horizontal (-X); Punkt 2 m davor auf einer Vertikalflaeche
        tilted = Luminaire("T", "F", "T", x=0.0, y=0.0, z=2.0, tilt=90.0, photometric_data=pd, luminous_flux=1000.0,
                           luminous_length=0.0, luminous_width=0.0)
        e_t = calculate_direct_contribution(CalculationPoint(-2.0, 0.0, 2.0), tilted, normal=(1.0, 0.0, 0.0))
        self.assertAlmostEqual(e_t, 250.0, places=6)
        # und nichts auf dem Boden unter der geneigten Leuchte (gamma = 90 => I = 0)
        e_floor = calculate_direct_contribution(CalculationPoint(0.0, 0.0, 0.0), tilted, normal=(0, 0, 1))
        self.assertAlmostEqual(e_floor, 0.0, places=6)


if __name__ == "__main__":
    unittest.main()
