# SCB Fault Diagnosis

When the Software-Configured Breadboard's verify step finds a problem, it reports
which component failed but not what is wrong with it or what to do. This adds a
plain-language explanation under each verify line, so a student can fix common
assembly mistakes without asking a TA.

It is rule-based. Every decision is a measurement compared with a threshold, and
every explanation is a fixed sentence with the part, value and hole numbers filled
in. There is no AI or machine learning anywhere in it.

## Try it without a board

**The real ALICE, with a simulated board:**

    python alice_sim.py

This opens ALICE itself, with the same windows and buttons, connected to a fake Red3
board. It finds the "Python UI" folder on its own (or asks), or you can pass the path:
`python alice_sim.py "C:\path\to\Python UI"`. A "Simulated Board" window opens next to it:

1. Click "Load demo circuit", or Browse to your own netlist in ALICE.
2. Pick what is wrong with each part (backwards, missing, wrong value, ...).
3. Click "Schematic Vs BB" in ALICE.

Only one ALICE function is replaced: `Get_Data()`, which normally reads the scope
over USB. It returns the voltages a real board would read for the fault you picked
(models in `sim/board_physics.py`). Every measurement, pass/fail decision and printed
line comes from ALICE's own unchanged code. `python alice_sim.py --original` shows
the board software as it is today, with no diagnosis. Your files are not changed;
the diagnosis is added in memory. Simulated results are logged to
`scb_readings_log_SIMULATED.jsonl`, separate from the real log.

**Quick tester in the browser:** `python app.py` opens http://localhost:8000. Type
in readings directly, see the board line next to the diagnosis, and score all 39
simulated cases.

## What a student sees

Today:

```
Q1 Found Open, Expected 2N3904
```

With the diagnosis:

```
Q1 Found Open, Expected 2N3904
   >> Q1 is in backwards: the collector and emitter are swapped.
   >> Fix: Turn it around. Make sure the emitter goes in TL12, the base in
           TL11 and the collector in TL10. On a 2N3904, with the flat face
           toward you and the legs pointing down, the legs are emitter,
           base, collector from left to right. Then run verify again.
   >> Still failing? Push the collector leg in firmly; it may not be
                     making contact.
```

It also catches faults the board currently passes:

```
D1 Verified at TR4 TR6
   !! Marked Verified, but this is not right.
   >> D1 is in backwards.
   >> Fix: Turn it around: the end with the stripe (the cathode) goes in
           TR6, and the other end (the anode) in TR4. Then run verify again.
```

Correct parts print nothing extra.

## What it can tell apart

| Part | Fault | Recognised by |
| --- | --- | --- |
| Transistor | In backwards | Junction present, gain under 20 (a working 2N3904 reads over 100) |
| Transistor | Wrong type (PNP for NPN or the reverse) | Working junction of the opposite polarity to the part in the circuit |
| Transistor | Legs in the wrong holes | Opposite-polarity junction that does not conduct |
| Transistor | Collector not connected | Junction present, gain 1 or less |
| Transistor | Collector-emitter short | Passes the on-test but does not switch off |
| Transistor | Low gain | Conducts, but not enough to pass |
| Resistor | Wrong value | Outside 10%; names the colour bands it needs and the value fitted |
| Resistor | Multiplier band misread | Off by exactly 10x or 100x |
| Resistor | Short | Near zero ohms |
| Capacitor | Wrong value or code misread | Off by 10x: names both 3-digit codes, such as 103 vs 104 |
| Capacitor | Slightly out | 10 to 25% off: may just be a 20% part |
| Capacitor | Short | Far above expected |
| Diode | In backwards | Conducts the wrong way |
| Diode | Short | Conducts both ways |
| Any | Missing, loose leg, wrong hole or dead | No connection at all |

Some causes produce identical readings. A missing part, a loose leg, a leg in an
empty hole and a dead part all read as no connection. In those cases it names all
of them in the order to check, and marks itself low confidence instead of guessing.

## Quick start

Needs Python 3.8 or newer. The diagnosis itself uses only the standard library;
the integration test also needs numpy, which the board software already uses.

**Run the tests, no board needed** (from this folder):

```
python -m unittest discover -s tests
python run_cases.py
python integration\test_integration.py "<bundle>\Python UI\Cross_point_SCB_M.py"
```

**Add it to the board software:**

```
python integration\apply_patch.py "<bundle>\Python UI\Cross_point_SCB_M.py"
```

Then run ALICE as usual. Add `--undo` to restore the original, or `--diff` to see
the changes without writing anything.

**Test it on the real board:** see `HARDWARE_TEST.md`.

## Files

| File | What it is |
| --- | --- |
| `scb_diagnose.py` | The diagnosis. One file, no dependencies. Thresholds are at the top. |
| `integration/apply_patch.py` | Adds the diagnosis to `Cross_point_SCB_M.py` |
| `integration/Cross_point_SCB_M.diagnosis.patch` | The exact changes, for review |
| `integration/test_integration.py` | Runs the board's real verify code, patched, with the hardware mocked |
| `tests/test_scb_diagnose.py` | Unit tests: one per rule and per threshold edge |
| `run_cases.py` | Scores the diagnosis against a file of cases with known causes |
| `cases/simulated.jsonl` | 39 simulated faults and correct builds |
| `sim/` | Reproduces the board's test circuits to make simulated readings |
| `tools/label_log.py` | Turns logged board results into labelled cases |
| `tools/calibrate.py` | Checks the thresholds against real readings |
| `HARDWARE_TEST.md` | Step-by-step procedure for testing on the board |

