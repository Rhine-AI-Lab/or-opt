# Getting started

A guide for new people on the project: what it is, how to set it up, how to
handle keys, and how to run and read experiments.

## 1. What the project is

We test whether an LLM agent can tune Gurobi for one MIP instance better than
generic tuning can. The agent sees the instance and Gurobi's parameters. It
changes the solver only through tools: it sets parameters, runs probe solves and
submits a configuration. The solver code and the model are fixed. The agent can
never change the problem being solved.

The setup replicates **GRIMIP** (arXiv 2606.23299; notes in
`docs/related/GRIMIP.md`):
- the same Gurobi version (11.0.1), tasks and metric (PDI);
- at most 6 of 15 parameters;
- ≤50 probes of 300 s per instance.

Unlike GRIMIP, we use a local model (Qwen3.8-27B on vLLM) and evaluate on solver
seeds the agent never saw.

**Read first, in this order:**
1. `results/SUMMARY.md`: every experiment so far, its results, and a glossary of
   all terms and metrics (PDI, primal gap, PAR2, seeds, protocol A, ...).
2. `results/README.md`: the detailed log with all numbers.
3. `research_direction.md`: the long-term research question.
4. `docs/ENVIRONMENT.md`: the design of the agent–solver interface.

## 2. Repository layout

```text
src/gurobi_steer/   worker.py   one solve in a separate process; records the incumbent/bound trajectory
                    runner.py   SolverPool: parallel solves, each pinned to one core with a memory cap
                    env.py      agent episode: tools (set_params, probe, submit, ...)
                    agent.py    tool-calling loop against an OpenAI-compatible LLM endpoint
                    metrics.py  pdi.py   all metrics (PDI, primal gap, PAR2, time to target, ...)
                    params.py   the 15-parameter GRIMIP pool and the parameters the harness owns
prompts/            agent prompts (versioned; their hashes are logged with every episode)
scripts/            run_config.py  fixed configuration (e.g. default) on many instances and seeds
                    run_agent.py   agent episodes (single-shot or iterative) + evaluation
                    run_search.py  same-budget random search baseline
                    run_smac.py    same-budget SMAC baseline
                    compare.py     paired comparison of methods vs default, with bootstrap CIs
                    plot_results.py  figures in results/figures/
                    *_pipeline.sh  the exact command chains of the experiments run so far
benchmarks/         instance lists and reference values (published MIPLIB optima)
results/            write-ups and figures
tests/              unit tests:  PYTHONPATH=src .venv/bin/python -m unittest discover -s tests
```

**Not in git:** `data/` (instances), `runs/` (experiment outputs), `models/` (LLM
weights), `.env` and any license. They are git-ignored.

## 3. Setup

