# Pilot report: tuning Gurobi per problem with an LLM, random search and SMAC

Draft, 2026-12-07. All numbers come from the pilot runs on Jed (`runs/pilot` on Jed), unless a sentence says
"estimate" or "interpretation". The scripts that computed the tables are `~/claude-stuff/pilot_offline.py` and
`~/claude-stuff/final_tables.py` on Jed.

## 1. Summary

We tuned Gurobi's parameters separately for 5 easy MIPLIB problems, with three methods (an LLM, random search
and SMAC) and three ways to spend the same budget of probe solves (1 seed, 3 seeds, 3 seeds plus a retest). Then
we tested every chosen setting on 4 new seeds.

- On one problem, `neos-4408804-prosna`, almost every method cut the solve time by about 80%, from 491 s to
  about 94 s. This one problem makes every method look good on average.
- On the other four problems, the gains were small and mixed. Without `prosna`, the best method is 7% faster
  than the defaults on average, and several are slower.
- The LLM was the only method that made `tr12-30` faster in all three versions (8-18%).
- Choosing with 1 seed is clearly misleading: in the median, the chosen settings were 1.3 times slower on the
  new seeds than on the probe seed, and more than 2 times slower in 5 of 12 cases.
- The LLM's probes cost much less solve time than the other methods' probes: 5-8 solve hours against 9-19.
- With 5 problems and 4 test seeds, none of the differences between the three versions is statistically
  clear.

## 2. The question

A MIP solver such as Gurobi has many parameters. Their defaults are good on average, but a specific problem can
often be solved faster with other values. We ask: **can an LLM find better parameters for one problem, with a
small number of test solves, and is it better than standard tuning methods with the same number of solves?**

## 3. Setup

### Problems

Five problems from MIPLIB 2017, drawn at random from our 99 "easy" candidates before any run
(`benchmarks/miplib2017/easy_pilot.txt`, `random.Random(0).sample(...)`).

| Problem | Defaults, final seeds 1-4 (s) | Note |
|---|---|---|
| `blp-ic98` | 36-65 | |
| `mappingmesh3x3mpeg2i` | 11-14 | very easy |
| `neos-4306827-ravan` | 22-156 | very different per seed |
| `neos-4408804-prosna` | 219-279, one seed unsolved | |
| `tr12-30` | 104-129 | |

### Score

The score is the **solve time**: the seconds until Gurobi proves the solution optimal (gap at most 0.01%, its
default). A run gets 600 s. An unsolved run scores 1200 s, twice the limit ("PAR2"). Lower is better. Gurobi
runs with 1 thread. The parameter space is the 15 parameters used by the related paper GRIMIP (for example
`MIPFocus`, `Heuristics`, `Cuts`, `Presolve`, `Method`).

### Methods

- **Defaults:** Gurobi with no parameter changed.
- **LLM:** Qwen3.8-27B through OpenRouter. It gets the problem's features (sizes and a 30 s default run) and
  the parameter list. In a loop, it sets parameters and calls `probe`, which solves the problem and reports
  the score, gap, bounds and a log excerpt. It ends with `submit`. Probe 0 is always the defaults, and repeated
  settings are refused.
- **Random search:** draws settings with 1-6 random parameters. It uses no feedback and keeps the best probe.
- **SMAC:** a standard tuning method (random forest plus expected improvement). It chooses each new setting
  from the results so far, so its probes run one after another. Its first probe is the defaults.

Random search and SMAC get exactly as many probes as the LLM used on each problem. The LLM may stop early.

### Versions

Each method was run in three versions with the same budget of at most 45 probe solves per problem:

| Version | How the 45 solves are spent | How the choice is made |
|---|---|---|
| `seed1` | up to 45 probes on seed 5 | the LLM submits one; random search and SMAC take the best probe |
| `seed3` | up to 15 probes on seeds 5, 6, 7 | the same, using the mean over the 3 seeds |
| `retest` | up to 11 probes on seeds 5, 6, 7, then the best 3 and the defaults on seeds 8, 9, 10 | best mean on seeds 8-10; the defaults win ties |

The idea behind the versions: a setting can look good on one seed only by luck. More seeds per probe and a
retest on new seeds should reduce that, at the cost of fewer probes.

### Final test

Every chosen setting and the defaults were solved on seeds 1-4, **all in one job on one node**, in a shuffled
order. Identical settings share their solves. The defaults were run a second time (`default_repeat`) to
measure how much the time varies when nothing changes.

### Hardware and runs

EPFL's Jed cluster, one full node (72 cores) per job, 4 cores per solve, so 18 solves at a time.

