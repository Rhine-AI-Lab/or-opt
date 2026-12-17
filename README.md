# Can a language model tune Gurobi better than standard search?

Gurobi is a solver for mixed-integer programs (MIPs). It has many parameters, and their best values change from one
problem to the next. This project asks whether a large language model (LLM) that tests settings and reads the results
finds better settings for one problem than a fixed list, random search and SMAC do, when every method may test at most
15 settings.

This is a project of the course CS-433 Machine Learning (EPFL), hosted by the Rhine AI Lab (University of Basel).
Authors: Youssef Benhayoun Sadafi, Leo Paoletti, Ilyass Bouazza. Supervisor: Robin Faro, who wrote the first version of
the code. [docs/CONTRIBUTIONS.md](docs/CONTRIBUTIONS.md) separates that version from what the students added.

## Result

Change against Gurobi's defaults on 8 solver seeds that the search never used (geometric mean over the problems, 95%
interval; lower is better). The experiment has 206 problems. Two are left out, because Gurobi returned wrong "optimal"
results on them, so the table covers 156 hard and 48 easy problems.

| Method | What it does | Hard problems | Easy problems |
|---|---|---|---|
| Screen | a fixed list: the defaults and 8 single changes | -12.9% [-16.4, -9.8] | -4.7% [-16.0, +9.6] |
| LLM | an LLM agent chooses one setting at a time | -14.7% [-18.4, -11.2] | -7.2% [-17.5, +5.8] |
| Screen+LLM | the screen first, then the LLM | -17.8% [-21.7, -14.2] | -12.1% [-22.3, -0.3] |
| LLM batch | the LLM may test up to 3 settings at once | -16.0% [-20.0, -12.3] | -11.1% [-22.0, +1.9] |
| LLM space+SMAC | the LLM chooses a small space, SMAC searches it | -14.5% [-18.8, -10.6] | -13.0% [-20.7, -5.6] |
| Random | random settings | -11.1% [-15.7, -5.3] | -16.0% [-23.2, -8.4] |
| SMAC | model-based search | -16.3% [-20.9, -12.2] | -10.5% [-21.8, +0.2] |

Hard problems are scored by the primal-dual integral (PDI) over 300 s, easy ones by the solving time with a 600 s limit.
The report ([report/main.tex](report/main.tex)) explains the methods, the statistics and the limits.

## Reproduce the results

There are three ways to do it, from the fastest to the complete one. All of them need step 1.

| | What you get | What you need | Time |
|---|---|---|---|
| Step 2 | every number, table and figure of the report, from our saved results | Python only | 1 minute |
| Step 3 | a small run of the real code on one problem | a Gurobi license | 2 minutes |
| Step 4 | the full experiment, from the download of the problems to the result files | a Slurm cluster and 2 GPUs | about 9700 core hours |

### Step 1. Install

