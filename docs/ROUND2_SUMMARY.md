# Round 2: tuning Gurobi per problem on 206 problems from MIPLIB and Distributional MIPLIB

Draft, 2026-12-15. All numbers are measured, unless a sentence says "interpretation". In every table, lower is
better, and a value in **bold** has a 95% interval that excludes zero.

## 1. Summary

We ran a second round on 206 new problems: 90 from MIPLIB 2017 and 116 from Distributional MIPLIB, which labels
each problem with its application. Seven tuning methods ran on every problem, each with at most 15 test solves
("probes") on 3 seeds. Every chosen setting was then tested on 8 new seeds.

- **Hard problems (157):** every method clearly beats Gurobi's defaults, by 11-18%. "Screen, then LLM" is the
  best method (-17.7%). It is clearly better than the screen alone and than random search, but it cannot be told
  apart from SMAC (-16.6%).
- **Easy problems (49):** the gains are 5-16%, and most differences between methods are within the noise.
  "Screen, then LLM" has the best result after the retest (-14.5%), and it is clearly better than the screen alone.
- **The LLM adds something beyond Gurobi's recommended settings** on both tracks: "screen, then LLM" beats the
  screen alone by 3.9 PDI points on hard problems and by 10.6 s on easy ones.
- **The two new LLM methods do not beat the existing ones.** Proposing 3 settings per round, and letting the LLM
  narrow the search for SMAC, both perform like the LLM alone and like SMAC.
- **The kind of problem matters more than the method.** Exam scheduling gains 24-30% with every method, and
  network design at most 6%. The LLM methods stand out on power-grid switching, vertex cover and set covering;
  SMAC stands out on item placement. These groups have 4-8 problems each, so they are first signs.

## 2. What is new in this round

- **A corrected LLM agent.** We read the LLM's reasoning from round 1 and fixed what slowed it down or misled it:
  it now chooses and tests a setting in one step, it sees the model's structure from the start, its reasoning is
  kept when a reply is cut off, each test reports seed by seed how the setting compares with the defaults, and
  the parameter list states Gurobi's default of each parameter. Replies may be 16384 tokens long (8192 before).
- **Two new LLM methods:**
  - **LLM, 3 settings per round:** the LLM proposes up to 3 settings at a time, and they are tested in parallel.
  - **LLM narrows, SMAC searches:** the LLM picks 2-5 parameters and the values worth trying, once. SMAC then
    searches only that space.
- **More varied problems,** as suggested: Distributional MIPLIB adds 12 named applications (section 3).

Because the agent changed, the LLM results of round 1 and round 2 should not be compared directly.

## 3. Setup

### Problems

| Source | Hard track | Easy track |
|---|---|---|
| MIPLIB 2017 (new problems, not used in round 1) | 80 | 10 |
| Distributional MIPLIB | 77 | 39 |
| **Total** | **157** | **49** |

- **Tracks:** as in round 1. A hard problem is one where the defaults find a solution but do not prove it optimal
  within the limit; it is scored by the PDI over 300 s. An easy problem is solved by the defaults in 30-600 s; it
  is scored by the solve time, and an unsolved run counts as 1200 s.
- **Variable types:** hard track 53 pure binary, 59 binary + continuous, 45 general integer; easy track 31, 14
  and 4.

Distributional MIPLIB (Huang et al., 2024) applications, with the number of problems used:

| Code | Application | Hard | Easy |
|---|---|---|---|
| CA | Combinatorial auctions | 8 | 7 |
| EXAM | Course exam scheduling | 6 | |
| GISP | Generalized independent set | 8 | 8 |
| IP | Item placement | 8 | |
| LB | Load balancing | 1 | |
| MIRP | Maritime inventory routing | 2 | |
| MIS | Maximum independent set | 8 | 4 |
| MMCN | Middle-mile consolidation network design | 8 | 4 |
| MVC | Minimum vertex cover | 8 | 5 |
| SC | Set covering | 8 | 7 |
| SRPN | Seismic-resilient pipe network planning | 8 | 4 |
| WF_OTS | Wildfire-aware optimal transmission switching (power grid) | 4 | |

### Methods

| Method | How it chooses | Probes |
|---|---|---|
| Screen alone | the defaults plus 8 single-parameter changes recommended by Gurobi | 9 |
| LLM alone | the LLM chooses each next setting from the results so far | up to 15 |
| Screen, then LLM | the LLM starts from the screen's 9 results and chooses up to 6 more | up to 9 + 6 |
| LLM, 3 settings per round (new) | as the LLM alone, but up to 3 settings per round | up to 15 |
| LLM narrows, SMAC searches (new) | the LLM picks the parameters and values once; SMAC searches them | 15 |
| Random search | random settings of 1-6 parameters, no feedback | 15 |
| SMAC | a standard model-based tuner over all 15 parameters | 15 |

