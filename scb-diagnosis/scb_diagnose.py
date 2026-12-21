import math

__version__ = "1.0"

TOLERANCE = 0.10
CAP_SOFT_TOLERANCE = 0.25
RES_OPEN_OHMS = 2.0e6
RES_NEGATIVE_OPEN = -2000.0
RES_SHORT_OHMS = 25.0
DECADE_MATCH = 0.15
STANDARD_MATCH = 0.05
CAP_OPEN_FRACTION = 0.02
CAP_SHORT_FACTOR = 50.0

DIODE_OPEN_VPP = 3.0
DIODE_SHORT_VPP = 1.0

BJT_BETA_PASS = 10
BJT_REVERSED_MAX = 20
VBE_ON = 0.55
NPN_COL_ON_MAX = 3.5
NPN_COL_OFF_MIN = 4.0
PNP_COL_ON_MIN = 1.1
PNP_COL_OFF_MAX = 1.0

TRANSISTORS = {
    "2N3904": ("NPN", "EBC"), "2N3906": ("PNP", "EBC"),
    "PN2222A": ("NPN", "EBC"), "PN2907A": ("PNP", "EBC"),
    "2N4401": ("NPN", "EBC"), "2N4403": ("PNP", "EBC"),
    "BC547": ("NPN", "CBE"), "BC548": ("NPN", "CBE"), "BC549": ("NPN", "CBE"),
    "BC557": ("PNP", "CBE"), "BC558": ("PNP", "CBE"),
}
_LEG_NAMES = {"E": "emitter", "B": "base", "C": "collector"}

COLOURS = ["black", "brown", "red", "orange", "yellow",
           "green", "blue", "violet", "grey", "white"]
E24 = [1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0,
       3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1, 10.0]

OK = "ok"
MISSING, LOOSE, WRONG_HOLES, DAMAGED = "missing_part", "loose_lead", "wrong_holes", "damaged_part"
OPEN_GROUP = [MISSING, LOOSE, WRONG_HOLES, DAMAGED]

_SCALE = [("meg", 1e6), ("t", 1e12), ("g", 1e9), ("k", 1e3), ("m", 1e-3),
          ("u", 1e-6), ("µ", 1e-6), ("μ", 1e-6), ("n", 1e-9),
          ("p", 1e-12), ("f", 1e-15)]


def parse_value(text):
    if text is None:
        return None
    s = str(text).strip()
    for unit in ("ohms", "ohm", "Ω", "F", "V", "H"):
        if s.endswith(unit) and len(s) > len(unit):
            s = s[: -len(unit)]
            break
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        pass
    low = s.lower()
    for suffix, mult in _SCALE:
        if suffix == "m" and s.endswith("M"):
            mult = 1e6
        if low.endswith(suffix):
            try:
                return float(s[: -len(suffix)]) * mult
            except ValueError:
                return None
        idx = low.find(suffix)
        if 0 < idx < len(low) - len(suffix):
            head, tail = s[:idx], s[idx + len(suffix):]
            if head.isdigit() and tail.isdigit() and len(head) <= 3 and len(tail) <= 2:
                m = 1e6 if (suffix == "m" and s[idx] == "M") else mult
                return float(head + "." + tail) * m
    if "r" in low:
        head, _, tail = low.partition("r")
        if head.isdigit() and tail.isdigit() and len(head) <= 3 and len(tail) <= 2:
            return float(head + "." + tail)
    return None


def board_can_parse(text):
    try:
        v = str(text).strip("V").strip("s")
        for c in ("K", "k", "m", "M", "u", "n"):
            if c in v:
                float(v.strip(c))
                return True
        float(v)
        return True
    except (ValueError, TypeError):
        return False


def _sig(x, digits=3):
    s = "%.*g" % (digits, x)
    if "e" in s:
        s = "%d" % round(x)
    return s


def fmt_ohms(r):
    if r is None:
        return "?"
    for div, unit in ((1e6, "M"), (1e3, "k")):
        if abs(r) >= div:
            return _sig(r / div) + unit
    return _sig(r) + " ohm"


def fmt_farads(c):
    if c is None:
        return "?"
    for div, unit in ((1e-3, "mF"), (1e-6, "uF"), (1e-9, "nF"), (1e-12, "pF")):
        if abs(c) >= div:
            return _sig(c / div) + unit
    return "0pF"


