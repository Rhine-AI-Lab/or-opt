# or-opt: LLM-guided Gurobi steering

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
docker/                 solver worker image (Python 3.12 + gurobipy)
models/                 local LLM weights (git-ignored; Qwen3.8-27B)
data/                   instances (git-ignored)
runs/                   experiment outputs (git-ignored)
```

Code will live in `src/gurobi_steer/` with tests in `tests/` once milestone 1 starts.

## Setup

The OS Python is 3.14 without `ensurepip`, so the project uses a `uv` venv
on Python 3.12 (already created in `.venv/`):

```bash
~/.local/bin/uv venv --python 3.12 .venv
~/.local/bin/uv pip install --python .venv/bin/python -r requirements.txt
docker build -t or-opt-solver:13.0.2 docker/    # solver worker image
```

The Gurobi license is the academic WLS license in `~/gurobi.lic`. It is
mounted read-only into containers
(`-v ~/gurobi.lic:/licenses/gurobi.lic:ro`). API keys go in `.env`. The LLM is
the local Qwen3.8-27B in `models/`, served with vLLM (micromamba env `vllm`).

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
