"""
SCB Diagnosis Tester: try the diagnosis in your browser, no board needed.

    python app.py            then open http://localhost:8000 (it opens by itself)
    python app.py 8050       use a different port

Pick a part and a fault (or type your own readings) and it shows what the board
prints today next to what the diagnosis adds. It runs the real scb_diagnose.py
from this folder. Uses only the Python standard library. Ctrl+C to stop.
"""
import json
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "sim"))
import scb_diagnose as sd  # noqa: E402
import run_cases  # noqa: E402
import board_physics as bp  # noqa: E402

CASES = os.path.join(HERE, "cases", "simulated.jsonl")

TRUTH_NAMES = {
    "ok": "Correct", "reversed_transistor": "In backwards", "wrong_part": "Wrong type fitted",
    "legs_wrong_order": "Shifted one hole", "damaged_part": "Dead part", "loose_lead": "Loose leg",
    "missing_part": "Missing", "wrong_holes": "Leg in an empty hole", "shorted_transistor": "Collector-emitter short",
    "weak_transistor": "Low gain", "collector_open": "Collector not connected", "wrong_value": "Wrong value",
    "short_circuit": "Shorted", "out_of_tolerance": "Slightly out of tolerance", "reversed_diode": "In backwards",
}


def _num(text, what):
    if text is None or str(text).strip() == "":
        return None
    v = sd.parse_value(str(text).strip())
    if v is None:
        raise ValueError("Could not read %s: %r" % (what, text))
    return v


def run_one(rec):
    """Diagnose one record from the page; also work out what the board would print today."""
    kind = rec.get("kind")
    name = (rec.get("name") or "").strip() or {"bjt": "Q1", "resistor": "R1", "capacitor": "C1", "diode": "D1"}[kind]
    rec["name"] = name
    r = rec.get("readings") or {}
    if kind == "bjt":
        holes = rec["holes"]
        be = int(r.get("be_check", 0))
        bjt = None
        if be != 0:
            bjt = {k: _num(r.get(k), k) for k in ("v_base", "v_col", "v_emit", "beta", "v_col_off")}
            missing = [k for k in ("v_base", "v_col", "v_emit", "beta") if bjt[k] is None]
            if missing:
                raise ValueError("Fill in: " + ", ".join(missing))
            bjt["beta"] = int(bjt["beta"])
        rec["readings"] = {"be_check": be, "bjt": bjt}
        board = bp.board_bjt(name, holes, rec.get("expected", ""), be, bjt or {})
    elif kind in ("resistor", "capacitor"):
        key = "ohms" if kind == "resistor" else "farads"
        meas = _num(r.get(key), "the measured value")
        if meas is None:
            raise ValueError("Fill in the measured value")
        rec["readings"] = {key: meas}
        board = bp.board_two_terminal(name, rec["holes"], rec.get("expected", ""), meas)
    elif kind == "diode":
        check = int(r.get("diode_check", 0))
        rec["readings"] = {"diode_check": check, "vmax": _num(r.get("vmax"), "Vmax"), "vmin": _num(r.get("vmin"), "Vmin")}
        board = bp.board_two_terminal(name, rec["holes"], rec.get("expected", ""), 0.0, check)
    else:
        raise ValueError("Unknown part type %r" % kind)
    rec["board_message"] = board
    d = sd.diagnose(rec)
    return {"board_message": board, "board_passed": sd.board_passed(board),
            "extra": sd.format_for_board(d), "diagnosis": d}