As in round 1, every probe solves a setting on seeds 5, 6 and 7, and each method makes two choices:

- **3-seed choice:** the setting with the best mean on the probe seeds.
- **Retest choice:** the method's 3 best settings and the defaults are solved on 3 more seeds (8, 9, 10), and the
  best of those is chosen.

Every choice and the defaults were then solved on 8 new seeds (1-4 and 11-14). All 26,368 final solves have a
result. The LLM is Qwen3.8-27B, as in round 1.

## 4. Results

"Mean" is the plain mean over problems, after averaging each problem over its 8 seeds. "Change" is the geometric
mean of each problem's ratio to the defaults, so every problem counts the same. "Better / worse" counts problems
that changed by more than 5%.

### 4.1 Hard problems (157; PDI over 300 s)

| Method | Mean, 3-seed choice | Change | Better / worse | Mean, retest choice | Change | Better / worse |
|---|---|---|---|---|---|---|
| Defaults | 128.8 | | | | | |
| Defaults, second run | 128.9 | +0.1% | 0 / 1 | | | |
| Screen alone | 115.8 | -12.9% | 85 / 7 | 115.8 | -12.7% | 82 / 5 |
| LLM alone | 114.3 | -14.6% | 84 / 6 | 114.8 | -13.9% | 75 / 2 |
| Screen, then LLM | 111.9 | -17.7% | 95 / 8 | 112.0 | -17.6% | 95 / 4 |
| LLM, 3 settings per round | 113.3 | -15.9% | 88 / 9 | 115.7 | -12.5% | 66 / 4 |
| LLM narrows, SMAC searches | 114.1 | -14.4% | 73 / 6 | 115.0 | -13.7% | 68 / 4 |
| Random search | 116.8 | -11.1% | 82 / 8 | 116.1 | -12.8% | 81 / 8 |
| SMAC | 112.9 | -16.6% | 82 / 10 | 114.6 | -14.4% | 76 / 6 |

Every method is clearly better than the defaults, with both choices: the mean differences are between -12.0 and
-16.9 PDI points, and every 95% interval excludes zero.

### 4.2 Easy problems (49; solve time in seconds)

| Method | Mean, 3-seed choice | Change | Better / worse | Mean, retest choice | Change | Better / worse |
|---|---|---|---|---|---|---|
| Defaults | 176.0 | | | | | |
| Defaults, second run | 176.0 | +0.0% | 0 / 0 | | | |
| Screen alone | 170.7 | -4.6% | 29 / 9 | 162.8 | -7.4% | 26 / 7 |
| LLM alone | 164.5 | -7.1% | 29 / 11 | 155.3 | -10.6% | 27 / 5 |
| Screen, then LLM | 159.8 | -11.2% | 32 / 11 | 152.2 | -14.5% | 30 / 6 |
| LLM, 3 settings per round | 159.2 | -10.1% | 27 / 12 | 164.5 | -7.0% | 17 / 3 |
| LLM narrows, SMAC searches | 144.4 | -12.7% | 24 / 5 | 152.7 | -12.3% | 20 / 2 |
| Random search | 146.7 | -16.4% | 31 / 5 | 158.4 | -12.2% | 22 / 7 |
| SMAC | 159.5 | -10.6% | 10 / 4 | 157.1 | -9.8% | 9 / 4 |

On this track, not every method is clearly better than the defaults. Mean difference to the defaults in seconds,
with its 95% bootstrap interval over problems:

| Method | 3-seed choice | Retest choice |
|---|---|---|
| Screen alone | -5.3 [-21.8, +13.9] | -13.3 [-30.2, +4.7] |
| LLM alone | -11.5 [-33.8, +12.1] | **-20.7 [-39.8, -1.5]** |
| Screen, then LLM | -16.2 [-35.1, +4.4] | **-23.9 [-41.8, -4.7]** |
| LLM, 3 settings per round | -16.9 [-45.3, +19.1] | -11.5 [-29.0, +5.8] |
| LLM narrows, SMAC searches | **-31.6 [-50.9, -15.2]** | **-23.4 [-39.1, -10.6]** |
| Random search | **-29.3 [-48.4, -12.5]** | **-17.6 [-33.9, -0.7]** |
| SMAC | -16.5 [-41.6, +3.9] | **-18.9 [-42.6, -1.9]** |

### 4.3 Direct comparisons between methods

Mean difference between two methods (first minus second), with its 95% bootstrap interval over problems. A
negative value means the first method is better.

**Hard track (PDI points):**

