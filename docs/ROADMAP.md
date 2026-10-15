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

### Semantic guard

After building the model and applying an intervention, compute a fingerprint
over:

- the constraint matrix, right-hand sides and senses;
- variable bounds and types;
- the objective;
- SOS and general constraints.

Any difference from the untouched model rejects the intervention. The final
solution is also re-checked against a freshly built model. This replaces
trust in whitelists with a mechanical check.

### Intervention space (matches the research direction's three groups)

| Group | Mechanism | Phase |
|---|---|---|
| config | Gurobi parameters. The denylist covers termination, tolerances, threads and seed, which the harness owns. | 1 |
| primal | Agent-written `advise(model, data) -> {var: value}` that produces a MIP start, a partial start, or `VarHintVal`/`VarHintPri`. It runs in a subprocess with a timeout, and its time counts as agent cost. | 1 |
| search | `BranchPriority` produced by the same advise mechanism. | 1 |
| search | Callbacks restricted to `cbSetSolution` heuristics. No cuts and no lazy constraints, because those can change the feasible set. | 2 |

The key change from the previous attempt: the agent **writes code** against
the real model and data. It does not pick from a menu.

### Agent tools

- `read_description()`, `read_reference_code()`
- `model_stats()`: size, variable types, coefficient ranges, presolve
  reductions, and optionally the root LP relaxation.
- `search_docs(query)`: retrieval over a local copy of the Gurobi reference
  manual (parameters, starts, hints, callbacks).
- `probe(intervention, time_limit)`: a short solve returning a structured
  summary. That covers incumbent and bound trajectory, gap, nodes, root
  information, whether the start was accepted, and the log tail. Probe time
  counts toward `T_agent`.
- `submit(intervention)`

Every tool call, prompt, response and probe result is logged to `runs/`.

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
- **Hardware:** fixed thread count (start with 1), with machine and Gurobi
  version recorded per run.

### Instance sources

1. **FrontierOR** (archived copy). It already pairs NL descriptions with
   paper-derived Gurobi code and instances, so it is the closest fit to `O_I`.
2. **OPTEngine** generators, for controllable difficulty and family-level
   train/test splits.
3. **MIPLIB 2017 (optional):** hand-written `N_I` for a handful of instances,
   as an external check.

## Milestones

Each milestone is small, tested, committed, and reviewed before the next.

1. **Harness and calibration.** Instance format, default-solve runner with
   seeds and trajectory logging, and 10–20 calibrated instances.
2. **Intervention layer.** Semantic guard, sandboxed `advise()`, parameter
   validation, and unit tests that check the guard rejects model-changing
   code.
3. **Baselines.** Tuning tool and random search under matched budgets.
4. **Agent loop.** One-shot first, then iterative with `probe`. Use a strong
   API model first to measure the ceiling, then the local Qwen3.8-27B.
   Pilot on about 10 instances, solver-only speedup first.
5. **Full evaluation.** E2E and amortized evaluation on held-out instances.

## Working rules

- One config file per experiment. Outputs go to
  `runs/<experiment>/<timestamp>/` with the config, git commit and Gurobi
  version.
- One results table per experiment. No append-only log documents.
- Autonomous agents get bounded tasks with explicit stop criteria, and work
  on branches.
