"""
Run the real ALICE with a simulated board, so you can use the SCB software
without the hardware.

    python alice_sim.py                          finds the "Python UI" folder, or asks for it
    python alice_sim.py "C:\\path\\to\\Python UI"  use this folder
    python alice_sim.py --original               the board software as it is today, no diagnosis

This is ALICE itself, the same windows and buttons. ALICE "connects" to a fake
Red3 board, and the scope readings come from sim/alice_hooks.py instead of USB.
A "Simulated Board" window lets you pick what is wrong with each part, then you
click "Schematic Vs BB" in ALICE as normal.

Your files are not changed. The diagnosis is added in memory only (the same
change integration/apply_patch.py makes). Needs numpy (ALICE needs it anyway).
"""
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ALICE_NAME = "Alice-universal-alpha.pyw"
EXEC_LINE = "exec( open(HardwareFile).read() )"
MARK = "# SCB-DIAGNOSIS"


# ------------------------------------------------------------ fake serial --
class FakeSerial:
    """Stands in for pyserial's Serial. Answers the ID request as a Red3 board."""
    def __init__(self, port=None, *args, **kwargs):
        self.port = port
        self.baudrate = 2000000
        self._reply = b""
        self.is_open = True

    def write(self, data):
        if bytes(data).strip() == b"I":
            self._reply = b"Pi Pico Cross Point Mini Red3 (simulated)\r\n"
        return len(data)

    def readline(self, *a):
        r, self._reply = (self._reply or b"\r\n"), b""
        return r

    def read(self, n=1):
        return b"\x00" * int(n)

    @property
    def in_waiting(self):
        return len(self._reply)

    def flush(self): pass
    def reset_input_buffer(self): pass
    def reset_output_buffer(self): pass
    def flushInput(self): pass
    def flushOutput(self): pass
    def close(self): self.is_open = False
    def open(self): self.is_open = True


def install_fake_serial():
    serial = types.ModuleType("serial")
    serial.Serial = FakeSerial
    serial.SerialException = IOError
    tools = types.ModuleType("serial.tools")
    list_ports = types.ModuleType("serial.tools.list_ports")
    list_ports.comports = lambda: [("SIM-SCB", "Simulated SCB board", "USB VID:PID=2E8A:000A SER=SIMULATED")]
    serial.tools = tools
    tools.list_ports = list_ports
    sys.modules.update({"serial": serial, "serial.tools": tools, "serial.tools.list_ports": list_ports})


# ------------------------------------------------------------ find ALICE --
def find_ui_folder(arg):
    if arg:
        return arg if os.path.exists(os.path.join(arg, ALICE_NAME)) else None
    candidates = [os.path.join(HERE, "Python UI"), os.path.join(os.path.dirname(HERE), "Python UI"), os.getcwd()]
    home = os.path.expanduser("~")
    for base in (os.path.join(home, "Downloads"), os.path.join(home, "Desktop"), os.path.join(home, "Documents"), HERE):
        for root, dirs, files in os.walk(base):
            if root[len(base):].count(os.sep) > 4:
                dirs[:] = []
                continue
            if ALICE_NAME in files:
                candidates.append(root)
    found = [c for c in candidates if os.path.exists(os.path.join(c, ALICE_NAME))]
    if found:
        found.sort(key=lambda p: os.path.getmtime(os.path.join(p, ALICE_NAME)), reverse=True)
        return found[0]
    try:
        import tkinter
        from tkinter import filedialog
        t = tkinter.Tk()
        t.withdraw()
        picked = filedialog.askdirectory(title="Pick the 'Python UI' folder (the one with %s)" % ALICE_NAME)
        t.destroy()
        if picked and os.path.exists(os.path.join(picked, ALICE_NAME)):
            return picked
    except Exception:
        pass
    return None


def read_source(path):
    raw = open(path, "rb").read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    return text.replace("\r\n", "\n")


def main(argv):
    original = "--original" in argv
    args = [a for a in argv if not a.startswith("--")]
    ui = find_ui_folder(args[0] if args else None)
    if not ui:
        print("Could not find %s. Run it like this:" % ALICE_NAME)
        print('    python alice_sim.py "C:\\path\\to\\Python UI"')
        return 1
    ui = os.path.abspath(ui)
    print("ALICE folder:", ui)
    print("Mode:", "board software as it is today (no diagnosis)" if original else "with the diagnosis added")

    sys.path[:0] = [HERE, os.path.join(HERE, "sim"), os.path.join(HERE, "integration")]
    import numpy  # noqa: F401  (fail early with a clear message if missing)
    import apply_patch
    install_fake_serial()
    hooks = read_source(os.path.join(HERE, "sim", "alice_hooks.py"))

    def sim_load(hardware_file):
        src = read_source(hardware_file)
        if not original and os.path.basename(hardware_file).lower().startswith("cross_point") and MARK not in src:
            src = apply_patch.patch_text(src)
        extra = os.environ.get("SCB_SIM_EXTRA")          # optional extra script, used for automated tests
        if extra:
            hooks_all = hooks + "\n\n" + read_source(extra)
        else:
            hooks_all = hooks
        return compile(src + "\n\n" + hooks_all, os.path.abspath(hardware_file), "exec")

    os.chdir(ui)
    sys.path.insert(0, ui)
    alice_path = os.path.join(ui, ALICE_NAME)
    alice = read_source(alice_path)
    if EXEC_LINE not in alice:
        print("This ALICE version loads its hardware file differently; the simulator does not support it.")
        return 1
    alice = alice.replace(EXEC_LINE, "exec( _SIM_LOAD(HardwareFile) )")
    g = {"__name__": "__main__", "__file__": alice_path, "_SIM_LOAD": sim_load,
         "SIM_DEMO_NETLIST": os.path.join(HERE, "sim", "demo_circuit.net")}
    sys.argv = [alice_path]
    exec(compile(alice, alice_path, "exec"), g)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
