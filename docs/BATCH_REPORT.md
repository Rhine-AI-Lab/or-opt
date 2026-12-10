# Batch report: tuning Gurobi per problem on 50 hard and 50 easy MIPLIB problems

Draft, 2026-12-10. All numbers come from the 10 batches on Jed (`runs/batches/hard_1` to `hard_5` and
`easy_1` to `easy_5` on Jed), unless a sentence says "estimate" or "interpretation". The tables were computed
by `scripts/compare.py` and by `~/claude-stuff/report_stats.py`, `~/claude-stuff/compare_all.sh` and
`~/claude-stuff/early.py` on Jed. The merged comparison tables are in `~/claude-stuff/compare/hard/compare.csv`
and `~/claude-stuff/compare/easy/compare.csv` on Jed.

## 1. Summary

We tuned Gurobi's parameters separately for 50 hard and 50 easy MIPLIB problems. We used five methods: the LLM
alone, Gurobi's recommended settings (the "screen"), the screen followed by the LLM, random search and SMAC.
Every method had at most 15 probes, and each probe was solved on 3 seeds. Then we tested every chosen setting on
8 new seeds.

- **Hard problems:** every method beat the defaults. The gain was 8-15% on the PDI, as a geometric mean. The
  LLM tied SMAC, the best method. The LLM alone beat random search, and "screen, then LLM" beat the screen
  alone, by about 4 PDI points each. The 95% intervals of both differences exclude zero.
- **Easy problems:** the LLM alone gave no clear gain. The best methods were random search (23.5% faster,
  geometric mean) and the screen followed by the LLM (26.8%). Both needed the retest step to get there.
- **Seed noise decides the easy track.** On easy problems, the settings chosen on 3 seeds were 12-30% slower
  on the new seeds, in the median. The retest on 3 more seeds brought this down to about 4% for most methods.
  On hard problems, the PDI was stable: the choices lost only 1-7%.
- **Pure binary problems gained the most** on the hard track: 21-27% for the LLM and SMAC, against 4-5% for
  problems with general integer variables.
- **The LLM's probes were not much cheaper** on hard problems, because almost every hard solve uses the full
  300 s. On easy problems, they took 184 s per solve on average, against 240 s for random search and 381 s for
  SMAC.
- **Running the LLM on our own GPUs (Kuma) cost no money but a lot of time.** The LLM's replies took up 72% of
  an LLM episode's time on the hard track. 3.8% of the replies were cut off at the 8192-token limit.

## 2. The problem and the motivation

A MIP solver such as Gurobi has many parameters. Their defaults are good on average, but one specific problem
can often be solved faster with other values. Finding those values takes test solves ("probes"), and each
probe of a hard problem takes minutes.

Standard tuning methods, such as random search and SMAC, treat the solver as a black box. They only see a score
per probe. An LLM can read the problem's description and the solver's log, and it knows Gurobi's documentation.
So it might find good settings with fewer probes.

The question of this round (from `docs/RESEARCH_PLAN.md`, section 1): **can an LLM find better Gurobi
parameters for one problem than simple or standard tuning methods, with the same number of probes, when the
result is checked on new seeds? And does the LLM add anything beyond the settings that Gurobi's own
documentation recommends?**

The pilot (`docs/PILOT_REPORT.md`, 5 easy problems) could not answer this, because it had too few problems and
too few test seeds. This round has 100 problems and 8 test seeds.

## 3. Setup

### Problems

| Track | Candidates | Passed calibration | Used | Pure binary / binary + continuous / general integer |
|---|---|---|---|---|
| Hard | 288 MIPLIB "hard" and "open" problems under 100 MB | 220 | 50 | 17 / 17 / 16 |
| Easy | 95 from `easy_selected.txt`, without the 5 pilot problems | 60 | 50 | 10 / 24 / 16 |

