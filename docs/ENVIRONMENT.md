# Agent–solver environment (v1 spec)

One **episode** = one agent working on one instance until it submits a
solver configuration or runs out of budget. The final configuration is then
evaluated separately (see ROADMAP, Evaluation).

## Principles

1. **The model is fixed.** The harness builds the model from the reference
   code `C_I` and instance data. The agent can read the code, query copies of
   the model and run its own code. It can never change the model that gets
   evaluated.
2. **Code produces data; tools configure.** Agent code runs in a sandbox and
   can only *return* things: printed output and named value maps
   (`{var_name: value}`). Gurobi is configured only through declarative action
   tools. The submitted configuration is therefore plain JSON plus referenced
   value-map files. It can be re-run without the agent or its code.
3. **Everything is logged, including exactly what the model saw.** Tool
   results are often truncated before being shown to the model. The log keeps
   both the full result and the version the model received.
4. **Every second counts.** LLM time, code time, relaxations and probes are
   all part of `T_agent`, and each is recorded separately.

## Episode inputs

| Input | Content |
|---|---|
| Instance | `N_I` (description), formulation (if available), `C_I` (reference code), instance data |
| Budget | Maximum turns, maximum agent wall time, maximum total probe solver time |
| Agent config | Model, sampling parameters, prompt version |
| Solver config | Threads, seed and container resources, owned by the harness |

## Workspace visible to the agent (read-only)

```text
/task/description.txt       N_I
/task/formulation.md        if the source provides one
/task/reference_code.py     C_I
/task/instance.json         instance data
/task/docs/                 Gurobi reference manual pages (search with search_docs)
/scratch/                   agent-writable; persists across run_python calls
```

## Tools

### Observe

| Tool | Arguments | Returns |
|---|---|---|
| `read_file` | `path, offset, limit` | File contents, paginated for large files |
| `model_summary` | none | Size, variable groups and types, coefficient ranges, presolve reductions |
| `search_docs` | `query` | Top Gurobi manual passages, with page references |

### Compute

All compute tools run in a solver container identical to the evaluation
containers. Their time counts as agent time.

| Tool | Arguments | Returns |
|---|---|---|
| `run_python` | `code, timeout_s` | stdout and stderr, plus any value maps saved (see below) |
| `solve_relaxation` | `time_limit_s` | LP bound and a per-group fractionality summary. The solution is stored as value map `lp`. |
| `probe` | `time_limit_s` | Short solve under the current configuration: incumbent and bound trajectory, gap, nodes, start acceptance, log tail. The incumbent is stored as `probe_<k>`. |

Inside `run_python`, a fresh process gets:

```python
inst                # dict, parsed /task/instance.json
build_model()       # returns a NEW gurobipy Model from C_I (a private copy)
load_values(name)   # read a stored value map (e.g. "lp", "probe_1")
save_values(name, mapping)  # store {var_name: value}; validated against the model
```

The sandbox has:
- no network;
- the CPU, memory and time limits of a solver container;
- `/task` read-only and `/scratch` writable.

The agent may call `optimize()` on its own copy. That is allowed, and simply
costs agent time. Each call is stateless: helper code is shared between calls
by writing files to `/scratch`.

### Configure

These tools change the pending configuration. Nothing runs.

| Tool | Arguments | Effect |
|---|---|---|
| `set_params` | `{name: value}` | Validated against Gurobi's parameter table. Denied: time limits, gap tolerances, feasibility and integrality tolerances, threads, seed, output and log parameters. |
| `set_start` | `values, partial` | MIP start from a stored value map. Values must lie within bounds and be integral where required. |
| `set_hints` | `values, priority` | `VarHintVal`, plus `VarHintPri` from a scalar or a second value map |
| `set_branch_priority` | `values` | `BranchPriority` from a value map of integers |
| `show_config` / `reset` | `component?` | Inspect or undo |
| `submit` | `rationale` | Ends the episode with the current configuration |

When the budget runs out, the current configuration is submitted
automatically, and this is logged as `budget_exhausted`.

### Not in v1

- **Agent callbacks during the evaluated solve.** A later version can allow a
  restricted callback API (`cbGetSolution`, `cbSetSolution` only, no cuts or
  lazy constraints) as an explicit extension.
- **Variable fixing, extra constraints, cuts:** these change the feasible set.

## Semantic guard

Before each probe and before the final run, the harness fingerprints the
built model: constraint matrix, right-hand sides and senses, bounds, variable
types, objective, and SOS and general constraints. The fingerprint must
equal that of the untouched model. The final incumbent is re-verified against
a freshly built model and, where the source provides one, with its
feasibility checker.

## Prompts

These are versioned files in `prompts/`. Their hashes are logged with every
episode.

- `prompts/system.md` covers the role, the objective (minimize total time to
  a proven gap of ε, own time included), the rules, the tools and the budget.
- `prompts/task.md` is a template for the first user message: a problem
  summary, file locations, a `model_summary` excerpt and the remaining budget.
- After each tool result, the harness appends a one-line budget status
  showing turns used, agent seconds elapsed and probe seconds left.

## Logging

Each episode writes to `runs/<experiment>/<episode_id>/`.

```text
episode.json        inputs, git commit, prompt hashes, model and sampling config,
                    container spec, Gurobi version, final config, termination
                    reason, time breakdown (llm / code / relaxation / probe / other)
events.jsonl        append-only, one event per line (below)
values/<name>.json  every stored value map
blobs/<sha256>      full tool outputs, solver logs, agent code
final_config.json   params + references to value maps; enough to re-run
```

Event types in `events.jsonl`. Each event carries a sequence number, a
timestamp and its duration.

| Event | Fields |
|---|---|
| `llm_call` | Message delta sent, response text, reasoning, tool calls, token counts, latency |
| `tool_call` | Name, arguments (code stored as a blob) |
| `tool_result` | Full-result blob, the exact text shown to the model, truncation flag, wall time, container ID |
| `config_change` | Diff of the pending configuration |
| `guard_check` | Fingerprint and pass/fail |
| `episode_end` | Termination reason |

The full conversation can be reconstructed from `events.jsonl` alone, and a
replay script must reproduce it exactly. That is a milestone-2 test.
