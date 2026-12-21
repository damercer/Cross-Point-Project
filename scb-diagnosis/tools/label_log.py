"""
Turn logged verify results into test cases by recording the true cause of each.

The patched board software appends every verify result to scb_readings_log.jsonl
(in the folder ALICE runs from). After you build a fault on purpose and run
verify, run this, say what you actually did, and the result is saved to
cases/real.jsonl with its true cause.

    python tools/label_log.py "path\\to\\Python UI\\scb_readings_log.jsonl"
    python tools/label_log.py LOG --all ok       label every new entry as correct (baseline runs)

Entries already in cases/real.jsonl are skipped, so it is safe to run repeatedly.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "cases", "real.jsonl")

COMMON = ["ok", "missing_part", "loose_lead", "wrong_holes", "damaged_part", "short_circuit"]
BY_KIND = {
    "bjt": COMMON + ["reversed_transistor", "wrong_part", "legs_wrong_order", "collector_open",
                     "shorted_transistor", "weak_transistor"],
    "resistor": COMMON + ["wrong_value"],
    "capacitor": COMMON + ["wrong_value", "out_of_tolerance"],
    "diode": COMMON + ["reversed_diode"],
}


def key(rec):
    return "%s|%s|%s" % (rec.get("time"), rec.get("name"), rec.get("board_message"))


def summary(rec):
    r = rec.get("readings") or {}
    if rec["kind"] == "bjt":
        b = r.get("bjt") or {}
        nums = "B-E check %s" % r.get("be_check")
        if b:
            nums += ", gain %s, Vb %.2f Vc %.2f Ve %.2f, Vc off %s" % (
                b.get("beta"), b.get("v_base", 0), b.get("v_col", 0), b.get("v_emit", 0),
                "%.2f" % b["v_col_off"] if b.get("v_col_off") is not None else "-")
        return nums
    return ", ".join("%s %s" % (k, v) for k, v in r.items())


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    log = args[0] if args else "scb_readings_log.jsonl"
    label_all = argv[argv.index("--all") + 1] if "--all" in argv else None
    if not os.path.exists(log):
        print("No log at %s. Run verify on the board first." % log)
        return 1
    done = set()
    if os.path.exists(OUT):
        with open(OUT) as f:
            done = {key(json.loads(l)) for l in f if l.strip()}
    entries = [json.loads(l) for l in open(log) if l.strip()]
    todo = [e for e in entries if key(e) not in done]
    print("%d logged results, %d not yet labelled.\n" % (len(entries), len(todo)))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)

    saved = 0
    with open(OUT, "a") as out:
        for i, e in enumerate(todo, 1):
            choices = BY_KIND.get(e.get("kind"), COMMON)
            if label_all:
                if label_all not in choices:
                    print("'%s' is not a cause for a %s" % (label_all, e.get("kind")))
                    return 1
                truth, note = label_all, ""
            else:
                d = e.get("diagnosis") or {}
                print("[%d/%d] %s  %s" % (i, len(todo), e.get("time"), e.get("board_message")))
                print("        readings:  " + summary(e))
                print("        diagnosis: %s (%s)" % (d.get("fault"), d.get("confidence")))
                for n, c in enumerate(choices, 1):
                    print("          %2d  %s" % (n, c))
                ans = input("        What did you actually do? number, s = skip, q = quit: ").strip().lower()
                if ans == "q":
                    break
                if ans in ("s", ""):
                    print()
                    continue
                if not ans.isdigit() or not 1 <= int(ans) <= len(choices):
                    print("        not a choice, skipped\n")
                    continue
                truth = choices[int(ans) - 1]
                note = input("        Note (optional): ").strip()
                print()
            case = dict(e)
            case["case_id"] = "%s_%s_%s" % (e.get("kind"), e.get("name"), (e.get("time") or "").replace(" ", "_").replace(":", ""))
            case["source"] = "real_board"
            case["truth"] = {"fault": truth, "notes": note}
            out.write(json.dumps(case) + "\n")
            saved += 1
    print("Saved %d labelled cases to %s" % (saved, OUT))
    print("Next: python run_cases.py cases/real.jsonl   and   python tools/calibrate.py")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
