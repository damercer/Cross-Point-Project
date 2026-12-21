"""
Score the diagnosis against a file of cases with known causes.

    python run_cases.py                       # the simulated set
    python run_cases.py cases/real.jsonl      # cases recorded on the board
    python run_cases.py --show                # also print every explanation

For each case it reports:
  right cause   the diagnosis named exactly the true cause
  covered       the true cause is among the causes the diagnosis says it cannot rule out
  sure & wrong  the true cause is not covered, yet the diagnosis was high confidence
  false alarm   a correct build diagnosed as faulty
  missed        a faulty build diagnosed as correct
and how often the board's own Verified / not-Verified matched the truth.
"""
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scb_diagnose  # noqa: E402


def load(path):
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def score(cases):
    rows = []
    for c in cases:
        d = scb_diagnose.diagnose(c)
        truth = c["truth"]["fault"]
        got = d["fault"] if d["status"] != "unknown" else "unknown"
        is_ok_truth = truth == "ok"
        exact = got == truth
        covered = exact or truth in d.get("possible", [])
        rows.append({
            "case": c.get("case_id", "?"), "kind": c.get("kind"), "truth": truth, "got": got,
            "confidence": d["confidence"], "exact": exact, "covered": covered,
            "sure_wrong": (not covered) and d["confidence"] == "high",
            "false_alarm": is_ok_truth and d["status"] == "fault",
            "missed": (not is_ok_truth) and d["status"] == "ok",
            "board_right": scb_diagnose.board_passed(c.get("board_message")) == is_ok_truth,
            "board_message": c.get("board_message", ""), "diag": d,
        })
    return rows


def summarise(rows):
    faults = [r for r in rows if r["truth"] != "ok"]
    goods = [r for r in rows if r["truth"] == "ok"]
    n = lambda rs, k: sum(1 for r in rs if r[k])  # noqa: E731
    return {
        "cases": len(rows), "faults": len(faults), "good_builds": len(goods),
        "right_cause": n(faults, "exact"), "covered": n(faults, "covered"),
        "sure_and_wrong": n(faults, "sure_wrong"), "missed": n(faults, "missed"),
        "false_alarms": n(goods, "false_alarm"), "correct_ok": len(goods) - n(goods, "false_alarm"),
        "board_right": n(rows, "board_right"),
        "board_passed_faulty": sum(1 for r in faults if not r["board_right"]),
        "board_failed_good": sum(1 for r in goods if not r["board_right"]),
    }


def main(argv):
    show = "--show" in argv
    args = [a for a in argv if not a.startswith("--")]
    here = os.path.dirname(os.path.abspath(__file__))
    path = args[0] if args else os.path.join(here, "cases", "simulated.jsonl")
    cases = load(path)
    if not cases:
        print("No cases in %s" % path)
        return 0
    rows = score(cases)

    print("Cases: %s\n" % path)
    for r in rows:
        mark = "OK " if r["exact"] else ("~  " if r["covered"] else "XX ")
        flag = "  <- board says Verified" if (not r["board_right"] and r["truth"] != "ok") else \
               ("  <- board says fail" if not r["board_right"] else "")
        print("%s%-18s truth=%-20s diagnosis=%-20s %-6s%s" % (mark, r["case"], r["truth"], r["got"], r["confidence"], flag))
        if show:
            print("     board: " + r["board_message"] + scb_diagnose.format_for_board(r["diag"]).replace("\n", "\n     "))
    s = summarise(rows)
    print("\nFAULTY BUILDS (%d)" % s["faults"])
    print("  right cause      %d/%d" % (s["right_cause"], s["faults"]))
    print("  covered          %d/%d   true cause is among the ones it names" % (s["covered"], s["faults"]))
    print("  sure and wrong   %d/%d" % (s["sure_and_wrong"], s["faults"]))
    print("  missed           %d/%d   called a faulty build correct" % (s["missed"], s["faults"]))
    print("CORRECT BUILDS (%d)" % s["good_builds"])
    print("  said correct     %d/%d" % (s["correct_ok"], s["good_builds"]))
    print("  false alarms     %d/%d" % (s["false_alarms"], s["good_builds"]))
    print("THE BOARD ON ITS OWN")
    print("  pass/fail right  %d/%d" % (s["board_right"], s["cases"]))
    print("  passed faulty    %d   (marked Verified, actually wrong)" % s["board_passed_faulty"])
    print("  failed good      %d   (marked failed, actually fine)" % s["board_failed_good"])

    by = defaultdict(lambda: [0, 0])
    for r in rows:
        by[r["truth"]][1] += 1
        by[r["truth"]][0] += r["covered"]
    print("BY TRUE CAUSE (covered/total)")
    for k in sorted(by):
        print("  %-20s %d/%d" % (k, by[k][0], by[k][1]))
    return 1 if (s["sure_and_wrong"] or s["false_alarms"] or s["missed"]) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
