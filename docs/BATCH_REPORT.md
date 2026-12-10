# Tuning Gurobi per problem: LLM against standard methods on 50 hard and 50 easy MIPLIB problems

Draft, 2026-12-10. All numbers are measured, unless a sentence says "estimate" or "interpretation".

## 1. Summary

We tuned Gurobi's parameters separately for 50 hard and 50 easy MIPLIB problems, with five methods: the LLM
alone, Gurobi's own recommended settings (the "screen"), the screen followed by the LLM, random search and SMAC.
Every method had at most 15 test solves ("probes"), each on 3 random seeds. Then we tested every chosen setting
on 8 new seeds.

- **Hard problems:** every method beat Gurobi's defaults, by 8-15%. The LLM tied SMAC, the best method. The LLM
  beat random search, and "screen, then LLM" beat the screen alone. Both differences are about 4 points of the
  score, with 95% intervals that exclude zero.
- **Easy problems:** the LLM alone gave no clear gain. The best methods were random search (23.5% faster) and the
  screen followed by the LLM (26.8% faster). Both needed a second test on new seeds (the "retest") to get there.
- **Seed noise decides the easy track.** On easy problems, the settings chosen after 3 seeds were 12-30% slower
  on new seeds than their probes promised. The retest brought this down to about 4% for most methods. On hard
  problems, the score was stable: the chosen settings lost only 1-7%.
- **Pure binary problems gained the most** on the hard track: 21-27% for the LLM and SMAC, against 4-5% for
  problems with general integer variables.

## 2. The question

A MIP solver such as Gurobi has many parameters. Their defaults are good on average, but one specific problem
can often be solved faster with other values. Finding those values takes test solves, and each test of a hard
problem takes minutes.

Standard tuning methods, such as random search and SMAC, treat the solver as a black box: they only see a score
per test. An LLM can read the problem's description and the solver's log, and it knows Gurobi's documentation.
So it might find good settings with fewer tests.

We ask two questions:

1. Can an LLM find better Gurobi parameters for one problem than simple or standard tuning methods, with the
   same number of tests, when the result is checked on new seeds?
2. Does the LLM add anything beyond the settings that Gurobi's own documentation recommends?

An earlier pilot on 5 easy problems could not answer this, because it had too few problems and too few test
seeds. This round has 100 problems and 8 test seeds.

## 3. Setup

### Problems

| Track | Candidates | Passed the selection run | Used | Pure binary / binary + continuous / general integer |
|---|---|---|---|---|
| Hard | 288 MIPLIB 2017 "hard" and "open" problems | 220 | 50 | 17 / 17 / 16 |
| Easy | 95 MIPLIB 2017 "easy" problems | 60 | 50 | 10 / 24 / 16 |

- **Selection run:** one solve with Gurobi's defaults. A hard problem passes when the defaults find a solution
  within 300 s but do not prove it optimal. An easy problem passes when the defaults prove it optimal in 30-600 s.
- **Categories** are the variable types, from MIPLIB's table of problems. "General integer" means the problem has
  at least one integer variable that is not 0/1. Problems were drawn at random within each category. The easy
  track has only 10 pure binary problems, because only 10 passed the selection run.

### Scores

- **Hard:** the primal-dual integral (PDI) over 300 s. It is the area under the curve of the gap between the
  best solution and the best bound, over time. The gap counts as 1 until a first solution and a bound exist. A
  setting that finds good solutions early and closes the gap fast gets a low PDI. Lower is better.
- **Easy:** the solve time until Gurobi proves the solution optimal, with a 600 s limit. A run that does not
  finish scores 1200 s, twice the limit (the usual "PAR2" rule). Lower is better.

Gurobi 11.0.1 runs with 1 thread. Gurobi's random seed changes its search path, so the same setting can take
quite different times on different seeds. This is why every test uses several seeds.

### Methods

Every method may change the same 15 Gurobi parameters (the list of the related paper GRIMIP, for example
`MIPFocus`, `Heuristics`, `Cuts`, `Presolve`, `Method`). A probe is one setting solved on seeds 5, 6 and 7; its
score is the mean of the 3. The first probe of every method is Gurobi's defaults.