You need Linux, [uv](https://docs.astral.sh/uv/) and, for steps 3 and 4, a Gurobi license (free for universities).
There are two Python environments, because the controlling program and the solver use different versions of Gurobi. All
versions are fixed in the two requirements files. Run all commands on this page from the main folder of the repository.

```bash
git clone https://github.com/Rhine-AI-Lab/or-opt.git && cd or-opt
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
uv venv --python 3.11 .venv-grb11
uv pip install --python .venv-grb11/bin/python -r requirements-solver.txt
PYTHONPATH=src .venv/bin/python -m pytest tests
```

The last command runs the unit tests. They need no license. Gurobi reads its license from `~/gurobi.lic`, or from the
file named by `GRB_LICENSE_FILE`.

### Step 2. Rebuild the numbers of the report from the saved results

```bash
(cd report && bash scripts/make_all.sh)
```

This reads `results/batches/` and `report/data/`, writes the numbers to `report/data/*.txt`, and fills the tables and
the figure of `report/main.tex`. The table at the top of this page is in `report/data/main_tables.txt`.

In the result files, the column `round` separates two groups of problems. The results above are the rows with `round` 2
(206 problems). The rows with `round` 1 are 100 other problems, which we ran earlier, while we were still changing the
LLM agent.

### Step 3. Small test on one computer

Download one problem, then run the screen with a limit of 5 s per solve, two solves at a time:

```bash
echo data/raw/dmiplib/CA_medium_009.lp.gz > /tmp/one.txt
.venv/bin/python scripts/problems/download_instances.py /tmp/one.txt
.venv/bin/python scripts/methods/run_search.py --method screen --instances data/raw/dmiplib/CA_medium_009.lp.gz \
    --objective pdi --time-limit 5 --probe-seeds 5 6 7 --eval-seeds --cores 0 1 --out runs/small_test
```

The chosen setting is written to `runs/small_test/pdi/selection.csv`. On a machine without a systemd user session, put
`OROPT_NO_SYSTEMD=1` in front of the last command.

### Step 4. The full experiment

**a. Download the 306 problems** (1.5 GB) into `data/raw/`:

```bash
.venv/bin/python scripts/problems/download_instances.py
```

**b. Start the LLM.** We used Qwen3.8-27B, served by vLLM 0.32.0 on two L40S GPUs (`scripts/cluster/kuma_serve.sh`). The
pipeline uses that server when `LLM_SERVER=kuma` is set. Without it, the pipeline calls the same model at OpenRouter,
with your own key in `.env` (see `.env.example`). For another OpenAI-compatible server, change `LLM_URL` in
`batch_pipeline.sh`.

**c. Run the stages of each batch.** A batch is a list of about 10 problems in `benchmarks/*/batches/`. One stage is one
Slurm job on a node with 72 cores. The comment at the top of
[scripts/cluster/batch_pipeline.sh](scripts/cluster/batch_pipeline.sh) gives the exact commands for one batch.

| Stage | What it does | Runs after | Longest job we had |
|---|---|---|---|
| `prep` | a 30 s run that gives the LLM its facts about the problem, and the screen | | 1.4 h |
| `search` | random search and SMAC | `prep` | 3.9 h |
| `llm`, `screen_llm`, `llm_batch` | the three LLM methods | `prep` | 6.8 h |
| `narrow` | the LLM chooses a small space, then SMAC searches it | `prep` | 2.7 h |
| `retest` | the 3 best settings of each method, on new seeds 8, 9, 10 | all the above | 5.4 h |
| `final` | every chosen setting and the defaults, on seeds 1-4 and 11-14 | `retest` | 1.6 h |

The seeds keep the steps separate: a setting is searched on seeds 5, 6, 7, and the final test uses 8 seeds that no
search has seen. The job files are written for the EPFL clusters Jed (solver) and Kuma (LLM). Another cluster needs
other account and partition names in `jed_job.sh` and `kuma_serve.sh`, in the same folder.

**d. Write the result files** `results/batches/final_solves.csv` and `choices.csv`, when all batches are finished:

```bash
.venv/bin/python scripts/evaluation/export_results.py --out results/batches
```

Step 2 also reads `report/data/all_solves.csv.gz`, `llm_runs.csv` and `retest_decisions.csv`. The scripts
`report/scripts/jed_read_*.py` write them from `runs/`; the command is at the top of each script.

Solving times depend on the machine, so a new run will not give exactly the same numbers.

### How the problems were chosen

The lists of problems are in Git, so you do not need this part to repeat the experiment. We solved every candidate once
with the defaults, and kept it as "hard" if Gurobi found a solution but did not prove it optimal within the limit, or as
"easy" if Gurobi proved it optimal in 30 s or more. Then we drew the batches at random with a fixed seed. These commands
do it for the hard problems of MIPLIB:

```bash
.venv/bin/python scripts/problems/download_instances.py benchmarks/miplib2017/hard_open_100mb.txt
.venv/bin/python scripts/methods/run_config.py --instances @benchmarks/miplib2017/hard_open_100mb.txt \
    --seeds 5 --time-limit 300 --out runs/calibration_hard
.venv/bin/python scripts/problems/calibration_table.py runs/calibration_hard/summary.csv
.venv/bin/python scripts/problems/draw_batches.py runs/calibration_hard/hard_track.txt --name hard --batches 13 \
    --out runs/redrawn_batches
```

We saved the results of the second command as `benchmarks/miplib2017/calibration_hard_summary.csv`, and the list that
the third command makes from it as `hard_calibrated.txt`. The easy problems work the same way, with
`easy_calibration_candidates.txt`, a limit of 600 s and `easy_track.txt`; the last easy batch holds the 10 problems that
were left. For Distributional MIPLIB, the candidates are in `benchmarks/dmiplib/candidates.txt` and the script that draws
the batches is `scripts/problems/dmiplib_batches.py`.

## Code organization

```text
src/gurobi_steer/     the library
  worker.py             one Gurobi solve in its own process; records solutions, bounds and the PDI
  runner.py             many solves in parallel, each on its own core
  params.py             the 15 parameters, their ranges, and the screen's list
  probing.py            one test = one setting solved on several seeds
  env.py, agent.py      the tools of the LLM agent, and the loop that calls the LLM
  features.py, model_tools.py, pdi.py, metrics.py, events.py   problem features, model inspection, scores, log
prompts/              the prompts of the agent
scripts/              one subfolder per step, see the table below
benchmarks/           which problems we use: miplib2017/batches/ and dmiplib/batches/ (306 problems)
results/batches/      the final test: final_solves.csv (one line per solve) and choices.csv (every chosen setting)
report/               the report, its scripts and the data behind its numbers
docs/                 guides and write-ups, see the end of this page
tests/                unit tests
data/, runs/          problems and raw outputs; created on use, not in Git
```

The scripts are sorted by step:

| Folder in `scripts/` | What it does | Files |
|---|---|---|
| `problems/` | downloads the problems, sorts them into hard and easy, draws the batches | `download_instances.py`, `miplib_collection_table.py`, `calibration_table.py`, `draw_batches.py`, `dmiplib_batches.py`, `dmiplib_variable_types.py` |
| `methods/` | runs Gurobi with one setting, or searches for a good setting | `run_config.py` (the defaults, and the 30 s run for the LLM), `run_search.py` (Screen, Random), `run_smac.py` (SMAC), `run_agent.py` (LLM, Screen+LLM, LLM batch), `run_narrow.py` (LLM space) |
| `evaluation/` | tests the chosen settings on new seeds and writes the result files | `retest.py`, `evaluate_together.py`, `export_results.py` |
| `cluster/` | runs all these steps for one batch, as Slurm jobs | `batch_pipeline.sh`, `jed_job.sh`, `kuma_serve.sh` (the LLM server) |
| `codex/` | the agent inside the program Codex (optional, not needed for the results) | `orc_backend.py`, `orc_client.py`, `jed_episode.sh`, `jed_screen.sh`, `codex_from_laptop.sh`, `codex_batch_laptop.sh` |
| `lab_experiments/` | the lab's earlier experiments, not in the report | `lb_*.sh`, `miplib_*`, `build_reference.py`, `compare.py`, `check_trajectory.py`, `plot_results.py`, `serve_qwen.sh` |

## Documents

| File | Content |
|---|---|
| [docs/CONTRIBUTIONS.md](docs/CONTRIBUTIONS.md) | the lab's version, and what the students added to it |
| [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md) | longer guide: data, licenses, LLM server, Codex |
| [research_direction.md](research_direction.md), [docs/ROADMAP.md](docs/ROADMAP.md), [docs/ENVIRONMENT.md](docs/ENVIRONMENT.md) | the lab's long-term question and the design of the agent |
| [results/SUMMARY.md](results/SUMMARY.md), [results/README.md](results/README.md) | the lab's earlier experiments (October 2026) |

## Sources

- Problems: [MIPLIB 2017](https://miplib.zib.de) and
  [Distributional MIPLIB](https://huggingface.co/datasets/weiminhu/D-MIPLIB).
- Parameter pool, PDI definition and the idea of tuning per problem: GRIMIP, [arXiv 2606.23299](https://arxiv.org/abs/2606.23299).
- Software: Gurobi 11.0.1, SMAC 2.4.1, vLLM 0.32.0, Codex CLI 0.172. Model: Qwen3.8-27B.
- The code was written with the help of Claude Code. The report's appendix describes this use.
