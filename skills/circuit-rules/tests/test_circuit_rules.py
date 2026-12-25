import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import circuit_rules as cr  # noqa: E402

GOOD = {
    "components": {
        "U1": {"value": "ATtiny85", "type": "ic"},
        "C1": {"value": "100nF 16V"},
        "R1": {"value": "330"},
        "LED1": {"value": "red"},
        "J1": {"value": "Conn_01x02"},
    },
    "nets": {
        "+5V": ["J1.1", "U1.8", "C1.1"],
        "GND": ["J1.2", "U1.4", "C1.2", "LED1.2"],
        "PB0": ["U1.5", "R1.1"],
        "LED_A": ["R1.2", "LED1.1"],
    },
    "supplies": {"PB0": 5.0},
}

BAD = {
    "components": {
        "U1": {"value": "NE555", "type": "ic"},
        "LED1": {"value": "blue"},
        "LED2": {"value": "red"},
        "R2": {"value": "47"},
        "R3": {"value": "0R"},
        "R4": {"value": "10k"},
        "R5": {"value": "22"},
        "C2": {"value": "10uF 6.3V"},
        "SW1": {"value": "push"},
        "U2": {"value": "74HC00", "type": "ic"},
    },
    "nets": {
        "+12V": ["U1.8", "LED1.1", "R3.1", "C2.1", "R5.1"],
        "GND": ["U1.1", "LED1.2", "R3.2", "C2.2", "LED2.2", "R5.2", "U2.7"],
        "+5V": ["R2.1", "U2.14"],
        "LEDB": ["R2.2", "LED2.1"],
        "loose": ["U1.3"],
        "both": ["R4.1", "R4.2"],
    },
}


def ids(results, status=None):
    return {(r["id"], r["ref"]) for r in results if status is None or r["status"] == status}


class Planted(unittest.TestCase):
    def setUp(self):
        self.r = cr.check(cr.parse_json(json.dumps(BAD)))

    def test_led_straight_across_supply_fails(self):
        self.assertIn(("led-no-resistor", "LED1"), ids(self.r, "FAIL"))

    def test_led_current_too_high_fails(self):
        self.assertIn(("led-current", "LED2"), ids(self.r, "FAIL"))   # (5-2)/47 = 64 mA

    def test_zero_ohm_between_supply_and_ground_fails(self):
        self.assertIn(("supply-short", "R3"), ids(self.r, "FAIL"))

    def test_resistor_overheats(self):
        self.assertIn(("resistor-power", "R5"), ids(self.r, "FAIL"))  # 144/22 = 6.5 W

    def test_cap_under_rated_fails(self):
        self.assertIn(("cap-voltage", "C2"), ids(self.r, "FAIL"))

    def test_shorted_part_fails(self):
        self.assertIn(("shorted-part", "R4"), ids(self.r, "FAIL"))

    def test_single_pin_net_warns(self):
        self.assertIn(("single-pin-net", "U1"), ids(self.r, "WARN"))

    def test_no_decoupling_warns(self):
        self.assertIn(("no-decoupling", "U2"), ids(self.r, "WARN"))
        self.assertNotIn(("no-decoupling", "U1"), ids(self.r))    # C2 is across its rail, even if under-rated

    def test_unconnected_part_warns(self):
        self.assertIn(("unconnected-part", "SW1"), ids(self.r, "WARN"))


