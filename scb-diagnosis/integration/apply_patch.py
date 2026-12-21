"""
Add the plain-language diagnosis to the board software.

    python apply_patch.py "path\\to\\Python UI\\Cross_point_SCB_M.py"
    python apply_patch.py "path\\to\\Python UI\\Cross_point_SCB_M.py" --undo
    python apply_patch.py "path\\to\\Python UI\\Cross_point_SCB_M.py" --diff   (show changes, write nothing)

What it changes (nothing else in the file is touched):
  * a block near the top that loads scb_diagnose.py and logs every verify result
  * VerifyDiode2 and VerifyBJT keep the voltages they measure instead of discarding them
  * ScanDev2 and ScanTrans3 print the explanation under each verify line

It also copies scb_diagnose.py into the same folder, and saves the original as
Cross_point_SCB_M.py.before-diagnosis. Every added line is marked SCB-DIAGNOSIS.
The board's own pass/fail decisions are left exactly as they were.
"""
import difflib
import os
import shutil
import sys

MARK = "# SCB-DIAGNOSIS"
BACKUP_SUFFIX = ".before-diagnosis"

TOP_ANCHOR = "from tkinter import scrolledtext"

TOP_BLOCK = '''# SCB-DIAGNOSIS: start (added by scb-diagnosis/integration/apply_patch.py)
# Explains verify results in plain words. Rule-based thresholds and fixed
# sentences; no AI. Remove everything between the start and end markers to undo.
try:
    import scb_diagnose
except Exception as _scb_err:
    scb_diagnose = None
    print("SCB diagnosis not loaded:", _scb_err)
LastReadings = {"bjt": None, "diode": None}
SCB_LOG_FILE = "scb_readings_log.jsonl"  # every verify result is appended here; set to "" to stop logging
def _scb_record(kind, name, holes, expected, board_message, readings):
    import json as _json, time as _time
    rec = {"time": _time.strftime("%Y-%m-%d %H:%M:%S"), "kind": kind, "name": name, "holes": holes,
           "expected": expected, "board_message": str(board_message).strip(), "readings": readings}
    text = ""
    if scb_diagnose is not None:
        try:
            d = scb_diagnose.diagnose(rec)
            rec["diagnosis"] = {k: d.get(k) for k in ("fault", "possible", "confidence", "headline")}
            text = scb_diagnose.format_for_board(d, width=0)  # ALICE's text box wraps lines itself
        except Exception as e:
            print("SCB diagnosis error:", e)
    if SCB_LOG_FILE:
        try:
            with open(SCB_LOG_FILE, "a") as f:
                f.write(_json.dumps(rec) + "\\n")
        except Exception as e:
            print("SCB log error:", e)
    return text
def SCB_Explain_2T(Name, xpin1, xpin2, ValString, Meas, DMeas, R_Line):
    try:
        if "R" in Name:
            return _scb_record("resistor", Name, [xpin1, xpin2], ValString, R_Line, {"ohms": float(Meas)})
        if "C" in Name:
            return _scb_record("capacitor", Name, [xpin1, xpin2], ValString, R_Line, {"farads": float(Meas)})
        if "D" in Name:
            dio = LastReadings.get("diode") or {}
            return _scb_record("diode", Name, [xpin1, xpin2], ValString, R_Line,
                               {"diode_check": DMeas, "vmax": dio.get("vmax"), "vmin": dio.get("vmin")})
    except Exception as e:
        print("SCB diagnosis error:", e)
    return ""
def SCB_Explain_BJT(Tname, xpin1, xpin2, xpin3, TVString, Polr, R_Line):
    try:
        return _scb_record("bjt", Tname, {"C": xpin1, "B": xpin2, "E": xpin3}, TVString, R_Line,
                           {"be_check": Polr, "bjt": LastReadings.get("bjt")})
    except Exception as e:
        print("SCB diagnosis error:", e)
        return ""
# SCB-DIAGNOSIS: end'''

