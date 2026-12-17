# What the students added to the lab's code

Robin Faro (Rhine AI Lab) supervised the project and wrote the first version of the code. Commit `58beb3c`
(20 October 2026) is the last version before the students started. Everything after it was added by the students, except
one commit of the lab, `b2d11a2`, which added `docs/GETTING_STARTED.md`. This command shows the difference in the code:

```bash
git diff -M --stat 58beb3c HEAD -- src scripts prompts tests
```

In short, the lab's version could run many solves in parallel, score them, and tune Gurobi with an LLM agent, random
search or SMAC, testing each setting on one seed. The students added tests on several seeds, four new methods, a new set
of 306 problems, a final test of all methods on new seeds, and the pipeline that runs everything on EPFL's clusters.

## The lab's version (Robin Faro)

- `src/gurobi_steer/`: the solver worker, the parallel runner, the scores, the LLM agent and its tools, the parameter
  list (every file except `probing.py`).
- `scripts/methods/`: `run_config.py`, `run_agent.py`, `run_search.py` (random search) and `run_smac.py`.
- `scripts/lab_experiments/`: the lab's experiments of October 2026.
- `prompts/`, `docker/`, `tests/test_pdi.py`, `tests/test_metrics.py`.
- `benchmarks/miplib2017/`: `easy_candidates.txt`, `easy_selected.txt`, `hard_candidates.txt` and the reference values.
- `research_direction.md`, `docs/ROADMAP.md`, `docs/ENVIRONMENT.md`, `docs/related/`, `docs/GETTING_STARTED.md`
  (sections 1 to 6 and 8), `results/README.md`, `results/SUMMARY.md`, `results/figures/`.

## New files of the students

| Files | What they do |
|---|---|
| `src/gurobi_steer/probing.py` | tests one setting on several seeds and combines the scores |
| `scripts/problems/`, `benchmarks/*/batches/` | download the problems, sort them into hard and easy, draw the batches |
| `scripts/methods/run_narrow.py` | the method LLM space+SMAC: the LLM chooses a small space for SMAC |
| `scripts/evaluation/`, `results/batches/` | the retest, the final test of all methods together, and its results |
| `scripts/cluster/` | the pipeline on the clusters Jed and Kuma |
| `scripts/codex/` | the agent's tools as shell commands, so that the program Codex can drive the same experiment |
| `tests/test_probing.py`, `tests/test_agent.py`, `tests/test_runner.py` | unit tests |
| `report/` | the report, its data and the scripts behind its numbers |
| `docs/CONTRIBUTIONS.md`, `requirements-solver.txt` | this page, and the package versions of the solver |

## Files of the lab that the students changed

| File | What changed |
|---|---|
| `src/gurobi_steer/env.py` | several seeds per test; up to 3 settings at once; repeated tests refused; results per seed compared with the defaults |
| `src/gurobi_steer/agent.py` | can start from the screen's results; choose and test in one step; model structure given at the start; reasoning kept when a reply is cut off |
| `src/gurobi_steer/runner.py` | solves as Slurm steps; memory shared between the solves of a job; old results reused only for the same solve |
| `src/gurobi_steer/params.py` | the screen's list of 9 settings; Gurobi's defaults; Gurobi's names for the cut levels |
| `src/gurobi_steer/worker.py` | no crash when Gurobi has no bound or gap |
| `src/gurobi_steer/model_tools.py` | search for names that contain brackets |
| `scripts/methods/run_search.py` | several seeds; the screen |
| `scripts/methods/run_smac.py` | several seeds; solving time as a score; a smaller search space |
| `scripts/methods/run_agent.py` | options for several seeds, and for the methods Screen+LLM and LLM batch |
| `prompts/mode_iterative.md`, `prompts/task.md` | wording for several seeds and several settings |
| `README.md`, `requirements.txt`, `docs/GETTING_STARTED.md` | new README; fixed versions; section 7, and the part on several seeds |
