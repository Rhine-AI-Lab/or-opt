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

### Instance = (N_I, C_I, data)

- `N_I`: natural-language description (markdown).
- `C_I`: a Python module exposing `build_model(data, env) -> gp.Model`. Only
  the harness executes it. The agent can read it but never edits the model
  object that gets solved.
- Every instance is calibrated before use (see Evaluation).

### Interface principle

The solver code is fixed. The harness builds the model from `C_I` and the
agent never edits code or runs its own. Everything the agent does goes
through a fixed set of typed tools. Each call is a structured action, which
keeps the action space finite and analyzable. It also makes the traces usable
later as RL training data.

The difficulty is that a MIP start or a set of hints can mean thousands of
values, which can't be typed into a tool call. The tools therefore refer to
values *indirectly*, through two things:

- **Variable groups,** derived from the variable names in `C_I`. For example,
  `x[i,j]` becomes group `x` with its index set. Filters can narrow a group,
  such as `x[3,*]`, or select by objective-coefficient rank.
- **Stored solutions** that the harness itself produced: the LP relaxation,
  and incumbents from earlier probe runs. Each gets a solution ID.

### Tools

Observation tools:

| Tool | Returns |
|---|---|
| `read_description()` | `N_I` |
| `read_reference_code()` | `C_I` source, read-only |
| `model_stats()` | Size, variable types per group, coefficient ranges, presolve reductions |
| `list_groups()` | Variable groups, index sets, and objective-coefficient summaries |
| `search_docs(query)` | Passages from a local index of the Gurobi reference manual |
| `solve_relaxation(time_limit)` | LP bound and a per-group summary of the fractional values. The solution is stored as `lp`. |
| `probe(time_limit)` | A short solve under the current configuration. It returns the incumbent and bound trajectory, gap, nodes, start acceptance and log tail, and stores the incumbent as `probe_k`. |

Action tools. These only change the current configuration; nothing runs.

| Tool | Effect |
|---|---|
| `set_params({...})` | Gurobi parameters, validated against Gurobi's parameter table. The harness owns termination, tolerance, thread and seed parameters, which are denied. |
| `set_start(solution_id, groups=all)` | Full or partial MIP start from a stored solution |
| `set_hints(solution_id, groups, rule, priority)` | `VarHintVal`/`VarHintPri` from a stored solution. A rule such as "LP value ≥ 0.9 → hint 1" can transform it. |
| `set_branch_priority(groups, priority \| rank_by)` | `BranchPriority` per group, or ranked by objective coefficient or LP fractionality |
| `reset(component)` / `show_config()` | Undo and inspect |
| `submit()` | Freeze the configuration for the final run |

Every tool call, prompt, response and probe result is logged to `runs/`. All
probe and relaxation time counts toward `T_agent`.

Deliberately excluded for now:

- **Fixing variables and adding constraints or cuts:** these change the feasible set.
- **Callbacks:** they could come later as a tool such as
  `set_heuristic_callback(solution_id, at_node=...)`.
- **Problem-specific constructive heuristics,** such as a nearest-neighbor
  tour: these would need code. A sandboxed `compute_values` tool can be added
  later as an ablation that measures how much code-writing adds over the
  fixed tools.

### Semantic guard

Before each probe and the final run, the harness fingerprints the model:
constraint matrix, right-hand sides and senses, bounds, variable types,
objective, and SOS and general constraints. The fingerprint must match the
untouched model. With tools only, this should never fail, so it serves as a
regression test for the harness, not as protection against the agent. The
final solution is re-checked against a freshly built model.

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

### Instance sources

1. **FrontierOR** (archived copy). It already pairs NL descriptions with
   paper-derived Gurobi code and instances, so it is the closest fit to `O_I`.
2. **OPTEngine** generators, for controllable difficulty and family-level
   train/test splits.
3. **MIPLIB 2017 (optional):** hand-written `N_I` for a handful of instances,
   as an external check.

## Milestones

Each milestone is small, tested, committed, and reviewed before the next.

1. **Harness and calibration.** Instance format, containerized solve runner
   with seeds, trajectory and `Work` logging, a parallel scheduler, and 10–20
   calibrated instances.
2. **Tool layer.** Variable groups, the solution store, action tools,
   parameter validation, and the semantic guard, with unit tests.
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
