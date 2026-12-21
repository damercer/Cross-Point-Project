"""
Integration test: run the board's own verify code, patched, with the hardware mocked.

    python integration/test_integration.py "path\\to\\Python UI\\Cross_point_SCB_M.py"

This does not touch the file you point it at. It patches a copy in memory, then
takes the real VerifyDiode2, VerifyBJT, ScanDev2 and ScanTrans3 functions out of
it and runs them with fake scope readings in place of the hardware. The scope
readings come from sim/board_physics.py.

What it proves: the patch wires up correctly, the board's own verify lines are
unchanged, the explanation appears under the right line, nothing crashes if
scb_diagnose.py is missing, and every result is logged with its raw readings.
What it cannot prove: that real hardware produces these readings. That needs
the board (see HARDWARE_TEST.md).
"""
import ast
import builtins
import json
import math
import os
import sys
import tempfile
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "sim"))

import apply_patch  # noqa: E402
import board_physics as bp  # noqa: E402
import numpy  # noqa: E402

FUNCS = ["VerifyDiode2", "VerifyBJT", "ScanDev2", "ScanTrans3"]


class Anything:
    """Stands in for any hardware object or GUI widget: every call and attribute is a no-op."""
    def __call__(self, *a, **k):
        return Anything()

    def __getattr__(self, name):
        return Anything()


class FakeText:
    """Stands in for the BOM text window."""
    def __init__(self):
        self.text = ""

    def insert(self, where, s):
        self.text += s

    def delete(self, *a):
        self.text = ""


def _board_unitconvert(value):
    """Mirror of UnitConvert from Alice-universal-alpha.pyw, used if that file is not beside the target."""
    value = str.strip(value, "V")
    value = str.strip(value, "s")
    for c, p in (("K", 3), ("k", 3), ("m", -3), ("M", 6), ("u", -6), ("n", -9)):
        if c in value:
            return float(str.strip(value, c)) * math.pow(10, p)
    return float(value)


def load_board(path):
    raw = open(path, "rb").read().decode("utf-8").replace("\r\n", "\n")
    patched = apply_patch.patch_text(raw)
    tree = ast.parse(patched)
    nodes = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in FUNCS}
    missing = set(FUNCS) - set(nodes)
    if missing:
        raise SystemExit("Functions not found in %s: %s" % (path, ", ".join(sorted(missing))))
    block = patched[patched.index("# SCB-DIAGNOSIS: start"):patched.index("# SCB-DIAGNOSIS: end")]
    code = block + "\n\n" + "\n\n".join(ast.get_source_segment(patched, nodes[f]) for f in FUNCS)

    unit_convert = _board_unitconvert
    alice = os.path.join(os.path.dirname(path), "Alice-universal-alpha.pyw")
    if os.path.exists(alice):
        asrc = open(alice, "rb").read().decode("utf-8", "replace").replace("\r\n", "\n")
        for n in ast.parse(asrc).body:
            if isinstance(n, ast.FunctionDef) and n.name == "UnitConvert":
                ns = {"math": math, "str": str, "float": float}
                exec(ast.get_source_segment(asrc, n), ns)
                unit_convert = ns["UnitConvert"]
    names = set()
    for f in FUNCS:
        for n in ast.walk(nodes[f]):
            if isinstance(n, ast.Name):
                names.add(n.id)
            elif isinstance(n, ast.Global):
                names.update(n.names)
    return code, unit_convert, names