# (function, anchor line inside that function, lines to insert BEFORE the anchor)
EDITS = [
    ("VerifyDiode2", "    return(DiodeAK)",
     ['    LastReadings["diode"] = {"vmax": float(VMaxB), "vmin": float(VMinB), "check": DiodeAK}  ' + MARK]),
    ("VerifyBJT", "    # Connect Open to Base",
     ['    LastReadings["bjt"] = {"v_base": float(VBase), "v_col": float(VCol), "v_emit": float(VEmit), "beta": int(Beta)}  ' + MARK]),
    ("VerifyBJT", "    return(BJTOn, BJTOff)",
     ['    LastReadings["bjt"]["v_col_off"] = float(VCol)  ' + MARK]),
    ("ScanDev2", "                DMeas = VerifyDiode2(xpin1,xpin2)",
     ['                LastReadings["diode"] = None  ' + MARK]),
    ("ScanDev2", "        else: # Use Red 2 limited device checks",
     ['            R_Line = R_Line + SCB_Explain_2T(Name, xpin1, xpin2, ValString, Meas, DMeas, R_Line)  ' + MARK]),
    ("ScanTrans3", "                QBeta, QOff = VerifyBJT(xpin1, xpin2, xpin3, BJT)",
     ['                LastReadings["bjt"] = None  ' + MARK]),
    ("ScanTrans3", "        else: # Use Red 2 limited device checks",
     ['            if "Q" in Tname:  ' + MARK,
      '                R_Line = R_Line + SCB_Explain_BJT(Tname, xpin1, xpin2, xpin3, TVString, Polr, R_Line)']),
]


class PatchError(Exception):
    pass


def _function_range(lines, name):
    starts = [i for i, l in enumerate(lines) if l.startswith("def %s(" % name)]
    if len(starts) != 1:
        raise PatchError("expected one 'def %s(' but found %d; this version of the file is not supported"
                         % (name, len(starts)))
    start = starts[0]
    end = len(lines)
    for j in range(start + 1, len(lines)):
        if lines[j].startswith("def "):
            end = j
            break
    return start, end


def patch_text(src):
    """Return the patched source. src must use \\n line endings."""
    if MARK in src:
        raise PatchError("already patched (found %r)" % MARK)
    lines = src.split("\n")

    tops = [i for i, l in enumerate(lines) if l.strip() == TOP_ANCHOR]
    if len(tops) != 1:
        raise PatchError("expected one line %r near the top, found %d" % (TOP_ANCHOR, len(tops)))

    # Collect insertions as (line index, new lines), then apply bottom-up so indices stay valid.
    inserts = [(tops[0] + 1, TOP_BLOCK.split("\n"))]
    for func, anchor, new_lines in EDITS:
        start, end = _function_range(lines, func)
        hits = [i for i in range(start, end) if lines[i] == anchor]
        if len(hits) != 1:
            raise PatchError("in %s(): expected one line %r, found %d" % (func, anchor.strip(), len(hits)))
        inserts.append((hits[0], new_lines))
    for idx, new_lines in sorted(inserts, key=lambda t: t[0], reverse=True):
        lines[idx:idx] = new_lines
    return "\n".join(lines)


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 2
    target = os.path.abspath(args[0])
    backup = target + BACKUP_SUFFIX
    here = os.path.dirname(os.path.abspath(__file__))
    diag_src = os.path.join(os.path.dirname(here), "scb_diagnose.py")

    if "--undo" in argv:
        if not os.path.exists(backup):
            print("No backup found at %s; nothing to undo." % backup)
            return 1
        shutil.copyfile(backup, target)
        print("Restored the original from %s" % backup)
        return 0

    raw = open(target, "rb").read()
    crlf = b"\r\n" in raw
    src = raw.decode("utf-8").replace("\r\n", "\n")
    try:
        new = patch_text(src)
    except PatchError as e:
        print("Not patched: %s" % e)
        return 1
    compile(new, target, "exec")          # refuse to write a file that does not parse

    if "--diff" in argv:
        sys.stdout.writelines(difflib.unified_diff(
            src.splitlines(True), new.splitlines(True), "Cross_point_SCB_M.py (original)",
            "Cross_point_SCB_M.py (with diagnosis)", n=2))
        return 0

    if not os.path.exists(backup):
        shutil.copyfile(target, backup)
        print("Saved the original as %s" % os.path.basename(backup))
    out = new.replace("\n", "\r\n") if crlf else new
    with open(target, "wb") as f:
        f.write(out.encode("utf-8"))
    dest = os.path.join(os.path.dirname(target), "scb_diagnose.py")
    if os.path.abspath(dest) != os.path.abspath(diag_src):
        shutil.copyfile(diag_src, dest)
    print("Patched %s" % target)
    print("Copied scb_diagnose.py next to it.")
    print("Run ALICE as usual. Explanations appear under each verify line, and every")
    print("result is logged to scb_readings_log.jsonl in the folder you run it from.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
