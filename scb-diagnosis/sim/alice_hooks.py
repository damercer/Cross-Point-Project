# Simulated SCB board for ALICE. Started by alice_sim.py; do not run this file directly.
#
# This code runs inside ALICE, straight after Cross_point_SCB_M.py is loaded.
# It replaces one function, Get_Data(), which normally reads the scope samples
# from the board over USB. Everything else (VerifyRes2, VerifyCap2,
# VerifyDiode2, VerifyBJT, ScanDev2, ScanTrans3 and all the screens) is ALICE's
# own unchanged code.
#
# Get_Data() looks at which ALICE function asked for samples and for which part
# (for example VerifyBJT's on-test for Q1), then returns the voltages a real
# board would see for the fault picked in the "Simulated Board" window.
# The voltage models are in sim/board_physics.py.
import sys as _sim_sys
import random as _sim_random
import tkinter as _sim_tk
from tkinter import ttk as _sim_ttk
import board_physics as _sim_bp
import scb_diagnose as _sim_sd

SIM_ACTIVE = True
_SIM_N = 1024                  # samples per buffer
_SIM_FAULTS = {}               # part name -> [fault label, fitted value text]
_SIM_PARTS = []                # [(name, kind, value text)] from the loaded netlist
_SIM_NOISE = 0.002             # volts of noise on DC readings (mean is kept exact)
_SIM_VOPEN = 2.4               # open-circuit scope reading, as VOpenCircuit defaults to

try:                           # keep simulated results out of the real readings log
    SCB_LOG_FILE = "scb_readings_log_SIMULATED.jsonl"
except NameError:
    pass

# ------------------------------------------------------------------ faults --
FAULTS = {
    "resistor": ["Correct", "Wrong value fitted", "Out of tolerance (+15%)", "Leg not pushed in",
                 "Missing", "Shorted (columns bridged)"],
    "capacitor": ["Correct", "Wrong value fitted", "Out of tolerance (-18%)", "Leg not pushed in",
                  "Missing", "Shorted (damaged)"],
    "diode": ["Correct", "In backwards", "Missing / leg not pushed in", "Shorted"],
    "npn": ["Correct", "In backwards (C and E swapped)", "Wrong type fitted (PNP)", "Shifted one hole",
            "Missing / leg not pushed in / dead", "Collector-emitter short", "Low gain (about 50)",
            "Collector leg not making contact"],
    "pnp": ["Correct", "In backwards (C and E swapped)", "Wrong type fitted (NPN)",
            "Missing / leg not pushed in / dead", "Low gain (about 50)", "Collector leg not making contact"],
}


def _sim_kind(name, value):
    c = name[:1].upper()
    if c == "R":
        return "resistor"
    if c in "CL":
        return "capacitor"
    if c == "D":
        return "diode"
    if c == "Q":
        info = _sim_sd.TRANSISTORS.get(str(value).upper().strip())
        return "pnp" if info and info[0] == "PNP" else "npn"
    return None


def _sim_fault(name):
    return _SIM_FAULTS.get(name, ["Correct", ""])


def _sim_value(name, text, default):
    v = _sim_sd.parse_value(str(text))
    return v if v else default


def _sim_two_terminal_target(name, value_text, kind):
    """The value the board should measure for this part (ohms or farads)."""
    fault, fitted = _sim_fault(name)
    nominal = _sim_value(name, value_text, 10e3 if kind == "resistor" else 100e-9)
    jitter = 1 + _sim_random.gauss(0, 0.006)
    if fault == "Correct":
        return nominal * jitter
    if fault == "Wrong value fitted":
        return _sim_value(name, fitted, nominal / 10) * jitter
    if fault.startswith("Out of tolerance"):
        return nominal * (1.15 if kind == "resistor" else 0.82)
    if kind == "resistor":
        return {"Leg not pushed in": 3.2e8, "Missing": -5.1e7, "Shorted (columns bridged)": -42.0}.get(fault, nominal)
    return {"Leg not pushed in": 3.0e-12, "Missing": 1.5e-12, "Shorted (damaged)": 2.1e-5}.get(fault, nominal)


def _sim_diode(fault):
    """(vmax, vmin) on scope B during VerifyDiode2."""
    if fault in ("Correct",):
        return 0.62, -2.0
    if fault == "In backwards":
        return 2.0, -0.62
    if fault == "Shorted":
        return 0.05, -0.05
    return 2.0, -2.0