- **Calibration** is one solve with the defaults on seed 5. A hard problem passes when the defaults find a
  solution within 300 s but do not prove it optimal. An easy problem passes when the defaults prove it optimal
  in 30-600 s.
- **Categories** are the variable types, read from MIPLIB's table of all problems
  (`benchmarks/miplib2017/collection_meta.csv`). "General integer" means the problem has at least one integer
  variable that is not 0/1.
- **Batches** of 10 problems were drawn at random within each category (`benchmarks/miplib2017/batches/`).
  The easy track has only 10 pure binary problems, because only 10 passed calibration.

### Scores

- **Hard:** the PDI (primal-dual integral) over 300 s. It is the area under the curve of the gap between the
  best solution and the bound, over time. The gap counts as 1 until the first solution and bound exist. Lower
  is better.
- **Easy:** the solve time until Gurobi proves the solution optimal, with a 600 s limit. An unsolved run scores
  1200 s, twice the limit ("PAR2"). Lower is better.

Gurobi 11.0.1 runs with 1 thread. The parameter space has the same 15 parameters as in the pilot.

### Methods

| Method | How it chooses | Probes |
|---|---|---|
| Screen alone | the defaults plus 8 single-parameter settings from Gurobi's "Parameter Guidelines" | 9 |
| LLM alone | probe 0 is the defaults, then the LLM chooses each next setting | up to 15 |
| Screen, then LLM | the screen's 9 results, then the LLM chooses up to 6 more | up to 9 + 6 |
| Random search | random settings of 1-6 parameters | 15 |
| SMAC | model-based search over all 15 parameters | 15 |

The LLM may stop before 15 probes. Random search and SMAC always get all 15 (decided 2026-12-07).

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

### Two choices per method

- **3-seed choice:** the setting with the best mean on the probe seeds 5, 6 and 7. For the LLM, it is the
  setting it submits.
- **Retest choice:** the method's 3 best settings and the defaults are solved again on seeds 8, 9 and 10. The
  best of those is the retest choice.

### Final test

Every choice and the defaults were solved on **8 new seeds** (1-4 and 11-14), in one job per batch. The defaults
were run a second time (`default_repeat`) to show how much the score changes when nothing changes. Every one of
the 9600 final solves finished normally: 4758 were solved to optimality and 4842 reached the time limit.

### Hardware

- **Solves:** EPFL's Jed cluster, 36 solves at a time per 72-core node. Jed's shared Gurobi license let us run
  all 10 batches at the same time. In the pilot, our own license allowed only 2 jobs at once.
- **LLM:** Qwen3.8-27B, the same model as in the pilot. This time it ran on our own vLLM servers on EPFL's Kuma
  cluster, instead of OpenRouter: two servers with 2 L40S GPUs each. Jed's compute nodes reached them through
  an SSH tunnel. Thinking was on, with at most 8192 tokens per reply.
- **Total:** 84 Slurm jobs, 10,135 reserved core-hours. The first job started on 2026-12-08, and the last one
  ended on 2026-12-10 at 05:38.

## 4. Results

### 4.1 Hard problems (PDI, lower is better)

"Mean" is the plain mean over the 50 problems. Each problem's score is first averaged over its 8 seeds. "Change"
is the geometric mean of the per-problem ratios to the defaults, so every problem has the same weight. "Better"
and "worse" count problems that changed by more than 5%.

| Method | Mean, 3-seed choice | Change | Better / worse | Mean, retest choice | Change |
|---|---|---|---|---|---|
| Defaults | 159.0 | | | | |
| Defaults, repeat | 159.0 | +0.1% | 0 / 1 | | |
| Screen alone | 147.1 | -8.4% | 17 / 1 | 147.7 | -8.0% |
| LLM alone | 143.4 | -11.6% | 16 / 2 | 143.7 | -11.6% |
| Screen, then LLM | 143.0 | -12.6% | 20 / 1 | 142.9 | -12.5% |
| Random search | 147.4 | -8.6% | 16 / 1 | 145.9 | -9.1% |
| SMAC | 141.6 | -14.5% | 20 / 0 | 142.5 | -13.6% |

