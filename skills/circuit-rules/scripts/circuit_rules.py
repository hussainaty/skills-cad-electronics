#!/usr/bin/env python3
"""Rule checks on a circuit netlist (KiCad .net export or a small JSON file).

Exit codes: 0 no FAIL, 1 at least one FAIL, 2 usage or parse error. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

GROUND = re.compile(r"^(?:/)?(?:GND[A-Z]*|[ADP]GND|VSS|0V|EARTH|CHASSIS)$", re.I)
NO_CONNECT = re.compile(r"^(?:/)?(?:NC|N/?C|unconnected-.*|Net-\(.*NC.*\))$", re.I)
PREFIX = {"R": "resistor", "C": "capacitor", "D": "diode", "LED": "led", "U": "ic", "IC": "ic",
          "Q": "transistor", "J": "connector", "P": "connector", "SW": "switch", "L": "inductor",
          "F": "fuse", "Y": "crystal", "X": "crystal", "K": "relay", "BT": "battery"}
SI = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "": 1.0, "k": 1e3, "K": 1e3, "M": 1e6, "R": 1.0}
LED_VF = {"red": 2.0, "orange": 2.0, "yellow": 2.1, "green": 2.2, "blue": 3.0, "white": 3.0}


# ------------------------------------------------------------------ parsing

def _sexpr(text: str):
    tokens = re.findall(r'"(?:\\.|[^"\\])*"|[()]|[^\s()"]+', text)
    stack: list[list] = [[]]
    for tok in tokens:
        if tok == "(":
            stack.append([])
        elif tok == ")":
            if len(stack) < 2:
                raise ValueError("unbalanced ')'")
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(tok[1:-1].replace('\\"', '"') if tok.startswith('"') else tok)
    if len(stack) != 1:
        raise ValueError("unbalanced '('")
    return stack[0]


def _find(node, key):
    return [c for c in node if isinstance(c, list) and c and c[0] == key]


def _val(node, key, default=""):
    hit = _find(node, key)
    return hit[0][1] if hit and len(hit[0]) > 1 else default


def parse_kicad(text: str) -> dict:
    root = _sexpr(text)
    export = next((n for n in root if isinstance(n, list) and n and n[0] == "export"), None)
    if export is None:
        raise ValueError("not a KiCad netlist: no (export ...)")
    comps = {}
    for block in _find(export, "components"):
        for comp in _find(block, "comp"):
            ref = _val(comp, "ref")
            lib = _find(comp, "libsource")
            part = _val(lib[0], "part") if lib else ""
            comps[ref] = {"value": _val(comp, "value"), "part": part, "footprint": _val(comp, "footprint")}
    nets = {}
    for block in _find(export, "nets"):
        for net in _find(block, "net"):
            name = _val(net, "name") or f"net{_val(net, 'code')}"
            pins = []
            for node in _find(net, "node"):
                pins.append({"ref": _val(node, "ref"), "pin": _val(node, "pin"),
                             "type": _val(node, "pintype"), "func": _val(node, "pinfunction")})
            nets[name] = pins
    return {"components": comps, "nets": nets, "supplies": {}}


def parse_json(text: str) -> dict:
    raw = json.loads(text)
    comps = {ref: (c if isinstance(c, dict) else {"value": str(c)}) for ref, c in raw.get("components", {}).items()}
    nets = {}
    for name, members in raw.get("nets", {}).items():
        pins = []
        for m in members:
            ref, _, pin = str(m).partition(".")
            role = raw.get("pin_roles", {}).get(ref, {}).get(pin, "")
            pins.append({"ref": ref, "pin": pin, "type": role, "func": ""})
        nets[name] = pins
    return {"components": comps, "nets": nets, "supplies": {k: float(v) for k, v in raw.get("supplies", {}).items()}}


def load(path: Path) -> dict:
    text = path.read_text(encoding="utf-8", errors="replace")
    return parse_json(text) if text.lstrip().startswith("{") else parse_kicad(text)


# ------------------------------------------------------------------ helpers

def kind(ref: str, comp: dict) -> str:
    part = (comp.get("part") or comp.get("type") or "").upper()
    if "LED" in part or ref.upper().startswith("LED"):
        return "led"
    if part in {"R", "C", "D", "L"}:
        return {"R": "resistor", "C": "capacitor", "D": "diode", "L": "inductor"}[part]
    if comp.get("type"):
        return str(comp["type"]).lower()
    m = re.match(r"^([A-Z]+)", ref.upper())
    letters = m.group(1) if m else ""
    for n in range(len(letters), 0, -1):
        if letters[:n] in PREFIX:
            return PREFIX[letters[:n]]
    return "other"


def si_value(text: str) -> float | None:
    """'4k7' -> 4700, '100nF' -> 1e-7, '330' -> 330, '0R1' -> 0.1."""
    t = text.strip().replace("Ω", "").replace("ohm", "")
    m = re.match(r"^(\d+)([pnuµmkKMR])(\d+)", t)
    if m:
        return float(f"{m.group(1)}.{m.group(3)}") * SI[m.group(2)]
    m = re.match(r"^(\d+(?:\.\d+)?)\s*([pnuµmkKMR]?)", t)
    if not m:
        return None
    return float(m.group(1)) * SI[m.group(2)]


def rated_volts(text: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*V\b", text, re.I)
    return float(m.group(1)) if m else None


def rated_watts(text: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?|\d+/\d+)\s*W\b", text, re.I)
    if not m:
        return None
    v = m.group(1)
    if "/" in v:
        a, b = v.split("/")
        return float(a) / float(b)
    return float(v)


def supply_voltage(name: str, given: dict) -> float | None:
    """'+5V' 5, '3V3' 3.3, 'VCC_12V' 12, '-12V' and 'NEG_12V' -12, 'GND' 0; other names need --supply."""
    bare = name.lstrip("/")
    if bare in given:
        return given[bare]
    if GROUND.match(bare):
        return 0.0
    s = bare.lstrip("+-")
    sign = -1.0 if re.search(r"(?:^|_)-\d|(?:^|[_\-])(?:NEG|MINUS)_?\d", bare, re.I) else 1.0      # 'USB-5V' is a plain dash
    m = re.search(r"(?<![\d.])(\d+)V(\d+)\b", s, re.I)
    if m:
        return sign * float(f"{m.group(1)}.{m.group(2)}")
    m = re.search(r"(?<![\d.])(\d+(?:\.\d+)?)V\b", s, re.I)
    return sign * float(m.group(1)) if m else None


# ------------------------------------------------------------------ checks

def check(data: dict, led_ma_max: float = 20.0, default_res_watts: float = 0.25) -> list[dict]:
    comps, nets = data["components"], data["nets"]
    supplies = {n: v for n in nets if (v := supply_voltage(n, data.get("supplies", {}))) is not None}
    pin_net: dict[tuple[str, str], str] = {}
    pin_type: dict[tuple[str, str], str] = {}
    for name, pins in nets.items():
        for p in pins:
            pin_net[(p["ref"], p["pin"])] = name
            pin_type[(p["ref"], p["pin"])] = p.get("type") or ""
    results: list[dict] = []

    def add(status, cid, ref, msg):
        results.append({"status": status, "id": cid, "ref": ref, "message": msg})

    def pins_of(ref):
        return sorted((pin for (r, pin) in pin_net if r == ref), key=lambda s: (len(s), s))

    # 1. nets with a single pin
    for name, pins in nets.items():
        if len(pins) == 1 and not NO_CONNECT.match(name.lstrip("/")):
            p = pins[0]
            if (p.get("type") or "") in {"no_connect", "passive+no_connect"}:
                continue
            add("WARN", "single-pin-net", p["ref"], f"net '{name}' reaches only {p['ref']}.{p['pin']}: a wire to nowhere")

    # 2. both pins of a two-terminal part on one net
    for ref, comp in comps.items():
        ps = pins_of(ref)
        if len(ps) == 2 and pin_net[(ref, ps[0])] == pin_net[(ref, ps[1])]:
            add("FAIL", "shorted-part", ref, f"{ref} has both pins on net '{pin_net[(ref, ps[0])]}' (shorted)")

    # 3. supply shorted to ground through a 0-ohm part, or supply net named as ground
    for ref, comp in comps.items():
        if kind(ref, comp) in {"resistor", "fuse", "inductor"}:
            ps = pins_of(ref)
            if len(ps) == 2:
                a, b = (pin_net[(ref, p)] for p in ps)
                va, vb = supplies.get(a), supplies.get(b)
                r = si_value(comp.get("value", "")) if kind(ref, comp) == "resistor" else 0.0
                if va is not None and vb is not None and va != vb:
                    if r is not None and r < 1.0:
                        add("FAIL", "supply-short", ref, f"{ref} ({comp.get('value')}) joins {a} ({va} V) and {b} ({vb} V) with ~0 ohm")
                    elif r:
                        watts = (va - vb) ** 2 / r
                        rating = rated_watts(comp.get("value", "") + " " + comp.get("footprint", "")) or default_res_watts
                        if watts > rating:
                            add("FAIL", "resistor-power", ref, f"{ref} dissipates {watts:.2f} W across {a}-{b}; rated {rating} W")

    # 4. LEDs: series resistor and current
    for ref, comp in comps.items():
        if kind(ref, comp) != "led":
            continue
        ps = pins_of(ref)
        if len(ps) != 2:
            continue
        nets_here = [pin_net[(ref, p)] for p in ps]
        colour = next((c for c in LED_VF if c in (comp.get("value", "") + comp.get("part", "")).lower()), None)
        vf = LED_VF.get(colour, 2.0)
        if all(n in supplies for n in nets_here):
            hi, lo = max(supplies[n] for n in nets_here), min(supplies[n] for n in nets_here)
            if hi - lo > vf:
                add("FAIL", "led-no-resistor", ref, f"{ref} sits directly across {hi - lo:g} V with no series resistor")
            continue
        for n in nets_here:
            other = [p for p in nets[n] if p["ref"] != ref]
            res = [p for p in other if kind(p["ref"], comps.get(p["ref"], {})) == "resistor"]
            if len(other) == 1 and res:
                rref = res[0]["ref"]
                rpins = pins_of(rref)
                far = [pin_net[(rref, p)] for p in rpins if pin_net[(rref, p)] != n]
                led_other = [x for x in nets_here if x != n][0]
                r = si_value(comps[rref].get("value", ""))
                live = far and supplies.get(far[0], 0) != supplies.get(led_other, 0) and far[0] in supplies and led_other in supplies
                if live and r == 0 and abs(supplies[far[0]] - supplies[led_other]) > vf:
                    add("FAIL", "led-no-resistor", ref, f"{ref} is fed through {rref}, a 0-ohm link: nothing limits its current")
                elif live and r:
                    ma = (abs(supplies[far[0]] - supplies[led_other]) - vf) / r * 1000
                    status = "FAIL" if ma > led_ma_max * 1.5 else "WARN" if ma > led_ma_max else "PASS"
                    add(status, "led-current", ref, f"{ref} via {rref} {comps[rref].get('value')}: about {ma:.1f} mA (Vf {vf} V, limit {led_ma_max:g} mA)")

    # 5. ICs need a decoupling capacitor between their supply and ground pins
    for ref, comp in comps.items():
        if kind(ref, comp) != "ic":
            continue
        ps = pins_of(ref)
        typed = {p for p in ps if "power" in (pin_type.get((ref, p)) or "")}
        named = {n for n in nets if supply_voltage(n, {}) is not None}   # rails by name, not --supply logic levels
        power = {pin_net[(ref, p)] for p in (typed or ps)
                 if supplies.get(pin_net[(ref, p)], 0) != 0 and (typed or pin_net[(ref, p)] in named)}
        ground = {pin_net[(ref, p)] for p in ps if supplies.get(pin_net[(ref, p)]) == 0.0}
        if not ground and any(supplies[n] < 0 for n in power):      # split supply: the chip itself may have no ground pin
            ground = {n for n, v in supplies.items() if v == 0} | power
        for pnet in sorted(power):
            ok = False
            for cref, cc in comps.items():
                if kind(cref, cc) != "capacitor":
                    continue
                cn = {pin_net.get((cref, p)) for p in pins_of(cref)}
                if pnet in cn and cn & (ground - {pnet}):
                    ok = True
                    break
            if ground and not ok:
                add("WARN", "no-decoupling", ref, f"{ref}: no capacitor from {pnet} to ground (add ~100 nF close to the pin)")

    # 6. capacitor voltage rating
    for ref, comp in comps.items():
        if kind(ref, comp) != "capacitor":
            continue
        rating = rated_volts(comp.get("value", ""))
        if rating is None:
            continue
        vs = [supplies[pin_net[(ref, p)]] for p in pins_of(ref) if pin_net[(ref, p)] in supplies]
        if len(vs) == 2:
            across = abs(vs[0] - vs[1])
            if across > rating:
                add("FAIL", "cap-voltage", ref, f"{ref} rated {rating:g} V sees {across:g} V")
            elif across > 0.8 * rating:
                add("WARN", "cap-voltage", ref, f"{ref} rated {rating:g} V sees {across:g} V (keep 20% margin)")

    # 7. parts that are not connected at all
    for ref in comps:
        if not pins_of(ref) and kind(ref, comps[ref]) not in {"other"} and not ref.startswith(("H", "MH", "TP", "#")):
            add("WARN", "unconnected-part", ref, f"{ref} has no connected pins")

    if not any(r["status"] in {"FAIL", "WARN"} for r in results):
        add("PASS", "all", "-", f"{len(comps)} parts, {len(nets)} nets, supplies {', '.join(f'{k}={v:g}V' for k, v in sorted(supplies.items())) or 'none found'}")
    return results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("netlist", type=Path)
    ap.add_argument("--supply", action="append", default=[], metavar="NET=VOLTS", help="voltage of a net the name does not show")
    ap.add_argument("--led-ma", type=float, default=20.0)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    try:
        data = load(a.netlist)
        for s in a.supply:
            k, _, v = s.partition("=")
            data["supplies"][k] = float(v)
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    results = check(data, a.led_ma)
    order = {"FAIL": 0, "WARN": 1, "PASS": 2}
    for r in sorted(results, key=lambda r: (order[r["status"]], r["id"], r["ref"])):
        print(f"{r['status']:<5} {r['id']:<17} {r['ref']:<6} {r['message']}")
    n = {s: sum(r["status"] == s for r in results) for s in order}
    print(f"FAIL {n['FAIL']}  WARN {n['WARN']}")
    if a.json:
        a.json.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return 1 if n["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