| Pair | 3-seed choices | Retest choices |
|---|---|---|
| Screen, then LLM − screen alone | **-3.8 [-5.4, -2.3]** | **-3.9 [-5.5, -2.4]** |
| Screen, then LLM − random search | **-4.9 [-8.9, -1.1]** | **-4.1 [-7.8, -0.7]** |
| Screen, then LLM − LLM alone | -2.4 [-4.8, +0.2] | **-2.8 [-5.3, -0.2]** |
| Screen, then LLM − SMAC | -1.0 [-4.8, +2.7] | -2.6 [-6.1, +0.8] |
| LLM alone − SMAC | +1.4 [-1.9, +4.6] | +0.1 [-2.8, +3.0] |
| LLM alone − random search | -2.5 [-6.0, +0.7] | -1.3 [-4.6, +1.7] |
| LLM narrows, SMAC searches − SMAC | +1.2 [-2.4, +4.7] | +0.4 [-2.9, +3.7] |
| LLM narrows, SMAC searches − LLM alone | -0.2 [-3.2, +2.9] | +0.3 [-2.4, +3.1] |
| LLM, 3 settings per round − LLM alone | -1.0 [-3.1, +1.2] | +0.9 [-1.5, +3.4] |
| SMAC − random search | -3.9 [-7.8, +0.1] | -1.5 [-5.2, +2.3] |

**Easy track (seconds):**

| Pair | 3-seed choices | Retest choices |
|---|---|---|
| Screen, then LLM − screen alone | -10.9 [-23.8, +0.8] | **-10.6 [-16.3, -5.5]** |
| Screen, then LLM − random search | +13.1 [-8.3, +38.0] | -6.3 [-19.3, +8.6] |
| Screen, then LLM − LLM alone | -4.7 [-18.7, +8.9] | -3.1 [-12.6, +7.5] |
| Screen, then LLM − SMAC | +0.3 [-30.2, +38.0] | -4.9 [-30.0, +24.3] |
| LLM alone − SMAC | +5.0 [-28.1, +46.9] | -1.8 [-26.9, +28.6] |
| LLM alone − random search | +17.9 [-2.5, +45.1] | -3.2 [-15.3, +9.4] |
| LLM narrows, SMAC searches − SMAC | -15.1 [-36.0, +7.0] | -4.4 [-24.6, +21.2] |
| LLM narrows, SMAC searches − LLM alone | -20.1 [-46.1, +0.7] | -2.6 [-20.6, +13.4] |
| LLM, 3 settings per round − LLM alone | -5.4 [-31.6, +20.2] | +9.2 [-8.2, +27.6] |
| SMAC − random search | +12.8 [-9.6, +34.9] | -1.4 [-30.5, +21.8] |

These are 40 comparisons. With that many, one or two may exclude zero by chance.

### 4.4 Hard problems per application

Change against the defaults (geometric mean, retest choices). LB and MIRP have only 1 and 2 problems and are
shown for completeness.

| Application | n | Screen alone | LLM alone | Screen, then LLM | LLM, 3 per round | LLM narrows, SMAC | Random search | SMAC |
|---|---|---|---|---|---|---|---|---|
| MIPLIB | 80 | -12% | -13% | -14% | -12% | -12% | -13% | -16% |
| CA | 8 | -8% | -6% | -10% | -4% | -5% | -8% | -5% |
| EXAM | 6 | -29% | -24% | -30% | -25% | -30% | -27% | -29% |
| GISP | 8 | -10% | -9% | -23% | -12% | -13% | -16% | -19% |
| IP | 8 | -7% | -15% | -17% | -10% | -15% | -15% | -32% |
| LB | 1 | -28% | 0% | -19% | +7% | +13% | -29% | +13% |
| MIRP | 2 | -14% | -11% | -29% | -26% | +5% | -21% | -4% |
| MIS | 8 | -19% | -11% | -20% | -22% | -9% | -11% | -8% |
| MMCN | 8 | -3% | -5% | -6% | -3% | -2% | 0% | +1% |
| MVC | 8 | -8% | -11% | -22% | -8% | -2% | -7% | -2% |
| SC | 8 | -7% | -10% | -18% | -5% | -17% | -8% | -5% |
| SRPN | 8 | -14% | -12% | -14% | -17% | -29% | -14% | -7% |
| WF_OTS | 4 | -33% | -63% | -65% | -38% | -47% | -17% | -38% |

The easy track has only 4-8 problems per application, and one problem can move a group by tens of percent
(section 6), so its per-application table is not shown.

### 4.5 Hard problems per variable type