For every method, the 95% interval of the difference to the defaults excludes zero.

### 4.2 Easy problems (solve time in seconds, PAR2, lower is better)

| Method | Mean, 3-seed choice | Change | Better / worse | Mean, retest choice | Change | Better / worse |
|---|---|---|---|---|---|---|
| Defaults | 135.3 | | | | | |
| Defaults, repeat | 133.8 | -0.9% | 1 / 0 | | | |
| Screen alone | 124.7 | -12.9% | 25 / 10 | 120.5 | -14.6% | 25 / 11 |
| LLM alone | 131.2 | -6.1% | 23 / 13 | 134.6 | -8.0% | 22 / 7 |
| Screen, then LLM | 139.9 | -17.2% | 26 / 12 | 111.2 | -26.8% | 33 / 3 |
| Random search | 113.9 | -18.6% | 26 / 9 | 106.0 | -23.5% | 32 / 2 |
| SMAC | 131.3 | -13.9% | 10 / 7 | 118.0 | -18.8% | 13 / 6 |

The 3-seed choice of "screen, then LLM" is better than the defaults in the geometric mean, but worse in the
plain mean. Two problems cause this. On `ns2034125`, its setting took 782 s on average, against 137 s for the
defaults. On `neos-3555904-turama`, it took 542 s, against 230 s.

### 4.3 Direct comparisons between methods

The difference in the plain mean, with a 95% bootstrap interval over problems (`compare.py`, with the second
method as the baseline). A negative difference means the first method is better.

| Track | Pair | Difference | 95% interval |
|---|---|---|---|
| Hard | LLM alone − SMAC | +1.7 | -2.9 to +7.6 |
| Hard | Screen, then LLM − SMAC | +1.4 | -7.0 to +10.0 |
| Hard | Random search − SMAC | +5.8 | +1.5 to +11.2 |
| Hard | Screen alone − SMAC | +5.5 | +0.2 to +12.3 |
| Hard | LLM alone − random search | -4.0 | -7.4 to -0.3 |
| Hard | Screen, then LLM − screen alone | -4.1 | -8.9 to -0.7 |
| Easy, retest choices | LLM alone − random search | +28.6 s | +4.7 to +64.2 |
| Easy, retest choices | Screen, then LLM − random search | +5.2 s | -10.8 to +27.0 |
| Easy, retest choices | SMAC − random search | +12.0 s | +1.8 to +22.1 |
| Easy, retest choices | Screen alone − random search | +14.5 s | -1.2 to +35.9 |
| Easy, retest choices | Screen, then LLM − screen alone | -9.3 s | -26.9 to +12.0 |

These are 11 tests. With that many, one of them may exclude zero by chance.

### 4.4 Results per category

The change against the defaults (geometric mean), per variable type. Hard: 3-seed choices. Easy: retest
choices, because the retest matters there (section 4.5).

| Method | Hard, pure binary (17) | Hard, binary + continuous (17) | Hard, general integer (16) | Easy, pure binary (10) | Easy, binary + continuous (24) | Easy, general integer (16) |
|---|---|---|---|---|---|---|
| Screen alone | -17% | -4% | -4% | -8% | -18% | -14% |
| LLM alone | -21% | -8% | -4% | -13% | -9% | -3% |
| Screen, then LLM | -22% | -9% | -6% | -21% | -31% | -25% |
| Random search | -20% | -1% | -4% | -21% | -22% | -27% |
| SMAC | -27% | -8% | -5% | -14% | -17% | -25% |

With 10-24 problems per category, these are first signs, not proofs (`RESEARCH_PLAN.md`, section 3).

### 4.5 How much the probe score promised and what the final test gave

