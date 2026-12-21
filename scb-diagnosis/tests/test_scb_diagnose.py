"""
Unit tests for scb_diagnose. No hardware needed.

    python -m unittest discover -s tests -v       (from the project folder)

Each test pins one rule: a reading on either side of a threshold, or one
branch of the decision. If a threshold is retuned after calibration, the
tests next to it say exactly what behaviour changes.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "sim"))

import scb_diagnose as sd  # noqa: E402
import board_physics as bp  # noqa: E402

Q = {"C": "TL10", "B": "TL11", "E": "TL12"}


def bjt(be_check, readings, part="2N3904", msg=None):
    return sd.diagnose_bjt("Q1", Q, part, be_check, readings, msg)


def npn(beta, shorted=False):
    r = bp.npn_on_shorted() if shorted else bp.npn_on(beta)
    r.update(bp.npn_off(shorted))
    return r


def pnp(beta):
    r = bp.pnp_on(beta)
    r.update(bp.pnp_off())
    return r


class TestValueHelpers(unittest.TestCase):
    def test_parse_common(self):
        for text, want in [("10k", 1e4), ("10K", 1e4), ("4.7k", 4700), ("4k7", 4700), ("470", 470),
                           ("1Meg", 1e6), ("1M", 1e6), ("100n", 1e-7), ("100nF", 1e-7),
                           ("100p", 1e-10), ("2.2u", 2.2e-6), ("4R7", 4.7), ("10kohm", 1e4)]:
            self.assertAlmostEqual(sd.parse_value(text), want, msg=text, delta=abs(want) * 1e-9)
        self.assertAlmostEqual(sd.parse_value("4k75"), 4750)
        self.assertAlmostEqual(sd.parse_value("2n2"), 2.2e-9)

    def test_parse_rejects_part_names(self):
        for text in ("2N3904", "1N4148", "", None, "abc"):
            self.assertIsNone(sd.parse_value(text), msg=repr(text))

    def test_board_parser_mirror(self):
        # These are what the board's UnitConvert can and cannot read.
        for text in ("10k", "4.7K", "100n", "2.2u", "470", "1M"):
            self.assertTrue(sd.board_can_parse(text), text)
        for text in ("100p", "1Meg", "4k7", "2N3904"):
            self.assertFalse(sd.board_can_parse(text), text)

    def test_colour_bands(self):
        self.assertEqual(sd.colour_bands(10000), "brown-black-orange")
        self.assertEqual(sd.colour_bands(4700), "yellow-violet-red")
        self.assertEqual(sd.colour_bands(470), "yellow-violet-brown")
        self.assertEqual(sd.colour_bands(47), "yellow-violet-black")
        self.assertEqual(sd.colour_bands(4.7), "yellow-violet-gold")
        self.assertEqual(sd.colour_bands(1e6), "brown-black-green")
        self.assertIsNone(sd.colour_bands(0.5))

    def test_capacitor_code(self):
        self.assertEqual(sd.capacitor_code(100e-9), "104")
        self.assertEqual(sd.capacitor_code(10e-9), "103")
        self.assertEqual(sd.capacitor_code(4.7e-9), "472")
        self.assertEqual(sd.capacitor_code(100e-12), "101")
        self.assertEqual(sd.capacitor_code(22e-12), "220")
        self.assertIsNone(sd.capacitor_code(10e-6))   # electrolytics print their value instead

    def test_nearest_standard(self):
        v, err = sd.nearest_standard(4683)
        self.assertAlmostEqual(v, 4700)
        self.assertLess(err, 0.01)

    def test_formatting(self):
        self.assertEqual(sd.fmt_ohms(4700), "4.7k")
        self.assertEqual(sd.fmt_ohms(470), "470 ohm")
        self.assertEqual(sd.fmt_ohms(1e6), "1M")
        self.assertEqual(sd.fmt_farads(1e-7), "100nF")
        self.assertEqual(sd.fmt_farads(1e-10), "100pF")


class TestResistor(unittest.TestCase):
    def d(self, meas, expected="10k", msg=None):
        return sd.diagnose_resistor("R1", ["BL3", "BL8"], expected, meas, msg)

    def test_ok_inside_window(self):
        self.assertEqual(self.d(9930)["fault"], "ok")
        self.assertEqual(self.d(10990)["fault"], "ok")

    def test_window_edge_matches_board(self):
        # ScanDev2 uses strict > 0.9 and < 1.1, so exactly 10% off fails on the board too.
        self.assertNotEqual(self.d(11000)["fault"], "ok")
        self.assertNotEqual(self.d(9000)["fault"], "ok")

    def test_wrong_value_names_both_parts(self):
        d = self.d(4683)
        self.assertEqual(d["fault"], "wrong_value")
        self.assertIn("brown-black-orange", d["fix"])
        self.assertIn("4.7k", d["fix"])
        self.assertIn("yellow-violet-red", d["fix"])

    def test_multiplier_band(self):
        for meas in (1004, 99200):
            d = self.d(meas)
            self.assertEqual(d["fault"], "wrong_value")
            self.assertIn("third colour band", d["fix"])

    def test_open_positive_and_negative(self):
        for meas in (3.2e8, -5.1e7):
            d = self.d(meas)
            self.assertEqual(d["fault"], "loose_lead")
            self.assertEqual(set(d["possible"]), set(sd.OPEN_GROUP))
            self.assertEqual(d["confidence"], "low")

    def test_large_resistor_is_not_called_open(self):
        self.assertEqual(self.d(2.25e6, "2.2M")["fault"], "ok")

    def test_short(self):
        self.assertEqual(self.d(-42)["fault"], "short_circuit")
        self.assertEqual(self.d(12)["fault"], "short_circuit")

    def test_small_resistor_low_reading_is_not_a_short(self):
        # Expected 10 ohm, read 5: wrong value, not a short.
        self.assertEqual(self.d(5, "10")["fault"], "wrong_value")

    def test_board_parse_failure_is_explained(self):
        d = self.d(1.02e6, "1Meg", msg="R1 = 1020.00 k Expected 1Meg")
        self.assertEqual(d["fault"], "ok")
        self.assertTrue(d["board_disagrees"])
        self.assertIn("could not read", d["note"])

    def test_unknown_expected(self):
        self.assertEqual(self.d(1000, "???")["status"], "unknown")


class TestCapacitor(unittest.TestCase):
    def d(self, meas, expected="100n", msg=None):
        return sd.diagnose_capacitor("C1", ["TR2", "TR5"], expected, meas, msg)

    def test_ok(self):
        self.assertEqual(self.d(98.5e-9)["fault"], "ok")

    def test_code_misread(self):
        d = self.d(10.2e-9)
        self.assertEqual(d["fault"], "wrong_value")
        self.assertIn("104", d["fix"])
        self.assertIn("103", d["fix"])

    def test_soft_tolerance(self):
        d = self.d(82e-9)
        self.assertEqual(d["fault"], "out_of_tolerance")
        self.assertEqual(d["confidence"], "medium")

    def test_open_and_negative(self):
        for meas in (3e-12, -1.4e-10, 0.0):
            self.assertEqual(self.d(meas)["fault"], "loose_lead", meas)

    def test_short(self):
        self.assertEqual(self.d(2.1e-5)["fault"], "short_circuit")

    def test_picofarad_board_parse_failure(self):
        d = self.d(1.02e-10, "100p", msg="C1 = 102.0 pF Expected 100p")
        self.assertEqual(d["fault"], "ok")
        self.assertTrue(d["board_disagrees"])


class TestDiode(unittest.TestCase):
    def d(self, check, vmax=None, vmin=None, msg=None):
        return sd.diagnose_diode("D1", ["TR4", "TR6"], "1N4148", check, vmax, vmin, msg)

    def test_correct_way_round(self):
        self.assertEqual(self.d(-1)["fault"], "ok")

    def test_reversed_even_though_board_passes(self):
        d = self.d(1, msg="D1 Verified at TR4 TR6")
        self.assertEqual(d["fault"], "reversed_diode")
        self.assertTrue(d["board_disagrees"])
        self.assertIn("TR6", d["fix"])            # stripe goes in the cathode hole

    def test_open(self):
        d = self.d(0, 2.0, -2.0)
        self.assertEqual(d["fault"], "loose_lead")
        self.assertIn("missing_part", d["possible"])

    def test_short_needs_voltages(self):
        self.assertEqual(self.d(0, 0.05, -0.05)["fault"], "short_circuit")
        self.assertEqual(self.d(0)["fault"], "loose_lead")   # without voltages it cannot tell


class TestTransistor(unittest.TestCase):
    def test_healthy_npn(self):
        for beta in (150, 220, 300):
            self.assertEqual(bjt(-1, npn(beta))["fault"], "ok", beta)

    def test_healthy_pnp(self):
        self.assertEqual(bjt(1, pnp(180), "2N3906")["fault"], "ok")

    def test_no_junction(self):
        d = bjt(0, None)
        self.assertEqual(d["fault"], "loose_lead")
        self.assertEqual(set(d["possible"]), set(sd.OPEN_GROUP))
        self.assertIn("TL12", d["fix"])

    def test_reversed(self):
        for reverse_gain in (1.2, 3.0, 8.0):
            d = bjt(-1, npn(reverse_gain))
            self.assertEqual(d["fault"], "reversed_transistor", reverse_gain)
            self.assertIn("emitter, base, collector", d["fix"])

    def test_reversed_pnp(self):
        self.assertEqual(bjt(1, pnp(4.0), "2N3906")["fault"], "reversed_transistor")

    def test_reversed_threshold_edges(self):
        r = npn(150)
        r.update(v_col=4.9)                       # force the on-test to fail
        for beta, want in [(19, "reversed_transistor"), (20, "weak_transistor"),
                           (2, "reversed_transistor"), (1, "collector_open"), (0, "collector_open")]:
            r["beta"] = beta
            self.assertEqual(bjt(-1, r)["fault"], want, beta)

    def test_pnp_contact_threshold_differs(self):
        # PNP gain is computed from collector current, so an open collector reads 0, not 1.
        r = pnp(150)
        r.update(v_col=0.5)
        r["beta"] = 1
        self.assertEqual(bjt(1, r, "2N3906")["fault"], "reversed_transistor")
        r["beta"] = 0
        self.assertEqual(bjt(1, r, "2N3906")["fault"], "collector_open")

    def test_wrong_part_both_directions(self):
        d = bjt(1, pnp(150), "2N3904", msg="Q1 PNP Verified at TL10 TL11 TL12")
        self.assertEqual(d["fault"], "wrong_part")
        self.assertTrue(d["board_disagrees"])
        self.assertEqual(bjt(-1, npn(150), "2N3906")["fault"], "wrong_part")

    def test_shifted_one_hole(self):
        r = bp.npn_shifted_one_hole()
        r.update(bp.pnp_off())
        self.assertEqual(bjt(1, r)["fault"], "legs_wrong_order")

    def test_shorted_passes_board_but_not_diagnosis(self):
        d = bjt(-1, npn(0, shorted=True), msg="Q1 NPN Verified at TL10 TL11 TL12")
        self.assertEqual(d["fault"], "shorted_transistor")
        self.assertTrue(d["board_disagrees"])

    def test_off_test_missing_does_not_flag_short(self):
        r = npn(150)
        del r["v_col_off"]
        self.assertEqual(bjt(-1, r)["fault"], "ok")

    def test_weak(self):
        self.assertEqual(bjt(-1, npn(50))["fault"], "weak_transistor")

    def test_unknown_part_skips_polarity_check(self):
        d = bjt(1, pnp(150), "MYSTERY99")
        self.assertEqual(d["fault"], "ok")
        self.assertIn("datasheet", sd._pinout_sentence("MYSTERY99", Q))

    def test_missing_readings_is_unknown(self):
        self.assertEqual(bjt(-1, None)["status"], "unknown")
        self.assertEqual(bjt(-1, {"v_base": 1.0})["status"], "unknown")


class TestFormatting(unittest.TestCase):
    def test_silent_when_board_and_diagnosis_agree_ok(self):
        d = sd.diagnose_resistor("R1", ["BL3", "BL8"], "10k", 9930, "R1 Verified at BL3 BL8")
        self.assertEqual(sd.format_for_board(d), "")

    def test_flags_hidden_fault(self):
        d = sd.diagnose_diode("D1", ["TR4", "TR6"], "1N4148", 1, board_message="D1 Verified at TR4 TR6")
        text = sd.format_for_board(d)
        self.assertIn("!!", text)
        self.assertTrue(text.startswith("\n"))

    def test_explains_false_fail(self):
        d = sd.diagnose_capacitor("C2", ["TR2", "TR5"], "100p", 1.02e-10, "C2 = 102.0 pF Expected 100p")
        self.assertIn("could not read", sd.format_for_board(d))

    def test_unknown_adds_nothing(self):
        self.assertEqual(sd.format_for_board(sd.diagnose({"kind": "mosfet", "name": "M1"})), "")

    def test_lines_are_wrapped(self):
        d = sd.diagnose_bjt("Q1", Q, "2N3904", -1, npn(3.0))
        for line in sd.format_for_board(d).splitlines():
            self.assertLessEqual(len(line), 80, line)


class TestDispatchAndRegression(unittest.TestCase):
    def test_dispatch(self):
        rec = {"kind": "resistor", "name": "R1", "holes": ["BL3", "BL8"], "expected": "10k", "readings": {"ohms": 4683}}
        self.assertEqual(sd.diagnose(rec)["fault"], "wrong_value")

    def test_simulated_case_set(self):
        """Every simulated case: true cause covered, nothing sure-and-wrong, no false alarms."""
        path = os.path.join(ROOT, "cases", "simulated.jsonl")
        if not os.path.exists(path):
            self.skipTest("run sim/make_cases.py first")
        sys.path.insert(0, ROOT)
        import run_cases
        s = run_cases.summarise(run_cases.score(run_cases.load(path)))
        self.assertEqual(s["covered"], s["faults"])
        self.assertEqual(s["sure_and_wrong"], 0)
        self.assertEqual(s["false_alarms"], 0)
        self.assertEqual(s["missed"], 0)


if __name__ == "__main__":
    unittest.main()
