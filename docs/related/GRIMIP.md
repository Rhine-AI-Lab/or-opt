# GRIMIP (Luo et al., arXiv 2606.23299v1, 22 Jun 2026)

"GRIMIP: A General Framework for Instance-Specific Configuration of MIP
Solvers Using LLMs." The authors are from CUHK-Shenzhen and Huawei Noah's
Ark. The paper gives no code link.

## What it does

GRIMIP tunes Gurobi **parameters only** for each instance, using Bayesian
optimization (BO) with the LLM in every role:

1. **Features.** Static features come from the model: variable and constraint
   counts and types, matrix density, coefficient statistics. Dynamic features
   come from a **30 s default Gurobi run**: root gap, root LP time and value,
   simplex iterations, nodes, tree depth, cut counts by type, presolve
   reductions, and solution counts and objectives (Tables 4–5).
2. **Automated Space Selection (ASS).** Given the features and a list of
   Gurobi parameters with one-line descriptions and ranges, the LLM picks
   **k = 6** parameters to tune. There is an optional dynamic mode that
   re-selects after each iteration.
3. **Warm start.** The LLM proposes N diverse initial configurations, which
   are all evaluated.
4. **Loop.** Each iteration:
   - the LLM proposes K candidates from the history;
   - the LLM predicts the mean and standard deviation of each candidate's
     score;
   - the candidate with the highest Expected Improvement (EI) is chosen;
   - one real Gurobi evaluation runs (300 s, PDI).

   Stopping: about 20 evaluations at most (5 initial, patience 4); about 11
   evaluations on average.
5. **Output:** the best observed configuration.

The LLM sees **only numeric features and parameter descriptions**. It gets no
natural-language description, no model code, no documentation beyond the
parameter one-liners, and no solver logs.

Main model: DeepSeek-V3.2-Exp. Also tested: Qwen3-235B, Gemini 2.5 Flash,
GPT-5, gpt-oss-20b, Qwen3-32B and Qwen3-8B. These were all worse than
DeepSeek on IP, and model size didn't predict quality.

## Data

The seven sets follow the dataset choice of L2P-MIP (Liu et al., ICLR 2024).
All are MPS-style instances with no natural-language description or source
code.

| Set | Difficulty | Metric | Size (vars) |
|---|---|---|---|
| MIK (mixed-integer knapsack) | medium | runtime | 255–520 |
| CORAL | medium | runtime | 62–573K |
| MIRP (maritime inventory routing) | hard | PDI | 2K–194K |
| MIPLIB 2017, "all hard instances" | hard | PDI | 71–1.6M |
| ML4CO 2021 Item Placement | hard | PDI | 1,083 |
| ML4CO 2021 Load Balancing | hard | PDI | 61,000 |
| ML4CO 2021 Anonymous | hard | PDI | 37,881 |

**The number of instances per set is never stated.**

## Where the benchmarks come from (checked 2026-10-15)

| Set | Source | Contents | Description/code? |
|---|---|---|---|
| MIK | atamturk.ieor.berkeley.edu (via the L2P-MIP README) | MPS | no |
| "CORAL" | Almost certainly **CORLAT** (Gomes et al. 2008 corridor instances, coral.ise.lehigh.edu). L2P-MIP, which GRIMIP follows, names it CORLAT. | MPS | no |
| MIRP | mirplib.scl.gatech.edu: 72 Group-2 instances (120/180/360 periods), MPS/LP plus underlying data and best bounds | MPS + data | paper describes the core model |
| MIPLIB hard | miplib.zib.de, status tag "hard" (the tag changes over time; v29 is unspecified) | MPS, licensed per instance | short descriptions only |
| Item Placement | ML4CO (github ds4dm/ml4co-competition, DATA.md; Google Drive): 9,900 / 100 / 100 instances | `.mps.gz` + `.json` of initial bounds | NL description and formulation in DATA.md |
| Load Balancing | same: 9,900 / 100 / 100 | same | same |
| Anonymous | same: 98 / 20 / 20. A curated MIRPLib subset. | same | none (anonymized) |

