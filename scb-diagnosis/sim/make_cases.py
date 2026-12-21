"""
Build cases/simulated.jsonl: one simulated verify result per known fault.

Every case is in the same format the board patch logs, plus a "truth" block,
so simulated and real cases are scored by the same script (run_cases.py).

Run from the project folder:  python sim/make_cases.py
"""
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board_physics as bp  # noqa: E402

random.seed(42)
Q_HOLES = {"C": "TL10", "B": "TL11", "E": "TL12"}
R_HOLES = ["BL3", "BL8"]
C_HOLES = ["TR2", "TR5"]
D_HOLES = ["TR4", "TR6"]          # anode, cathode
OPEN_GROUP = ["missing_part", "loose_lead", "wrong_holes", "damaged_part"]


def noisy(d, sd=0.004):
    """Add ADC-like noise to voltages (gain values are recomputed by the board, so leave them)."""
    out = dict(d)
    for k in ("v_base", "v_col", "v_emit", "v_col_off"):
        if k in out and out[k] is not None:
            out[k] = round(out[k] + random.gauss(0, sd), 4)
    return out


def bjt(case_id, truth, be_check, on, off, part="2N3904", notes=""):
    readings = None
    if on is not None:
        readings = noisy(dict(on, **(off or {})))
    msg = bp.board_bjt("Q1", Q_HOLES, part, be_check, readings or {})
    return {"case_id": case_id, "source": "simulated", "kind": "bjt", "name": "Q1",
            "holes": Q_HOLES, "expected": part, "board_message": msg,
            "readings": {"be_check": be_check, "bjt": readings},
            "truth": {"fault": truth, "notes": notes}}


def two(case_id, kind, name, holes, expected, truth, meas=None, diode_check=0, vmax=None, vmin=None, notes=""):
    if kind == "diode":
        readings = {"diode_check": diode_check, "vmax": vmax, "vmin": vmin}
        msg = bp.board_two_terminal(name, holes, expected, 0.0, diode_check)
    else:
        readings = {"ohms": meas} if kind == "resistor" else {"farads": meas}
        msg = bp.board_two_terminal(name, holes, expected, meas)
    return {"case_id": case_id, "source": "simulated", "kind": kind, "name": name, "holes": holes,
            "expected": expected, "board_message": msg, "readings": readings,
            "truth": {"fault": truth, "notes": notes}}