def _two_digits(x):
    exp = int(math.floor(math.log10(x))) - 1
    digits = int(round(x / 10 ** exp))
    if digits >= 100:
        digits //= 10
        exp += 1
    return digits, exp


def colour_bands(ohms):
    if ohms is None or ohms < 1 or ohms >= 1e10:
        return None
    digits, exp = _two_digits(ohms)
    if exp < -2:
        return None
    mult = {-1: "gold", -2: "silver"}.get(exp, COLOURS[exp] if 0 <= exp <= 9 else None)
    if mult is None:
        return None
    return "%s-%s-%s" % (COLOURS[digits // 10], COLOURS[digits % 10], mult)


def capacitor_code(farads):
    if farads is None or farads <= 0 or farads >= 1e-6:
        return None
    pf = farads * 1e12
    if pf < 10:
        return None
    digits, exp = _two_digits(pf)
    if not 0 <= exp <= 9:
        return None
    return "%d%d" % (digits, exp)


def nearest_standard(x):
    if x is None or x <= 0:
        return None, None
    decade = 10 ** math.floor(math.log10(x))
    best = min(E24, key=lambda m: abs(math.log(x / (m * decade))))
    value = best * decade
    return value, abs(x / value - 1)


def _decade_error(measured, expected):
    if measured is None or expected is None or measured <= 0 or expected <= 0:
        return None
    ratio = measured / expected
    k = int(round(math.log10(ratio)))
    if k != 0 and abs(ratio / 10 ** k - 1) <= DECADE_MATCH:
        return k
    return None


def _result(component, fault, confidence="high", headline="", fix="", if_not="",
            evidence="", possible=None, board_message=None, note=""):
    status = "ok" if fault == OK else ("unknown" if fault is None else "fault")
    d = {
        "component": component,
        "status": status,
        "fault": fault,
        "possible": possible if possible is not None else ([fault] if fault and fault != OK else []),
        "confidence": confidence,
        "headline": headline,
        "fix": fix,
        "if_not": if_not,
        "evidence": evidence,
        "note": note,
        "version": __version__,
    }
    if board_message is not None:
        passed = board_passed(board_message)
        d["board_passed"] = passed
        d["board_disagrees"] = (passed and status == "fault") or (not passed and status == "ok")
    return d


def board_passed(board_message):
    m = board_message or ""
    return (" Verified at " in m) or (" Confirmed at " in m)


def _unknown(component, why, board_message=None):
    return _result(component, None, "low", headline="", evidence=why, board_message=board_message)


def diagnose_resistor(name, holes, expected, measured_ohms, board_message=None):
    h1, h2 = (list(holes) + ["?", "?"])[:2]
    exp = parse_value(expected)
    m = measured_ohms
    if exp is None or exp <= 0:
        return _unknown(name, "Cannot read the expected value %r." % (expected,), board_message)
    if m is None:
        return _unknown(name, "No resistance reading.", board_message)

    bands = colour_bands(exp)
    want = fmt_ohms(exp) + (" (%s)" % bands if bands else "")
    unparsed = not board_can_parse(expected)
    parse_note = ("The board could not read the value %r from the circuit file, so it reports a "
                  "fail for this part whatever is fitted." % expected) if unparsed else ""

    if 1 - TOLERANCE < m / exp < 1 + TOLERANCE:
        return _result(name, OK, headline="%s is correct: it measures %s against %s." % (name, fmt_ohms(m), fmt_ohms(exp)),
                       evidence="Within %d%% of the expected value." % (TOLERANCE * 100),
                       board_message=board_message, note=parse_note)

    if m > max(RES_OPEN_OHMS, 20 * exp) or m < RES_NEGATIVE_OPEN:
        return _result(
            name, LOOSE, "low", possible=list(OPEN_GROUP), board_message=board_message,
            headline="No connection through %s between %s and %s." % (name, h1, h2),
            fix="Check, in this order: that %s is in the board, that both legs are pushed all the way in, "
                "and that the legs are in holes %s and %s. Then run verify again." % (name, h1, h2),
            if_not="The resistor may be broken; swap it for a new %s." % want,
            evidence="Measured %s: no current flows between the two holes." % fmt_ohms(m))

    if m < min(RES_SHORT_OHMS, 0.2 * exp):
        return _result(
            name, "short_circuit", "medium", board_message=board_message,
            headline="Holes %s and %s are joined directly, so %s is being bypassed." % (h1, h2, name),
            fix="Look for something else joining those two columns: a leg of another part, a wire, "
                "or bent legs touching. Then run verify again.",
            evidence="Measured %s, far below the expected %s." % (fmt_ohms(m), fmt_ohms(exp)))

    k = _decade_error(m, exp)
    std, std_err = nearest_standard(m)
    have = ""
    if std is not None and std_err <= STANDARD_MATCH:
        sb = colour_bands(std)
        have = " The one in the board looks like a %s%s." % (fmt_ohms(std), " (%s)" % sb if sb else "")

    if k is not None:
        return _result(
            name, "wrong_value", board_message=board_message,
            headline="%s is the wrong value: it measures %s, but the circuit needs %s (%s times %s)."
                     % (name, fmt_ohms(m), fmt_ohms(exp), "ten" if abs(k) == 1 else "%d" % 10 ** abs(k),
                        "less" if k > 0 else "more"),
            fix="The third colour band was probably misread. A %s resistor is %s.%s Swap it and run verify again."
                % (fmt_ohms(exp), bands or "marked " + fmt_ohms(exp), have),
            evidence="Off by a factor of 10^%d." % k, possible=["wrong_value"])

    return _result(
        name, "wrong_value", board_message=board_message,
        headline="%s is the wrong value: it measures %s but the circuit needs %s." % (name, fmt_ohms(m), fmt_ohms(exp)),
        fix="Swap it for a %s resistor.%s Then run verify again." % (want, have),
        if_not="Check the bands on the new one read %s." % (bands or fmt_ohms(exp)),
        evidence="Off by %.0f%%." % (abs(m / exp - 1) * 100))


def diagnose_capacitor(name, holes, expected, measured_farads, board_message=None):
    h1, h2 = (list(holes) + ["?", "?"])[:2]
    exp = parse_value(expected)
    m = measured_farads
    if exp is None or exp <= 0:
        return _unknown(name, "Cannot read the expected value %r." % (expected,), board_message)
    if m is None:
        return _unknown(name, "No capacitance reading.", board_message)

    code = capacitor_code(exp)
    want = fmt_farads(exp) + (" (marked %s)" % code if code else "")
    unparsed = not board_can_parse(expected)
    parse_note = ("The board could not read the value %r from the circuit file, so it reports a "
                  "fail for this part whatever is fitted." % expected) if unparsed else ""

    if m > 0 and 1 - TOLERANCE < m / exp < 1 + TOLERANCE:
        return _result(name, OK, headline="%s is correct: it measures %s against %s." % (name, fmt_farads(m), fmt_farads(exp)),
                       evidence="Within %d%% of the expected value." % (TOLERANCE * 100),
                       board_message=board_message, note=parse_note)

    if m <= exp * CAP_OPEN_FRACTION:
        return _result(
            name, LOOSE, "low", possible=list(OPEN_GROUP), board_message=board_message,
            headline="Almost no capacitance measured on %s between %s and %s." % (name, h1, h2),
            fix="Check, in this order: that %s is in the board, that both legs are pushed all the way in, "
                "and that the legs are in holes %s and %s. Then run verify again." % (name, h1, h2),
            if_not="The capacitor may be damaged; swap it for a new %s." % want,
            evidence="Measured %s against an expected %s." % (fmt_farads(m), fmt_farads(exp)))

    if m >= exp * CAP_SHORT_FACTOR:
        return _result(
            name, "short_circuit", "medium", board_message=board_message,
            headline="%s reads far too high (%s against %s), which is what a short looks like to this test."
                     % (name, fmt_farads(m), fmt_farads(exp)),
            fix="Check nothing else joins holes %s and %s. If they are clear, the capacitor is "
                "probably damaged; swap it for a new %s." % (h1, h2, want),
            evidence="More than %dx the expected value." % CAP_SHORT_FACTOR)

    k = _decade_error(m, exp)
    if k is not None:
        std, _ = nearest_standard(m)
        have_code = capacitor_code(std) if std else None
        hint = ("Check the 3-digit code: %s is marked %s; the one in the board is probably %s (%s)."
                % (fmt_farads(exp), code, have_code, fmt_farads(std))) if (code and have_code) \
            else "Check the value printed on it."
        return _result(
            name, "wrong_value", board_message=board_message,
            headline="%s is the wrong value: it measures %s, but the circuit needs %s (%s times %s)."
                     % (name, fmt_farads(m), fmt_farads(exp), "ten" if abs(k) == 1 else "%d" % 10 ** abs(k),
                        "less" if k > 0 else "more"),
            fix="%s Swap it and run verify again." % hint,
            evidence="Off by a factor of 10^%d." % k)

    off = abs(m / exp - 1)
    if off <= CAP_SOFT_TOLERANCE:
        return _result(
            name, "out_of_tolerance", "medium", board_message=board_message,
            headline="%s measures %s, %.0f%% away from %s. The board only allows %d%%."
                     % (name, fmt_farads(m), off * 100, fmt_farads(exp), TOLERANCE * 100),
            fix="Many capacitors are only rated to +/-20%%. If %s is marked with a 20%% tolerance "
                "(often the letter M), it is fine and you can carry on. If not, swap it for a new %s."
                % (name, want),
            evidence="Off by %.0f%%." % (off * 100))

    return _result(
        name, "wrong_value", board_message=board_message,
        headline="%s is the wrong value: it measures %s but the circuit needs %s." % (name, fmt_farads(m), fmt_farads(exp)),
        fix="Swap it for a %s capacitor. Then run verify again." % want,
        evidence="Off by %.0f%%." % (off * 100))


def diagnose_diode(name, holes, expected, diode_check, vmax=None, vmin=None, board_message=None):
    a, k = (list(holes) + ["?", "?"])[:2]
    if diode_check == -1:
        return _result(name, OK, headline="%s is in the right way round." % name,
                       evidence="Conducts from %s to %s only." % (a, k), board_message=board_message)
    if diode_check == 1:
        return _result(
            name, "reversed_diode", board_message=board_message,
            headline="%s is in backwards." % name,
            fix="Turn it around: the end with the stripe (the cathode) goes in %s, and the other end "
                "(the anode) in %s. Then run verify again." % (k, a),
            evidence="Conducts from %s to %s, the opposite of the circuit." % (k, a),
            note="The board reports this as Verified because it accepts a diode either way round.")

    if vmax is not None and vmin is not None:
        vpp = vmax - vmin
        if vpp <= DIODE_SHORT_VPP:
            return _result(
                name, "short_circuit", "medium", board_message=board_message,
                headline="%s conducts both ways: holes %s and %s are effectively shorted." % (name, a, k),
                fix="Check nothing else joins those two columns. If they are clear, %s is damaged; "
                    "swap it for a new %s." % (name, expected or "diode"),
                evidence="Test signal swing only %.2f V." % vpp)
    return _result(
        name, LOOSE, "low", possible=list(OPEN_GROUP), board_message=board_message,
        headline="No diode response from %s between %s and %s." % (name, a, k),
        fix="Check, in this order: that %s is in the board, that both legs are pushed all the way in, "
            "and that it sits in holes %s and %s. Then run verify again." % (name, a, k),
        if_not="%s may be damaged. LEDs cannot be checked by this test, so an LED always shows here." % name,
        evidence="Diode check returned 0%s." % (
            "; full test swing of %.2f V passed through" % (vmax - vmin) if vmax is not None and vmin is not None else ""))


def _pinout_sentence(part, holes):
    info = TRANSISTORS.get((part or "").upper().strip())
    order = "the emitter goes in %s, the base in %s and the collector in %s" % (
        holes.get("E", "?"), holes.get("B", "?"), holes.get("C", "?"))
    if not info:
        return "Make sure %s. Check the part's datasheet for which leg is which." % order
    legs = ", ".join(_LEG_NAMES[c] for c in info[1])
    return ("Make sure %s. On a %s, with the flat face toward you and the legs pointing down, "
            "the legs are %s from left to right." % (order, part, legs))


def _on_ok(found, r):
    vbe = r["v_base"] - r["v_emit"]
    if found == "NPN":
        cond = vbe > VBE_ON and r["v_col"] < NPN_COL_ON_MAX
    else:
        cond = vbe < -VBE_ON and r["v_col"] > PNP_COL_ON_MIN
    return cond and r["beta"] > BJT_BETA_PASS


def _switches_off(found, r):
    if r.get("v_col_off") is None:
        return None
    if found == "NPN":
        return r["v_col_off"] > NPN_COL_OFF_MIN
    return r["v_col_off"] < PNP_COL_OFF_MAX


def diagnose_bjt(name, holes, expected, be_check, readings=None, board_message=None):
    part = (expected or "").strip()
    info = TRANSISTORS.get(part.upper())
    want_pol = info[0] if info else None
    found = {-1: "NPN", 1: "PNP"}.get(be_check)
    pin = _pinout_sentence(part, holes)
    c, b, e = holes.get("C", "?"), holes.get("B", "?"), holes.get("E", "?")
    newpart = "a new %s" % part if part else "a new transistor"

    if found is None:
        return _result(
            name, LOOSE, "low", possible=list(OPEN_GROUP), board_message=board_message,
            headline="No transistor junction found between the base (%s) and emitter (%s) holes." % (b, e),
            fix="Check, in this order: that %s is in the board, that all three legs are pushed all the "
                "way in, and that each leg is in the right hole. %s Then run verify again." % (name, pin),
            if_not="%s is probably damaged; swap in %s." % (name, newpart),
            evidence="Base-emitter diode check found no junction in either direction.")

    if not readings or any(readings.get(x) is None for x in ("v_base", "v_col", "v_emit", "beta")):
        return _unknown(name, "%s junction found but no on-test readings were recorded." % found, board_message)

    beta = readings["beta"]
    on = _on_ok(found, readings)
    off = _switches_off(found, readings)

    if want_pol and found != want_pol:
        if on:
            return _result(
                name, "wrong_part", board_message=board_message,
                headline="%s is the wrong type: the board found a working %s, but the circuit needs an %s %s."
                         % (name, found, want_pol, part),
                fix="Read the number printed on the flat face and swap it for %s. Then run verify again." % newpart,
                evidence="%s junction with gain %d; %s is %s." % (found, beta, part, want_pol),
                note="The board marks this as Verified because it does not compare the type it finds "
                     "with the one the circuit asks for.")
        return _result(
            name, "legs_wrong_order", "medium", possible=["legs_wrong_order", "wrong_part"],
            board_message=board_message,
            headline="%s's legs are not where the circuit expects: its base-emitter junction reads "
                     "backwards and it does not conduct properly." % name,
            fix="A common cause is the whole part sitting one hole over. %s Then run verify again." % pin,
            if_not="Check the part really is a %s." % (part or "the right type"),
            evidence="%s junction where the circuit needs %s; gain only %d." % (found, want_pol, beta))

    if on:
        if off is False:
            return _result(
                name, "shorted_transistor", "medium", board_message=board_message,
                headline="%s does not switch off: current still flows from collector to emitter with the base off." % name,
                fix="Check the legs are not bent into each other and nothing else in the %s or %s columns joins "
                    "them. If they are clear, %s is damaged; swap in %s." % (c, e, name, newpart),
                evidence="Collector stayed at %.2f V in the off-test." % readings["v_col_off"],
                note="The board marks this as Verified because its switch-off test is not used in the pass/fail decision.")
        return _result(name, OK, headline="%s is working (%s, gain %d)." % (name, found, beta),
                       evidence="On-test passed%s." % ("" if off is None else ", switches off cleanly"),
                       board_message=board_message)

    contact_max = 1 if found == "NPN" else 0
    if beta <= contact_max:
        return _result(
            name, "collector_open", "medium", possible=["collector_open", LOOSE, WRONG_HOLES, "reversed_transistor"],
            board_message=board_message,
            headline="%s's collector is not connected: no current flows through the collector hole (%s)." % (name, c),
            fix="Push %s in firmly and check the collector leg is in %s. %s Then run verify again." % (name, c, pin),
            if_not="%s may be in backwards; try turning it around." % name,
            evidence="Gain %d: only base current flows." % beta)
    if beta < BJT_REVERSED_MAX:
        return _result(
            name, "reversed_transistor", "high", possible=["reversed_transistor", "collector_open"],
            board_message=board_message,
            headline="%s is in backwards: the collector and emitter are swapped." % name,
            fix="Turn it around. %s Then run verify again." % pin,
            if_not="Push the collector leg in firmly; it may not be making contact.",
            evidence="Gain %d with a junction present. A working %s reads above 100, and only a transistor "
                     "running backwards conducts with gain this low." % (beta, part or "transistor"))
    return _result(
        name, "weak_transistor", "medium", board_message=board_message,
        headline="%s conducts, but too weakly to pass (gain %d)." % (name, beta),
        fix="Its gain is low for a %s. Swap in %s and run verify again." % (part or "transistor", newpart),
        if_not="Check every leg of the new part is pushed fully into its hole.",
        evidence="Gain %d; collector only reached %.2f V." % (beta, readings["v_col"]))


def diagnose(record):
    kind = record.get("kind")
    name = record.get("name", "?")
    holes = record.get("holes") or []
    exp = record.get("expected")
    r = record.get("readings") or {}
    msg = record.get("board_message")
    if kind == "resistor":
        return diagnose_resistor(name, holes, exp, r.get("ohms"), msg)
    if kind == "capacitor":
        return diagnose_capacitor(name, holes, exp, r.get("farads"), msg)
    if kind == "diode":
        return diagnose_diode(name, holes, exp, r.get("diode_check"), r.get("vmax"), r.get("vmin"), msg)
    if kind == "bjt":
        bjt = r.get("bjt")
        return diagnose_bjt(name, holes if isinstance(holes, dict) else {}, exp, r.get("be_check"), bjt, msg)
    return _unknown(name, "No diagnosis rules for component kind %r." % (kind,), msg)


def format_for_board(d, width=74):
    import textwrap
    if d.get("status") == "unknown":
        return ""
    disagrees = d.get("board_disagrees")
    if d.get("status") == "ok" and not disagrees:
        return ""

    def wrap(prefix, text):
        if not width:
            return prefix + text
        return "\n".join(textwrap.wrap(text, width=width, initial_indent=prefix,
                                       subsequent_indent=" " * len(prefix)))

    lines = []
    if d.get("status") == "fault" and d.get("board_passed"):
        lines.append(wrap("   !! ", "Marked Verified, but this is not right."))
    lines.append(wrap("   >> ", d.get("headline", "")))
    if d.get("fix"):
        lines.append(wrap("   >> Fix: ", d["fix"]))
    if d.get("if_not"):
        lines.append(wrap("   >> Still failing? ", d["if_not"]))
    if d.get("note"):
        lines.append(wrap("   >> Note: ", d["note"]))
    return "\n" + "\n".join(lines)


def explain(d):
    out = ["%s: %s" % (d["component"], d.get("headline") or d.get("evidence") or d["status"])]
    for key, label in (("fix", "Fix"), ("if_not", "Still failing?"), ("note", "Note"), ("evidence", "Why")):
        if d.get(key):
            out.append("  %s: %s" % (label, d[key]))
    return "\n".join(out)


if __name__ == "__main__":
    demo = [
        {"kind": "bjt", "name": "Q1", "holes": {"C": "TL10", "B": "TL11", "E": "TL12"}, "expected": "2N3904",
         "board_message": "Q1 Found Open, Expected 2N3904",
         "readings": {"be_check": -1, "bjt": {"v_base": 0.68, "v_col": 4.95, "v_emit": 0.025, "beta": 3, "v_col_off": 5.0}}},
        {"kind": "resistor", "name": "R1", "holes": ["BL3", "BL8"], "expected": "10k",
         "board_message": "R1 = 1.00 k Expected 10k", "readings": {"ohms": 1004.0}},
        {"kind": "diode", "name": "D1", "holes": ["TR4", "TR6"], "expected": "1N4148",
         "board_message": "D1 Verified at TR4 TR6", "readings": {"diode_check": 1, "vmax": 2.0, "vmin": -0.62}},
    ]
    for rec in demo:
        print(rec["board_message"] + format_for_board(diagnose(rec)))
        print()