class Board:
    """One fake board: a namespace holding the patched functions plus mocks."""

    def __init__(self, code, unit_convert, names, log_path, diagnosis=True):
        ns = {n: Anything() for n in names if not hasattr(builtins, n)}
        self.queue = []

        def get_data():
            a, b, c = self.queue.pop(0)
            ns["VBuffA"], ns["VBuffB"], ns["VBuffC"] = numpy.array(a, float), numpy.array(b, float), numpy.array(c, float)

        self.text = FakeText()
        self.r_values, self.c_values = [], []
        fast_time = types.SimpleNamespace(sleep=lambda s: None, strftime=time.strftime)
        ns.update({
            "__builtins__": builtins, "numpy": numpy, "math": math, "time": fast_time,
            "UnitConvert": unit_convert, "Get_Data": get_data, "BOMtext": self.text, "END": "end",
            "ComponentList": [], "FWRevOne": "Red3", "BBwidth": 500.0, "BBGridSize": 50, "BL1XY": [1, 20],
            "VOpenCircuit": 2.4, "FindBBPin": lambda pin, step: (0, 0, 0),
            "FindPowerRail": lambda *a: (0, 0, 0, 0), "DrawCompOval": lambda *a: None,
            "VerifyRes2": lambda p1, p2, test_r="33k": self.r_values.pop(0),
            "VerifyCap2": lambda p1, p2, test_r="24k", test_f=500: self.c_values.pop(0),
        })
        exec(compile(code, "<patched board code>", "exec"), ns)
        ns["SCB_LOG_FILE"] = log_path
        if not diagnosis:
            ns["scb_diagnose"] = None
        self.ns = ns

    # --- scripted readings --------------------------------------------------
    def diode_scope(self, vmax, vmin):
        self.queue.append(([0.0], [vmax, vmin], [0.0]))

    def bjt_scope(self, on, off, drive):
        self.queue.append(([on["v_base"]], [on["v_col"]], [on["v_emit"]]))
        self.queue.append(([drive], [off["v_col_off"]], [0.0]))

    def verify_transistor(self, part="2N3904"):
        self.text.delete()
        self.ns["ScanTrans3"]([["Q1", "TL10", "TL11", "TL12", "0", part]])
        assert not self.queue, "unused scope readings: %r" % self.queue
        return self.text.text

    def verify_two(self, entry):
        self.text.delete()
        self.ns["ScanDev2"]([entry])
        assert not self.queue, "unused scope readings"
        return self.text.text


NPN_DIODE = (0.62, -2.0)     # base is the anode: VerifyDiode2 returns -1
PNP_DIODE = (2.0, -0.62)     # base is the cathode: returns +1
NO_DIODE = (2.0, -2.0)       # nothing conducts: returns 0


