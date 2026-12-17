# Who wrote what

This list comes from the Git history up to commit `fc335be` (55 commits). On `main`, the last 23 of them are combined
into one commit. The separate commits are on the branch `miplib-batches`. You can check the list with these commands:

```bash
git log fc335be --format='%h %ad %an  %s' --date=short   # every commit with its author
git log fc335be --format=%an -- scripts/run_smac.py      # the authors of one file
git diff 58beb3c HEAD -- src scripts prompts             # everything that changed since the lab's version
```

Commit `58beb3c` (20 October 2026) is the last version written only by the lab, before the students started.

## Summary

| Person | Commits | Part |
|---|---|---|
| Robin Faro (Rhine AI Lab, supervisor) | 28 | The first version: solver worker, parallel runner, PDI, LLM agent, prompts, random search and SMAC, the lab's experiments of October 2026 |
| Leo Paoletti | 3 | Tests on several seeds, the check on held-out seeds, SMAC for solving time |
| Ilyass Bouazza (`Bouazz-a`) | 1 | The agent inside the program Codex, first Slurm jobs on Jed. He also ran and analysed 60 problems with it |
| Youssef Benhayoun Sadafi (`youssef`) | 23 | The experiments on the 306 problems: problems, pipeline, screen, retest, joint final test, two LLM variants, result files |

The number of commits does not measure the work: one commit can hold a day or a week of it. 53 of the 55 commits,
including those of the lab, name Claude as a co-author.

## The lab's version (Robin Faro)

- `src/gurobi_steer/`: `worker.py`, `runner.py`, `pdi.py`, `metrics.py`, `features.py`, `params.py`, `model_tools.py`,
  `env.py`, `agent.py`, `events.py`.
- `scripts/`: `run_config.py`, `run_agent.py`, `run_search.py`, `run_smac.py`, `compare.py`, `plot_results.py`,
  `build_reference.py`, `check_trajectory.py`, `serve_qwen.sh`, `lb_pipeline.sh`, `lb_objectives_pipeline.sh`,
  `miplib_pipeline.sh`, `miplib_screen.sh`, `miplib_select_easy.py`, `miplib_reference.py`.
- `prompts/`, `docker/`, `tests/test_pdi.py`, `tests/test_metrics.py`.
- `benchmarks/`: `easy_candidates.txt`, `easy_selected.txt`, `hard_candidates.txt` and the reference values.
- `research_direction.md`, `docs/ROADMAP.md`, `docs/ENVIRONMENT.md`, `docs/related/`, `docs/GETTING_STARTED.md`
  (sections 1 to 6 and 8), `results/README.md`, `results/SUMMARY.md`, `results/figures/`.

## What the students added

**Leo Paoletti**

- New: `src/gurobi_steer/probing.py`, `tests/test_probing.py`.
- Every test can use several solver seeds, and a choice can be checked on held-out seeds. SMAC can search for the
  solving time, and it no longer reuses old results after a restart.

**Ilyass Bouazza**

- New: `scripts/orc_backend.py`, `scripts/orc_client.py`, `scripts/jed_episode.sh`, `scripts/jed_screen.sh`,
  `scripts/codex_from_laptop.sh`, `scripts/codex_batch_laptop.sh`, section 7 of `docs/GETTING_STARTED.md`.
- The agent's tools became shell commands, so that Codex can drive the same experiment.
- Not in this repository: the runs and the analysis code of his 60 problems with Codex.

**Youssef Benhayoun Sadafi**

- Problems: `download_instances.py`, `miplib_collection_table.py`, `calibration_table.py`, `draw_batches.py`,
  `dmiplib_batches.py`, `dmiplib_variable_types.py`, and the lists in `benchmarks/*/batches/`.
- Methods: the screen (`params.py`, `run_search.py`), Screen+LLM and LLM batch (`env.py`, `agent.py`, `run_agent.py`),
  LLM space+SMAC (`run_narrow.py`, `run_smac.py --space`).
- Evaluation: `retest.py`, `evaluate_together.py`, `export_results.py`, `results/batches/`.
- Cluster: `batch_pipeline.sh`, `jed_job.sh`, `kuma_serve.sh`.
- Tests: `tests/test_agent.py`, `tests/test_runner.py`.
- `docs/CONTRIBUTIONS.md`, `report/`.

## Files of the lab that the students changed

Lines added and removed since `58beb3c`.

| File | Leo | Ilyass | Youssef | What changed |
|---|---|---|---|---|
| `src/gurobi_steer/env.py` | +53 -20 | | +107 -17 | several seeds; the screen's tests first; several settings at once; repeated tests refused; results per seed |
| `src/gurobi_steer/agent.py` | +14 -1 | | +77 -6 | choose and test in one step; model structure given at the start; reasoning kept when a reply is cut off |
| `src/gurobi_steer/runner.py` | +15 -1 | +13 -6 | +56 -14 | solves as Slurm steps; memory per solve |
| `src/gurobi_steer/params.py` | | | +22 -3 | the screen's list; Gurobi's defaults in the parameter list; Gurobi's names for the cut levels |
| `src/gurobi_steer/worker.py` | | | +10 -2 | no crash when Gurobi has no bound or gap |
| `src/gurobi_steer/model_tools.py` | | | +7 -2 | search for names that contain brackets |
| `scripts/run_smac.py` | +75 -48 | | +30 -12 | several seeds; solving time; a smaller search space |
| `scripts/run_search.py` | +39 -18 | | +19 -6 | several seeds; the screen |
| `scripts/run_agent.py` | +44 -4 | | +6 -1 | options for the points above |
| `prompts/mode_iterative.md`, `prompts/task.md` | +1 -1 | | +2 -2 | wording for several seeds and several settings |