| Job | Run time | Reserved core-hours |
|---|---|---|
| features (30 s default runs) | 1.5 min | 0.2 |
| `seed3` | 3 h 43 min | 268 |
| `retest` | 3 h 30 min | 252 |
| `seed1` | 9 h 41 min | 697 |
| final test | 18 min | 22 |

## 4. Results

### 4.1 Final test per problem

Mean solve-time score on seeds 1-4, in seconds. In brackets is the score the chosen setting had on the probe
seeds, which the method saw when it chose. "def" means the method chose the defaults.

| | `blp-ic98` | `mappingmesh` | `ravan` | `prosna` | `tr12-30` |
|---|---|---|---|---|---|
| defaults | 48.0 | 12.8 | 92.6 | 491.2 | 117.0 |
| defaults, repeat | 48.2 | 12.8 | 90.7 | 492.5 | 116.5 |
| LLM, seed1 | 43.1 (36.5) | 22.4 (11.1) | 97.2 (36.5) | 101.0 (86.7) | 107.7 (83.0) |
| random, seed1 | 50.6 (18.4) | 13.1 (11.6) | 68.7 (64.5) | 94.1 (94.6) | 111.3 (84.4) |
| SMAC, seed1 | def | def | 76.6 (37.6) | 315.8 (124.5) | def |
| LLM, seed3 | 39.4 (34.0) | def | 100.4 (56.1) | 92.8 (91.6) | 99.0 (101.5) |
| random, seed3 | 34.3 (37.6) | 13.9 (13.2) | 149.7 (82.2) | 94.1 (96.4) | 117.6 (105.2) |
| SMAC, seed3 | def | def | 82.9 (91.7) | 160.7 (158.4) | def |
| LLM, retest | 47.2 (35.9) | 15.3 (11.7) | def | 94.0 (92.2) | 95.7 (115.8) |
| random, retest | def | 17.2 (14.7) | def | 94.1 (98.0) | 117.6 (105.5) |
| SMAC, retest | def | 14.7 (15.5) | def | 154.3 (135.3) | def |

### 4.2 Summary per method and version

The change in solve time against the defaults, as a geometric mean of the per-problem ratios. A geometric mean
gives each problem the same weight, so one large problem cannot dominate it. "Better" and "worse" count problems
with a change of more than 5%.

| Method, version | All 5 problems | Without `prosna` | Better | Worse | Same |
|---|---|---|---|---|---|
| defaults, repeat | 0% | -1% | 0 | 0 | 5 |
| LLM, seed1 | -21% | +11% | 3 | 1 | 1 |
| random, seed1 | -32% | -7% | 2 | 1 | 2 |
| SMAC, seed1 | -12% | -5% | 2 | 0 | 3 |
| LLM, seed3 | -32% | -7% | 3 | 1 | 1 |
| random, seed3 | -25% | +6% | 2 | 2 | 1 |
| SMAC, seed3 | -22% | -3% | 2 | 0 | 3 |
| LLM, retest | -29% | -1% | 2 | 1 | 2 |
| random, retest | -24% | +8% | 1 | 1 | 3 |
| SMAC, retest | -18% | +4% | 1 | 1 | 3 |

`compare.py` also reports the plain mean over problems, with a 95% bootstrap interval. For example, the LLM's
`retest` version has a mean of 69.0 s against 152.3 s for the defaults. But 95% of the difference comes from
`prosna`, and the interval for the difference includes zero for every method except random search `seed1`.

### 4.3 How much the probe score promised and what the final test gave

For each chosen setting, we divide its final score by its probe-seed score. A ratio of 1 means the probe
predicted the final result well. A ratio of 2 means it was twice as slow on the new seeds.

| Version | Median ratio | Cases with ratio above 1.5 |
|---|---|---|
| `seed1` | 1.31 | 5 of 12 |
| `seed3` | 1.01 | 2 of 11 |
| `retest` (seeds 5-7 score) | 1.11 | 0 of 9 |

### 4.4 Cost of tuning

Summed over the 5 problems. "Probe hours" is the total solve time of all probes. The LLM time is the time spent
waiting for the LLM's replies.

| Version | Method | Probes per problem | Probe hours | Retest hours | LLM time | LLM tokens in / out |
|---|---|---|---|---|---|---|
| `seed1` | LLM | 17/27/31/19/44 | 5.2 | | 21 min | 7.5 M / 286 k |
| `seed1` | random | same | 9.4 | | | |
| `seed1` | SMAC | same | 13.6 | | | |
| `seed3` | LLM | 13/13/15/14/14 | 7.6 | | 20 min | 3.1 M / 270 k |
| `seed3` | random | same | 12.6 | | | |
| `seed3` | SMAC | same | 19.1 | | | |
| `retest` | LLM | 10/11/11/10/11 | 6.7 | 1.5 | 13 min | 1.9 M / 125 k |
| `retest` | random | same | 9.7 | 1.8 | | |
| `retest` | SMAC | same | 12.9 | 2.7 | | |

