# Round 2: summary of results

Draft, 2026-12-12. All numbers are measured, unless a sentence says "estimate" or "interpretation". They come
from `results/batches/final_solves.csv` and were computed with `scripts/summarize_results.py --round 2`.

## 1. What changed since round 1

- **The LLM agent was fixed** after reading its traces from round 1. It now sets and tests a configuration in one
  call, gets the model's structure up front, keeps its reasoning when a reply is cut off, gets per-seed
  comparisons in numbers, and sees Gurobi's default of each parameter. The reply limit is 16384 tokens.
- **Two new LLM methods:**
  - **C, several settings per round:** the LLM proposes up to 3 configurations at once, and they are tested in
    parallel.
  - **B, LLM narrows, SMAC searches:** the LLM picks 2-5 parameters and their values once, and SMAC searches only
    that space.
- **More varied problems:** 90 new MIPLIB problems and 116 from Distributional MIPLIB (12 named applications),
  so 206 problems in total: 157 on the hard track and 49 on the easy track.
- Everything else is as in round 1: 15 probes on 3 seeds, a 3-seed choice and a retest choice per method, and a
  final test of every choice on 8 new seeds.

Because the agent's prompt and tools changed, round-2 LLM results should not be compared directly with round 1.

## 2. Hard problems (157; PDI over 300 s, lower is better)

"Change" is the geometric mean of each problem's ratio to the defaults, so every problem counts the same.
"Better / worse" counts problems that changed by more than 5%.

| Method | Mean, 3-seed choice | Change | Better / worse | Mean, retest choice | Change |
|---|---|---|---|---|---|
| Defaults | 128.8 | | | | |
| Defaults, second run | 128.9 | +0.1% | 0 / 1 | | |
| Screen alone | 115.8 | -12.9% | 85 / 7 | 115.8 | -12.7% |
| LLM alone (A) | 114.3 | -14.6% | 84 / 6 | 114.8 | -13.9% |
| **Screen, then LLM** | **111.9** | **-17.7%** | 95 / 8 | **112.0** | **-17.6%** |
| C, 3 per round | 113.3 | -15.9% | 88 / 9 | 115.7 | -12.5% |
| B, LLM narrows, SMAC | 114.1 | -14.4% | 73 / 6 | 115.0 | -13.7% |
| Random search | 116.8 | -11.1% | 82 / 8 | 116.1 | -12.8% |
| SMAC | 112.9 | -16.6% | 82 / 10 | 114.6 | -14.4% |

Direct comparisons (mean difference in PDI, 95% bootstrap interval over problems; negative means the first is
better):

| Pair | 3-seed choices | Retest choices |
|---|---|---|
| Screen, then LLM − screen alone | **-3.8** [-5.4, -2.3] | **-3.9** [-5.5, -2.4] |
| Screen, then LLM − SMAC | -1.0 [-4.8, +2.7] | -2.6 [-6.1, +0.8] |
| Screen, then LLM − random search | **-4.9** [-8.9, -1.1] | |
| LLM alone − SMAC | +1.4 [-1.9, +4.6] | +0.2 [-2.8, +3.0] |
| LLM alone − random search | -2.5 [-6.0, +0.7] | -1.4 [-4.6, +1.7] |
| B − SMAC | +1.2 [-2.4, +4.7] | +0.4 [-2.9, +3.7] |
| B − LLM alone | -0.2 [-3.2, +2.9] | +0.3 [-2.4, +3.1] |
| C − LLM alone | -1.0 [-3.2, +1.2] | +0.9 [-1.5, +3.4] |

**Reading:** every method beats the defaults by 11-18%. "Screen, then LLM" is the best method and the only one
that is clearly better than another method: it beats the screen alone (the LLM adds something beyond Gurobi's
recommended settings) and random search. Against SMAC, the difference is not clear. A, B, C and SMAC cannot be
told apart.

## 3. Easy problems (49; solve time in seconds, PAR2, lower is better)

| Method | Mean, 3-seed choice | Change | Better / worse | Mean, retest choice | Change | Better / worse |
|---|---|---|---|---|---|---|
| Defaults | 176.0 | | | | | |
| Defaults, second run | 176.0 | +0.0% | 0 / 0 | | | |
| Screen alone | 170.7 | -4.6% | 29 / 9 | 162.8 | -7.4% | 26 / 7 |
| LLM alone (A) | 164.5 | -7.1% | 29 / 11 | 155.3 | -10.6% | 27 / 5 |
| **Screen, then LLM** | 159.8 | -11.2% | 32 / 11 | **152.2** | **-14.5%** | 30 / 6 |
| C, 3 per round | 159.2 | -10.1% | 27 / 12 | 164.5 | -7.0% | 17 / 3 |
| B, LLM narrows, SMAC | 144.4 | -12.7% | 24 / 5 | 152.7 | -12.3% | 20 / 2 |
| Random search | 146.7 | -16.4% | 31 / 5 | 158.4 | -12.2% | 22 / 7 |
| SMAC | 159.5 | -10.6% | 10 / 4 | 157.1 | -9.8% | 9 / 4 |

Only two comparisons are clear on this track:

- Screen, then LLM − screen alone (retest choices): **-10.6 s** [-16.3, -5.5].
- LLM alone − defaults (retest choice): **-20.7 s** [-39.8, -1.5]. In round 1 the LLM alone gave no clear gain on
  easy problems.

All other pairs have intervals wider than ±20 s, so with 49 problems they cannot be told apart.

## 4. Which problems benefit

Change against the defaults, geometric mean, retest choices. Applications with fewer than 4 problems are left
out of the reading.