def run(board_file):
    code, unit_convert, names = load_board(board_file)
    tmp = tempfile.mkdtemp()
    log = os.path.join(tmp, "log.jsonl")
    b = Board(code, unit_convert, names, log)
    results = []

    def check(label, out, board_line, *expect, absent=()):
        lines = out.rstrip("\n").split("\n")
        flat = " ".join(out.split())              # ignore where the explanation wraps
        ok = lines[0] == board_line and all(e in flat for e in expect) and not any(a in flat for a in absent)
        results.append((label, ok, out))

    # 1. healthy 2N3904: board passes it, nothing added
    b.diode_scope(*NPN_DIODE); b.bjt_scope(bp.npn_on(200), bp.npn_off(), 3.0)
    check("healthy NPN, silent", b.verify_transistor(), "Q1 NPN Verified at TL10 TL11 TL12", absent=(">>", "!!"))

    # 2. inserted backwards
    b.diode_scope(*NPN_DIODE); b.bjt_scope(bp.npn_on(3.0), bp.npn_off(), 3.0)
    check("reversed NPN", b.verify_transistor(), "Q1 Found Open, Expected 2N3904",
          ">> Q1 is in backwards", "emitter goes in TL12")

    # 3. no junction right after a good part: stale readings must not leak through
    b.diode_scope(*NO_DIODE)
    check("no junction, no stale readings", b.verify_transistor(), "Q1 No Transistor Found at TL10 TL11 TL12",
          "No transistor junction found")

    # 4. 2N3906 fitted where a 2N3904 belongs: board says Verified
    b.diode_scope(*PNP_DIODE); b.bjt_scope(bp.pnp_on(150), bp.pnp_off(), 1.0)
    check("PNP in NPN slot", b.verify_transistor(), "Q1 PNP Verified at TL10 TL11 TL12",
          "!! Marked Verified", "wrong type")

    # 5. collector shorted to emitter: board says Verified
    b.diode_scope(*NPN_DIODE); b.bjt_scope(bp.npn_on_shorted(), bp.npn_off(shorted=True), 3.0)
    check("shorted NPN", b.verify_transistor(), "Q1 NPN Verified at TL10 TL11 TL12",
          "!! Marked Verified", "does not switch off")

    # 6. whole part one hole over
    b.diode_scope(*PNP_DIODE); b.bjt_scope(bp.npn_shifted_one_hole(), bp.pnp_off(), 1.0)
    check("shifted one hole", b.verify_transistor(), "Q1 Found Open, Expected 2N3904", "one hole over")

    # 7. resistor: 1k fitted for 10k
    b.r_values.append(1004.0)
    check("1k for 10k", b.verify_two(["R1", "BL3", "BL8", "10k"]), "R1 = 1.00 k Expected 10k",
          "third colour band", "brown-black-orange")

    # 8. resistor correct: silent
    b.r_values.append(9930.0)
    check("resistor OK, silent", b.verify_two(["R1", "BL3", "BL8", "10k"]), "R1 Verified at BL3 BL8", absent=(">>",))

    # 9. diode backwards: board says Verified
    b.diode_scope(*PNP_DIODE)
    check("reversed diode", b.verify_two(["D1", "TR4", "TR6", "1N4148"]), "D1 Verified at TR4 TR6",
          "!! Marked Verified", "stripe", "goes in TR6")

    # 10. diode correct: silent
    b.diode_scope(*NPN_DIODE)
    check("diode OK, silent", b.verify_two(["D1", "TR4", "TR6", "1N4148"]), "D1 Verified at TR4 TR6", absent=(">>",))

    # 11. 100pF capacitor, correct, but the board cannot read '100p'
    b.c_values.append(1.02e-10)
    check("100p false fail explained", b.verify_two(["C2", "TR2", "TR5", "100p"]),
          "C2 = 102.0 pF Expected 100p", "C2 is correct", "could not read")

    # 12. scb_diagnose.py missing: verify still works, no explanation, still logged
    b2 = Board(code, unit_convert, names, log, diagnosis=False)
    b2.diode_scope(*NPN_DIODE); b2.bjt_scope(bp.npn_on(3.0), bp.npn_off(), 3.0)
    check("works without scb_diagnose.py", b2.verify_transistor(), "Q1 Found Open, Expected 2N3904", absent=(">>",))

    # 13. the log holds one line per component with its raw readings
    entries = [json.loads(l) for l in open(log)]
    rev = entries[1]
    log_ok = (len(entries) == 12 and rev["readings"]["be_check"] == -1
              and rev["readings"]["bjt"]["beta"] == bp.npn_on(3.0)["beta"]
              and "v_col_off" in rev["readings"]["bjt"]
              and entries[2]["readings"]["bjt"] is None
              and rev["diagnosis"]["fault"] == "reversed_transistor"
              and "diagnosis" not in entries[-1])
    results.append(("log file has every result and its readings", log_ok, "%d entries" % len(entries)))

    width = max(len(r[0]) for r in results)
    for label, ok, out in results:
        print("%s  %s" % ("PASS" if ok else "FAIL", label.ljust(width)))
        if not ok or "--show" in sys.argv:
            print("      " + out.rstrip().replace("\n", "\n      "))
    failed = sum(1 for r in results if not r[1])
    print("\n%d/%d passed" % (len(results) - failed, len(results)))
    return 1 if failed else 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        print(__doc__)
        sys.exit(2)
    sys.exit(run(args[0]))
