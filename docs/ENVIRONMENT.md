# Agent–solver environment (v1 spec)

One **episode** = one agent working on one instance until it submits a
solver configuration or runs out of budget. The final configuration is then
evaluated separately (see ROADMAP, Evaluation).

## Principles

1. **The model is fixed.** The harness builds the model, either by running
   the reference code `C_I` on the instance data or by reading an MPS file.
   The agent can read the sources, query copies of the model and run its own
   code. It can never change the model that gets evaluated.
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

## Instance kinds

Both kinds produce the same thing: an in-memory gurobipy model. Everything
after that point is identical: tools, guard, configuration and evaluation.

| Kind | Source of the model | Typical source |
|---|---|---|
| `code` | The harness runs `C_I` on `instance.json` and intercepts its `optimize()` call, which yields the model and any callback `C_I` passes. | FrontierOR, OPTEngine |
| `mps` | `gp.read(model.mps[.gz])` | ML4CO, MIRPLib, MIPLIB |

Each instance has a `manifest.json`. It records:
- the kind and the files present;
- the problem family;
- whether `C_I` installs a callback;
- the MPS export status (below).

**MPS export for `code` instances.** At interception the harness writes the
model to `/task/model.mps`, so the agent can always inspect the expanded
model. If `C_I` adds constraints inside a callback (lazy constraints), the
MPS is **incomplete**. The manifest and the file header say so, and an MPS
alone is never used to evaluate such an instance. Scripts that call
`optimize()` more than once are not single models and are excluded in v1.

**Optional text for `mps` instances.** A description and formulation can be
attached, for example the ML4CO problem descriptions. Without them, the
model's variable and constraint names are all the agent has.

## Information conditions

Each experiment fixes which sources the agent may see. Hidden files are
absent from `/task`, and tools that depend on them are disabled. The
condition is logged with every episode.

| Condition | Description | Formulation | `C_I` + data | MPS | Notes |
|---|---|---|---|---|---|
| `full` | yes | yes | yes | yes | Main condition for `code` instances |
| `code_only` | no | no | yes | yes | Is the description needed beyond the code? |
| `text_mps` | yes | yes | no | yes | Main condition for `mps` instances with text |
| `mps_only` | no | no | no | yes | GRIMIP-like information. The tools still allow more than parameters, unless the experiment also restricts the action set. |

Action sets are restricted per experiment in the same way. For example,
`params_only` reproduces a GRIMIP-style comparison.

## Episode inputs

| Input | Content |
|---|---|
| Instance | `manifest.json` plus the files of its kind (above) |
| Information condition | Which files and tools are visible (above) |
| Budget | Maximum turns, maximum agent wall time, maximum total probe solver time |
| Agent config | Model, sampling parameters, prompt version |
| Solver config | Threads, seed and container resources, owned by the harness |

## Workspace visible to the agent (read-only)

```text
/task/manifest.json         kind, family, files, callback/MPS-export flags
/task/description.txt       N_I (if available and visible)
/task/formulation.md        if available and visible
/task/reference_code.py     C_I       (code instances)
/task/instance.json         data      (code instances)
/task/model.mps             expanded model (always present; see MPS export)
/task/docs/                 Gurobi reference manual pages (search with search_docs)
/scratch/                   agent-writable; persists across run_python calls
```

## Tools

### Observe

Constraint classes in `model_summary` follow MIPLIB's constraint
classification: set partitioning, packing and covering, cardinality,
knapsack, variable bound, precedence, and so on. They are computed from the
matrix, so they are available for both instance kinds.


| Tool | Arguments | Returns |
|---|---|---|
| `read_file` | `path, offset, limit` | File contents, paginated for large files. `model.mps` can be read raw, but the structured tools below are usually clearer. |
| `model_summary` | none | Size; variable types; coefficient, bound and right-hand-side ranges; objective sense and density; constraint classes; presolve reductions |
| `list_groups` | none | Variable and constraint groups by name prefix (`x[i,j]` → `x`, `cap_17` → `cap`), with counts, index arity, types and coefficient ranges. Unnamed `C1234` rows form one group. |
| `show_rows` | `pattern, limit` | Matching constraints in algebraic form, e.g. `cap_3: 4 x[0] + 6 x[1] + 3 x[2] <= 8`. Long rows are truncated with term counts. |
| `show_columns` | `pattern, limit` | Matching variables: type, bounds, objective coefficient, and the constraints they appear in with coefficients |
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
inst                # dict, parsed /task/instance.json (code instances; None otherwise)
build_model()       # a NEW private gurobipy Model, built the same way as the evaluated one
                    # (C_I via interception, or gp.read of the MPS)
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