## 5. Explanations and intuitions

These are interpretations of the results. Each one says what supports it.

**Why `prosna` improved so much.** The LLM's own explanation, from its submitted rationale: the optimal solution
is found in about 1 s, and the rest of the time is spent proving it, by raising the lower bound from 914 to
1306. `MIPFocus=3` tells Gurobi to focus on the bound, and `Method=2` (barrier) makes each root LP solve cheaper.
Random search drew the same two parameters by chance, and its choice scored almost the same (94.1 s). With the
defaults, one of the four final seeds did not finish in 600 s, which alone adds 1200 s to that seed's score.

**All five problems are "bound-limited".** In the LLM's rationales, every problem has its best solution early
and spends most of the time on the proof. This explains why the LLM mostly tried `MIPFocus` 2 or 3 and more
cuts. It is a reasonable general rule for these problems, and it worked on `blp-ic98`, `prosna` and `tr12-30`.

**The LLM reads the solver details, not only the score.** Its rationales cite numbers from the probe reports:
simplex iterations per cut round (371k against 171k), rows removed by presolve, and when the first solution was
found. So the extra information in the probe report is used. Whether it improves the choice is not tested.

**Why the LLM's probes are cheaper.** It rarely tries settings that run to the time limit. SMAC sets up to 15
parameters at once, and many of its probes hit 600 s (26 of 42 probe solves on `tr12-30` in `seed3`).

**Why SMAC found little.** SMAC needs many results to learn which of the 15 parameters matter. With 10-45
probes, it returned the defaults in 9 of 15 cases. This is a known weakness of model-based search with a
small budget, not a bug.

**Why one seed is not enough.** The defaults' time varies a lot between seeds: on `neos-4306827-ravan` from 22 s
to 156 s on seeds 1-4. With 45 probes on one seed, the best probe is often a setting that was lucky on that seed.
Table 4.3 shows this: the `seed1` choices were 1.3 times slower on new seeds, in the median.

**What the retest did.** On `neos-4306827-ravan`, the `seed3` choice of random search was 62% slower than the
defaults on the final seeds. The retest version sent all three methods back to the defaults on this problem,
which avoided that loss. But on `mappingmesh3x3mpeg2i` the retest chose settings that were 15-34% slower on the
final seeds. The defaults were slower on seeds 8-10 (about 17.5 s) than on seeds 1-4 (12.8 s), so the retest
seeds themselves were not representative there.

**Very easy problems are not worth tuning.** `mappingmesh3x3mpeg2i` takes about 13 s. No method made it faster,
and five made it 9-75% slower, after hours of probes.

## 6. Comparison with the earlier experiments

Before this pilot, the project ran the LLM on 100 easy MIPLIB problems (October 2026, `results/README.md`,
section "Easy, iterative"). Our 5 pilot problems were drawn from those same 100. Both runs use the same LLM
(Qwen3.8-27B), the same 15 parameters, the same score (solve time, 600 s, PAR2) and the same final seeds 1-4.

| | Earlier run (October) | This pilot |
|---|---|---|
| Problems | 100 easy | 5 of those 100 |
| Probes | up to 50, all on seed 0 | 3 versions: 1 seed, 3 seeds, 3 seeds + retest |
| Random search and SMAC on easy problems | not run | run, with the same budget |
| Machine and LLM | shared server, local GPU (vLLM) | Jed, OpenRouter |
| Final test | separate jobs | one job, with a repeat of the defaults |
| LLM gain on seeds 1-4 (geometric mean) | 13%, mean not significant | 21-32% with `prosna`; from 11% worse to 7% better without it |
| LLM time per problem | 3,841 s (median) | 2.5-4 min (average) |
| Probe solve time per problem | 5,422 s (median) | 3,700-5,900 s (average) |

**Both runs show that choosing on one seed does not hold up.** In the earlier run, the chosen settings were about
twice as fast as the defaults on seed 0, the seed it probed on (geometric-mean ratio 0.51). On seeds 1-4 they were
only 13% faster (ratio 0.87), and the difference in the mean was not significant. In the pilot, the `seed1`
choices were 1.3 times slower on new seeds than on their probe seed, in the median (Table 4.3). The pilot adds a
first test of the fix: with 3 seeds per probe, the median ratio was 1.01.

**Neither run shows a reliable gain on easy problems.** The earlier run found no significant gain over 100
problems. The pilot shows a large gain on one problem only. The related paper GRIMIP also found no gain on its two
easy sets (MIK and CORLAT, `docs/related/GRIMIP.md`).