For each chosen setting that is not the defaults, we divide its final score by its score on the probe seeds 5-7.
A ratio of 1 means that the probes predicted the final result well. A ratio of 1.3 means that the setting was 30%
worse on the new seeds.

| Method | Hard, 3-seed: median ratio | Hard, retest | Easy, 3-seed: median ratio (cases above 1.5) | Easy, retest (cases above 1.5) |
|---|---|---|---|---|
| Screen alone | 1.01 | 1.01 | 1.17 (9 of 43) | 1.04 (2 of 40) |
| LLM alone | 1.07 | 1.04 | 1.30 (16 of 47) | 1.17 (6 of 33) |
| Screen, then LLM | 1.05 | 1.03 | 1.24 (14 of 45) | 1.04 (4 of 41) |
| Random search | 1.02 | 1.00 | 1.23 (10 of 47) | 1.04 (3 of 44) |
| SMAC | 1.02 | 1.02 | 1.12 (6 of 21) | 1.05 (4 of 20) |

The retest ratio still uses the probe-seed score, as in the pilot.

### 4.6 What the methods chose

How often each method's choice was the defaults, out of 50:

| Track | Screen | LLM alone | Screen, then LLM | Random search | SMAC |
|---|---|---|---|---|---|
| Hard, 3-seed / retest | 12 / 10 | 4 / 9 | 5 / 10 | 12 / 12 | 13 / 15 |
| Easy, 3-seed / retest | 7 / 10 | 3 / 17 | 5 / 9 | 3 / 6 | 29 / 30 |

The most frequent parameter values in the 3-seed choices:

- **Hard, LLM alone:** `MIPFocus=1` (21 of 50), `Method=2` (12), `Cuts=2` (9), `Cuts=0` (8), `GomoryPasses=100` (8).
- **Hard, screen alone:** `MIPFocus=1` (10), `Method=2` (8), `Cuts=0` (6).
- **Easy, LLM alone:** `MIPFocus=2` (15), `Cuts=3` (11), `Presolve=2` (9), `Symmetry=2` (8).
- **Easy, screen alone:** `Cuts=0` (15), `Method=2` (10).

### 4.7 Cost of tuning

Summed over the 50 problems of each track. "Probe hours" is the total solve time of all probes. The screen's 27
solves per problem are shared by both screen methods. The "screen, then LLM" row counts only its own probes: its
total minus the screen (an inference from the file counts).

| Track | Method | Probe solves | Probe hours | Seconds per solve |
|---|---|---|---|---|
| Hard | Screen alone | 1350 | 113 | 301 |
| Hard | LLM alone | 1998 | 166 | 299 |
| Hard | Screen, then LLM (own) | 774 | 64 | 298 |
| Hard | Random search | 2250 | 188 | 301 |
| Hard | SMAC | 2250 | 187 | 299 |
| Easy | Screen alone | 1350 | 73 | 195 |
| Easy | LLM alone | 2091 | 107 | 184 |
| Easy | Screen, then LLM (own) | 843 | 39 | 167 |
| Easy | Random search | 2250 | 150 | 240 |
| Easy | SMAC | 2250 | 238 | 381 |

LLM time and tokens, summed over episodes. Many episodes ran at the same time, so these are not wall-clock hours.

| Track | Method | Waiting for the LLM | Probes inside the episodes | Tokens in / out |
|---|---|---|---|---|
| Hard | LLM alone | 141 h | 54 h | 27.8 M / 3.55 M |
| Hard | Screen, then LLM | 83 h | 23 h | 14.4 M / 1.73 M |
| Easy | LLM alone | 64 h | 42 h | 24.4 M / 1.22 M |
| Easy | Screen, then LLM | 46 h | 16 h | 12.5 M / 0.66 M |

### 4.8 How the LLM behaved