| Method | How it chooses | Probes |
|---|---|---|
| Screen alone | the defaults plus 8 single-parameter changes recommended by Gurobi (below) | 9 |
| LLM alone | the LLM chooses each next setting from the results so far | up to 15 |
| Screen, then LLM | the LLM starts from the screen's 9 results and chooses up to 6 more | up to 9 + 6 |
| Random search | random settings of 1-6 parameters, no feedback | 15 |
| SMAC | a standard model-based tuner; it learns from the results so far | 15 |

The LLM decides when to stop, so it may use fewer than 15 probes. Random search and SMAC always use all 15.

**The screen** tries Gurobi's own advice. Gurobi's documentation recommends a few single parameter changes, each
for a stated situation. The screen tests the defaults and 8 of those changes. Each change touches one parameter
and leaves the others at their defaults:

| Setting | Gurobi's stated reason |
|---|---|
| `MIPFocus=1` | more interested in good feasible solutions |
| `MIPFocus=2` | the optimal solution is found easily; focus on the proof |
| `MIPFocus=3` | the objective bound moves very slowly |
| `Method=2` | the root relaxation is slow |
| `Heuristics=0.2` | find more solutions, at the cost of bound progress (the value 0.2 is our choice) |
| `Cuts=0` | very easy models can benefit from turning cuts off |
| `Cuts=2` | very difficult models can benefit from the "Aggressive" setting |
| `Presolve=2` | more presolve time can give a much tighter model |

All 9 settings run at the same time, and the screen alone keeps the best one. It uses no feedback and knows
nothing about the problem, so it shows how far the textbook advice gets without any search. "Screen, then LLM"
gives these 9 results to the LLM as its first 9 probes.

**The LLM** is Qwen3.8-27B with reasoning ("thinking") turned on. It receives the problem's features (sizes, and a
30 s run with the defaults) and the parameter list. In a loop, it sets parameters and calls a `probe` tool, which
returns the score on each seed and solver details (bounds, gap over time, when the first solution was found).
It ends by submitting one setting.

### Two choices per method

Each method makes two choices from its probes, and both go to the final test:

- **3-seed choice:** the setting with the best mean on seeds 5-7. For the LLM, the setting it submits.
- **Retest choice:** the method's 3 best settings and the defaults are solved again on 3 new seeds (8, 9 and 10).
  The best of those 4 on the new seeds is the retest choice; the defaults win ties.

The retest exists because picking the best of 15 noisy scores tends to pick a setting that was lucky on seeds 5-7.

### Final test

Every choice and the defaults were solved on **8 new seeds** (1-4 and 11-14). All solves of a group of 10
problems ran in one job on one machine, so that times are comparable. The defaults were run twice; the
difference between the two runs shows the timing noise of the machine. All 9600 final solves finished normally.

## 4. Results

### 4.1 Hard problems (PDI, lower is better)

"Mean" is the plain mean over the 50 problems, after averaging each problem over its 8 seeds. "Change" is the
geometric mean of each problem's ratio to the defaults, so every problem counts the same. "Better / worse" counts
problems that changed by more than 5%.

| Method | Mean, 3-seed choice | Change | Better / worse | Mean, retest choice | Change |
|---|---|---|---|---|---|
| Defaults | 159.0 | | | | |
| Defaults, second run | 159.0 | +0.1% | 0 / 1 | | |
| Screen alone | 147.1 | -8.4% | 17 / 1 | 147.7 | -8.0% |
| LLM alone | 143.4 | -11.6% | 16 / 2 | 143.7 | -11.6% |
| Screen, then LLM | 143.0 | -12.6% | 20 / 1 | 142.9 | -12.5% |
| Random search | 147.4 | -8.6% | 16 / 1 | 145.9 | -9.1% |
| SMAC | 141.6 | -14.5% | 20 / 0 | 142.5 | -13.6% |

For every method, the 95% interval of the difference to the defaults excludes zero.