The project uses Python virtual environments created with [uv](https://docs.astral.sh/uv/):

```bash
git clone https://github.com/Rhine-AI-Lab/or-opt.git && cd or-opt
uv venv --python 3.12 .venv                      # harness, agent, analysis (gurobipy 13)
uv pip install --python .venv/bin/python -r requirements.txt
uv venv --python 3.11 .venv-grb11                # solver workers for GRIMIP-comparable runs
uv pip install --python .venv-grb11/bin/python gurobipy==11.0.1 numpy scipy
cp .env.example .env                             # then fill in what you need (section 4)
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests   # 9 tests, should pass
```

The solver version is chosen per run with `--gurobi 11.0.1` (default) or `13.0.2`.
Each version runs in its own venv (`PYTHON_FOR_GUROBI` in `runner.py`).

**On the server,** home directories are on a network drive, so the first Python start after a while
can take minutes (cold imports of `openai`, `pydantic`, ...). It is I/O, not a hang.

**Platform:** the parallel runner is written for Linux. It uses `systemd-run
--user` and `taskset` to pin each solve to one core with a memory cap. On a Mac,
the analysis scripts (`compare.py`, `plot_results.py`) and single solves work,
but `SolverPool` does not.

### Data

Put the instances under `data/raw/`; the paths in the benchmark lists and
pipelines assume this layout.

- **MIPLIB 2017** (https://miplib.zib.de/download.html):
  - `collection.zip` (all 1,065 instances), unpacked into `data/raw/miplib2017/instances/`;
  - `miplib2017-v37.solu` (published optimal values) and the test lists
    (`hard-v31.test`, `easy-v19.test`, ...) into `data/raw/miplib2017/`.

  The instance lists we use are in `benchmarks/miplib2017/`, and the
  reference optima are already in `benchmarks/miplib2017/*_reference.json`.
- **ML4CO** (Load Balancing, Item Placement, Anonymous): download as described in
  https://github.com/ds4dm/ml4co-competition/blob/main/DATA.md. Public instances go
  in `data/raw/ml4co/instances/` and the hidden test set in
  `data/raw/ml4co/instances_hidden/`.

### LLM

- **Local (what we use):** Qwen3.8-27B served by vLLM on one GPU, on
  `127.0.0.1:8000`. The weights go in `models/Qwen3.8-27B`, vLLM in its own
  environment:
  ```bash
  VLLM_BIN=~/micromamba/envs/vllm/bin GPU=1 scripts/serve_qwen.sh
  ```
  It takes about 1–2 minutes to load and needs no key.
- **Hosted:** any OpenAI-compatible API works. Set `LLM_API_KEY` in `.env`, then
  pass the endpoint and model name, e.g.
  `--base-url https://openrouter.ai/api/v1 --model deepseek/deepseek-v3.2`.
  This costs money per token. Results from a different model are a different
  experiment; say so when you report them.

## 4. Keys, licenses and secrets

There are three kinds of credentials. **Everyone uses their own; nobody shares
keys, and no key ever goes into git.**

### Gurobi license

- Get your own free academic license at https://www.gurobi.com/academia/ with your
  university email.
- **On a laptop:** a *named-user academic license*. Run `grbgetkey <code>` from the
  university network. It writes `~/gurobi.lic`, bound to that machine.
- **On a server or in containers:** an *academic WLS license*. Download its
  `gurobi.lic` (it contains `WLSACCESSID`, `WLSSECRET`, `LICENSEID`).
- gurobipy looks for `~/gurobi.lic`, or the file named by `GRB_LICENSE_FILE`.
  Keep it outside the repository, readable only by you (`chmod 600`).
- **The WLS limit:** an academic WLS license allows 2 concurrent sessions. All
  processes on one host share one session (we verified 48 parallel solves), but
  every Docker container counts as its own machine. That is why the runner uses
  host processes, not containers.
- **Never** copy someone else's license file. Never mount it into an image you
  push, and never paste its contents into chats, issues or logs.

### LLM API keys

Only needed for a hosted endpoint. Use your own key in `.env` (`LLM_API_KEY`); the
agent reads it from the environment. Load `.env` into your shell before running:

```bash
set -a; . ./.env; set +a
```

Set a spending limit on the provider's dashboard.

### GitHub access

- The repo is `Rhine-AI-Lab/or-opt` (private). An organization admin adds you as a
  collaborator. You then use **your own** GitHub account.
- Authenticate with an SSH key (https://docs.github.com/en/authentication/connecting-to-github-with-ssh),
  or with the GitHub CLI (`gh auth login`).
- If you use a personal access token, make it a *fine-grained* token, limited to
  this repository and with an expiry date. Keep it in a credential helper, not in
  the remote URL.

### Rules

1. **Secrets live only in** `.env`, `~/gurobi.lic` (or `GRB_LICENSE_FILE`) and your
   SSH / credential store. All of these are outside git or git-ignored.
2. **Before every commit,** look at what you stage. `git status`, then `git diff --cached`.
   Never use `git add -A` / `git add .` blindly; `runs/` logs can contain paths and
   machine details.
3. **Never** put keys in code, notebooks, command lines that get logged, issue
   comments, or chat messages (including to AI assistants).
4. **If a secret leaks** (committed, pushed, pasted):
   - First revoke or rotate it at the provider (Gurobi user portal, the LLM
     provider, GitHub → Settings → Developer settings). Deleting the commit is
     not enough: anyone who fetched it, and GitHub's caches, still have it.
   - Then tell the project lead.
   - Only after that remove it from history (`git filter-repo`) and force-push, in
     agreement with everyone who has a clone.

## 5. The shared server

Our experiments run on a shared machine with 2 × 96 cores, 24 L3-cache groups of 8
cores, and 4 GPUs. About 50 other people use it too.

- **One GPU, one vLLM server for the whole project** (GPU 1, port 8000). Do not
  start a second one; reuse the running server. Shut it down when nobody needs it.
- **CPU slots.** By default `SolverPool` uses 2 cores per L3 group and skips group
  23, which is reserved for the host and the LLM server. That gives 46 slots.
  - We tested 4 per group: Gurobi does about 7–11% less work in the same time, and
    metrics come out about 2% worse.
  - Results are only comparable to ours at 2 per group.
- **Two people running at once must not use the same cores.** Every script takes
  `--cores` (explicit list) or `--slots-per-group`. Agree on a split first; e.g.
  one person takes groups 0–11 (cores `0 4 8 12 ... 92`), the other groups 12–22.
- **Every solve is capped:**
  - memory: 16 GB, no swap; Gurobi `SoftMemLimit` 12 GB;
  - wall clock: a solve is killed at 2 × time limit + 10 min.
  
  A failed probe is reported to the agent and does not count as a probe.
- **Long runs:**
  - Start them with `nohup ... > runs/<name>.log 2>&1 &`.
  - They resume: results are cached by file name, and a rerun skips everything
    already done.
  - To restart cleanly, move the output directory aside rather than deleting
    parts of it.
- **Timing:** a 300 s solve takes 300 s. 95 instances × ~28 probes on 46 slots is
  about 5 h; budget your runs accordingly.

## 6. Running experiments

Every experiment so far is a command chain in `scripts/*_pipeline.sh`. The usual
steps:

```bash
PY=.venv/bin/python
L=@benchmarks/miplib2017/hard_candidates.txt
R=benchmarks/miplib2017/hard_reference.json
# 1. 30 s default runs: features the agent sees
$PY scripts/run_config.py --instances $L --time-limit 30 --features --out runs/hard_features30
# 2. default baseline on seeds 0-4
$PY scripts/run_config.py --instances $L --seeds 0 1 2 3 4 --out runs/hard_default
# 3. agent: iterative, probes on seed 0, evaluation on seeds 0-4
$PY scripts/run_agent.py --instances $L --features runs/hard_features30 --reference $R \
    --mode iterative --objective quality --max-probes 50 --concurrency 46 --out runs/hard_iter_quality
# 4. baselines with the same number of probes per instance
$PY scripts/run_search.py --method random --instances $L --reference $R \
    --match quality=runs/hard_iter_quality --out runs/hard_random
$PY scripts/run_smac.py --instances $L --reference $R --match quality=runs/hard_iter_quality --out runs/hard_smac
# 5. compare on the seeds the tuning never saw
$PY scripts/compare.py --default runs/hard_default --reference $R --seeds 1 2 3 4 \
    --method agent=runs/hard_iter_quality --method random=runs/hard_random/quality --method smac=runs/hard_smac/quality
```

Try anything new on 2–3 instances with `--time-limit 5` and a few `--cores`
first.

### Multi-seed probes and the held-out seed check

Tuning on one seed overfits that seed (MIPLIB easy: the runtime gain on seed 0
disappears on seeds 1–4). `run_agent.py`, `run_search.py` and `run_smac.py`
take the same three options:

- `--probe-seeds 5 6 7`: every probe solves the configuration on each seed, in
  parallel, and is scored by the aggregate. A probe counts only if every seed
  solved. The agent sees the mean and the score on each seed ("seed 1..3").
- `--aggregate mean|gmean`: `gmean` is the shifted geometric mean (shift 10),
  the usual choice for solve times.
- `--holdout-seeds 8`: the chosen configuration and the defaults are solved on
  the holdout seeds. The configuration is evaluated only if its aggregate is
  strictly better, otherwise the defaults are (`holdout/holdout.json` records
  the decision). The same rule applies to every method.

Keep probe and holdout seeds out of the evaluation seeds (`--eval-seeds 1 2 3 4`).
The scripts refuse a holdout seed that is also a probe or evaluation seed. A
probe on 3 seeds costs 3 solves, so `--max-probes` stays a number of
configurations. Matched baselines need the same `--probe-seeds`. Without these
options, files, scores and prompts are those of the original protocol.

### Methodology rules we follow

- **Report out-of-sample seeds.** Probes run on Gurobi seed 0, so seed 0 results
  are optimistic (seed overfitting). Headline numbers are on seeds 1–4.
- **Compare paired.** Same instances and seeds, same Gurobi version, same core
  density, same time limit. `compare.py` reports paired bootstrap 95% CIs.
- **Same budget for baselines.** A tuning method is compared with others that get
  the same number of probes per instance.
- **Protocol A:** tuning time is not charged, as in GRIMIP. Say so whenever you
  report a gain.
- **PDI has two definitions.** `pdi` is GRIMIP's stated formula; `pdi_recorded`
  matches their published numbers. Both are recorded (see `src/gurobi_steer/pdi.py`).
- Every episode logs its prompts' hashes, the git commit, every LLM call and tool
  result (`runs/<run>/episodes/<instance>/events.jsonl`). Commit your code before
  a run you intend to report.

## 7. Contributing

- Branch from `main`, open a pull request, keep commits small and described.
- Run the unit tests before pushing (`PYTHONPATH=src .venv/bin/python -m unittest discover -s tests`).
- Results go in `results/` (write-up + figures); raw outputs stay in `runs/` and
  out of git. If others need your raw outputs, share them on the server or as an
  archive, not in the repository.
