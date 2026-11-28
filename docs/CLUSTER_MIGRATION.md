# Moving the pipeline to the Jed cluster (EPFL)

This is the to-do list for the agent (or person) who moves the project from the
old shared server to Jed. Work through it top to bottom and tick boxes as you go,
in a PR on your own branch. Read `docs/GETTING_STARTED.md` first: it explains the
project, the scripts and the methodology rules. All of them still apply.

## 0. What the human provides before you start

You can't get these yourself. If one is missing, stop and ask for it.

- [ ] GitHub access to `Rhine-AI-Lab/or-opt`: a deploy key or an SSH key on the cluster.
- [ ] `~/gurobi.lic`: Gurobi WLS academic license, mode 600.
- [ ] `~/or-opt/.env` with `LLM_API_KEY`: an OpenRouter key with a credit limit, mode 600.
- [ ] A spending cap and a node budget you must stay under. Ask if nobody has told you.
- [ ] A way to reach the old server's results (`runs/`, needed for task 6): SSH access, or a copy at a path you're given.

**Never** print, copy, commit or send the contents of `gurobi.lic` or `.env`.

## Ground rules

- **Git:** work on a branch, commit often, open a PR, and never push to `main`.
- **Ask first** before any job longer than 4 h or using more than 1 node. Until a human gives you other figures, those are the limits.
- **License:**
  - The WLS license allows **2 concurrent sessions**, and each machine running Gurobi counts as one.
  - Use at most 2 nodes at once, or 1 if someone's laptop is also using the license. Ask if you're unsure.
- **Comparability:**
  - Cluster wall-time results can't be mixed with the old server's, because the hardware is different.
  - Every comparison has to be rerun on Jed: defaults, agent and baselines, same node type, same slot density.
- **Seeds:** probes, the holdout and evaluation use disjoint seeds. Use `--probe-seeds 5 6 7 --holdout-seeds 8 --eval-seeds 1 2 3 4`.
- **Reporting:** after each task, report what you did, what you found, what's blocking, and the next step.

## What is already known about Jed

- **Accounts and QOS:** accounts `cs-433` and `cs-500`, QOS `academic`.
  - Jobs run at most 7 days.
  - Per user: 1152 CPUs and 1801 submitted jobs.
  - The whole QOS shares 6624 CPUs.
- **Partition:** `academic`, 92 nodes.
- **Login node:** 2× Xeon Platinum 8360Y, 72 cores, SMT off, 2 L3 groups of 36 cores, 4 NUMA nodes, 512 GB of RAM. Compute nodes are still to be confirmed (task 1).
- **No GPUs on Jed.** The LLM runs through OpenRouter (`qwen/qwen3.8-27b`) unless a GPU cluster becomes available (task 2).
- **No `systemd-run --user` with cpuset,** even on the login node, so solves have to become Slurm job steps (task 4).
- **Sizing:**
  - One MIPLIB hard objective with 3-seed probes is about 670 core-hours.
  - At 18 clean slots per node and 2 nodes (license cap), that's about 36 slots, so about 19 h.

## 1. Hardware and environment diagnosis (one short probe job)

- [ ] Submit one ≤ 15-minute job on `academic` and record the following.
  - Node layout: `lscpu`, `lscpu -e=CPU,CORE,SOCKET,NODE,CACHE`, `free -g` and `nproc`.
  - Slurm limits: `scontrol show config | grep -i -E 'Constrain|TaskPlugin|ProctrackType'`.
  - Core pinning: does `srun --cpus-per-task=1 --cpu-bind=cores` pin each step to one core? Check `taskset -cp $$` inside the step.
  - Memory: does a step with `--mem=1G` get killed above 1 GB, with no swap?
  - Outbound HTTPS to `token.gurobi.com` and `openrouter.ai`, HEAD requests only.
- [ ] Are compute nodes the same as the login node? Is the CPU frequency fixed, or does it vary with turbo?
- [ ] Storage:
  - inode and space quotas on `/home` and `/scratch` (`quota`, `lfs quota` or the site tool);
  - the scratch purge rules;
  - whether node-local `$TMPDIR` exists.
- [ ] Clean and maximum solver slots per node. Clean means 1 slot per 4 physical cores of an L3 group.

**Done when** the facts above are written into the "Known about Jed" section of this file in your PR.

## 2. Blockers for the admins

Questions you can't answer from the probe job. Write them as one email draft for the human to send; don't contact the admins yourself.

- [ ] May `cs-433` / `cs-500` be used for a research campaign of about 670 core-hours per objective? If not, which account should we use?
- [ ] If outbound HTTPS is blocked on compute nodes: is there a proxy?
- [ ] Is there a Gurobi site license (token server or module)? Do the academic WLS terms allow cluster use?
- [ ] Which EPFL cluster has GPUs with ≥ 80 GB of VRAM, and can Jed nodes reach a port there? Otherwise OpenRouter it is.
- [ ] Is `--exclusive` allowed on `academic`, and is it charged as 72 cores? Typical queue waits? Is there fair-share decay?