def _sim_bjt(name, kind):
    """(B-E diode (vmax, vmin), on-test dict or None, off-test v_col_off)."""
    fault = _sim_fault(name)[0]
    npn_j, pnp_j, open_j = (0.62, -2.0), (2.0, -0.62), (2.0, -2.0)
    beta = _sim_random.uniform(140, 260)
    if kind == "npn":
        table = {
            "Correct": (npn_j, _sim_bp.npn_on(beta), _sim_bp.npn_off()),
            "In backwards (C and E swapped)": (npn_j, _sim_bp.npn_on(_sim_random.uniform(2, 8)), _sim_bp.npn_off()),
            "Wrong type fitted (PNP)": (pnp_j, _sim_bp.pnp_on(beta), _sim_bp.pnp_off()),
            "Shifted one hole": (pnp_j, _sim_bp.npn_shifted_one_hole(), _sim_bp.pnp_off()),
            "Collector-emitter short": (npn_j, _sim_bp.npn_on_shorted(), _sim_bp.npn_off(shorted=True)),
            "Low gain (about 50)": (npn_j, _sim_bp.npn_on(50), _sim_bp.npn_off()),
            "Collector leg not making contact": (npn_j, _sim_bp.npn_on(0), _sim_bp.npn_off()),
        }
    else:
        table = {
            "Correct": (pnp_j, _sim_bp.pnp_on(beta), _sim_bp.pnp_off()),
            "In backwards (C and E swapped)": (pnp_j, _sim_bp.pnp_on(_sim_random.uniform(2, 8)), _sim_bp.pnp_off()),
            "Wrong type fitted (NPN)": (npn_j, _sim_bp.npn_on(beta), _sim_bp.npn_off()),
            "Low gain (about 50)": (pnp_j, _sim_bp.pnp_on(50), _sim_bp.pnp_off()),
            "Collector leg not making contact": (pnp_j, _sim_bp.pnp_on(0), _sim_bp.pnp_off()),
        }
    return table.get(fault, (open_j, None, None))


# --------------------------------------------------------------- buffers --
def _sim_dc(v):
    noise = numpy.random.normal(0, _SIM_NOISE, _SIM_N)
    return float(v) + noise - noise.mean()


def _sim_wave():
    return 2 * numpy.pi * 8 * numpy.arange(_SIM_N) / _SIM_N   # exactly 8 cycles


def _sim_res_buffers(target, pin1, pin2, test_value):
    """DC buffers that make VerifyRes2's formula return `target` ohms."""
    t = float(test_value)                     # VerifyRes2 has already added 96 to TestValue
    vplus = VPlus if VPlus else 5.0
    pins = (pin1, pin2)
    if "VDD" in pins or "VEE" in pins:
        x = target + 48
        rail = vplus if "VDD" in pins else -5.2
        vb = rail * t / ((x + t) if abs(x + t) > 1e-9 else 1e-9)
        return _sim_dc(0.0), _sim_dc(vb)
    x = target + (50 if ("0" in pins or "GND" in pins) else 158)
    vb = 4.0 * x / ((t + x) if abs(t + x) > 1e-9 else 1e-9)
    return _sim_dc(4.0), _sim_dc(vb)


def _sim_cap_buffers(target, pin1, pin2, test_value, test_f):
    """Sine buffers that make VerifyCap2's formula return `target` farads."""
    import math
    t = float(test_value)
    pins = (pin1, pin2)
    if "VDD" in pins or "VEE" in pins:
        rsw = 48
    elif "0" in pins or "GND" in pins:
        rsw = 50
    else:
        rsw = 100 if t == 470 else 96
    c = max(target + 1.5e-10, 1e-15)
    x = 1.0 / (2 * math.pi * float(test_f) * c) + rsw   # |Zc| as VerifyCap2 sees it
    h = (-1j * x) / ((t + 96) - 1j * x)                  # divider: test resistor over the capacitor
    th = _sim_wave()
    a = 2.0 + 2.0 * numpy.sin(th)
    b = 2.0 + 2.0 * abs(h) * numpy.sin(th + numpy.angle(h))
    return a, b


def _sim_diode_buffers(vmax, vmin):
    th = _sim_wave()
    mid, amp = (vmax + vmin) / 2, (vmax - vmin) / 2
    return 2.0 + 2.0 * numpy.sin(th), mid + amp * numpy.sin(th)


