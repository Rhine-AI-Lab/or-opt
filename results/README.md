# Results summary

Status as of 2026-10-18 (short version: `results/SUMMARY.md`). Raw data in `runs/` (git-ignored); the numbers below come from
`scripts/lab_experiments/compare.py` and the episode files listed in each section.

## 1. Goal and setting

We replicate the setting of **GRIMIP** (Luo et al., arXiv 2606.23299, see `docs/related/GRIMIP.md`), an LLM-driven
Bayesian optimization method for tuning Gurobi parameters on each instance. Then we compare our Qwen agent against it.

| | GRIMIP | Ours |
|---|---|---|
| Solver | Gurobi 11.0.1, 1 thread, 300 s | same (`.venv-grb11`) |
| Task | ML4CO Load Balancing, 100 test instances (their largest gain: 45.6%) | same instances (`instances_hidden/2_load_balancing/test`) |
| Metric | primal-dual integral (PDI) over 300 s, lower is better | same, two variants (see §2) |
| Search space | ≤6 params chosen from a pool of 15 | full 15-param pool (`params.py`) |
| LLM | DeepSeek-V3.2-Exp, temperature 0.1 | Qwen3.8-27B (local vLLM), temperature 0.6, thinking on |
| What the LLM sees | numeric features (static + 30 s default run) | same features + inspection tools (rows/columns/groups of the MPS) |
| Tuning cost | not charged | not charged ("protocol A") |
| Final evaluation | not fully specified | 5 seeds (0–4) per instance |

Parallelism: up to 46 solves run at once as host processes, 1 pinned physical core each with a 16 GB cap. Docker is
not used because the WLS license allows only 2 sessions.

## 2. Measurement notes (read before the numbers)

- **Two PDI definitions.** `pdi` follows the paper's stated definition: gap = 1 until the first incumbent and
  bound, integrated over [0, 300] s. `pdi_recorded` integrates only over the recorded trajectory points, which
  ignores the time before the first incumbent. GRIMIP's reported default (2.72) matches `pdi_recorded`, so their
  implementation evidently uses that variant. The two can rank configurations differently, because
  `pdi_recorded` does not penalize a slow start. We report both.
- **Two recording bugs were fixed before the runs below.**
  1. The bound was missed early on; we now also record MIPNODE callbacks.
  2. Incumbents were recorded late: MIPSOL_OBJBST is the value *before* the new solution, which delayed some
     incumbents by up to ~50 s. We now use MIPSOL_OBJ.

  All results from before the fixes were discarded. `scripts/lab_experiments/check_trajectory.py` checks recorded incumbent
  times against the Gurobi log; sampled runs match to within 1 s.

## 3. Baseline calibration: default Gurobi

`runs/lb_test_default`: 100 instances × 5 seeds.