**Hard track, per application:**

| Application | n | Screen | A | Screen, then LLM | C | B | Random | SMAC |
|---|---|---|---|---|---|---|---|---|
| MIPLIB | 80 | -12% | -13% | -14% | -12% | -12% | -13% | -16% |
| CA | 8 | -8% | -6% | -10% | -4% | -5% | -8% | -5% |
| EXAM | 6 | -29% | -24% | -30% | -25% | -30% | -27% | -29% |
| GISP | 8 | -10% | -9% | -24% | -12% | -13% | -16% | -19% |
| IP | 8 | -7% | -15% | -18% | -10% | -15% | -15% | -32% |
| MIS | 8 | -20% | -11% | -20% | -22% | -9% | -11% | -8% |
| MMCN | 8 | -4% | -5% | -6% | -3% | -2% | 0% | +1% |
| MVC | 8 | -8% | -11% | -22% | -8% | -2% | -7% | -2% |
| SC | 8 | -7% | -10% | -18% | -5% | -17% | -8% | -5% |
| SRPN | 8 | -14% | -12% | -14% | -17% | -29% | -15% | -7% |
| WF_OTS | 4 | -33% | -64% | -65% | -38% | -47% | -17% | -38% |

**Hard track, per variable type:**

| Variable type | n | Screen | A | Screen, then LLM | C | B | Random | SMAC |
|---|---|---|---|---|---|---|---|---|
| Pure binary | 53 | -13% | -11% | -19% | -13% | -11% | -10% | -11% |
| Binary + continuous | 59 | -11% | -17% | -17% | -12% | -15% | -15% | -18% |
| General integer | 45 | -15% | -13% | -17% | -13% | -16% | -14% | -14% |

**What stands out (interpretation; 4-8 problems per application, so these are first signs):**

- **The kind of problem matters more than the method.** Some applications gain a lot for every method (EXAM about
  -25 to -30%), others almost nothing (MMCN about -5% to +1%).
- **The LLM helps most where structure matters.** On wind-farm problems (WF_OTS), the two LLM methods cut the PDI
  by 64-65%, against 38% for SMAC and 17% for random search. On vertex cover (MVC), set cover (SC) and GISP,
  "screen, then LLM" gains 18-24%, against 2-19% for SMAC.
- **SMAC wins on item placement (IP):** -32%, against -18% for the best LLM method.
- **On pure binary problems, "screen, then LLM" stands out** (-19%, against -10 to -13% for every other method),
  as in round 1.
- On the easy track (not shown), the groups have 4-10 problems and some swing by tens of percent because of one
  problem (section 5), so they are too small to read.

## 5. Odd results, explained

- **Easy MIS problems: three methods 84% slower than the defaults.** On two of the four problems, the screen, A and
  "screen, then LLM" all chose the same one-parameter screen setting (`Presolve=2` on one, `Method=2` on the other).
  It was good on the 6 probe and retest seeds, but on 3 of the 8 final seeds it took up to 10 times longer (for
  example 420 s instead of about 30 s). This is seed noise with a heavy tail, not a bug.
- **15 of the 80 new MIPLIB hard problems give no signal:** the defaults score the maximum PDI of 300 on all probe
  seeds, as 8 of 50 did in round 1. None of the Distributional MIPLIB hard problems does.

## 6. Running the round

- **Faster LLM:** a LLM-alone stage took 2-5.5 h per batch of 10 problems (4-6 h in round 1). The agent needed a
  median of 8 replies per run (about 32 in round 1).
- **B always found a valid space:** all 206 problems, 10 of them on the second try. It almost always chose `MIPFocus`
  (204 of 206), `Cuts` (195) and `Heuristics` (180), and 4 parameters in total in 159 of 206 cases.
- **A cluster problem was found and fixed:** 36 solves at 16 GB each asked for more memory than a job has, so
  Slurm held some solves back until our wall-clock limit killed them. Each solve now gets 8 GB (the largest used
  2.3 GB). The final tests that had failed were rerun; every final test now has all its solves.
- **Lost probe solves, left as they are (decided 2026-12-11):** screen 14 of 5,562, random search 22 of 9,270 and
  SMAC 29 of 9,270, mostly on Distributional MIPLIB. On about 10 problems, SMAC's defaults probe counted as failed.

## 7. Limitations

- 157 hard and 49 easy problems; on the easy track most intervals are still wide.
- 4-8 problems per application: differences between applications are first signs, not proofs.
- Distributional MIPLIB problems are the first ones of each test file, not a random sample of the dataset.
- On Distributional MIPLIB, "hard" means not solved by the defaults in 600 s (300 s for MIPLIB).
- One LLM (Qwen3.8-27B) and one prompt; round-1 and round-2 LLM results are not directly comparable.

## 8. Data

- `results/batches/final_solves.csv`: every final-test solve of both rounds (35,968 rows): round, track, batch,
  source, instance, application, variable type, method, configuration, seed, status, runtime, PDI, gap,
  objective and bound, nodes, work, time limit, and `score` (PDI on the hard track, PAR2 solve time on the easy
  track). Made by `scripts/export_results.py`.
- `results/batches/choices.csv`: the configuration each method chose, per problem (4,496 rows).
- `benchmarks/dmiplib/variable_types.csv`: variable types of the Distributional MIPLIB problems, counting binaries
  by their bounds, as MIPLIB's own table does (`scripts/dmiplib_variable_types.py`).
- All tables above: `python scripts/summarize_results.py --round 2` (and `--round 1` for round 1).