def _sim_part_from(frame):
    """Name and value of the part being scanned, from ScanDev2 or ScanTrans3."""
    while frame is not None:
        loc = frame.f_locals
        if frame.f_code.co_name == "ScanDev2":
            return loc.get("Name", "?"), loc.get("ValString", "")
        if frame.f_code.co_name == "ScanTrans3":
            return loc.get("Tname", "?"), loc.get("TVString", "")
        frame = frame.f_back
    return None, None


def _sim_buffers():
    caller = _sim_sys._getframe(2)
    fn, loc = caller.f_code.co_name, caller.f_locals
    idle = (_sim_dc(0.0), _sim_dc(0.0), _sim_dc(0.0))
    if fn == "MeasVOpenCircuit":
        return _sim_dc(_SIM_VOPEN), _sim_dc(_SIM_VOPEN), _sim_dc(_SIM_VOPEN)
    if fn == "ScanPwrGnd":
        rail = loc.get("VPower", [""])[loc.get("PWR", 0)] if loc.get("VPower") else ""
        v = {"VDD": 5.0, "VEE": -5.0}.get(rail, 0.0)
        return _sim_dc(v), _sim_dc(0.0), _sim_dc(0.0)
    name, value = _sim_part_from(caller)
    if name is None:
        return idle
    kind = _sim_kind(name, value)
    if fn == "VerifyRes2" and kind:
        a, b = _sim_res_buffers(_sim_two_terminal_target(name, value, "resistor"),
                                loc["Pin1"], loc["Pin2"], loc["TestValue"])
        return a, b, _sim_dc(0.0)
    if fn == "VerifyCap2" and kind:
        a, b = _sim_cap_buffers(_sim_two_terminal_target(name, value, "capacitor"),
                                loc["Pin1"], loc["Pin2"], loc["TestValue"], loc.get("TestF", 500))
        return a, b, _sim_dc(0.0)
    if fn == "VerifyDiode2":
        if kind == "diode":
            vmax, vmin = _sim_diode(_sim_fault(name)[0])
        else:                                            # B-E check of a transistor
            _SIM_BJT_NOW[name] = _sim_bjt(name, kind)    # fresh readings for this transistor
            (vmax, vmin), _, _ = _SIM_BJT_NOW[name]
        a, b = _sim_diode_buffers(vmax, vmin)
        return a, b, _sim_dc(0.0)
    if fn == "VerifyBJT":
        _, on, off = _SIM_BJT_NOW.get(name) or _sim_bjt(name, kind)
        npn = loc.get("BJT") == "NPN"
        if on is None:
            return idle
        if "VBase" not in loc:                           # first Get_Data: on-test
            return _sim_dc(on["v_base"]), _sim_dc(on["v_col"]), _sim_dc(on["v_emit"])
        _SIM_BJT_NOW.pop(name, None)                     # second Get_Data: off-test
        return (_sim_dc(_SIM_VOPEN + 0.1), _sim_dc(off["v_col_off"]), _sim_dc(0.0 if npn else 4.0))
    return idle


_SIM_BJT_NOW = {}   # one transistor's readings, shared by its B-E check and on/off tests


def Get_Data():
    """Simulated board: fills the scope buffers instead of reading them over USB."""
    global VBuffA, VBuffB, VBuffC, VBuffD, VBuffG
    a, b, c = _sim_buffers()
    VBuffA, VBuffB, VBuffC = numpy.array(a), numpy.array(b), numpy.array(c)
    VBuffD = numpy.zeros(_SIM_N)
    VBuffG = numpy.zeros(_SIM_N, dtype=int)


# ---------------------------------------------------------- control window --
def _sim_read_parts(path):
    parts = []
    try:
        lines = ReadNetlist(path)
    except Exception:
        return parts
    for line in lines:
        if ".subckt" in line:
            break
        t = line.split()
        if not t or t[0][:1].upper() not in "RCDQ":
            continue
        value = t[5] if t[0][:1].upper() == "Q" and len(t) > 5 else (t[3] if len(t) > 3 else "")
        kind = _sim_kind(t[0], value)
        if kind:
            parts.append((t[0], kind, value))
    return parts