## 3. Software

- [ ] Python 3.12 (module or `uv`). Create `.venv` from `requirements.txt` with Gurobi 13.0.2, and `.venv-grb11` with **Gurobi 11.0.1**, the version all reported results use. Add `pytest` to `.venv`.
- [ ] `PYTHONPATH=src .venv/bin/python -m pytest -q tests`: all tests pass (29 at the time of writing).
- [ ] The license works **on a compute node**, not only on the login node: `gp.Model()` in a 1-minute job, with both venvs.
- [ ] Data:
  - MIPLIB 2017 instances in `data/raw/miplib2017/` (download from miplib.zib.de, or ask the human for a copy);
  - every file listed in `benchmarks/miplib2017/*.txt` exists;
  - large data on scratch if `/home` is small, with a symlink.

## 4. Pipeline changes (code, with tests)

- [ ] **Runner without systemd** (`src/gurobi_steer/runner.py`):
  - a launcher option, e.g. `--launcher systemd|srun`;
  - `srun` starts each solve as a job step with `--exclusive --cpus-per-task=1 --mem=16G --cpu-bind=cores` (or the pinning the probe proved works);
  - the wall-clock kill and `SoftMemLimit` stay;
  - `systemd` stays the default, so the old server keeps working.
- [ ] **Core layout:** `default_cores()` is hard-coded for the old server (24 L3 groups of 8, group 23 reserved). Derive it from the topology, or take it from the Slurm allocation. Check every `scripts/*_pipeline.sh` that calls it.
- [ ] **LLM endpoint:** run the agent with `--base-url https://openrouter.ai/api/v1 --model qwen/qwen3.8-27b`, key from `.env`. Check that `--concurrency` doesn't hit OpenRouter's rate limits.
- [ ] **Batch scripts:** replace the `nohup … &` chains with `sbatch` scripts: one exclusive node per chain, an explicit time limit, logs in `runs/`.
- [ ] **Job time limits and resuming:**
  - `run_config.py`, `run_search.py` and `run_smac.py` resume from their caches.
  - An **unfinished agent episode restarts from zero** and its probes are set aside, so plan batches of instances where every episode finishes within the job time limit. Or implement episode resume, with tests.
  - Make sure no Gurobi processes are left orphaned when a job is killed.
- [ ] **Small files:** if inode quotas are tight, write runs to `$TMPDIR` and tar them back to scratch at the end of each job.
- [ ] Results already record the hostname. Also record the CPU model and the Slurm job id in every result.
- [ ] Update `docs/GETTING_STARTED.md`: rewrite §5 for Jed (submitting jobs, sharing nodes and licenses, what the old server rules become).

## 5. Validation before any real run

- [ ] Smoke test: 2–3 MIPLIB easy instances with `--time-limit 5`, through `run_config.py`, `run_agent.py` (iterative, 2 probes), `run_search.py` and `run_smac.py`, all on 1 node.
- [ ] Failure handling: a solve that runs out of memory, or one killed by the wall clock, must show up as a failed probe, not a crash.
- [ ] **Slot-density calibration:**
  - Run the defaults on about 10 MIPLIB easy instances at the clean density and at 2× that density, 5 seeds each.
  - Compare Gurobi `Work` and the metrics.
  - Pick a density and write it here. The old server lost about 7–11% of `Work` at 4 instead of 2 slots per group.
- [ ] Estimate the cost of a full campaign: core-hours, OpenRouter dollars (measured cost per episode × number of episodes) and wall time with the license cap. Get a human's go-ahead.

## 6. Audit of the old SMAC results

On a resume, older code reused SMAC probe files by name, even when SMAC proposed a different configuration (fixed in `520d12b`).

- [ ] For each old `runs/*smac*/<objective>/probes/<instance>/probe_kk.json`, compare `spec.params` with the configuration of trial kk in `smac/<instance>/.../runhistory.json`. Watch the parameters left out at their defaults (see `to_params` in `scripts/run_smac.py`).
- [ ] Report which instances are affected, if any, and whether the SMAC numbers in `results/README.md` §8 need a rerun.

## 7. First real experiment (after a human's go-ahead)

- [ ] MIPLIB easy, `runtime` objective. This is where the single-seed gain disappeared out of sample.
  - Defaults on seeds 1–4.
  - Iterative agent with `--probe-seeds 5 6 7 --holdout-seeds 8 --eval-seeds 1 2 3 4`.
  - Random search and SMAC matched to the agent, with the same seed options.
  - `compare.py` on seeds 1–4.
- [ ] Write up the result in `results/` as a **new** section (Jed, OpenRouter Qwen), not mixed with the old server's numbers.