### 4.2 Easy problems (solve time in seconds, lower is better)

| Method | Mean, 3-seed choice | Change | Better / worse | Mean, retest choice | Change | Better / worse |
|---|---|---|---|---|---|---|
| Defaults | 135.3 | | | | | |
| Defaults, second run | 133.8 | -0.9% | 1 / 0 | | | |
| Screen alone | 124.7 | -12.9% | 25 / 10 | 120.5 | -14.6% | 25 / 11 |
| LLM alone | 131.2 | -6.1% | 23 / 13 | 134.6 | -8.0% | 22 / 7 |
| Screen, then LLM | 139.9 | -17.2% | 26 / 12 | 111.2 | -26.8% | 33 / 3 |
| Random search | 113.9 | -18.6% | 26 / 9 | 106.0 | -23.5% | 32 / 2 |
| SMAC | 131.3 | -13.9% | 10 / 7 | 118.0 | -18.8% | 13 / 6 |

The 3-seed choice of "screen, then LLM" is better than the defaults in the geometric mean but worse in the plain
mean. Two problems cause this: on `ns2034125` its setting took 782 s against 137 s for the defaults, and on
`neos-3555904-turama` 542 s against 230 s. The retest removed both.

### 4.3 Direct comparisons between methods

The difference in the plain mean between two methods, with a 95% bootstrap interval over problems. A negative
difference means the first method is better. When the interval contains zero, we cannot tell the two apart.

| Track | Pair | Difference | 95% interval | Reading |
|---|---|---|---|---|
| Hard | LLM alone − SMAC | +1.7 | -2.9 to +7.6 | no clear difference |
| Hard | Screen, then LLM − SMAC | +1.4 | -7.0 to +10.0 | no clear difference |
| Hard | Random search − SMAC | +5.8 | +1.5 to +11.2 | SMAC better |
| Hard | Screen alone − SMAC | +5.5 | +0.2 to +12.3 | SMAC better |
| Hard | LLM alone − random search | -4.0 | -7.4 to -0.3 | LLM better |
| Hard | Screen, then LLM − screen alone | -4.1 | -8.9 to -0.7 | the LLM adds to the screen |
| Easy, retest choices | LLM alone − random search | +28.6 s | +4.7 to +64.2 | random search better |
| Easy, retest choices | Screen, then LLM − random search | +5.2 s | -10.8 to +27.0 | no clear difference |
| Easy, retest choices | SMAC − random search | +12.0 s | +1.8 to +22.1 | random search better |
| Easy, retest choices | Screen alone − random search | +14.5 s | -1.2 to +35.9 | no clear difference |
| Easy, retest choices | Screen, then LLM − screen alone | -9.3 s | -26.9 to +12.0 | no clear difference |

These are 11 tests; with that many, one of them may exclude zero by chance.

### 4.4 Results per category

The change against the defaults (geometric mean), per variable type. Hard: 3-seed choices. Easy: retest choices,
because the retest matters there (section 4.5).

| Method | Hard, pure binary (17) | Hard, binary + continuous (17) | Hard, general integer (16) | Easy, pure binary (10) | Easy, binary + continuous (24) | Easy, general integer (16) |
|---|---|---|---|---|---|---|
| Screen alone | -17% | -4% | -4% | -8% | -18% | -14% |
| LLM alone | -21% | -8% | -4% | -13% | -9% | -3% |
| Screen, then LLM | -22% | -9% | -6% | -21% | -31% | -25% |
| Random search | -20% | -1% | -4% | -21% | -22% | -27% |
| SMAC | -27% | -8% | -5% | -14% | -17% | -25% |

With 10-24 problems per category, these are first signs, not proofs.

### 4.5 How much the probes promised and what the final test gave

For each chosen setting that is not the defaults, we divide its final score by its score on the probe seeds 5-7.
A ratio of 1 means the probes predicted the final result well; 1.3 means the setting was 30% worse on new seeds.

