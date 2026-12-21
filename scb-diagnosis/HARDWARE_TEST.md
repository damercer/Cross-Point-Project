# Testing on the real board

Everything so far was tested on simulated readings. This procedure replaces them
with real ones, checks the thresholds, and measures how often the diagnosis names
the right cause on real faults. One full pass takes about an hour.

## 1. Set up (once)

1. In PowerShell, from the `scb-diagnosis` folder:

   ```
   python integration\apply_patch.py "<bundle>\Python UI\Cross_point_SCB_M.py"
   ```

   This saves the original as `Cross_point_SCB_M.py.before-diagnosis`, adds the
   diagnosis, and copies `scb_diagnose.py` into `Python UI`. To remove it again,
   run the same command with `--undo`.

2. Start ALICE as usual from the `Python UI` folder:
   `python Alice-universal-alpha.pyw`

3. The board must be a Red3. The diagnosis is only added to the Red3 checks.

## 2. Build a test circuit

Any circuit containing at least one 2N3904, one 10k resistor, one 100nF ceramic
capacitor (marked 104) and one 1N4148 diode. Draw it in LTspice with the board
symbols and set it up as in `How-to-use-auto-placer.pdf`. Verify tests each part
on its own, so the circuit does not need to do anything useful.

## 3. Baseline: everything correct

Run **Schematic Vs BB** three times with every part fitted correctly. Every line
should read Verified with nothing printed under it. Then record those as correct:

```
python tools\label_log.py "<bundle>\Python UI\scb_readings_log.jsonl" --all ok
```

If any `>>` lines appear on a correct build, that is a false alarm. Note the part
and keep the log before going further.

## 4. Fault runs

For each row: make the fault, run verify once, then run

```
python tools\label_log.py "<bundle>\Python UI\scb_readings_log.jsonl"
```

and pick the cause you actually made. Undo the fault before the next row. Do each
row three times, reseating the part between runs.

| Part | Fault to make | Board prints today | Diagnosis should say |
| --- | --- | --- | --- |
| 2N3904 | Turn it 180 degrees | Found Open | in backwards |
| 2N3904 | Fit a 2N3906 instead | **PNP Verified** | wrong type (with `!!`) |
| 2N3904 | Shift the whole part one hole over | Found Open | legs not where expected |
| 2N3904 | Pull the base leg out | No Transistor Found | no junction, lists all causes |
| 2N3904 | Remove it | No Transistor Found | no junction, lists all causes |
| 2N3904 | Pull the collector leg out | Found Open | collector not connected |
| 2N3904 | Wire across the collector and emitter columns (see note) | **NPN Verified** | does not switch off (with `!!`) |
| 10k | Fit a 1k (brown-black-red) | R1 = 1.00 k | ten times, third colour band |
| 10k | Fit a 4.7k | R1 = about 4.7 k | wrong value, names 4.7k |
| 10k | Pull one leg out | R1 = (huge) | no connection |
| 10k | Remove it | R1 = (huge) | no connection |
| 10k | Wire across its two columns | R1 = (near 0) | joined directly |
| 100nF | Fit a 10nF (103) | C1 = about 10 nF | wrong value, 103 vs 104 |
| 100nF | Pull one leg out | C1 = (near 0) | almost no capacitance |
| 1N4148 | Turn it around | **D1 Verified** | in backwards (with `!!`) |
| 1N4148 | Pull one leg out | Found Open | no diode response |
| 1N4148 | Wire across its two columns | Found Open | conducts both ways |

The rows in bold are where the board itself gives the wrong answer today. They
are the most important to confirm.

**Note on the transistor short:** with collector and emitter wired together, the
transistor test pushes roughly twice its normal current through the board's
emitter driver. Check with your advisor before running that row. The resistor and
diode shorts are driven through 33k and 3.9k test resistors and draw well under
1 mA.

## 5. Score and calibrate

```
python run_cases.py cases\real.jsonl
python tools\calibrate.py
```

`run_cases.py` lists every case and the totals. `calibrate.py` shows where the
real readings fall against each threshold and flags any that real parts land on
the wrong side of.

If a threshold is flagged, change it in the `TUNABLES` section at the top of
`scb_diagnose.py`, then:

1. rerun `python -m unittest discover -s tests`. A threshold test may now fail;
   update it to the new value, which records the change.
2. rerun `python run_cases.py cases\real.jsonl`
3. copy the new `scb_diagnose.py` into `Python UI` (the patch script copies it
   only once)

## 6. What counts as done

- Correct builds show nothing under the verify line: no false alarms.
- For every fault, the true cause is among the causes the diagnosis names.
- Nothing is wrong at high confidence.
- Each bold row above is confirmed or ruled out on hardware.

## If something looks wrong

Keep `scb_readings_log.jsonl`. It has the raw readings behind every result, which
is what is needed to fix a threshold.
