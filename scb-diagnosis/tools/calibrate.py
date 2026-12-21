"""
Check the diagnosis thresholds against real, labelled board readings.

    python tools/calibrate.py                    uses cases/real.jsonl
    python tools/calibrate.py some_cases.jsonl

For every threshold in scb_diagnose.py it shows the readings that fall on each
side of it, grouped by true cause, and flags any threshold that real parts land
on the wrong side of. Change flagged values in the TUNABLES section of
scb_diagnose.py, then rerun the unit tests and this script.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import scb_diagnose as sd  # noqa: E402
import run_cases  # noqa: E402

problems = []


def rng(values):
    if not values:
        return "no data"
    return "%s to %s  (%d)" % (_f(min(values)), _f(max(values)), len(values))


def _f(x):
    return "%.3g" % x


def check(label, threshold, values, must, advice):
    """must: 'above' or 'below' the threshold."""
    if not values:
        print("  %-44s threshold %-8s  no data" % (label, _f(threshold)))
        return
    bad = [v for v in values if (v <= threshold if must == "above" else v >= threshold)]
    verdict = "ok" if not bad else "CHECK"
    print("  %-44s threshold %-8s  %s  %s" % (label, _f(threshold), rng(values), verdict))
    if bad:
        problems.append("%s: %d reading(s) on the wrong side (%s). %s" % (label, len(bad), ", ".join(_f(b) for b in bad[:5]), advice))


def main(argv):
    path = argv[0] if argv else os.path.join(ROOT, "cases", "real.jsonl")
    if not os.path.exists(path):
        print("No labelled cases at %s. Run tools/label_log.py first." % path)
        return 1
    cases = run_cases.load(path)
    print("%d labelled cases from %s\n" % (len(cases), path))

    def bjt(truth, pol, field):
        out = []
        for c in cases:
            r = c.get("readings") or {}
            b = r.get("bjt") or {}
            found = {-1: "NPN", 1: "PNP"}.get(r.get("be_check"))
            if c.get("kind") == "bjt" and c["truth"]["fault"] == truth and found == pol and b.get(field) is not None:
                out.append(b[field])
        return out

    for pol in ("NPN", "PNP"):
        contact = 1 if pol == "NPN" else 0
        print("%s transistors" % pol)
        check("good parts: gain", sd.BJT_REVERSED_MAX, bjt("ok", pol, "beta"), "above",
              "Lower BJT_REVERSED_MAX below the lowest good gain.")
        check("backwards: gain (upper limit)", sd.BJT_REVERSED_MAX, bjt("reversed_transistor", pol, "beta"), "below",
              "Raise BJT_REVERSED_MAX above the highest backwards gain.")
        check("backwards: gain (lower limit)", contact, bjt("reversed_transistor", pol, "beta"), "above",
              "Backwards parts are reading like an open collector; the two cannot be separated by gain.")
        check("collector not connected: gain", contact + 1, bjt("collector_open", pol, "beta"), "below",
              "Open-collector gain is higher than expected; check the contact threshold in diagnose_bjt.")
        if pol == "NPN":
            check("good parts: collector when off", sd.NPN_COL_OFF_MIN, bjt("ok", pol, "v_col_off"), "above",
                  "Lower NPN_COL_OFF_MIN below the lowest good reading.")
            check("shorted: collector when off", sd.NPN_COL_OFF_MIN, bjt("shorted_transistor", pol, "v_col_off"), "below",
                  "Raise NPN_COL_OFF_MIN above the highest shorted reading.")
        else:
            check("good parts: collector when off", sd.PNP_COL_OFF_MAX, bjt("ok", pol, "v_col_off"), "below",
                  "Raise PNP_COL_OFF_MAX above the highest good reading.")
            check("shorted: collector when off", sd.PNP_COL_OFF_MAX, bjt("shorted_transistor", pol, "v_col_off"), "above",
                  "Lower PNP_COL_OFF_MAX below the lowest shorted reading.")
        print()

    def passive(kind, truth, fn):
        out = []
        for c in cases:
            if c.get("kind") == kind and c["truth"]["fault"] == truth:
                exp = sd.parse_value(c.get("expected"))
                v = (c.get("readings") or {}).get("ohms" if kind == "resistor" else "farads")
                if exp and v is not None:
                    out.append(fn(v, exp))
        return out

    print("Resistors")
    ratio = lambda v, e: v / e  # noqa: E731
    check("good parts: measured / expected (low side)", 1 - sd.TOLERANCE, passive("resistor", "ok", ratio), "above",
          "Good resistors read low; the board's own 10% window would also fail them. Check the switch-resistance correction.")
    check("good parts: measured / expected (high side)", 1 + sd.TOLERANCE, passive("resistor", "ok", ratio), "below",
          "Good resistors read high; check the switch-resistance correction.")
    open_r = [v for t in ("loose_lead", "missing_part", "wrong_holes") for v in passive("resistor", t, lambda v, e: v)]
    check("open: reading (positive ones)", sd.RES_OPEN_OHMS, [v for v in open_r if v >= 0], "above",
          "Some open resistors read below RES_OPEN_OHMS; lower it.")
    check("short: reading", sd.RES_SHORT_OHMS, passive("resistor", "short_circuit", lambda v, e: v), "below",
          "Shorts read higher than RES_SHORT_OHMS; raise it.")
    print("\nCapacitors")
    check("good parts: measured / expected (low side)", 1 - sd.TOLERANCE, passive("capacitor", "ok", ratio), "above",
          "Good capacitors read low; consider the stray-capacitance correction in VerifyCap2.")
    open_c = [v for t in ("loose_lead", "missing_part", "wrong_holes") for v in passive("capacitor", t, ratio)]
    check("open: measured / expected", sd.CAP_OPEN_FRACTION, open_c, "below",
          "Open capacitors read higher than CAP_OPEN_FRACTION of expected; raise it.")

    print("\nDiodes")
    vpp = lambda t: [(c["readings"]["vmax"] - c["readings"]["vmin"]) for c in cases  # noqa: E731
                     if c.get("kind") == "diode" and c["truth"]["fault"] == t
                     and (c.get("readings") or {}).get("vmax") is not None]
    check("short: test-signal swing (V)", sd.DIODE_SHORT_VPP, vpp("short_circuit"), "below",
          "Shorted diodes swing more than DIODE_SHORT_VPP; raise it.")
    check("open: test-signal swing (V)", sd.DIODE_SHORT_VPP, vpp("missing_part") + vpp("loose_lead"), "above",
          "Open diodes swing less than DIODE_SHORT_VPP and would be called shorted; lower it.")

    print("\n" + ("No thresholds need changing." if not problems else "THRESHOLDS TO REVIEW"))
    for p in problems:
        print("  - " + p)
    print("\n" + "=" * 70)
    run_cases.main([path])
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