| Method | Hard, 3-seed: median ratio | Hard, retest | Easy, 3-seed: median ratio (cases above 1.5) | Easy, retest (cases above 1.5) |
|---|---|---|---|---|
| Screen alone | 1.01 | 1.01 | 1.17 (9 of 43) | 1.04 (2 of 40) |
| LLM alone | 1.07 | 1.04 | 1.30 (16 of 47) | 1.17 (6 of 33) |
| Screen, then LLM | 1.05 | 1.03 | 1.24 (14 of 45) | 1.04 (4 of 41) |
| Random search | 1.02 | 1.00 | 1.23 (10 of 47) | 1.04 (3 of 44) |
| SMAC | 1.02 | 1.02 | 1.12 (6 of 21) | 1.05 (4 of 20) |

### 4.6 What the methods chose

How often each method's choice was simply the defaults, out of 50 problems:

| Track | Screen | LLM alone | Screen, then LLM | Random search | SMAC |
|---|---|---|---|---|---|
| Hard, 3-seed / retest choice | 12 / 10 | 4 / 9 | 5 / 10 | 12 / 12 | 13 / 15 |
| Easy, 3-seed / retest choice | 7 / 10 | 3 / 17 | 5 / 9 | 3 / 6 | 29 / 30 |

The most frequent parameter values in the 3-seed choices:

- **Hard, LLM alone:** `MIPFocus=1` (21 of 50), `Method=2` (12), `Cuts=2` (9), `Cuts=0` (8), `GomoryPasses=100` (8).
- **Hard, screen alone:** `MIPFocus=1` (10), `Method=2` (8), `Cuts=0` (6).
- **Easy, LLM alone:** `MIPFocus=2` (15), `Cuts=3` (11), `Presolve=2` (9), `Symmetry=2` (8).
- **Easy, screen alone:** `Cuts=0` (15), `Method=2` (10).

### 4.7 Cost of tuning

Total solve time of all probes, over the 50 problems of each track. The screen's solves are shared by both screen
methods, so the "screen, then LLM" row counts only the probes the LLM added.

| Method | Hard: probe hours | Hard: seconds per solve | Easy: probe hours | Easy: seconds per solve |
|---|---|---|---|---|
| Screen alone | 113 | 301 | 73 | 195 |
| LLM alone | 166 | 299 | 107 | 184 |
| Screen, then LLM (added probes) | 64 | 298 | 39 | 167 |
| Random search | 188 | 301 | 150 | 240 |
| SMAC | 187 | 299 | 238 | 381 |

On hard problems, almost every solve uses the full 300 s, so the LLM saves only by using fewer probes (13.3 per
problem on average, against 15). On easy problems, its solves are also shorter.

The LLM's own time was large: on the hard track, waiting for its replies took 72% of an LLM run, and the probes
the rest. It ran on EPFL's own GPUs, which are free but slower than a commercial API.

### 4.8 How the LLM behaved

- **Early stops.** 115 of the 200 LLM runs stopped before 15 probes (smallest: 9 probes).
- **Replies cut off.** A reply may use at most 8192 tokens, reasoning included. 3.8% of the replies reached this
  limit before the LLM decided anything; such a reply is discarded and the LLM is asked again. On hard problems,
  this is linked to stopping early: 25 of the 62 hard runs that stopped early had a cut-off reply, against 4 of
  the 38 that used all 15 probes. There is no such link on easy problems (3 of 53 against 3 of 47).

## 5. Interpretation

These are interpretations of the results. Each one says what supports it.

**Why the easy track is so noisy.** On an easy problem, the score is one moment: when the proof ends. A different
seed can move that moment a lot. The PDI of a hard problem is an area over 300 s, so one lucky or unlucky moment
changes it much less. Table 4.5 supports this: the hard choices lost 1-7% on new seeds, the easy ones 12-30%.

**Why the retest helps on easy problems and not on hard ones.** The retest gives an independent second look on
seeds that played no role in the search. On easy problems, it removed most of the loss (Table 4.5) and changed
the ranking of the methods (Table 4.2). On hard problems, there was little luck to remove.