GRIMIP doesn't state which subset or how many instances it used.

## Evaluation

- Gurobi 11.0.1, single thread, AMD EPYC 9754 (a sibling of our 9654).
- **PDI** is the primal-dual integral over a 300 s limit, using
  `Gap(t)·Δt`. The formula is written as an absolute objective difference,
  but the reported values (≤ 300) imply a normalized gap.
- MIK and CORAL use time to optimality instead.
- Final evaluation: "5 in-distribution assessments" of each method's
  configuration on the same instances.
- Baselines: Default, Random search, SMAC-P (one configuration for the whole
  population), SMAC-I (per instance), Gurobi's tuning tool, LLAMBO, ifBO and
  TuRBO. **All baselines are restricted to one fixed space of 6 parameters**
  (MIPFocus, Heuristics, Cuts, Presolve, Method, VarBranch). Per-instance
  baselines get the same wall-clock tuning budget as GRIMIP.

## Results (Table 2, PDI improvement over default)

| Set | GRIMIP | Best baseline |
|---|---|---|
| IP | 31.7% | ifBO 24.1% |
| LB | 45.6% | LLAMBO 44.9% |
| Anonymous | 25.4% | SMAC-I 23.3% |
| MIRP | 42.3% | TuRBO 29.5%; Random 25.8% |
| MIPLIB | 12.7% | ifBO and TuRBO 12.1% |
| MIK | no gain | — |
| CORAL | no gain | — |

On the medium sets the authors themselves say tuning cost far exceeds any
benefit.

## Critical points

1. **Tuning cost is not charged.** The average tuning time is about 3,500 s
   per instance with DeepSeek (Fig. 5), spent to improve a 300 s solve. Run
   end to end, this is a large slowdown, not a speedup. Running default
   Gurobi for those 3,500 s is never compared.
2. **The search spaces are unequal.** GRIMIP chooses its 6 parameters from
   the full set, while every baseline is locked to one fixed 6. Without
   space selection, GRIMIP scores 152.45 PDI on IP versus 152.28 for
   SMAC-I, which is essentially equal. **The measurable LLM contribution is
   choosing which parameters to tune.** Gurobi's tuning tool is also
   handicapped by the 6-parameter restriction.
3. **No variance reporting.** There are no confidence intervals, no
   instance counts, and no seed analysis, even though the paper's theory
   assumes run-to-run noise. "Best of about 11 noisy runs" is selected
   in-sample; the 5 re-evaluations only partly correct that winner's curse.
4. **Ablations are on IP only.** The cross-model comparison appears to be
   on IP only too.
5. **The theory is generic.** It is a finite-arm convergence bound under a
   minimum-selection-probability assumption, and says nothing specific
   about LLMs.

## Relevance to this project

- **It covers the config-only, iterative, features-only corner of
  `research_direction.md`.** A parameter-only agent from us would be
  incremental.
- **Where we can differ:**
  - semantic inputs: `N_I`, `C_I` and the docs, not just features;
  - primal and search interventions: starts, hints, priorities, and agent
    code;
  - end-to-end accounting with agent time charged;
  - an open tool loop instead of a fixed BO pipeline.
- **Use as baselines:**
  - a GRIMIP-style condition (features plus parameters only), reimplemented
    because there is no code;
  - SMAC-I and random search with matched budgets;
  - Gurobi's tuning tool on the **full** parameter space.
- **Report PDI@300 s** alongside our time-to-ε metric, for comparability.
- Their datasets lack `N_I`/`C_I`, so they can't directly test our setting.
  The ML4CO sets, MIRP and MIPLIB are still useful for a features-only
  comparison.
- The archived agent's draft already cited this paper (`LuoEtAl2026GRIMIP`).