**Random search on easy problems is new.** On the earlier hard problems (95 MIPLIB problems, 300 s), the LLM
clearly beat random search with the same number of probes: it improved the final solution quality by 21.5%
against 5% for random search. In the pilot on easy problems, random search did about as well as the LLM. With 5
problems we cannot tell whether easy and hard problems really differ here.

**The LLM time is much smaller now.** In the earlier run, 46 episodes shared one local GPU. The pilot used a
hosted API. This is the likely reason for the difference, but it was not measured.

**What the pilot repeated.** The `seed1` version (45 probes on one seed) is almost the earlier method on 5
problems. It was kept as a reference measured on the same machine and in the same final job as the new versions,
because results from different jobs differ by about 6%. It was also the most expensive part of the pilot: 9 h
41 min and about 700 of the 1,240 reserved core-hours. Reusing the earlier results for these 5 problems would have
been cheaper, at the cost of comparing across machines.

**Not compared yet.** The earlier per-problem results (`runs/miplib_easy_iterative_runtime` on the shared server)
were not available here, so the 5 pilot problems were not compared one by one. With the same Gurobi version, 1
thread and the same seeds, the defaults' times on seeds 1-4 should be almost the same in both runs; comparing them
would show how much the two machines differ.

## 7. Complications we met, and how we handled them

1. **Gurobi license sessions.** The academic WLS license allows 2 sessions, one per machine. The first `seed1`
   job started on a third node and failed every solve with "Too many sessions". The job script now waits for a
   free session (`scripts/jed_job.sh`), and we never run more than 2 jobs at once.
2. **Timing noise between jobs.** Identical runs in two different jobs differed by about 6% in earlier tests. So
   all final solves now run in one job, and the repeated defaults show the remaining noise: about 2% or
   less per problem (Table 4.1).
3. **Bugs found and fixed in the tuning code.** A multi-seed LLM probe that failed on one seed made every later
   probe fail. Settings written with their default value (for example `Symmetry=-1`) counted as different from
   the defaults. The retest script accepted wrong probe seeds silently. The LLM sometimes repeated the defaults
   right after probe 0. All four are fixed and tested.
4. **Budgets smaller than planned.** The LLM often stopped before using its probes (in `seed1`: 17-44 of 45).
   Random search and SMAC get the same number, so the comparison stays fair, but less of the budget was used.
5. **Sequential steps waste the node.** The LLM's and SMAC's probes run one after another, so during most of
   the `seed1` job only a few of the 18 solve slots were busy. The jobs reserved about 1,240 core-hours for about
   100 hours of probe solves (estimate of the waste: most of the reserved time was idle).
6. **Random search draws the same settings in all versions.** Its random draws depend on the problem name, so
   the three random-search versions are not independent attempts. This is why it chose the same setting on
   `prosna` in all three versions.
7. **The final seeds are few.** 4 seeds are not enough to tell versions apart, given that the defaults alone vary
   by a factor of 7 between seeds on `ravan`.

## 8. Limitations

- Only 5 problems, chosen at random. One of them (`prosna`) decides most of the average.
- Only 4 final seeds. Most confidence intervals include zero.
- The tuning cost is large compared with the gain. For example, the LLM's `retest` version used about 1.6 solve
  hours per problem on average; on `tr12-30` it saves about 21 s per solve, so it pays off only after about 280 solves of
  that problem (estimate). On `prosna` it saves about 400 s per solve and pays off after about 15 solves.
- One LLM (Qwen3.8-27B) and one prompt.

## 9. What to do next

The plan in `docs/RESEARCH_PLAN.md` still holds, with these changes from the pilot:

- **Choose problems where tuning can matter:** default time of at least 30 s. This would have removed
  `mappingmesh3x3mpeg2i`.
- **Drop the `seed1` version.** It is the least reliable (Table 4.3) and the slowest to run.
- **Use more final seeds** (8 instead of 4) and more problems (15-20), so differences can be told apart from
  seed noise.
- **Add capping** for the runtime score, which would have cut the probe time by about half (`RESEARCH_PLAN.md`,
  pilot point 5).
- **Report the geometric mean and per-problem results**, not only the plain mean.
- **Run several steps at once** to use the node better, for example the LLM and random search together.

## 10. Open questions

- Is the LLM's consistent gain on `tr12-30` real, or seed luck? Its three versions chose different settings
  (`Presolve=1`, `Cuts=3`, `Cuts=3` with `Heuristics=0.02`), and the gain is 8-18% with 4 seeds.
- Does the retest help in general? It helped on `ravan` and hurt on `mappingmesh`. The pilot cannot say.
- How much did the LLM cost in money? The token counts are above; the OpenRouter price was not checked.