## What the patch changes

58 added lines, nothing removed or altered, all marked `SCB-DIAGNOSIS`:

- `VerifyDiode2` and `VerifyBJT` keep the voltages they already measure, which
  they currently discard after deciding pass or fail.
- `ScanDev2` and `ScanTrans3` print the explanation under each verify line.
- Every verify result is appended to `scb_readings_log.jsonl` with its raw
  readings. This is how real test cases are collected.

The board's own pass/fail decisions are not changed. Where the diagnosis disagrees
with a "Verified", it prints `!!` rather than overriding the board. If
`scb_diagnose.py` is missing or fails, verify runs exactly as before.

## Issues found in the existing verify code

Found while reading `Cross_point_SCB_M.py` (September 2026 bundle). None is
confirmed on hardware yet; `HARDWARE_TEST.md` covers the first four.

| Where | What happens | Effect | Checked by |
| --- | --- | --- | --- |
| `ScanTrans3`, line 7727 | A transistor passes if its gain is over 10. The polarity it found is printed but never compared with the part in the circuit. | A 2N3906 fitted for a 2N3904 shows "PNP Verified". | Running the board's code |
| `VerifyBJT` lines 8428-8452, `ScanTrans3` | The off-test result (`QOff`) is computed but not used in the pass/fail decision. | A transistor with collector shorted to emitter shows "Verified". | Running the board's code |
| `ScanDev2`, lines 7584-7589 | A diode check of -1 (right way round) and +1 (backwards) both print Verified. | A backwards diode shows "Verified". | Running the board's code |
| `UnitConvert` (Alice-universal-alpha.pyw, line 1019) | Has no `p` (pico) and cannot read `Meg`. `ScanDev2` then uses 0 as the expected value. | Any picofarad capacitor, or a resistor written `1Meg`, always fails. | Running the board's code (picofarad case) |
| `VerifyBJT`, PNP off-test | Requires the base reading to exceed `VOpenCircuit`, the voltage an unconnected scope input reads (2.4 V by default). The PNP base drive is 1.0 V. | If the board measures anything near the default, the PNP off-test cannot pass. Harmless while the result is unused; matters if the second issue is fixed. | Reading the code |
| `VerifyDiode2` | The pass levels assume a silicon diode's 0.6 V drop within a +/-2 V test signal. | LEDs (1.8 to 3 V drop) should always read "Found Open". | Reading the code |

"Running the board's code" means `integration/test_integration.py` executed the
board's own functions with simulated scope readings and got the result shown.

Each is a few lines to fix in the board's own logic. That is a decision for the
code's owner, so this project reports them rather than changing them.

## Limits

- **Thresholds are not yet calibrated.** They come from the verify source code
  and simulated readings. One value is assumed rather than read from the code or
  schematic: the 270 ohm collector test resistor, taken from `VerifyBJT`'s PNP
  formula. Run `tools/calibrate.py` on real readings before relying on them.
- **Red3 hardware only.** Red2 boards use different, simpler checks.
- **BJTs, resistors, capacitors and diodes only.** No MOSFETs (such as the CD4007)
  or ICs. Parts the diagnosis does not cover print nothing extra.
- **Electrolytic polarity** cannot be detected: this test does not see it.
- **One fault per part.** Each part is tested on its own, so faults in different
  parts do not interfere, but two faults in the same part show as whichever
  dominates the readings.
- **Pinout hints** are given only for TO-92 parts whose pinout is standard
  (2N3904, 2N3906, PN2222A, PN2907A, 2N4401, 2N4403, BC547/548/549, BC557/558).
  Other parts are still diagnosed, without the pinout sentence.

## How it has been checked

| Check | Count | What it shows | What it does not show |
| --- | --- | --- | --- |
| Unit tests | 48 | Each rule fires where it should, including either side of each threshold | Anything about real hardware |
| Simulated cases | 39 | Every fault's true cause is named; nothing wrong at high confidence; no false alarms | Real accuracy: the cases come from the same assumptions as the rules |
| Integration test | 13 | The patch works inside the board's real verify code; board lines are unchanged; nothing breaks without `scb_diagnose.py` | That real hardware produces these readings |
| Hardware test | not yet run | Real accuracy and correct thresholds | |

## Earlier approach: a language model

Before this, the project tested whether a language model could diagnose the same
faults. On 12 simulated faults, a small local model
named the right cause 3 to 4 times at best, and was confidently wrong 3 to 9 times
depending on how much context it was given. It reliably handled only faults whose
answer was already printed in the board's message. The fault list is finite and
the readings are numbers, so rules were simpler, more accurate and fully
predictable, and the language model was dropped on the advisor's direction.