| | Ours | GRIMIP paper |
|---|---|---|
| `pdi_recorded` (GRIMIP's apparent metric) | **2.23** | 2.72 |
| `pdi` (stated definition) | 8.90 | – |

Default on the separate validation split (`runs/lb_valid_default`): `pdi_recorded` 2.31, `pdi` 8.38.
Our setup is close to theirs; the remaining difference is plausibly hardware. GRIMIP's other reported numbers on this
task, for reference (their metric): Random 6.00, SMAC-P 10.12, SMAC-I 1.77, GPTT 3.11, LLAMBO 1.50, ifBO 5.84,
TuRBO 6.40, **GRIMIP 1.48**.

## 4. Experiment A: single-shot steerer (done)

`runs/lb_test_agent_single`. The agent sees the features, may inspect the model (≤15 turns), and submits **one**
parameter configuration. It has no probe solves. The configuration is then evaluated on seeds 0–4.

| Metric | Default | Single-shot | Change | 95% CI of diff | Agent ≤ default |
|---|---|---|---|---|---|
| `pdi_recorded` | 2.23 | 3.16 | **−41.5% (worse)** | +0.61 … +1.29 | 35% of instances |
| `pdi` | 8.90 | 10.66 | **−19.7% (worse)** | +1.27 … +2.27 | 21% of instances |

**The single-shot agent is significantly worse than default.** This agrees with GRIMIP v2 Table 1, where one-shot LLM
advice is not useful (DeepSeek +2.0%, GPT-5.5 +3.6% worse).

Why: the agent applies a generic rule of thumb instead of reasoning about the instance. MIPFocus appears in 95/100
configurations and Cuts in 87/100; the most common choice is `{MIPFocus: 2, Cuts: 3}`. Effect by choice, as the
change in mean `pdi_recorded` versus default:

| Choice | n | Δ `pdi_recorded` |
|---|---|---|
| MIPFocus=2, Cuts=3, Heuristics ~0.1 | 21 | ±0.00 |
| MIPFocus=2, Cuts=3 | 31 | +0.18 |
| MIPFocus=1 (with Heuristics ~0.1) | 18 | +3.2 … +3.9 |
| MIPFocus=3 | 7 | +2.0 … +3.6 |

Cost: median 6 turns and ~475 s of LLM time per instance. The LLM time is inflated because 16 episodes share one GPU.

## 5. Experiment B: iterative agent with probes (done)

`runs/lb_test_agent_iterative`. Same tools as single-shot, plus `probe`: a full 300 s solve on **seed 0** that
returns `pdi` and a log excerpt. The agent can run ≤50 probes and ≤120 turns, then submits a configuration. If it
does not submit, the best probe is used. The submitted configuration is evaluated on seeds 0–4. **Seeds 1–4 are the
out-of-sample result**; seed 0 was used for the search.

Note: the probes report the stated-definition `pdi`, so the agent optimizes that metric, not GRIMIP's
`pdi_recorded`.

### Results

All columns are lower-is-better PDI means over 100 instances; Imp. = relative improvement over default.

| Seeds | Metric | Default | Single-shot | Iterative | Imp. | 95% CI of diff | Iterative ≤ default |
|---|---|---|---|---|---|---|---|
| 1–4 (out of sample) | `pdi` | 8.94 | 10.69 | **6.55** | **+26.7%** | −2.95 … −1.86 | 83% |
| 1–4 (out of sample) | `pdi_recorded` | 2.23 | 3.18 | **1.99** | **+10.9%** | −0.39 … −0.08 | 62% |
| 0–4 | `pdi` | 8.90 | 10.66 | 6.21 | +30.2% | −3.22 … −2.18 | 85% |
| 0–4 | `pdi_recorded` | 2.23 | 3.16 | 1.91 | +14.4% | −0.46 … −0.18 | 67% |

**The iterative agent clearly beats default on unseen seeds**, under both metrics. Most of the in-sample gain on
seed 0 carries over: the best probe on seed 0 averaged 4.73 vs 8.74 for default, and on unseen seeds the submitted
configurations score 6.55 vs 8.94. Part of the seed-0 gain was therefore seed luck, as expected.

Comparison with GRIMIP (their metric ≈ our `pdi_recorded`, different hardware): GRIMIP reports 2.72 → 1.48
(45.6%); we get 2.23 → 1.99 (10.9% out of sample). So on GRIMIP's metric we are well short of GRIMIP and close to
SMAC-I (1.77 vs their default 2.72, i.e. 35%). The comparison is imperfect in two ways:
- **Different objectives.** Our agent optimized the stated `pdi`, which also penalizes a slow first incumbent. On
  that metric the gain is larger (26.7%).
- **Unclear evaluation seeds.** GRIMIP does not say whether its final numbers are on the tuning seed.

### Search statistics (100 instances)

| | Value |
|---|---|
| Probes per instance | median 30.5 (range 17–46); GRIMIP averages ~11 evaluations |
| Turns | median 67.5 |
| Auto-submitted (agent did not submit itself) | 13 / 100 |
| Time per instance | median ~6,050 s LLM + ~9,170 s probes; GRIMIP ~3,500 s |

The configurations are diverse, unlike the single-shot ones: few repeat across instances. Parameters used:
Heuristics 69, Cuts 52, Method 47, MIPFocus 36, VarBranch 26, GomoryPasses 26, NodeMethod 20, Symmetry 18,
Presolve 17. The agent's rationales cite the probes it tested and rejected. For example, it reports that
VarBranch=1 + GomoryPasses=100 beat MIPFocus 1/2/3, Cuts 1/2/3 and others.

**Caveat:** we have no search baseline at the same budget yet. The agent used ~30 probes, about 3× GRIMIP's
budget. Without random search or SMAC at 30 probes, we cannot say how much of the gain comes from the LLM's
reasoning rather than from the search budget.

## Figures

Regenerate with `.venv/bin/python scripts/lab_experiments/plot_results.py` (writes `results/figures/`). The figures cover all
experiments (Load Balancing and MIPLIB); `results/SUMMARY.md` § Figures describes each one, and § "What seed means
here" defines seeds. Every figure states task, instances, time limit, tuning objective and seeds in its titles.

![overview](figures/overview.png)
![seed overfitting](figures/seed_overfitting.png)
![per instance](figures/per_instance.png)
![gap over time](figures/gap_over_time.png)
![search progress](figures/search_progress.png)
![parameters](figures/parameters.png)

## 6. Other objectives on Load Balancing: time to best known, final quality (stopped)

PDI rewards early progress, and §Figures shows the PDI-tuned configurations give up end-of-run quality to get it.
So we repeat experiments A and B with two other objectives the agent optimizes (`src/gurobi_steer/metrics.py`):

- **ttb (time to best known):** seconds until the incumbent first reaches the instance's reference value.
  Runs that do not reach it within 300 s score 600 (PAR2). The bound is irrelevant.
- **quality:** relative gap of the final (300 s) incumbent to the reference value. 0 = matched, negative =
  beaten, 1 = no solution.

The reference values (`results/lb_test_reference.json`, built by `scripts/lab_experiments/build_reference.py`) are frozen: the best
objective over all 4,647 runs we already had per instance. 8 of them are proven optimal. The agent is told the
target value and the objective (`prompts/objective_*.md`). For ttb, probes stop as soon as the target is reached.
Evaluations always run the full 300 s, so every method is scored on every metric.

**Existing methods scored on the new metrics** (seeds 1–4, 100 instances; Better/Worse = share of instances
strictly better/worse than default):

| Metric (lower is better) | Default | Single-shot (PDI) | Iterative (PDI) |
|---|---|---|---|
| ttb, mean s | **118** | 224 (better 23% / worse 75%) | 178 (29% / 70%) |
| reached reference within 300 s | **88%** | 71% | 80% |
| quality, mean final primal gap | **0.015%** | 0.053% (3% / 35%) | 0.025% (8% / 24%) |
| final optimality gap | **0.29%** | 0.36% (10% / 53%) | 0.35% (9% / 58%) |

The PDI-tuned configurations are significantly *worse* than default on all end-of-run metrics: every CI excludes
0. The 26.7% PDI gain is a pure trade of final quality for early progress.

Caveat on headroom: under `quality`, default already matches the reference on 87% of runs, so the room for
improvement is small. ttb has more room (12% of default runs miss the reference; the median time is 34 s).

**Stopped (2026-10-16).** Agent runs that *optimize* ttb/quality on LB were started
(`scripts/lab_experiments/lb_objectives_pipeline.sh`) and then stopped: the reference is the best value seen in our own runs, not a
known optimum, and the agent is told it. That makes the target circular (it depends on which methods ran) and
for most instances not proven optimal. The cross-metric table above is still valid as a description of the PDI-tuned
configurations. Partial outputs remain in `runs/lb_test_agent_{single,iterative}_{ttb,quality}`; do not use them.
These objectives are now studied on MIPLIB 2017, where published optima exist (§8).

## 7. Open items / next steps

1. Same-budget baselines on MIPLIB hard: random search done (section 8: the agent is significantly better on
   both objectives); SMAC running.
2. A GRIMIP reimplementation from the v2 prompts, if we want a head-to-head on our hardware.
3. Other GRIMIP tasks: MIRP (their second-largest gain), Item Placement, Anonymous, MIPLIB.
4. Protocol B: end-to-end, with LLM and probe time charged.
5. Later: semantic inputs (NL description, code) and FrontierOR.

## 8. MIPLIB 2017: objectives with known optima (running)

Every instance used here has a **published optimal value** (`miplib2017-v37.solu`, `=opt=` lines), so time to
optimum and final quality are measured against a fixed external target, unlike §6. Setup is protocol A as before
(Gurobi 11.0.1, 1 thread, seeds 0–4, the iterative agent probes on seed 0; report seeds 1–4). Only MPS files exist
(no generator code or model text), so the agent sees the MPS-based tools and 30 s default-run features.

**Hard set** (GRIMIP's MIPLIB set is "all hard instances"): the 104 instances tagged hard in `hard-v31.test`. 9 are
infeasible, which leaves **95** with a published optimum (`benchmarks/miplib2017/hard_candidates.txt`). 300 s limit.
Objectives: `quality` (primal gap of the final incumbent to the optimum) and `pdi` (to compare with GRIMIP's
12.7%).

| Default Gurobi, 95 hard, 300 s, 5 seeds | Value |
|---|---|
| never finds a solution (all 5 seeds) | 22 instances |
| some seed without a solution | 28 instances |
| proves optimality (any seed) | 3 instances |
| mean final primal gap to optimum (`quality`) | 0.439 |
| mean final optimality gap (capped at 1) | 0.599 |
| mean PDI / PDI on recorded points | 198 / 186 |

So within 300 s on one thread most hard instances are far from solved, and ~23% get no incumbent at all; quality
is dominated by "finds any solution or not".

**Easy set**: from the 697 easy instances with an optimum, a 600 s seed-0 default screen gave 294 solved in <10 s,
229 in 10–300 s, 174 slower or unsolved. Of the 229, 4 ended with an objective that does not match the published
optimum to 1e-4 (dale-cta, neos-3083784-nive, neos-619167, shiftreg2-7; numerics or tolerance) and were excluded,
leaving 225. 100 chosen at random (seed 0): `benchmarks/miplib2017/easy_selected.txt`. Limit 600 s, objective
`runtime` (time to proven optimality, PAR2 = 1200 s if unsolved).

### Single-shot results (seeds 0–4; no probes, so all seeds are out of sample)

**Hard, quality-tuned** (94 instances; neos-3740487-motru has no evaluation yet, see below):

| Metric | Default | Single-shot | 95% CI of diff |
|---|---|---|---|
| quality (final primal gap) | 0.433 | 0.423 (better 41% / worse 28%) | −0.041..+0.020 |
| ttb (s, PAR2 600) | 526 | 516 | −21.7..+0.9 |
| pdi_recorded | 184 | 175 | −21.1..+0.0 |

No significant difference on any metric. 79/95 submissions set MIPFocus=1, 5 submitted default.

**Hard, pdi-tuned** (95): pdi_recorded 182.3 vs 185.6 (+1.8%, CI −11.9..+3.8), pdi +1.1% (CI −6.0..+1.5),
quality unchanged. Not significant; GRIMIP reports 12.7% with ≤50 tuning runs, which is the iterative setting.

**Easy, runtime-tuned** (100 instances, 600 s):

| Metric | Default | Single-shot | 95% CI of diff |
|---|---|---|---|
| runtime (s, PAR2 1200) | **99** | 232 (better 25% / worse 75%) | +84..+189 |
| ttb to optimum (s) | **55** | 129 | +40..+116 |

Significantly worse: 2.3× slower on average. Common choices are MIPFocus=2 (55) and Cuts=3 (54); 11 submitted
default. Median LLM time was 516 s per instance, so even an equal result would not pay off.

### Hard, iterative, quality-tuned (≤50 probes on seed 0; table: 94 instances; all 95 after the rerun: quality 0.341 vs 0.434, CI −0.142..−0.051)

| Metric, seeds 1–4 (out of sample) | Default | Single-shot | Iterative | 95% CI (iterative − default) |
|---|---|---|---|---|
| quality (final primal gap) | 0.428 | 0.431 | **0.334** (better 56% / worse 15%) | −0.143..−0.052 |
| final optimality gap | 0.592 | 0.604 | **0.534** | −0.104..−0.021 |
| pdi_recorded | 183.6 | 176.4 | **165.9** (+9.6%) | −29.8..−7.0 |
| ttb to optimum (s) | 523 | 519 | 509 | −31.2..+0.1 |

On seed 0 (probed) the quality gain is 43%, out of sample 22%: some seed overfitting, but unlike the easy runtime
case a large, significant gain survives. It comes from two sources: the tuned configuration finds a feasible solution
on 7 instances where default never does in 300 s (1 the other way; 310 vs 283 of 376 runs have a solution), and on
the 68 instances where both always find one, the mean primal gap drops from 0.240 to 0.183. As a side effect PDI
improves by 9.6% out of sample (GRIMIP: 12.7% with PDI as the target and DeepSeek-V3.2). Cost per instance (not
charged, as in GRIMIP): median 28 probes, 2,989 s LLM, 8,640 s probing, against one 300 s solve. 14 instances
submitted default, 33 hit the probe budget and were auto-submitted.

### Hard, iterative, pdi-tuned (table: 91 instances; all 95 after the reruns: pdi_recorded 165.9 vs 184.8, −10.2%, CI −30.4..−9.2)

Seeds 1–4: pdi_recorded 161.0 vs default 179.9 (**+10.5%**, better 56% / worse 29%, CI −31.0..−8.5); pdi 174.7 vs
193.0 (+9.4%, CI −27.1..−10.7); quality 0.352 vs 0.410 (CI −0.101..−0.021); final gap 0.512 vs 0.579. Seed 0
(probed): pdi_recorded +19.8%. GRIMIP: 12.7%. Median 26 probes, 6,127 s LLM, 7,940 s probing; 7 submitted default.

### Hard, same-budget random search (`scripts/methods/run_search.py --method random`, `runs/miplib_hard_random`)

Per instance, as many probes as the agent used (separately for each objective; one shared probe sequence, so the
probes run are the maximum of the two budgets): probe 0 = default, then k ~ U{1..6} pool parameters at uniform
values; all on seed 0. The best probe among the first n (ties: earliest) is evaluated on seeds 1–4. 2,797 probes
(5.1 h) + 760 evaluations (1.4 h) on 46 slots, 0 failures.

| Seeds 1–4, 95 instances | Default | RS quality-selected | Agent quality | RS pdi-selected | Agent pdi |
|---|---|---|---|---|---|
| quality | 0.434 | 0.413 (−5.0%, CI −0.046..−0.000) | **0.341 (−21.5%)** | 0.413 (−4.9%, n.s.) | 0.378 (−12.9%) |
| pdi_recorded | 184.8 | 179.4 (−2.9%, n.s.) | 167.3 (−9.4%) | 175.7 (−4.9%, CI −17.3..−2.7) | **165.9 (−10.2%)** |
| pdi | 197.5 | 195.1 (−1.2%, n.s.) | 185.0 (−6.3%) | 187.5 (−5.1%, CI −15.5..−5.2) | **180.0 (−8.8%)** |
| final gap | 0.597 | 0.581 | 0.539 | 0.567 | 0.533 |

Paired, agent vs random search on its own objective: quality 0.341 vs 0.413 (−17.4%, CI −0.110..−0.036); pdi
180.0 vs 187.5 (CI −15.1..−1.0), pdi_recorded 165.9 vs 175.7 (CI −18.7..−1.8). Seed 0 (probed): RS quality −24.0%,
pdi_recorded −12.9% (agent −42.1%, −20.0%). RS kept default on 37/95 (quality) and 31/95 (pdi) instances; the
agent submitted default on 14 and 7.

SMAC (SMAC3 2.4.1, HPO facade, one search per objective and instance with the agent's budget, defaults first;
all 15 pool parameters may be set at once): running, `runs/miplib_hard_smac`.

### Easy, iterative (≤50 probes on seed 0, runtime objective)

Table: 99 instances. With the supportcase11 rerun (100): seeds 1–4 110.3 vs 104.4 s, CI −11.0..+26.3.

| Runtime (s, PAR2 1200) | Default | Iterative | 95% CI of diff |
|---|---|---|---|
| seed 0 (the seed it probed on) | 78.3 | 45.6 (better 91%) | −42.6..−23.6 |
| seeds 1–4 (out of sample) | 105.3 | 111.3 (better 54% / worse 46%) | −11.6..+26.5 |

Geometric-mean runtime ratio tuned/default: 0.51 on seed 0, 0.87 on seeds 1–4. 15 instances are ≥2× faster
out of sample and 5 are ≥2× slower. Almost all of the in-sample gain is **seed overfitting**: on MIP, runtime
varies a lot with the random seed, and choosing the best of ~31 probes on one seed picks configurations that
were lucky on that seed. The mean out-of-sample difference is not significant. Cost per instance: median 31 probes,
3,841 s LLM and 5,422 s probing, against a default solve of ~100 s. Implication: probes for a runtime objective
need several seeds (or a held-out seed check before submit) to mean anything.

**Incident (2026-10-17):** one hard configuration (Method=2 barrier root on neos-3740487-motru) sat at the 16 GB
cgroup cap and swapped for 17 h instead of stopping at 300 s, which blocked the hard chain. Workers now set Gurobi
SoftMemLimit=12 GB (status 17 MEM_LIMIT, incumbent kept), solver cgroups have no swap, and the runner kills a worker
after 2× the limit + 10 min (commit b7b4be1). The 5 stuck evaluations and one easy iterative episode
(supportcase11) failed and will be rerun from cache.

Pipeline: `scripts/lab_experiments/miplib_screen.sh` then `scripts/lab_experiments/miplib_pipeline.sh` (hard chain on 30 cores with Qwen :8000,
easy chain on 16 cores with Qwen :8001). Outputs `runs/miplib_{hard,easy}_{single,iterative}_<objective>`.

## File map

| Run | Directory |
|---|---|
| 30 s feature runs (agent input) | `runs/lb_test_features30` |
| Default, 5 seeds | `runs/lb_test_default` |
| Single-shot episodes and eval | `runs/lb_test_agent_single/{episodes,eval,summary.csv}` |
| Iterative episodes and eval | `runs/lb_test_agent_iterative/{episodes,eval,summary.csv}` |
| Pipeline script / log | `scripts/lab_experiments/lb_pipeline.sh`, `runs/lb_pipeline.log` |
