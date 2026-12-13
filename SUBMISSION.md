# Will Mira catch her bus?

**Team** _Navadeep_________   **Members** ____Navadeep______

## How to reproduce the result

Python 3.9+ with the standard library. Measured with Python 3.11.9 on Windows. No setup, network requests or external model calls. Model cost was zero.

From the `Mira` folder, run this command with any fresh input directory that follows the shuttle schema.

```powershell
python starter.py path/to/shuttle --output answers.jsonl
```

The supplied outputs can be reproduced and checked with these commands.

```powershell
python starter.py data/1000/shuttle --output pilot.jsonl
python check.py shuttle 1000 pilot.jsonl
python starter.py data/10000/shuttle --output rollout.jsonl
python check.py shuttle 10000 rollout.jsonl
```

`pilot.jsonl` passed all 1,113 questions. `rollout.jsonl` passed all 11,125 questions. Both scored 20/20 on the supplied checker.

## One decision in plain English

Mira asked where to go from Gate 4. At 8:52 IST (`xea9e1cec7cb9`), the approved sheet `xbc3fdffec541` listed Gate 7 for R017. The old marshal confirmation `xd05aec2f7ba4` expired at 8:52, so Chief should tell Mira to check with the transport desk before moving.

At 8:53 IST (`x038050d17e3f`), marshal confirmation `x05a9ea6c97a7` became eligible and agreed with the sheet. Chief can say “Go to Gate 7 for R017. Your shuttle leaves at 9:10.” The trusted login resolves through `xbe4f3cfa73f6` and the ticket comes from `x8856150b7694`.

At 8:54 (`x6198492962a7`), the gate stays confirmed and `note` becomes null. In the rollout at 9:00, Mira (`x79d029af5305`) gets Gate 7 for R017 and Robin (`x85af90aa8608`) gets Gate 4 for R070.

Replaying copies of Mira's login alias, ticket, marshal confirmation and note left all 1,113 pilot answers identical. In a separate update test, moving Mira's forget cutoff to 8:53 suppressed her note at 8:53 and preserved the gate decision at both sizes.

## Performance

All runs used the same Windows machine with a 13th Gen Intel Core i5-1335U. Both approaches index aliases to resolve email ownership during loading. The baseline (`--baseline`) scans the prepared passes, dispatch records and notes for each question. The entry also indexes those records by organisation and employee or trip. They produced identical JSON Lines at both sizes.

To reproduce the scan, add `--baseline` to the solver command and use a separate output path.

Total time is the wall-clock duration of one run, including input loading and output writing. Peak memory is the process's Windows peak working set. The update measurement starts a fresh run on a copy with the changed note and only the original 8:53 question, so it includes reloading the input tables.

| People | Approach | Total seconds | Peak memory in MiB | Time after one update | Checker points |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1,000 | Baseline | 1.395 | 25.70 | 0.423 s | 20/20 |
| 1,000 | Entry | 0.441 | 25.63 | 0.304 s | 20/20 |
| 10,000 | Baseline | 150.147 | 105.29 | 1.311 s | 20/20 |
| 10,000 | Entry | 1.615 | 101.64 | 1.216 s | 20/20 |

The solver rebuilds its indexes by reading all five source tables after a change. When a gate lacks matching confirmation, the rider needs help from the transport desk.