**Why the LLM alone did worst on easy problems.** Its 3-seed choices promised the most and kept the least (median
ratio 1.30), and its retest choice went back to the defaults on 17 problems. One possible reason: it tried bold
settings (`Cuts=3`, `Symmetry=2`, `Presolve=2`) whose effect on the solve time varies a lot between seeds. This
was not tested.

**Why "screen, then LLM" worked better than the LLM alone on easy problems.** The screen's 9 probes are single,
documented changes, so they show the LLM which direction helps. The LLM then combines or adjusts them. This fits
the results, but was not tested directly.

**Why `MIPFocus=1` is the most frequent hard choice.** The PDI counts the gap from the first second. A setting
that finds good solutions early shrinks the gap early, and the early gap weighs a lot in the area. The LLM's own
reasoning makes this argument on at least one problem (`van`).

**Why pure binary problems gain more on the hard track.** We have no tested explanation yet.

**Why SMAC did well on hard problems but often chose the defaults on easy ones.** On hard problems, every probe
gives an informative score, so SMAC's model learns from all 15. On easy problems, many of SMAC's probes hit the
600 s limit (381 s per solve on average, the highest of all methods), and such a probe only says "too slow".

## 6. What worked and what did not

**What worked:**

1. **On hard problems, the LLM is as good as SMAC and better than random search,** with fewer probes than both.
2. **The LLM adds something beyond Gurobi's recommended settings on hard problems:** "screen, then LLM" beat the
   screen alone (Table 4.3).
3. **3 seeds per probe plus a retest give reliable choices:** with the retest, most methods' choices kept their
   probe score on new seeds within 1-5% in the median.
4. **The screen alone is a cheap baseline that already helps:** 9 probes gave 8% on hard and 15% on easy problems.

**What did not work:**

1. **The LLM alone on easy problems:** slower than random search, and no clear gain over the defaults.
2. **Choosing after 3 seeds on easy problems:** without the retest, every method lost 12-30% of its promised gain.
3. **SMAC on easy problems:** it chose the defaults on 29 of 50 problems and used the most probe time.

## 7. Comparison with the earlier experiments

| | Earlier hard run | Pilot | This round |
|---|---|---|---|
| Problems | 95 hard | 5 easy | 50 hard + 50 easy |
| Seeds per probe | 1 | 1 or 3 | 3, plus a retest on 3 more |
| Final seeds | 4 | 4 | 8 |
| LLM against random search | LLM clearly better (solution quality 21.5% against 5%) | about the same | hard: LLM better; easy: random search better |

- **The LLM's advantage on hard problems is smaller with 3 seeds than with 1.** The earlier run measured solution
  quality on one seed; this round measures the PDI on 3. The scores differ, so the numbers are not directly
  comparable.
- **Easy problems remain hard to tune reliably.** The earlier runs found no reliable gain. This round finds one,
  but only with the retest and only for some methods.

## 8. Limitations

- 50 problems per track, and 10-24 per category. Many intervals are wide.
- One LLM (Qwen3.8-27B), one prompt, and at most 8192 tokens per reply.
- 115 of 200 LLM runs stopped early, so the LLM had less budget than random search and SMAC.
- 10 LLM runs failed because the LLM server was too busy, and were restarted later. This changes only when they
  ran, not how they were scored.

## 9. Next steps

1. **Checks on the saved results, with no new solves:** would 8-10 probes have been enough? Would shorter probes
   (60 or 120 s) rank hard settings the same way? Would adding seeds only for promising settings choose the same?
2. **Results per problem type** (MIPLIB tags such as set partitioning or knapsack), to find where the LLM helps.
3. **If time allows:** rerun the two LLM methods with a larger reply limit (16384 tokens), to see whether the
   cut-off replies mattered.

## 10. Open questions

- Is the LLM's weakness on easy problems about the LLM itself, or about how noisy easy problems are? Its retest
  choice is no better than its 3-seed choice.
- Do cut-off replies make the LLM stop early, or do difficult problems cause both?
- Why do pure binary problems gain the most on the hard track?