class _SimPanel:
    def __init__(self, master):
        self.win = _sim_tk.Toplevel(master)
        self.win.title("Simulated Board (no hardware)")
        self.win.geometry("+40+60")
        self.last_path = None
        top = _sim_ttk.Frame(self.win, padding=8)
        top.pack(fill="both", expand=True)
        _sim_ttk.Label(top, text="Simulated board: no hardware connected", font=("Arial", 12, "bold")).pack(anchor="w")
        _sim_ttk.Label(top, justify="left", text=(
            "1. Load a netlist (Browse in ALICE, or the demo below).\n"
            "2. Pick what is wrong with each part.\n"
            "3. Click 'Schematic Vs BB' in ALICE (or Run Verify here).")).pack(anchor="w", pady=(2, 6))
        bar = _sim_ttk.Frame(top)
        bar.pack(fill="x", pady=(0, 6))
        _sim_ttk.Button(bar, text="Load demo circuit", command=self.load_demo).pack(side="left")
        _sim_ttk.Button(bar, text="All correct", command=self.all_correct).pack(side="left", padx=4)
        _sim_ttk.Button(bar, text="Random faults", command=self.random_faults).pack(side="left")
        _sim_ttk.Button(bar, text="Run Verify", command=self.run_verify).pack(side="left", padx=4)
        self.rows = _sim_ttk.Frame(top)
        self.rows.pack(fill="both", expand=True)
        self.status = _sim_ttk.Label(top, text="No netlist loaded yet.", foreground="#555")
        self.status.pack(anchor="w", pady=(6, 0))
        self.vars = {}
        self.poll()

    def poll(self):
        try:
            path = FileString.get().strip()
        except Exception:
            path = ""
        if path and path != self.last_path and (path.endswith(".cir") or path.endswith(".net")):
            self.last_path = path
            self.build(_sim_read_parts(path), path)
        self.win.after(700, self.poll)

    def build(self, parts, path):
        global _SIM_PARTS
        _SIM_PARTS = parts
        for w in self.rows.winfo_children():
            w.destroy()
        self.vars = {}
        if not parts:
            self.status.config(text="No R, C, D or Q parts found in %s" % path)
            return
        for col, head in enumerate(["Part", "Value", "What is wrong", "Fitted value"]):
            _sim_ttk.Label(self.rows, text=head, font=("Arial", 9, "bold")).grid(row=0, column=col, sticky="w", padx=3)
        for i, (name, kind, value) in enumerate(parts, start=1):
            fault, fitted = _SIM_FAULTS.get(name, ["Correct", ""])
            fv, tv = _sim_tk.StringVar(value=fault), _sim_tk.StringVar(value=fitted)
            _sim_ttk.Label(self.rows, text=name).grid(row=i, column=0, sticky="w", padx=3, pady=1)
            _sim_ttk.Label(self.rows, text=value).grid(row=i, column=1, sticky="w", padx=3)
            cb = _sim_ttk.Combobox(self.rows, textvariable=fv, values=FAULTS[kind], state="readonly", width=34)
            cb.grid(row=i, column=2, sticky="w", padx=3)
            ent = _sim_ttk.Entry(self.rows, textvariable=tv, width=9)
            ent.grid(row=i, column=3, sticky="w", padx=3)
            self.vars[name] = (fv, tv, ent, kind)
            fv.trace_add("write", lambda *a, n=name: self.changed(n))
            tv.trace_add("write", lambda *a, n=name: self.changed(n))
            self.changed(name)
        self.status.config(text="Loaded %d parts from %s" % (len(parts), path.replace("\\", "/").split("/")[-1]))

    def changed(self, name):
        fv, tv, ent, kind = self.vars[name]
        wrong = fv.get() == "Wrong value fitted"
        ent.config(state="normal" if wrong else "disabled")
        if wrong and not tv.get():
            tv.set("1k" if kind == "resistor" else "10n")
        _SIM_FAULTS[name] = [fv.get(), tv.get()]

    def all_correct(self):
        for fv, tv, ent, kind in self.vars.values():
            fv.set("Correct")

    def random_faults(self):
        for fv, tv, ent, kind in self.vars.values():
            fv.set(_sim_random.choice(FAULTS[kind]))

    def load_demo(self):
        FileString.delete(0, "end")
        FileString.insert(0, SIM_DEMO_NETLIST)

    def run_verify(self):
        if not self.last_path:
            self.status.config(text="Load a netlist first.")
            return
        VerifyCompsFile()


def _sim_start_panel():
    global SIM_PANEL
    try:
        SIM_PANEL = _SimPanel(root)
    except Exception as e:
        print("Simulated board window failed:", e)


root.after(1500, _sim_start_panel)
print("SIMULATED BOARD: Get_Data() replaced; no hardware is used.")