- **Probes used.** 79 of the 200 LLM episodes stopped before 15 probes. The median was 15, and the smallest
  number was 10.

  | | Stopped early | Early stops with a cut-off reply | Full episodes with a cut-off reply |
  |---|---|---|---|
  | Hard, LLM alone | 23 of 50 | 14 of 23 | 2 of 27 |
  | Hard, screen then LLM | 24 of 50 | 9 of 24 | 2 of 26 |
  | Easy, LLM alone | 14 of 50 | 1 of 14 | 1 of 36 |
  | Easy, screen then LLM | 18 of 50 | 1 of 18 | 1 of 32 |

- **Cut-off replies.** 177 of the 4699 replies (3.8%) reached the 8192-token limit while thinking, without
  calling a tool. The agent then drops that reply, including its thinking, and asks the LLM to call a tool
  (`src/gurobi_steer/agent.py`, lines 165-174). The worst case was `van` (hard_3): 23 cut-off replies out of 33,
  and 6 h 14 min for one episode.
- **Reply length.** The median reply had 640 tokens, and 90% of the replies had fewer than 4351.

## 5. Explanations and intuitions

These are interpretations of the results. Each one says what supports it.

**Why the easy track is so noisy.** On an easy problem, the score is one moment: when the proof ends. Small
changes in the search, such as a different seed, can move that moment a lot. The pilot saw the defaults vary by a
factor of 7 between seeds on one problem. The PDI is an area over 300 s, so one lucky or unlucky moment changes it
much less. Table 4.5 supports this: the hard choices lost 1-7% on new seeds, and the easy ones lost 12-30%.

**Why the retest helps on easy problems and not on hard ones.** Picking the best of 15 noisy scores tends to
pick a setting that was lucky on those seeds. Three new seeds give an independent second look. On easy problems,
this removed most of the loss (Table 4.5) and changed the ranking of the methods (Table 4.2). On hard problems,
there was little luck to remove.

**Why the LLM alone did worst on easy problems.** Its 3-seed choices promised the most and kept the least
(median ratio 1.30). Its retest choice went back to the defaults on 17 problems. So the retest often found that
the LLM's best probes were not really better than the defaults. One possible reason: the LLM tried bold settings
(`Cuts=3`, `Symmetry=2`, `Presolve=2`) whose effect on the solve time varies a lot between seeds. This was not
tested.

**Why "screen, then LLM" worked better than the LLM alone on easy problems.** The screen's 9 probes are
single, documented changes. They give the LLM a clean view of which direction helps. The LLM then combines or
adjusts them (`Method=2`, `Cuts=0` and `MIPFocus=2` are its most frequent values). This is consistent with the
results, but we did not test it directly.

**Why `MIPFocus=1` is the most frequent hard choice.** The PDI counts the gap from the first second. A setting
that finds good solutions early (`MIPFocus=1` asks Gurobi to focus on feasible solutions) shrinks the gap early,
and the early gap weighs a lot in the area. The LLM's reasoning on `van` makes the same argument: most of that
problem's PDI came from the time before the bound appeared.

**Why pure binary problems gain more on the hard track.** We have no tested explanation. One guess: Gurobi's
heuristics and cuts for 0/1 problems are strong, so switching them toward solutions or bounds changes more. This
is a guess, not a result.

**Why SMAC did well on hard problems but chose the defaults on easy ones.** On hard problems, every probe gives
a PDI, even a bad one, so SMAC's model learns from all 15. On easy problems, many of SMAC's probes hit the 600 s
limit (381 s per solve on average, the highest of all methods). Each such probe only says "too slow". The pilot
saw the same pattern: SMAC sets many parameters at once, and many of its probes run to the limit.

**Why the LLM's probes were not much cheaper on hard problems.** Almost every hard solve uses the full 300 s, for
every method (Table 4.7, about 300 s per solve). Fewer probes are the only saving: the LLM used 13.3 probes per
problem on average, against 15.