cases = [
    # ---------------------------------------------------------------- BJTs --
    bjt("q_ok_150", "ok", -1, bp.npn_on(150), bp.npn_off()),
    bjt("q_ok_220", "ok", -1, bp.npn_on(220), bp.npn_off()),
    bjt("q_ok_300", "ok", -1, bp.npn_on(300), bp.npn_off()),
    bjt("q_ok_pnp", "ok", 1, bp.pnp_on(180), bp.pnp_off(), part="2N3906"),
    bjt("q_rev_b2", "reversed_transistor", -1, bp.npn_on(1.2), bp.npn_off(), notes="reverse gain 1.2"),
    bjt("q_rev_b4", "reversed_transistor", -1, bp.npn_on(3.0), bp.npn_off(), notes="reverse gain 3"),
    bjt("q_rev_b9", "reversed_transistor", -1, bp.npn_on(8.0), bp.npn_off(), notes="reverse gain 8"),
    bjt("q_rev_low", "reversed_transistor", -1, bp.npn_on(0.6), bp.npn_off(),
        notes="reverse gain under 1 reads the same as an open collector; diagnosis should name both"),
    bjt("q_rev_pnp", "reversed_transistor", 1, bp.pnp_on(4.0), bp.pnp_off(), part="2N3906"),
    bjt("q_pnp_in_npn", "wrong_part", 1, bp.pnp_on(150), bp.pnp_off(), notes="2N3906 fitted, board says PNP Verified"),
    bjt("q_npn_in_pnp", "wrong_part", -1, bp.npn_on(150), bp.npn_off(), part="2N3906",
        notes="2N3904 fitted, board says NPN Verified"),
    bjt("q_shifted", "legs_wrong_order", 1, bp.npn_shifted_one_hole(), bp.pnp_off(),
        notes="whole part one hole over"),
    bjt("q_dead_open", "damaged_part", 0, None, None, notes="base-emitter junction open"),
    bjt("q_base_loose", "loose_lead", 0, None, None, notes="base leg not pushed in"),
    bjt("q_missing", "missing_part", 0, None, None, notes="not fitted"),
    bjt("q_emit_wrong_hole", "wrong_holes", 0, None, None, notes="emitter leg in an empty column"),
    bjt("q_shorted", "shorted_transistor", -1, bp.npn_on_shorted(), bp.npn_off(shorted=True),
        notes="collector-emitter short, board says NPN Verified"),
    bjt("q_weak", "weak_transistor", -1, bp.npn_on(50), bp.npn_off(), notes="gain 50"),
    bjt("q_col_open", "collector_open", -1, bp.npn_on(0), bp.npn_off(), notes="collector leg not making contact"),
    # ----------------------------------------------------------- resistors --
    two("r_ok_a", "resistor", "R1", R_HOLES, "10k", "ok", 9930.0),
    two("r_ok_b", "resistor", "R1", R_HOLES, "10k", "ok", 10210.0),
    two("r_4k7", "resistor", "R1", R_HOLES, "10k", "wrong_value", 4683.0, notes="4.7k fitted"),
    two("r_22k", "resistor", "R1", R_HOLES, "10k", "wrong_value", 21890.0, notes="22k fitted"),
    two("r_1k", "resistor", "R1", R_HOLES, "10k", "wrong_value", 1004.0, notes="1k fitted: multiplier band misread"),
    two("r_100k", "resistor", "R1", R_HOLES, "10k", "wrong_value", 99200.0, notes="100k fitted"),
    two("r_open_pos", "resistor", "R1", R_HOLES, "10k", "loose_lead", 3.2e8, notes="leg not pushed in"),
    two("r_open_neg", "resistor", "R1", R_HOLES, "10k", "missing_part", -5.1e7, notes="not fitted; reading went negative"),
    two("r_short", "resistor", "R1", R_HOLES, "10k", "short_circuit", -42.0, notes="something bridging the two columns"),
    two("r_1meg_ok", "resistor", "R2", R_HOLES, "1Meg", "ok", 1.02e6, notes="board cannot read '1Meg'"),
    # ---------------------------------------------------------- capacitors --
    two("c_ok", "capacitor", "C1", C_HOLES, "100n", "ok", 98.5e-9),
    two("c_103_for_104", "capacitor", "C1", C_HOLES, "100n", "wrong_value", 10.2e-9, notes="10nF (103) fitted"),
    two("c_soft", "capacitor", "C1", C_HOLES, "100n", "out_of_tolerance", 82.0e-9, notes="18% low"),
    two("c_open", "capacitor", "C1", C_HOLES, "100n", "loose_lead", 3.0e-12, notes="leg not pushed in"),
    two("c_short", "capacitor", "C1", C_HOLES, "100n", "short_circuit", 2.1e-5, notes="damaged"),
    two("c_pf_ok", "capacitor", "C2", C_HOLES, "100p", "ok", 1.02e-10, notes="board cannot read '100p'"),
    # -------------------------------------------------------------- diodes --
    two("d_ok", "diode", "D1", D_HOLES, "1N4148", "ok", diode_check=-1, vmax=0.62, vmin=-2.0),
    two("d_rev", "diode", "D1", D_HOLES, "1N4148", "reversed_diode", diode_check=1, vmax=2.0, vmin=-0.62,
        notes="board says Verified"),
    two("d_missing", "diode", "D1", D_HOLES, "1N4148", "missing_part", diode_check=0, vmax=2.0, vmin=-2.0),
    two("d_short", "diode", "D1", D_HOLES, "1N4148", "short_circuit", diode_check=0, vmax=0.05, vmin=-0.05),
]

for c in cases:
    if c["truth"]["fault"] in OPEN_GROUP:
        c["truth"]["notes"] = (c["truth"]["notes"] + "; " if c["truth"]["notes"] else "") + \
            "indistinguishable from the other open-circuit causes"

here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
out = os.path.join(here, "cases", "simulated.jsonl")
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w") as f:
    for c in cases:
        f.write(json.dumps(c) + "\n")
print("wrote %d cases to %s" % (len(cases), out))
