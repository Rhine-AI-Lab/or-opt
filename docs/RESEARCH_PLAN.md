# Research plan (revised after the pilot)

Revised 2026-12-07. Earlier versions are in the Git history. The report is due 2026-12-17. Pilot results:
`docs/PILOT_REPORT.md`. Times and costs marked "estimate" are guesses that still need checking.

## 1. The question

Can an LLM find better Gurobi parameters for one problem than simple or standard tuning methods, with the same
number of test solves ("probes"), when the result is checked on new seeds? And does the LLM add anything beyond
the settings Gurobi's own documentation recommends?

## 2. What we know now

From the earlier experiments (`results/README.md`) and the pilot (`docs/PILOT_REPORT.md`):

1. **Probes on one seed mislead.** Settings chosen on one seed lose most of their gain on new seeds. With 3
   seeds per probe, the probe score predicted the final score well in the pilot (median ratio 1.01). Gurobi's
   own tuning page warns of "100X performance swings" from small changes in the search.
2. **On easy problems, no method gave a reliable gain.** The earlier run (100 problems) found none. In the pilot,
   one problem improved by about 80% for almost every method; the other four did not change much.
3. **On hard problems, the LLM did clearly better than random search** in the earlier run (95 problems, 300 s,
   one probe seed): final solution quality improved by 21.5% against 5%. This has not been checked with probes
   on several seeds, and SMAC was never finished on it.
4. **The LLM's probes are cheaper.** In the pilot they took 38-69% of the solve time of random search and SMAC
   for the same number of probes.
5. **The winning settings were often textbook settings** (`MIPFocus=2` or `3`, more cuts, barrier at the root).
   So we must check whether the LLM adds anything beyond them.

## 3. Problems

The lab supervisor asked (2026-12-07) for a mixed set of problem kinds, to see which kinds of problems gain
most from LLM tuning. There is no fixed total: problems run in batches, and each finished batch adds to the
results.

**Kinds of problems.** Every problem gets one category, its variable type, read from MIPLIB's table of all
1,065 problems (`benchmarks/miplib2017/collection_meta.csv`, built by `scripts/miplib_collection_table.py`):

| Category | Hard: MIPLIB "hard" + "open" | Easy: `easy_selected.txt` |
|---|---|---|
| only yes/no variables (pure binary) | 21 + 31 | 18 |
| yes/no plus continuous variables | 44 + 118 | 54 |
| general integer variables | 24 + 57 | 28 |

MIPLIB's constraint tags (`set_partitioning`, `knapsack`, `precedence`, ...) are kept for every problem too.
A problem usually has several, so they are used in the analysis (gain on problems with a tag against problems
without it), not to form groups.

**Sources.**

- **MIPLIB 2017, hard:** "hard" and "open" problems where the defaults find a solution within 300 s but do not
  prove it optimal. "Open" problems have no known optimum, which PDI does not need. Score: PDI over 300 s.
- **MIPLIB 2017, easy:** from `easy_selected.txt` (not the 5 pilot problems), where the defaults take 30-600 s.
  Score: solve time with a 600 s limit, PAR2.
- **Distributional MIPLIB** (Huang et al., 2024; huggingface.co/datasets/weiminhu/D-MIPLIB): problems
  generated from 15 named applications, such as set covering, facility location, load balancing and course
  exam scheduling, with many similar problems per application and difficulty labels. Here the category is the
  application. A few applications, with 3-5 problems each at a difficulty that fits our time limits. Not
  downloaded yet.

**How problems are picked.** At random within each category, among the problems that pass a calibration run
(defaults, one seed), with at most 2 problems from the same MIPLIB group (one family of similar models).

**Batches of 10, each with every category.** A hard MIPLIB batch has 3-4 problems of each variable type, so
every finished batch adds to every category. Order: hard MIPLIB first, then Distributional MIPLIB, then easy.

**How much a category comparison can show.** With about 10 problems per category, a difference between
categories is a first sign, not a proof: the uncertainty only shrinks with the square root of the number of
problems. The pure binary category has the fewest candidates (52 hard, 18 easy before calibration).

## 4. Methods

Every method gets **15 probes, each on seeds 5, 6 and 7** (45 solves per problem), except the screen alone.

| Method | How it chooses | Probes |
|---|---|---|
| LLM alone | probe 0 = defaults, then the LLM chooses each next setting | 15 |
| Screen, then LLM | the screen (below), then the LLM chooses with all its results | 9 + 6 |
| Screen alone | the best of the screen's 9 settings; no LLM | 9 |
| Random search | random settings of 1-6 parameters | 15 |
| SMAC | model-based search over all 15 parameters | 15 |

**The screen** is the defaults plus 8 single-parameter tweaks, each one recommended for a stated situation in
Gurobi's MIP parameter guidelines (docs.gurobi.com, "Parameter Guidelines"). In each tweak, all other parameters
stay at their defaults. All 9 run at the same time.

| Tweak | Gurobi's stated reason |
|---|---|
| `MIPFocus=1` | more interested in good feasible solutions |
| `MIPFocus=2` | the optimal solution is found easily; focus on the proof |
| `MIPFocus=3` | the objective bound moves very slowly |
| `Method=2` | the root relaxation is slow |
| `Heuristics=0.2` | find more solutions, at the cost of bound progress (the value 0.2 is our choice) |
| `Cuts=0` | very easy models can benefit from turning cuts off |
| `Cuts=2` | very difficult models can benefit from the "Aggressive" setting |
| `Presolve=2` | more presolve time can give a much tighter model |