def presets():
    out = {"bjt": [], "resistor": [], "capacitor": [], "diode": []}
    for c in run_cases.load(CASES):
        truth = c["truth"]["fault"]
        note = (c["truth"].get("notes") or "").split(";")[0].strip()
        r = c.get("readings") or {}
        if not note:
            if c["kind"] == "bjt" and (r.get("bjt") or {}).get("beta") is not None:
                note = "gain %d" % r["bjt"]["beta"]
            elif c["kind"] == "resistor":
                note = "measures %s" % sd.fmt_ohms(r.get("ohms"))
            elif c["kind"] == "capacitor":
                note = "measures %s" % sd.fmt_farads(r.get("farads"))
        base = TRUTH_NAMES.get(truth, truth)
        if note.lower().startswith(base.lower()):
            note = note[len(base):].lstrip(" ,;")
        label = base + (" (%s)" % note if note else "")
        out[c["kind"]].append({"id": c["case_id"], "label": label, "truth": truth, "record": c})
    return out


def all_cases():
    rows = run_cases.score(run_cases.load(CASES))
    summary = run_cases.summarise(rows)
    slim = [{k: r[k] for k in ("case", "kind", "truth", "got", "confidence", "exact", "covered",
                                "board_right", "board_message")} for r in rows]
    return {"summary": summary, "rows": slim}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self._send(200, PAGE, "text/html")
        if self.path == "/api/presets":
            return self._send(200, json.dumps(presets()))
        if self.path == "/api/cases":
            return self._send(200, json.dumps(all_cases()))
        self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        if self.path != "/api/diagnose":
            return self._send(404, json.dumps({"error": "not found"}))
        try:
            n = int(self.headers.get("Content-Length", 0))
            rec = json.loads(self.rfile.read(n) or b"{}")
            self._send(200, json.dumps(run_one(rec)))
        except (ValueError, KeyError, TypeError) as e:
            self._send(400, json.dumps({"error": str(e)}))

    def log_message(self, *args):
        pass


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>SCB Diagnosis Tester</title>
<style>
:root{--bg:#f4f6f8;--panel:#fff;--ink:#17212b;--muted:#5b6876;--line:#d6dde4;--accent:#0b63ce;--soft:#e7f0fc;
--good:#1d7a46;--goodbg:#e4f4ea;--bad:#b3261e;--badbg:#fbe9e7;--warn:#8a5a00;--warnbg:#fdf1d8;--term:#10161d;--termink:#d6e2ee;
--mono:ui-monospace,Consolas,"Cascadia Mono",Menlo,monospace}
@media (prefers-color-scheme:dark){:root{--bg:#0f1419;--panel:#171e26;--ink:#e6edf3;--muted:#94a3b3;--line:#2a3542;
--accent:#62a8ff;--soft:#15283d;--good:#6fd39a;--goodbg:#14301f;--bad:#ff8a80;--badbg:#3a1714;--warn:#f0c060;--warnbg:#33280f;--term:#0a0e12}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,"Segoe UI",sans-serif;padding:24px max(16px,3vw) 48px}
header{max-width:1200px;margin:0 auto 18px;display:flex;flex-wrap:wrap;align-items:baseline;gap:8px 18px}
h1{font-size:22px;margin:0}
header p{margin:0;color:var(--muted);font-size:14px}
.tabs{max-width:1200px;margin:0 auto 14px;display:flex;gap:6px}
.tab,.seg button{border:1px solid var(--line);background:var(--panel);color:var(--ink);padding:7px 14px;border-radius:7px;font:inherit;cursor:pointer}
.tab[aria-selected=true],.seg button[aria-pressed=true]{background:var(--accent);border-color:var(--accent);color:#fff}
main{max-width:1200px;margin:0 auto}
.grid{display:grid;grid-template-columns:minmax(0,400px) minmax(0,1fr);gap:16px;align-items:start}
@media(max-width:860px){.grid{grid-template-columns:1fr}}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:18px}
h2{font-size:13px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);margin:0 0 10px;font-weight:600}
.seg{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:14px}
label{display:block;font-size:13px;font-weight:600;margin:10px 0 3px}
label small{font-weight:400;color:var(--muted)}
input,select{width:100%;padding:7px 9px;border:1px solid var(--line);border-radius:6px;background:var(--panel);color:var(--ink);font:inherit}
input:focus,select:focus,button:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
input:disabled{opacity:.45}
.row{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.row2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.hint{font-size:12.5px;color:var(--muted);margin:6px 0 0}
.term{background:var(--term);color:var(--termink);font:13.5px/1.5 var(--mono);padding:14px 16px;border-radius:8px;white-space:pre-wrap;overflow-x:auto;min-height:48px;margin:0}
.term .warn{color:#ffb4a8}.term .add{color:#a8d4ff}
.res{display:flex;flex-direction:column;gap:14px}
.headline{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.pill{font-size:12.5px;font-weight:600;padding:3px 10px;border-radius:999px;border:1px solid transparent}
.pill.good{background:var(--goodbg);color:var(--good)}.pill.bad{background:var(--badbg);color:var(--bad)}
.pill.warn{background:var(--warnbg);color:var(--warn)}.pill.plain{background:var(--soft);color:var(--accent)}
.chips{display:flex;flex-wrap:wrap;gap:6px}
.chip{font:12.5px var(--mono);background:var(--soft);color:var(--accent);padding:2px 8px;border-radius:5px}
dl{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:6px 14px;margin:0;font-size:14px}
dt{color:var(--muted)}dd{margin:0;min-width:0}
.err{color:var(--bad);font-weight:600}
.banner{border-radius:8px;padding:10px 14px;font-weight:600;font-size:14px}
.banner.bad{background:var(--badbg);color:var(--bad)}.banner.good{background:var(--goodbg);color:var(--good)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:16px}
.tile{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.tile b{display:block;font-size:24px;font-variant-numeric:tabular-nums}
.tile span{font-size:13px;color:var(--muted)}
.tablewrap{overflow-x:auto;background:var(--panel);border:1px solid var(--line);border-radius:10px}
table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--line);white-space:nowrap}
th{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);position:sticky;top:0;background:var(--panel)}
tbody tr{cursor:pointer}tbody tr:hover{background:var(--soft)}
td.mono{font-family:var(--mono);font-size:12.5px}
.mark{font-weight:700}.mark.ok{color:var(--good)}.mark.near{color:var(--warn)}.mark.bad{color:var(--bad)}
[hidden]{display:none!important}
</style></head><body>
<header><h1>SCB Diagnosis Tester</h1>
<p>Runs <code>scb_diagnose.py</code> on readings you choose. No board needed: readings are typed in or simulated.</p></header>
<div class="tabs" role="tablist">
<button class="tab" role="tab" aria-selected="true" data-tab="try">Try a part</button>
<button class="tab" role="tab" aria-selected="false" data-tab="all">Run all test cases</button></div>
<main>
<section id="try" class="grid">
<div class="card">
<h2>1. Part</h2>
<div class="seg" id="kinds">
<button data-kind="bjt" aria-pressed="true">Transistor</button><button data-kind="resistor" aria-pressed="false">Resistor</button>
<button data-kind="capacitor" aria-pressed="false">Capacitor</button><button data-kind="diode" aria-pressed="false">Diode</button></div>
<h2>2. Start from a fault</h2>
<select id="preset" aria-label="Fault preset"></select>
<p class="hint">Fills in the readings the board would take for that fault. Then change any number to see how the diagnosis reacts.</p>
<h2 style="margin-top:18px">3. Readings</h2>
<div id="fields"></div></div>
<div class="res">
<div class="card"><h2>What the board prints today</h2><pre class="term" id="today"></pre></div>
<div class="card"><h2>With the diagnosis</h2><pre class="term" id="withdiag"></pre></div>
<div class="card" id="detail"><h2>How it decided</h2><div id="detailbody"></div></div>
</div></section>
<section id="all" hidden>
<p class="hint" style="margin:0 0 12px">Runs every case in <code>cases/simulated.jsonl</code> through the diagnosis. Click a row to open it in "Try a part".</p>
<div class="tiles" id="tiles"></div>
<div class="tablewrap"><table><thead><tr><th></th><th>Case</th><th>True cause</th><th>Diagnosis</th><th>Confidence</th><th>Board prints</th></tr></thead>
<tbody id="rows"></tbody></table></div></section>
</main>
<script>
const F = {
 bjt:[["name","Name","Q1"],["expected","Part","2N3904","the part the circuit asks for"],
  ["C","Collector hole","TL10"],["B","Base hole","TL11"],["E","Emitter hole","TL12"],
  ["be_check","Base-emitter check","-1","what VerifyDiode2 found between base and emitter",[["-1","NPN junction found"],["1","PNP junction found"],["0","No junction"]]],
  ["v_base","Base volts","","on-test"],["v_col","Collector volts","","on-test"],["v_emit","Emitter volts","","on-test"],
  ["beta","Gain","","as VerifyBJT computes it"],["v_col_off","Collector volts, off-test","","with base tied to emitter"]],
 resistor:[["name","Name","R1"],["expected","Value in the circuit","10k"],["h1","Hole 1","BL3"],["h2","Hole 2","BL8"],
  ["ohms","Measured","","ohms; 9.93k, -42, 3.2e8 all work"]],
 capacitor:[["name","Name","C1"],["expected","Value in the circuit","100n"],["h1","Hole 1","TR2"],["h2","Hole 2","TR5"],
  ["farads","Measured","","farads; 98.5n, 3p, 2.1e-5 all work"]],
 diode:[["name","Name","D1"],["expected","Part","1N4148"],["h1","Anode hole","TR4"],["h2","Cathode hole (stripe)","TR6"],
  ["diode_check","Diode check","-1","what VerifyDiode2 returned",[["-1","Conducts anode to cathode (right way)"],["1","Conducts cathode to anode (backwards)"],["0","No normal diode response"]]],
  ["vmax","Peak volts, high","","optional"],["vmin","Peak volts, low","","optional"]]};
const VOLT = ["v_base","v_col","v_emit","beta","v_col_off"];
let kind = "bjt", presets = {}, timer = null;
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const fmt = (v, d=3) => (v === null || v === undefined) ? "" : (Number.isInteger(v) ? String(v) : String(+v.toPrecision(d+1)));

function buildFields(){
  const groups = kind === "bjt" ? [["name","expected"],["C","B","E"],["be_check"],["v_base","v_col","v_emit"],["beta","v_col_off"]]
               : kind === "diode" ? [["name","expected"],["h1","h2"],["diode_check"],["vmax","vmin"]]
               : [["name","expected"],["h1","h2"],[kind === "resistor" ? "ohms" : "farads"]];
  const spec = Object.fromEntries(F[kind].map(f => [f[0], f]));
  $("#fields").innerHTML = groups.map(g => `<div class="${g.length===3?"row":g.length===2?"row2":""}">` + g.map(k => {
    const [id, lab, def, hint, opts] = spec[k];
    const inp = opts ? `<select id="f_${id}">${opts.map(o=>`<option value="${o[0]}">${esc(o[1])}</option>`).join("")}</select>`
                     : `<input id="f_${id}" value="${esc(def)}" autocomplete="off" spellcheck="false">`;
    return `<div><label for="f_${id}">${esc(lab)}${hint&&!opts?` <small>${esc(hint)}</small>`:""}</label>${inp}</div>`;
  }).join("") + "</div>").join("");
  $("#fields").querySelectorAll("input,select").forEach(el => el.addEventListener("input", schedule));
  if (kind === "bjt") $("#f_be_check").addEventListener("change", lockVolts);
}
function lockVolts(){
  const off = $("#f_be_check").value === "0";
  VOLT.forEach(k => { const el = $("#f_"+k); el.disabled = off; });
}
function fillPresets(){
  const list = presets[kind] || [];
  $("#preset").innerHTML = `<option value="">Type your own readings</option>` + list.map((p,i) => `<option value="${i}">${esc(p.label)}</option>`).join("");
}
function loadRecord(rec){
  const set = (k, v) => { const el = $("#f_"+k); if (el) el.value = (v ?? ""); };
  set("name", rec.name); set("expected", rec.expected);
  const r = rec.readings || {};
  if (kind === "bjt"){
    ["C","B","E"].forEach(k => set(k, rec.holes[k]));
    set("be_check", String(r.be_check));
    const b = r.bjt || {};
    VOLT.forEach(k => set(k, b[k] === undefined ? "" : fmt(b[k])));
    lockVolts();
  } else {
    set("h1", rec.holes[0]); set("h2", rec.holes[1]);
    if (kind === "resistor") set("ohms", fmt(r.ohms, 4));
    if (kind === "capacitor") set("farads", r.farads === undefined ? "" : String(r.farads));
    if (kind === "diode"){ set("diode_check", String(r.diode_check)); set("vmax", fmt(r.vmax)); set("vmin", fmt(r.vmin)); }
  }
}
function gather(){
  const v = k => { const el = $("#f_"+k); return el ? el.value.trim() : ""; };
  const rec = {kind, name: v("name"), expected: v("expected")};
  if (kind === "bjt"){ rec.holes = {C:v("C"),B:v("B"),E:v("E")}; rec.readings = {be_check:v("be_check")}; VOLT.forEach(k => rec.readings[k] = v(k)); }
  else { rec.holes = [v("h1"), v("h2")]; rec.readings = {};
    if (kind === "resistor") rec.readings.ohms = v("ohms");
    if (kind === "capacitor") rec.readings.farads = v("farads");
    if (kind === "diode"){ rec.readings.diode_check = v("diode_check"); rec.readings.vmax = v("vmax"); rec.readings.vmin = v("vmin"); } }
  return rec;
}
function schedule(){ clearTimeout(timer); timer = setTimeout(run, 200); }
async function run(){
  let res;
  try { res = await (await fetch("/api/diagnose", {method:"POST", body: JSON.stringify(gather())})).json(); }
  catch(e){ res = {error: "Could not reach the app. Is python app.py still running?"}; }
  if (res.error){ $("#today").textContent = ""; $("#withdiag").textContent = "";
    $("#detailbody").innerHTML = `<p class="err">${esc(res.error)}</p>`; return; }
  $("#today").textContent = res.board_message;
  const extra = res.extra ? res.extra.split("\n").filter(Boolean).map(l => `<span class="${l.trim().startsWith("!!")?"warn":"add"}">${esc(l)}</span>`).join("\n") : "";
  $("#withdiag").innerHTML = esc(res.board_message) + (extra ? "\n" + extra : `\n<span style="opacity:.6">   (nothing added: the part is correct)</span>`);
  const d = res.diagnosis;
  const status = d.status === "ok" ? `<span class="pill good">Correct</span>` : d.status === "fault" ? `<span class="pill bad">Fault</span>` : `<span class="pill plain">Not covered</span>`;
  const conf = d.status === "unknown" ? "" : `<span class="pill ${d.confidence==="high"?"plain":"warn"}">${esc(d.confidence)} confidence</span>`;
  const board = `<span class="pill ${res.board_passed?"good":"bad"}">Board: ${res.board_passed?"Verified":"fail"}</span>`;
  let banner = "";
  if (d.board_disagrees) banner = d.status === "fault"
     ? `<div class="banner bad">The board says Verified, but the readings show a fault.</div>`
     : `<div class="banner good">The board reports a fail, but the part is fine.</div>`;
  const poss = (d.possible||[]).length > 1 ? `<dt>Can't rule out</dt><dd class="chips">${d.possible.map(p=>`<span class="chip">${esc(p)}</span>`).join("")}</dd>` : "";
  $("#detailbody").innerHTML = `${banner}<div class="headline" style="margin:${banner?"12px":"0"} 0 12px">${status}${conf}${board}</div>
    <dl><dt>Fault code</dt><dd class="chips"><span class="chip">${esc(d.fault ?? "none")}</span></dd>${poss}
    <dt>Why</dt><dd>${esc(d.evidence || "No rule covers this part.")}</dd></dl>`;
}
async function runAll(){
  const data = await (await fetch("/api/cases")).json(), s = data.summary;
  const tile = (n, of, t) => `<div class="tile"><b>${n}${of!==null?` / ${of}`:""}</b><span>${t}</span></div>`;
  $("#tiles").innerHTML = tile(s.right_cause, s.faults, "faults: exact cause named") + tile(s.covered, s.faults, "faults: true cause among those named")
    + tile(s.sure_and_wrong, s.faults, "sure and wrong") + tile(s.false_alarms, s.good_builds, "false alarms on correct builds")
    + tile(s.board_passed_faulty, null, "faulty parts the board marks Verified") + tile(s.board_failed_good, null, "good parts the board fails");
  $("#rows").innerHTML = data.rows.map((r,i) => {
    const m = r.exact ? `<span class="mark ok" title="exact">&#10003;</span>` : r.covered ? `<span class="mark near" title="covered">~</span>` : `<span class="mark bad">&#10007;</span>`;
    const bm = (!r.board_right ? `<span class="pill ${r.truth==="ok"?"good":"bad"}" style="margin-right:6px">${r.truth==="ok"?"false fail":"passed a fault"}</span>` : "") + esc(r.board_message);
    return `<tr data-i="${i}" data-kind="${r.kind}" data-case="${esc(r.case)}"><td>${m}</td><td class="mono">${esc(r.case)}</td><td>${esc(r.truth)}</td><td>${esc(r.got)}</td><td>${esc(r.confidence)}</td><td class="mono">${bm}</td></tr>`;
  }).join("");
  $("#rows").querySelectorAll("tr").forEach(tr => tr.addEventListener("click", () => {
    const k = tr.dataset.kind, idx = presets[k].findIndex(p => p.id === tr.dataset.case);
    setTab("try"); setKind(k); $("#preset").value = String(idx); loadRecord(presets[k][idx].record); run();
  }));
}
function setKind(k){
  kind = k;
  document.querySelectorAll("#kinds button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.kind === k)));
  buildFields(); fillPresets();
}
function setTab(t){
  document.querySelectorAll(".tab").forEach(b => b.setAttribute("aria-selected", String(b.dataset.tab === t)));
  $("#try").hidden = t !== "try"; $("#all").hidden = t !== "all";
  if (t === "all") runAll();
}
document.querySelectorAll("#kinds button").forEach(b => b.addEventListener("click", () => {
  setKind(b.dataset.kind); const list = presets[kind]; if (list.length){ $("#preset").value = "0"; loadRecord(list[0].record); } run(); }));
document.querySelectorAll(".tab").forEach(b => b.addEventListener("click", () => setTab(b.dataset.tab)));
$("#preset").addEventListener("change", e => { if (e.target.value !== ""){ loadRecord(presets[kind][+e.target.value].record); } run(); });
(async () => {
  presets = await (await fetch("/api/presets")).json();
  setKind("bjt");
  const i = presets.bjt.findIndex(p => p.truth === "reversed_transistor");
  $("#preset").value = String(i); loadRecord(presets.bjt[i].record); run();
})();
</script></body></html>"""


def main(argv):
    port = int(argv[0]) if argv and argv[0].isdigit() else 8000
    server = None
    for p in range(port, port + 10):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", p), Handler)
            port = p
            break
        except OSError:
            continue
    if server is None:
        print("No free port between %d and %d." % (port, port + 9))
        return 1
    url = "http://localhost:%d" % port
    print("SCB Diagnosis Tester running at %s" % url)
    print("Press Ctrl+C to stop.")
    if "--no-browser" not in argv:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
