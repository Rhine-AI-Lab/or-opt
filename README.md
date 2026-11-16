# or-opt: LLM-guided Gurobi steering

**New to the project? Start with [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md)**: setup, data, keys and
licenses, the shared server, and how to run experiments. Results: [results/SUMMARY.md](results/SUMMARY.md).

Can an LLM agent, given a natural-language problem description, a correct
reference Gurobi model, and the Gurobi documentation, find instance-specific
solver interventions that reduce time-to-solution without changing the
problem? The formal problem statement is in
[research_direction.md](research_direction.md); the plan is in
[docs/ROADMAP.md](docs/ROADMAP.md).

## Layout

```text
research_direction.md   problem formulation (source of truth for the goal)
docs/ROADMAP.md         design of the agent-solver interface and milestones
docs/ENVIRONMENT.md     agent environment spec (tools, logging, conditions)
docs/related/           paper notes (GRIMIP)
src/gurobi_steer/       worker (one solve), runner (parallel pinned solves), PDI,
                        features, model inspection, episode env, agent loop
prompts/                versioned agent prompts (hashes logged per episode)
scripts/                run_config.py (fixed config), run_agent.py (agent),
                        compare.py (GRIMIP metrics), experiment chains (*.sh)
tests/                  unit tests (PYTHONPATH=src .venv/bin/python -m unittest discover -s tests)
benchmarks/             instance lists and reference values (MIPLIB 2017 optima)
results/                write-ups (SUMMARY.md, README.md) and figures
docker/                 solver image (unused for parallel runs, see below)
models/                 local LLM weights (git-ignored; Qwen3.8-27B)
data/                   instances (git-ignored; ML4CO in data/raw/ml4co)
runs/                   experiment outputs (git-ignored)
```

## Setup

The OS Python is 3.14 without `ensurepip`, so the project uses `uv` venvs:

```bash
~/.local/bin/uv venv --python 3.12 .venv            # harness + agent (gurobipy 13.0.2)
~/.local/bin/uv pip install --python .venv/bin/python -r requirements.txt
~/.local/bin/uv venv --python 3.11 .venv-grb11      # solver workers for the GRIMIP comparison
~/.local/bin/uv pip install --python .venv-grb11/bin/python gurobipy==11.0.1 numpy scipy
VLLM_BIN=~/micromamba/envs/vllm/bin GPU=1 scripts/serve_qwen.sh                         # Qwen3.8-27B on 127.0.0.1:8000
```

**Parallel solves run as host processes, not Docker containers.** The
academic WLS license in `~/gurobi.lic` allows 2 concurrent sessions and counts
every container as a separate machine (even with host network/UTS), while all
processes on the host share one session (48 concurrent verified). Each solve
runs in its own systemd user scope pinned to one physical core with a memory
cap (`src/gurobi_steer/runner.py`).

**Two PDI definitions are recorded for every run.** `pdi` follows GRIMIP's
stated definition (gap 1 until the first incumbent); `pdi_recorded` sums over
recorded points only and reproduces GRIMIP's published numbers (see
`src/gurobi_steer/pdi.py`).

## Previous work

Everything from before 2026-10-15 (benchmark-coverage analysis, the
autonomous agent's speed experiments, FrontierOR/OPTEngine clones and their
results) was moved intact to `../or-opt-archive-2026-10-15/`. Notable reusable
material there:

- `FrontierOR/frontier-or/`: FrontierOR dataset (NL descriptions, reference
  Gurobi code, instances; 16 GB). Upstream: https://github.com/Minw913/FrontierOR
- `OPTEngine/`: instance generators with difficulty ladders (locally modified).
  Upstream: https://github.com/Cardinal-Operations/OPTEngine
- `src/`, `analysis_out/`, `review/`: phase-1 benchmark classification.
