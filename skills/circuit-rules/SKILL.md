---
name: circuit-rules
description: Checks a circuit netlist (KiCad .net export or a small JSON netlist) against hard electrical rules and reports PASS, WARN or FAIL per part - LEDs with no series resistor or too much current, 0-ohm or overheating resistors across a supply, shorted parts, capacitors rated below the voltage they see, chips with no decoupling capacitor, wires to nowhere and parts that connect to nothing. Use before ordering a PCB, wiring a breadboard from a schematic, or when the user asks "will this circuit work" or "check my schematic".
metadata:
  short-description: Electrical rule check for a netlist
---

# Circuit rules

A schematic can look right and still burn an LED or brown out a chip. This skill turns the
netlist into numbers (volts, ohms, milliamps, watts) and checks them. Each line is a fact the
script computed, not an opinion. Standard library only.

## Run

```
python scripts/circuit_rules.py <board.net | board.json> [--supply NET=VOLTS ...] [--led-ma 20] [--json out.json]
```

- **Exit codes:** 0 no FAIL, 1 at least one FAIL, 2 the file could not be read.
- **KiCad:** in the schematic editor, File > Export > Netlist (KiCad format). Pin types from KiCad
  (`power_in`, `no_connect`) are used when present.
- **Supplies:** nets named like `+5V`, `-12V`, `3V3`, `VCC_12V`, `GND` get their voltage from the name. Give the
  rest with `--supply VBAT=7.4` or a GPIO's high level with `--supply PB0=5` to check an LED it drives.
- **JSON form:** `{"components": {"R1": {"value": "330"}}, "nets": {"+5V": ["R1.1", "U1.8"]},
  "supplies": {"VBAT": 7.4}, "pin_roles": {"U1": {"8": "power_in"}}}`. A part's kind comes from its
  reference (R, C, D, LED, U, Q, J ...) or an explicit `"type"`.

| id | Status when |
|---|---|
| led-no-resistor | FAIL: an LED sits straight across two supplies, or is fed through a 0-ohm link |
| led-current | (V - Vf) / R over the limit: WARN above `--led-ma`, FAIL above 1.5x. Vf from colour in the value (red 2.0, green 2.2, blue/white 3.0) |
| supply-short | FAIL: a 0-ohm resistor, fuse or inductor joins two different supplies |
| resistor-power | FAIL: V²/R across two supplies exceeds the rating in the value (`1/2W`) or 0.25 W |
| shorted-part | FAIL: both pins of a two-pin part on one net |
| cap-voltage | FAIL above the rating in the value (`10uF 6.3V`); WARN above 80 % of it |
| no-decoupling | WARN: a chip's supply pin has no capacitor to ground |
| single-pin-net | WARN: a net reaches one pin only (KiCad `unconnected-` nets are skipped) |
| unconnected-part | WARN: a part with no connected pins |

## How to use the result

1. Fix every FAIL before building. Say the computed number to the user (for example "LED2 would draw
   64 mA; use 150 ohm for 20 mA").
2. Treat WARN as a question: a single-pin net may be a test point.
3. The script checks DC rules only. It does not simulate timing, analog behaviour, signal integrity or
   PCB layout (clearances, trace widths). Say so when the user asks "is it safe".
4. For a schematic drawing (PDF or picture), write the netlist JSON from it first and have the user
   confirm the connections before trusting the result.

## Measured

- **Unit tests** (`tests/`, 17): a board with every planted fault is caught, split supplies, a clean board passes, a
  KiCad export parses, exit codes.
- **Lift** (`evals/mixed-supply-board`, 2026-12-25): measured with `skill-eval` on Linux, haiku, 6 runs per arm: no difference (6 of 6 both ways). The model finds these faults on a 16-part board by itself.