**Why cut-off replies go with early stops on hard problems.** The data only shows a link (section 4.8). Two
explanations fit it. Difficult problems may make the LLM think long and also give up early. Or a cut-off reply
loses its thinking, and after a few of them the LLM may submit what it has. We cannot tell them apart from this
data.

## 6. What worked and what did not (the research question)

**What worked:**

1. **On hard problems, the LLM is as good as SMAC and better than random search.** It found settings 11.6% better
   than the defaults (geometric mean), with fewer probes than SMAC.
2. **The LLM adds something beyond Gurobi's recommended settings** on hard problems. "Screen, then LLM" beat the
   screen alone by 4.1 PDI points (interval -8.9 to -0.7).
3. **3 seeds per probe and the retest give reliable choices.** With the retest, most methods' choices kept their
   probe score on new seeds within 1-5% in the median.
4. **The screen alone is a cheap baseline that already works.** Its 9 probes gave 8% on hard and 15% on easy
   problems (retest choice).

**What did not work:**

1. **The LLM alone on easy problems.** It was 28.6 s slower than random search on average (interval +4.7 to
   +64.2), and its gain over the defaults is not clear.
2. **The 3-seed choice on easy problems.** Without the retest, every method lost 12-30% of its promised gain.
3. **SMAC on easy problems.** It chose the defaults on 29 of 50 problems and used the most probe time.
4. **We cannot yet say which problem types benefit from the LLM.** The categories have 10-24 problems each.

## 7. Running the experiment: what went well, what did not, and the solutions

### What went well

1. **All 10 batches ran in parallel.** Jed's shared Gurobi license removed the pilot's limit of 2 jobs. The
   whole round ran between 2026-12-08 and the morning of 2026-12-10, less than the 3-4 days the plan estimated.
2. **The pipeline ran without supervision.** Each stage was a Slurm job that waited for the previous one, so the
   chain ran overnight. Failed LLM episodes were rerun by jobs that were already queued.
3. **No final solve failed.** All 9600 finished normally.
4. **The LLM cost no money.** Kuma's GPUs are free for the course. For comparison, at OpenRouter's list prices
   in the plan ($0.06 per million input tokens and $1.96 per million output tokens), the tokens we used would cost
   about $19 (estimate). On OpenRouter, the replies were about 1.8 times longer than on Kuma (3102 against 1717
   output tokens per reply, measured on a few episodes), so the real price would be closer to $30 (estimate).
5. **Timing noise stayed small.** The repeated defaults differ from the first run by 0.1% (hard) and 0.9% (easy).

### What did not go well, and what we did about it

1. **Codex was too slow.** In a 3-probe test, it spent 4-15 min between probes, against 17 s per probe on
   OpenRouter in the pilot (`RESEARCH_PLAN.md`, section 8). It also needed a laptop online for the whole run. We
   dropped it.
2. **OpenRouter looked too expensive at the time.** We estimated $60-90 and moved the LLM to Kuma. In hindsight,
   the estimate above ($19-30) suggests the cost would have been acceptable. We have not rechecked how the first
   estimate was made.
3. **Kuma's GPUs are slow for this model.** One reply ran at about 23 tokens per second on Kuma, against about 200
   on OpenRouter. Kuma's L40S GPUs have about 864 GB/s of memory bandwidth, against about 3350 GB/s for an H100
   (from memory, not checked), and token speed mostly depends on that. Waiting for the LLM took 72% of a hard
   LLM-alone episode.
4. **Setting up vLLM on Kuma took several tries.** Kuma's NVIDIA driver supports only CUDA 12.6. The newest vLLM
   needed CUDA 13, so we installed vLLM 0.32.0 built for CUDA 12.9. We also had to fix a library mismatch in
   `torchcodec` and turn off a sampler that needs a compiler (`VLLM_USE_FLASHINFER_SAMPLER=0`).
5. **Jed's compute nodes cannot reach Kuma's compute nodes.** They can reach Kuma's login node. So each LLM job
   opens an SSH tunnel through it, with a key that is only allowed to forward ports.