| Variable type | n | Screen alone | LLM alone | Screen, then LLM | LLM, 3 per round | LLM narrows, SMAC | Random search | SMAC |
|---|---|---|---|---|---|---|---|---|
| Pure binary | 53 | -13% | -11% | -19% | -13% | -10% | -10% | -11% |
| Binary + continuous | 59 | -11% | -17% | -17% | -12% | -15% | -15% | -18% |
| General integer | 45 | -15% | -13% | -17% | -13% | -16% | -14% | -14% |

### 4.6 How the LLM methods ran

- **Fewer replies.** The LLM alone needed a median of 8 replies per problem (about 32 in round 1), because it now
  chooses and tests a setting in one step.
- **Less time.** An LLM-alone run of a batch of 10 problems took 1.9-5.6 h, with a median of 2.6 h (2.5-6.0 h and
  a median of 3.6 h in round 1).
- **The LLM's narrowing was consistent.** It gave a valid search space for all 206 problems. It chose `MIPFocus`
  for 204 of them, `Cuts` for 195 and `Heuristics` for 180, and 4 parameters in total in 159 cases.

## 5. Interpretation

These are interpretations of the results. The per-application groups have 4-8 problems, so they are first signs.

- **The LLM is most useful on top of Gurobi's recommended settings.** "Screen, then LLM" is clearly better than
  the screen alone on both tracks, and on hard problems it is also clearly better than the LLM alone (retest
  choice). Starting from 9 well-chosen results seems to help the LLM more than its own first probes do.
- **The two new methods do not help.** Testing 3 settings per round, and narrowing the search for SMAC, give the
  same results as the LLM alone and as SMAC (Table 4.3). Narrowing does make SMAC useful on easy problems, where
  it is clearly better than the defaults with both choices, and SMAC alone is only with the retest choice.
- **The kind of problem matters more than the method.** Exam scheduling gains 24-30% with every method, and
  network design (MMCN) between 6% and nothing.
- **Where the LLM stands out:** power-grid switching (WF_OTS: -63% and -65% for the two LLM methods, -38% for SMAC,
  -17% for random search), and "screen, then LLM" on vertex cover (-22% against -2% for SMAC), set covering (-18%
  against -5%) and pure binary problems in general (-19% against -10 to -13% for every other method).
- **Where SMAC stands out:** item placement (-32%, against -17% for the best LLM method).
- **The retest matters on easy problems, as in round 1.** With the 3-seed choice, only two methods are clearly
  better than the defaults there; with the retest choice, five are.
- **Round 1's pattern for pure binary problems did not repeat.** In round 1, pure binary hard problems gained the
  most with every method. Here the three variable types gain about the same (10-19%).

## 6. Odd results, explained

- **Easy maximum-independent-set problems: three methods are 83-84% slower than the defaults.** On 2 of the 4
  problems, the screen, the LLM alone and "screen, then LLM" all chose the same single-parameter setting. It was
  better on the 6 probe and retest seeds. On the 8 final seeds it was sometimes much slower: on one problem, 1
  seed took 420 s instead of about 35 s; on the other, 4 seeds took 350-510 s instead of about 45 s. This is seed
  noise with a heavy tail, which 6 seeds did not show.
- **13 of the 80 MIPLIB hard problems give no signal:** the defaults score the maximum PDI of 300 on all 8 final
  seeds, so the gap never drops below 100%. It was 6 of 50 in round 1. None of the 77 Distributional MIPLIB hard
  problems behaves this way.
- **One final solve ended at once with status "infeasible"** (`bley_xs1noM`, SMAC's 3-seed choice, one seed). It
  is scored as the maximum PDI of 300. It is 1 of 26,368 final solves.

## 7. Limitations

- 157 hard and 49 easy problems. On the easy track, most intervals are still wide.
- 4-8 problems per application: differences between applications are first signs, not proofs.
- The Distributional MIPLIB problems are the first ones of each test file, not a random sample of the dataset.
- On Distributional MIPLIB, "hard" means not solved by the defaults in 600 s; on MIPLIB, in 300 s.
- A few probe solves were lost to a cluster problem that is now fixed: 14 of 5,562 for the screen, 22 of 9,270
  for random search, 29 of 9,270 for SMAC and 3 of 9,267 for "LLM narrows, SMAC searches", mostly on Distributional
  MIPLIB. On about 10 problems, SMAC's first probe (the defaults) counted as failed. The final tests are complete.
- One LLM (Qwen3.8-27B) and one prompt. The LLM results of the two rounds are not directly comparable.

## 8. Data

- `results/batches/final_solves.csv`: every final-test solve of both rounds, one row per solve (35,968 rows).
- `results/batches/choices.csv`: the setting each method chose for each problem.
- `python scripts/summarize_results.py --round 2` prints the tables of section 4.