class SplitSupplyAndLinks(unittest.TestCase):
    def run_board(self, components, nets):
        return cr.check(cr.parse_json(json.dumps({"components": components, "nets": nets})))

    def test_negative_rail_names(self):
        for name, v in (("-12V", -12), ("/-5V", -5), ("VEE_-12V", -12), ("NEG_3V3", -3.3), ("+12V", 12), ("USB-5V", 5)):
            self.assertEqual(cr.supply_voltage(name, {}), v, name)

    def test_faults_between_split_rails(self):
        r = self.run_board({"R1": {"value": "0"}, "C1": {"value": "10uF 16V"}},
                           {"+12V": ["R1.1", "C1.1"], "-12V": ["R1.2", "C1.2"]})
        self.assertIn(("supply-short", "R1"), ids(r, "FAIL"))
        self.assertIn(("cap-voltage", "C1"), ids(r, "FAIL"))         # sees 24 V

    def test_op_amp_without_ground_pin_needs_decoupling(self):
        comps = {"U1": {"value": "TL072", "type": "ic"}, "C1": {"value": "100nF 50V"}, "C2": {"value": "100nF 50V"}}
        nets = {"+12V": ["U1.8", "C1.1"], "-12V": ["U1.4"], "GND": ["C1.2", "C2.2"], "X": ["C2.1", "U1.1"]}
        r = self.run_board(comps, nets)
        self.assertEqual([x["message"].split()[4] for x in r if x["id"] == "no-decoupling"], ["-12V"], r)
        nets["-12V"].append("C2.1"); nets["X"] = ["U1.1", "U1.2"]
        self.assertNotIn("no-decoupling", {x["id"] for x in self.run_board(comps, nets)})

    def test_led_through_a_zero_ohm_link(self):
        r = self.run_board({"R1": {"value": "0"}, "LED1": {"value": "red"}},
                           {"+5V": ["R1.1"], "A": ["R1.2", "LED1.1"], "GND": ["LED1.2"]})
        self.assertIn(("led-no-resistor", "LED1"), ids(r, "FAIL"))


class Clean(unittest.TestCase):
    def test_good_board_has_no_fail_or_warn(self):
        r = cr.check(cr.parse_json(json.dumps(GOOD)))
        self.assertEqual(ids(r, "FAIL") | ids(r, "WARN"), set(), r)
        self.assertIn(("led-current", "LED1"), ids(r, "PASS"))       # (5-2)/330 = 9 mA


KICAD = """(export (version "E")
  (components
    (comp (ref "R1") (value "1k") (libsource (lib "Device") (part "R")))
    (comp (ref "D1") (value "LED_green") (libsource (lib "Device") (part "LED")))
    (comp (ref "U1") (value "LM358") (libsource (lib "Amplifier_Operational") (part "LM358"))))
  (nets
    (net (code "1") (name "+3V3") (node (ref "R1") (pin "1")) (node (ref "U1") (pin "8") (pintype "power_in")))
    (net (code "2") (name "GND") (node (ref "D1") (pin "1")) (node (ref "U1") (pin "4") (pintype "power_in")))
    (net (code "3") (name "Net-(D1-A)") (node (ref "R1") (pin "2")) (node (ref "D1") (pin "2")))
    (net (code "4") (name "unconnected-(U1-Pad1)") (node (ref "U1") (pin "1")))))
"""


class KiCad(unittest.TestCase):
    def test_parses_kicad_and_checks(self):
        data = cr.parse_kicad(KICAD)
        self.assertEqual(set(data["components"]), {"R1", "D1", "U1"})
        r = cr.check(data)
        self.assertIn(("led-current", "D1"), ids(r, "PASS"))          # (3.3-2.2)/1k = 1.1 mA
        self.assertIn(("no-decoupling", "U1"), ids(r, "WARN"))
        self.assertNotIn(("single-pin-net", "U1"), ids(r))            # KiCad marks it unconnected on purpose

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            bad, good, broken = Path(d, "bad.json"), Path(d, "good.json"), Path(d, "x.net")
            bad.write_text(json.dumps(BAD), encoding="utf-8")
            good.write_text(json.dumps(GOOD), encoding="utf-8")
            broken.write_text("(export (components", encoding="utf-8")
            self.assertEqual(cr.main([str(bad)]), 1)
            self.assertEqual(cr.main([str(good)]), 0)
            self.assertEqual(cr.main([str(broken)]), 2)

    def test_values(self):
        self.assertAlmostEqual(cr.si_value("4k7"), 4700)
        self.assertAlmostEqual(cr.si_value("0R1"), 0.1)
        self.assertEqual(cr.supply_voltage("3V3", {}), 3.3)
        self.assertIsNone(cr.supply_voltage("VCC", {}))


if __name__ == "__main__":
    unittest.main()