6. **One server got too much load.** Odd batches used one server and even batches the other. The first server
   had up to 16 requests waiting and its memory 94% full, while the second had none waiting. Requests waited
   more than the 15-minute timeout, and 10 episodes failed. We raised the timeout to 1 hour and reran those
   episodes. These reruns happened hours later than the rest of their batch. That does not change the final
   scores, but the LLM ran under a different server load.
7. **Replies cut off at 8192 tokens** (section 4.8). They cost about 27 hours of LLM time in total and may have
   caused early stops. Our older pipelines used 16384, and the batch pipeline now passes `--max-tokens 16384` for
   future runs. Today's batches were not rerun, so that all 200 episodes stay comparable.
8. **Capping for easy probes was not written.** The plan wanted easy probes to stop once they are clearly worse
   than the best so far. Without it, the easy probes took 607 hours in total. The results are still valid; only
   the tuning took longer.
9. **The hard runtime score is useless.** No hard run proved optimality in 300 s, so every method scores 600 s on
   it. Only the PDI matters on the hard track.

## 8. Comparison with the earlier experiments

| | Earlier hard run (October) | Pilot (December 7) | This round |
|---|---|---|---|
| Problems | 95 hard | 5 easy | 50 hard + 50 easy |
| Seeds per probe | 1 | 1 or 3 | 3, plus a retest on 3 more |
| Final seeds | 4 | 4 | 8 |
| LLM server | local GPU | OpenRouter | Kuma |
| LLM against random search | LLM clearly better (quality 21.5% against 5%) | about the same | hard: LLM better by 4 PDI points; easy: random search better |

- **The LLM's advantage on hard problems is smaller with 3 seeds than with 1.** The October run measured solution
  quality on one probe seed. This round measures the PDI on 3 seeds. The two scores differ, so the numbers are not
  directly comparable.
- **Easy problems are still hard to tune reliably.** The pilot and the October run found no reliable gain. This
  round finds one, but only with the retest and for some methods.

## 9. Limitations

- 50 problems per track. Many intervals in Table 4.3 are wide.
- One LLM (Qwen3.8-27B), one prompt and a limit of 8192 tokens per reply.
- 79 of 200 LLM episodes stopped early, so the LLM had less budget than random search and SMAC.
- The categories have 10-24 problems each.
- On the easy track, the probes were not capped, unlike the plan.

## 10. What to do next

1. **The free checks on saved results** (`RESEARCH_PLAN.md`, section 7). They need no new solves: fewer probes,
   adaptive seeds, short probes for hard problems, capping hard probes, and Gurobi's work count instead of seconds.
2. **Results per MIPLIB tag** (`set_partitioning`, `knapsack`, ...), to look for problem types where the LLM helps.
3. **If there is time:** rerun the two LLM methods with 16384 tokens, to see if the cut-offs mattered.
4. **Update `docs/RESEARCH_PLAN.md`** with Kuma, the shared license, the easy calibration and these results.

## 11. Open questions and decisions for the team

Decisions taken during the run, to confirm or overrule:

1. Kuma instead of OpenRouter for all LLM stages.
2. No capping on easy probes, unlike the plan.
3. The easy calibration used 4 slots per solve group, the hard calibration used 2.
4. 10 episodes were restarted after timeouts and ran later than their batch.
5. All runs used 8192 tokens per reply. 16384 is set for future runs only.
6. The two idle Kuma servers were cancelled on 2026-12-10.

Open questions:

- Is the LLM's weakness on easy problems about the LLM, or about its noisy choices? Its retest choice is no better
  than its 3-seed choice.
- Do the cut-off replies cause the early stops, or do difficult problems cause both?
- Should the Codex scripts (`scripts/codex_batch.sh` and related changes) be kept or dropped?
- Should the Kuma SSH key be removed if Kuma is not used again?