Left out because Gurobi says their defaults are usually best: `NodeMethod`, `Symmetry`, `VarBranch`.

**Two choices per method from the same probes.** After the probes, each method's best setting is its "3-seed
choice". Then its 3 best settings and the defaults are solved on seeds 8, 9 and 10 (12 solves), and the best of
those is its "retest choice". Comparing the two measures what the retest adds.

**What the comparisons answer:**

- LLM alone against random search and SMAC: does the LLM search better? (repeats the earlier hard result with 3
  seeds)
- Screen then LLM against screen alone: does the LLM add anything beyond Gurobi's recommended settings?
- Retest choice against 3-seed choice: does the retest help?

## 5. Speed

- **Capping (easy problems only):** a probe stops once it runs 1.3 times longer than the best score so far. In a
  replay on the pilot's results, this cut the probe time by about half.
- **The screen runs in one round,** so "screen, then LLM" needs 7 rounds instead of 15.
- **Many problems at once** keep the node busy while the LLM and SMAC probe one setting at a time.

## 6. Final test

Every choice and the defaults are solved on **8 new seeds** (1-4 and 11-14), all in one job per batch, with a
second run of the defaults to show the timing noise.

## 7. Free checks on saved results

- **Fewer probes:** would the best of the first 8-10 probes have been as good as the best of 15?
- **Adaptive seeds:** would probing seed 5 first, and adding seeds 6 and 7 only for promising settings, have
  chosen the same?
- **Short probes for hard problems:** does the PDI over the first 60 or 120 s rank settings like the PDI over
  300 s? Every probe saves its full gap curve, so this needs no new solves.
- **Work instead of seconds:** Gurobi's deterministic `Work` count is recorded for every solve. How closely does
  it follow the solve time?

## 8. Resources

- **Jed:** our account can use the `academic` partition (92 nodes of 72 cores). Our WLS Gurobi license allows
  only 2 machines at once, so we run 2 jobs at a time, 18 solves each.
- **Estimated running time:** per problem, about 180 probe solves (the screen's 27 serve both screen methods),
  48 retest solves and 96 final solves. That is about 27 solve hours per hard problem (most hard solves use the
  full 300 s) and about 9 per easy problem (with capping), so about 1,000 solve hours for 30 + 20 problems:
  about 2 days on 2 nodes, including a margin for idle slots (estimate).
- **LLM, two ways to run it; Codex was chosen on 2026-12-07.** Both use the same `Episode` code, so the probes, the refusal of repeated
  settings and the output files are the same. `retest.py` and `evaluate_together.py` read both.
  - `run_agent.py` on Jed with Qwen3.8-27B through OpenRouter, as in the pilot. The pilot cost $1.92 in total;
    this plan should cost about $10-20 (estimate). The key's spending limit is now $25.
  - Codex on a laptop with `qwen3.8-max` (Ilyass's setup on `main`, `scripts/jed_episode.sh` and
    `scripts/codex_batch_laptop.sh`). Codex sends each probe through an SSH tunnel to a backend in a Jed job.
    This costs nothing per token, but it uses a different and larger model than the pilot, needs the laptop
    online for the whole run, and runs one 4-CPU job per problem. Jobs on different nodes run into the
    2-machine limit of the WLS license (the setup's own notes report failed solves with about 10 jobs).
- **The Alibaba Token Plan key** is for interactive coding tools. Its terms forbid "non-interactive batch
  call scenarios", and `codex_batch_laptop.sh` runs Codex without a window (`codex exec`). Whether the batch
  use is allowed is for the team and the lab to decide.

## 9. Order

| Days | Work |
|---|---|
| Dec 7-8 | Code: the screen, capping, 8 final seeds, batch pipeline. Calibration run. Free checks on pilot data. |
| Dec 9-11 | Batches of hard and easy problems, side by side. Start the methods section of the report. |
| Dec 12 | Last final tests. |
| Dec 13-16 | Analysis and report. |

If time runs short, we stop adding batches; easy problems are cut first.

## 10. Not in this round

- A second LLM run whose prompt states how much times vary between seeds (only if the main runs finish early).
- The LLM proposing several settings per round.
- The LLM choosing which parameters to tune and random search choosing their values.
- The LLM giving SMAC its starting points.

## 11. Open decisions

1. When the LLM stops early, should random search and SMAC still get all 15 probes? With 15, all methods can run
   at the same time, and the baselines get at least the LLM's budget.
2. Our parameter list tells the LLM that `Cuts=2` is "moderate" and `3` is "aggressive". Gurobi's guidelines call
   2 "Aggressive". Fix the description, at the cost of a small change from the earlier prompts?
3. Ask whether we may use Jed's shared Gurobi license (versions 11.0.3 and 13.0.2), which may allow up to 8
   nodes at once instead of 2.
4. The `cs-433` core-hour allowance was never confirmed. This plan reserves roughly 5,000-8,000 core-hours
   (estimate: 2 full nodes for about 2 days).
5. Decided 2026-12-07: the LLM methods run through Codex with `qwen3.8-max`. Still to do: pack the jobs onto
   1-2 nodes (several problems per job) to stay within the license, and make the Codex backend run the defaults
   (and the screen) itself, as `run_agent.py` does for probe 0, so that every episode starts the same way.
6. Which Distributional MIPLIB applications, and at which difficulty? Their difficulty labels are the authors';
   a calibration run on our setup must check that they fit 300 s (hard) or 30-600 s (easy).
