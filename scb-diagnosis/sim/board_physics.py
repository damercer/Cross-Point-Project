"""
Simulated readings for the SCB verify tests, for testing without hardware.

Each function reproduces the test circuit of one board function in
Cross_point_SCB_M.py and returns the numbers that function would compute.
The board_* functions build the exact verify line the board would print, by
mirroring the decision code in ScanDev2 and ScanTrans3.

ASSUMPTIONS (the parts to recheck against a real board):
  * Collector test resistor is 270 ohm. VerifyBJT's PNP branch computes
    IC = VCol / 270, so this is taken from the code, not the schematic.
  * Emitter source resistance is 108 ohm (left-side holes), from VerifyBJT.
  * Base drive is 3.0 V (NPN) or 1.0 V (PNP) through 33.1k, from VerifyBJT.
  * Silicon junctions drop 0.65 V; transistors are ideal apart from gain.
These are good enough to exercise every branch of the diagnosis. They are not
a substitute for real readings, which is what tools/calibrate.py is for.
"""

R_BASE = 33100.0
R_EMIT = 108.0
R_COL = 270.0
V_RAIL = 5.0
VBE = 0.65
V_SAT = 0.2


def _npn_forward(beta, v_drive=3.0):
    """NPN on-test with forward gain `beta` (beta=0 models an open collector)."""
    ib = (v_drive - VBE) / (R_BASE + (beta + 1) * R_EMIT)
    ic = beta * ib
    ve = (ib + ic) * R_EMIT
    vc = V_RAIL - ic * R_COL
    if vc < ve + V_SAT:                       # saturated: collector current is resistor-limited
        for _ in range(50):
            vc = ve + V_SAT
            ic = (V_RAIL - vc) / R_COL
            ib = (v_drive - VBE - ve) / R_BASE
            ve = (ib + ic) * R_EMIT
    vb = ve + VBE
    return vb, vc, ve


def npn_on(beta):
    vb, vc, ve = _npn_forward(beta)
    beta_raw = int((ve / R_EMIT) / ((3.0 - vb) / R_BASE))   # VerifyBJT's own formula
    return {"v_base": vb, "v_col": vc, "v_emit": ve, "beta": beta_raw}


def npn_on_shorted():
    """Collector shorted to emitter: the collector resistor feeds the emitter node."""
    ve = (R_EMIT * (3.0 - VBE) / R_BASE + V_RAIL * R_EMIT / R_COL) / (1 + R_EMIT / R_COL + R_EMIT / R_BASE)
    vb = ve + VBE
    return {"v_base": vb, "v_col": ve, "v_emit": ve,
            "beta": int((ve / R_EMIT) / ((3.0 - vb) / R_BASE))}


def npn_off(shorted=False):
    return {"v_col_off": V_RAIL * R_EMIT / (R_COL + R_EMIT) if shorted else V_RAIL}


def pnp_on(beta):
    """PNP on-test: emitter from 4.0 V through 108 ohm, base to 1.0 V through 33.1k, collector to ground."""
    ib = (4.0 - VBE - 1.0) / (R_BASE + (beta + 1) * R_EMIT)
    ic = beta * ib
    ve = 4.0 - (ib + ic) * R_EMIT
    vc = ic * R_COL
    if vc > ve - V_SAT:
        vc = ve - V_SAT
    vb = ve - VBE
    beta_raw = int((vc / R_COL) / ((vb - 1.0) / R_BASE))   # VerifyBJT's own formula
    return {"v_base": vb, "v_col": vc, "v_emit": ve, "beta": beta_raw}


def pnp_off(shorted=False):
    return {"v_col_off": 4.0 * R_COL / (R_COL + R_EMIT) if shorted else 0.0}


def npn_shifted_one_hole():
    """NPN sitting one hole over: base hole holds the real emitter, emitter hole the real base,
    collector hole empty. The B-E check reads it as PNP, so VerifyBJT applies PNP bias."""
    i = (4.0 - 1.0 - VBE) / (R_BASE + R_EMIT)
    ve_hole = 4.0 - i * R_EMIT
    vb_hole = 1.0 + i * R_BASE
    return {"v_base": vb_hole, "v_col": 0.0, "v_emit": ve_hole, "beta": 0}


# ---------------------------------------------------------- board messages --
def _board_value(text):
    """Mirror of the board's UnitConvert; 0.0 when it raises, as ScanDev2 does."""
    import math
    try:
        v = str(text).strip("V").strip("s")
        for c, p in (("K", 3), ("k", 3), ("m", -3), ("M", 6), ("u", -6), ("n", -9)):
            if c in v:
                return float(v.strip(c)) * math.pow(10, p)
        return float(v)
    except (ValueError, TypeError):
        return 0.0


def board_two_terminal(name, holes, expected, meas=0.0, diode_check=0):
    """The line ScanDev2 prints for a resistor, capacitor or diode (Red3 hardware)."""
    h1, h2 = holes
    value = _board_value(expected)
    ftxt = ""
    if meas < 1 and "C" in name:
        vt = meas * 1e6
        if vt < 0.001:
            ftxt = "{0:.1f} ".format(vt * 1e6) + "pF"
        else:
            ftxt = "{0:.3f} ".format(vt * 1e3) + "nF"
    if "R" in name:
        ftxt = "{0:.2f} ".format(meas / 1e3) + "k" if meas > 1000 else "{0:.3f} ".format(meas)
    if (meas > 0.9 * value) and (meas < 1.1 * value):
        return "%s Verified at %s %s" % (name, h1, h2)
    if diode_check in (1, -1) and "D" in name:
        return "%s Verified at %s %s" % (name, h1, h2)
    if diode_check == 0 and "D" in name:
        return "%s Found Open, Expected %s" % (name, expected)
    return "%s = %s Expected %s" % (name, ftxt, expected)


def board_bjt(name, holes, part, be_check, r):
    """The line ScanTrans3 prints for a BJT (Red3 hardware)."""
    c, b, e = holes["C"], holes["B"], holes["E"]
    found = {-1: "NPN", 1: "PNP"}.get(be_check)
    if found is None:
        return "%s No Transistor Found at %s %s %s" % (name, c, b, e)
    vbe = r["v_base"] - r["v_emit"]
    cond = (vbe > 0.55 and r["v_col"] < 3.5) if found == "NPN" else (vbe < -0.55 and r["v_col"] > 1.1)
    q_beta = r["beta"] if cond else 0
    if q_beta > 10:
        return "%s %s Verified at %s %s %s" % (name, found, c, b, e)
    return "%s Found Open, Expected %s" % (name, part)
