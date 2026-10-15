# Roadmap: a real agent–Gurobi interaction loop

## Why the previous attempt didn't answer the question

The autonomous agent (Sep–Oct 2026, archived) found that Qwen-chosen starts
never beat fixed heuristic starts once inference time was charged. That result
doesn't test `research_direction.md`, for five reasons:

1. **No real interface.** The agent never saw the reference code `C_I` or the
   real Gurobi docs. It got no solver feedback in the headline runs. It picked
   from 4–6 pre-coded constructors plus at most 2 parameters, in one shot.
2. **Speedup was undefined.** Most instances hit the time limit without a
   proof, so the agent switched the metric to incumbent AUC. That replaced the
   `T_default / T_E2E` objective.
3. **Only one solver seed.** MIP run times vary a lot from seed to seed, and a
   single seed can't separate an effect from noise.
4. **No generic tuning baseline.** Nothing compared the agent with Gurobi's
   own tuning tool or random parameter search under the same budget.
5. **Inference was not amortized.** About 16 s of inference against a 600 s
   horizon decided the outcome. The comparison never tested a setting where
   the agent's cost is paid once per problem family.

## Design

### Instances

There are two kinds, both supported end to end (see ENVIRONMENT.md):

- **`code`:** `N_I`, formulation, reference code `C_I` and instance data.
  The harness runs `C_I` and intercepts its `optimize()`. Sources:
  FrontierOR, OPTEngine.
- **`mps`:** a model file, with an optional description and formulation.
  Sources: ML4CO Item Placement and Load Balancing (with descriptions),
  MIRPLib and MIPLIB.

Every instance is calibrated before use (see Evaluation).

### Agent–solver environment

Specified in [ENVIRONMENT.md](ENVIRONMENT.md):

- the fixed model;
- tools for observing, computing (including sandboxed `run_python`) and
  configuring;
- the semantic guard;
- versioned prompts;
- complete per-episode logging.

### Evaluation

- **Target:** time to proven gap ≤ ε (Gurobi's default `MIPGap`, adjustable),
  as in the research direction.
- **Instance selection:** keep instances where default Gurobi proves
  optimality in roughly 30 s to 30 min, median over seeds. Speedup is then
  defined, and there is headroom over agent cost.
- **Variability:** at least 5 Gurobi seeds per instance and method. Report the
  shifted geometric mean, with unsolved runs censored at the cap.
- **Two settings:**
  - **per-instance:** `T_E2E = T_agent + T_solver`.
  - **amortized:** one intervention per family, decided on training
    instances and evaluated on held-out ones.
- **Two numbers per setting:** solver-only speedup answers "does the
  intervention help at all?". E2E speedup answers "does it pay for itself?".
- **Baselines:**
  - default Gurobi;
  - Gurobi's tuning tool (`model.tune()` / `grbtune`) given the same wall
    budget as the agent;
  - random search over the same parameter space with the same budget;
  - for the amortized setting, the best fixed configuration per family.
- **Hardware:** see Parallel execution. Machine, container resources and
  Gurobi version are recorded per run.

### Parallel execution

Every Gurobi solve (baseline, probe, final) runs in its own container from
`docker/Dockerfile` (image `or-opt-solver:13.0.2`). The WLS license is
mounted read-only. Verified on 2026-10-15: 48 concurrent license sessions all
succeeded, and pinned containers see only their own cores.

Identical resources per container:

- `--cpuset-cpus` set to physical cores only (0–191). SMT siblings 192–383
  stay unused so that two containers never share a core.
- Cores are allocated inside one CCD of 8 cores sharing an L3 cache, and
  never across NUMA nodes.
- A fixed `--memory` limit, and the same `Threads` value inside the container.

Default: `Threads=4` on 4 physical cores, giving up to 2 containers per CCD.
Part of the 24 CCDs stays free for the vLLM host process and for other users,
because this machine is shared (about 40 users, load about 12).

Contention can't be removed entirely, since memory bandwidth and other users'
processes are shared. Two mitigations:

1. **Constant load.** The scheduler keeps the number of running containers
   fixed and interleaves methods randomly across slots, so contention affects
   every method equally.
2. **Deterministic effort.** Every run records Gurobi's `Work` (deterministic
   work units) alongside wall time. Solver-only comparisons use `Work`.
   End-to-end comparisons use wall time.

The agent's LLM side is a single shared vLLM server for Qwen3.8-27B. Agent
episodes run concurrently, and their latency depends on how many are
batched. The number of concurrent episodes is therefore fixed per experiment
and recorded.

### Instance sources (checked 2026-10-15 in the archive)

**FrontierOR**
- 180 problems from papers.
- Each problem has a description, formulation, and reference code that is
  generic over the instance JSON (`gurobi_code.py --instance ...`).
- Each has a feasibility checker, 1 tiny instance and 5 large instances.
  There is no generator.
- The reference runs proved optimality on all 5 large instances for only 25
  problems; 122 problems had none proven. The status fields are inconsistent
  strings, so this needs re-calibration in our own containers.
- Some reference codes return infeasible, so each problem needs a check
  before use.

**OPTEngine**
- One generator per class gives unlimited instances at controllable size,
  with template NL.
- Only 4 classes are real MIPs: knapsack, bin packing, MTZ-TSP and big-M job
  shop. The rest are LPs.
- The formulations are textbook, and the Gurobi code is embedded in the
  generator.

**Roles**
- FrontierOR is the main benchmark for per-instance steering. It is diverse
  and realistic, and its 5 instances per problem allow a small family-level
  split.
- OPTEngine is for amortized and family-level experiments and, later, RL
  training data, where many instances from one template matter.
- Option: write perturbation generators for selected FrontierOR problems
  from `instance_schema.json` to get more instances per family.

## Milestones

Each milestone is small, tested, committed, and reviewed before the next.

1. **Harness and calibration.** Instance format, containerized solve runner
   with seeds, trajectory and `Work` logging, a parallel scheduler, and 10–20
   calibrated instances.
2. **Environment.** Tools, sandbox, value-map store, semantic guard and
   logging as in ENVIRONMENT.md, with unit tests and a replay test.
3. **Baselines.** Tuning tool and random search under matched budgets.
4. **Agent loop** with the local Qwen3.8-27B (vLLM). One-shot first, then
   iterative with `probe`. Pilot on about 10 instances, solver-only speedup
   first.
5. **Full evaluation.** E2E and amortized evaluation on held-out instances.

## Working rules

- One config file per experiment. Outputs go to
  `runs/<experiment>/<timestamp>/` with the config, git commit and Gurobi
  version.
- One results table per experiment. No append-only log documents.
- Autonomous agents get bounded tasks with explicit stop criteria, and work
  on branches.
