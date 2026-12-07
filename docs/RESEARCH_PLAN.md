# Research plan: faster and more accurate LLM parameter tuning

Written 2026-12-06, while the pilot was still running. The report is due 2026-12-17, so about 10 working days are
left. Every number below says where it comes from. "Measured" means it was computed from the pilot's saved
results. "Estimate" means it is a guess that still needs to be checked.

## 1. The question

We tune Gurobi's parameters for each problem separately. A method tries some settings ("probes"), chooses one,
and the chosen settings are then tested on new seeds ("final test"). We want to know two things:

- **Accuracy:** do the chosen settings really beat the defaults on new seeds, and by how much?
- **Speed:** how much solve time and LLM time does the tuning itself cost?

A method is better if it gets the same gain for less tuning time, or a larger gain for the same tuning time.

## 2. What the pilot already shows (measured, seeds 5-10 only)

These numbers come from the probe and retest results of the `seed3` and `retest` versions on the 5 pilot
problems (`~/claude-stuff/pilot_offline.py` on Jed). They are not the final test. The final test on seeds 1-4 is
still to come.

1. **The seed changes the defaults' time a lot.** On `neos-4408804-prosna`, the defaults score about 585 s on
   seeds 5-7 and about 245 s on seeds 8-10 (unsolved runs count as 1200 s). On `blp-ic98` it is 56 s against
   39 s. So a gain measured on a few seeds can be mostly luck.
2. **The retest often changes the choice.** In 8 of 15 retests (3 methods x 5 problems), the best probe on seeds
   5-7 was not the best on seeds 8-10. In 6 of those 8, the defaults won the retest.
3. **SMAC rarely finds anything with 10-15 probes.** In 7 of its 10 runs, its best probe was at most 2% better
   than the defaults. The LLM found more than 30% on `blp-ic98` in both versions, and all methods found 73-84%
   on `neos-4408804-prosna`, where the defaults often hit the 600 s limit. These are gains on the probe seeds,
   so they are likely too optimistic (pilot point 2).
4. **The LLM's probes cost less solve time.** With the same number of probes, the LLM's probes took 14.2 solve
   hours in total, random search 22.4 and SMAC 32.0. The LLM proposes fewer settings that run to the limit.
5. **Capping would have saved about half of the probe time.** Capping stops a probe once it has run 1.3 times
   longer than the best score so far. Replayed on the saved results, it cuts the probe time from 68.6 to 32.4
   solve hours (53%). Only 5 of the 366 probes would have been stopped although their true score was a new best.
   This replay does not include how a method would react to the stopped probes, so it is an approximation.
6. **A 60 s PDI does not rank settings like the full solve time.** The rank correlation between the PDI over the
   first 60 s and the full runtime score was mostly between 0.3 and 0.7, and once -0.62. It was above 0.9 only
   on `mappingmesh3x3mpeg2i`, which finishes in under 60 s anyway. On these easy problems, a short probe is not
   a reliable stand-in for a full one.
7. **On the very easy problem, tuning cannot pay off.** `mappingmesh3x3mpeg2i` solves in about 15 s with the
   defaults. Tuning it costs 0.7 to 1.7 solve hours to save a few seconds per solve.

## 3. Strategies and how to test each one

Each strategy has a claim, the reason we think it might hold, and a test that can confirm or deny it. "Offline"
means the test reuses saved results and needs no new solves.

### Making tuning faster

**S1. Capping (runtime objective only).**
- Claim: stopping probes at 1.3 x the best score so far cuts the probe time by about half and does not change
  the final gain.
- Reason: a stopped probe could not have become the best one, so nothing useful is lost (pilot point 5).
- Test: offline replay is done. Next, run the main experiment with capping and compare its final gain with the
  pilot's uncapped versions on the 5 pilot problems.
- Denied if the capped runs choose clearly worse settings, or save much less than 40%.

**S2. Adaptive seeds ("racing").**
- Claim: run a probe on one seed first, and add the other two seeds only if the first result is close to the
  best. This saves solves without losing accuracy.
- Reason: most probes are clearly worse than the best already on their first seed.
- Test: offline replay on the `seed3` and `retest` probes, which have all three seeds saved. Count the solves
  saved and how often the chosen settings change.
- Denied if the choice changes often, because one seed is too noisy to reject settings (pilot point 1 suggests
  this is a real risk).

**S3. Fewer probes.**
- Claim: most of the gain is found in the first few probes, so a budget of 8-10 probes is enough.
- Reason: in 24 of the pilot's 30 runs, a probe within 5% of the best one was among the first 7. But in many
  of those runs the best probe was the defaults themselves (probe 0), so this needs the retest or final
  scores to be sure.
- Test: offline. For each budget k, take the best of the first k probes and look up its retest or final score.
- Denied if the score keeps improving up to the full budget.

**S4. Short probes for hard problems.**
- Claim: on problems the defaults cannot solve in 600 s, the PDI over the first 120 s ranks settings like the
  PDI over 600 s, so probes can be 5 times shorter.
- Reason: on hard problems, early progress may be what separates good and bad settings. Pilot point 6 says
  this does not hold for easy problems.
- Test: offline, once the hard-problem runs exist. Each 600 s probe saves its full gap curve, so the PDI at
  60, 120 and 300 s can be computed from the same run.
- Denied if the rank correlation is low (below about 0.8).

### Making tuning more accurate

**S5. Retest before choosing.**
- Claim: checking the top 3 settings on new seeds avoids choosing settings that were only lucky.
- Reason: pilot point 2.
- Test: already in the pilot. The final test compares `retest` with `seed1` and `seed3` at the same budget.
- Denied if `retest` is not better than `seed3` in the final test.

**S6. Tell the LLM how noisy the measurements are.**
- Claim: if the prompt says that the same settings can vary by 30% or more between seeds, the LLM will stop
  chasing small differences and will try more different settings.
- Reason: pilot point 1. The LLM currently sees each score as if it were exact.
- Test: one prompt change, run on the main easy set with the same budget. Compare the final gain, and how
  often the LLM repeats near-identical settings.
- Denied if the final gain and the choice of settings do not change.

**S7. The LLM picks the parameters, a search method picks the values.**
- Claim: the LLM's main value is knowing which 3-6 parameters matter for a problem. Random search or SMAC
  then searches only those, and does better than both alone.
- Reason: the related paper GRIMIP found that its gain came mostly from this step (see
  `docs/related/GRIMIP.md`, critical point 2). SMAC is weak in our pilot because 15 parameters is too many for
  10-15 probes (pilot point 3).
- Test: new condition "LLM space + random search" (simplest version). The LLM sees the features and names up
  to 6 parameters, then random search uses only those. Same budget as the others.
- Denied if it does not beat plain random search in the final test.

**S8. The LLM gives SMAC its starting points.**
- Claim: SMAC starts from the defaults and random settings. Starting from 3 LLM proposals instead gives SMAC
  a better start.
- Reason: pilot point 3.
- Test: new condition "SMAC with LLM start". Lower priority than S7, because it needs changes inside SMAC's
  setup.

**S9. Does the LLM read the log?**
- Claim: the LLM uses the gap, bounds and log in each probe report, not only the score.
- Reason: unknown. We have not read the LLM's reasoning yet.
- Test: first, read the reasoning in the pilot's `episode.json` files (free). Only if it looks useful, run an
  ablation where the probe report shows the score only.
- Denied if the score-only version does as well.

## 4. Easy and hard problems

The objective depends on the problem.

| Kind | Rule (defaults, 1 seed, 600 s) | Objective | Capping |
|---|---|---|---|
| Easy | solved in 30-600 s | runtime (PAR2) | yes (S1) |
| Hard | not solved in 600 s, but a solution is found | PDI over 600 s | no |
| Skip | solved in under 30 s, or no solution at all | none | none |

The 30 s lower bound comes from pilot point 7 and from `docs/ROADMAP.md`. Problems with no solution at all
give every setting the same score, so they cannot be tuned with these objectives.

To choose the problems, we first run the defaults once for 600 s on the 100 easy candidates
(`easy_selected.txt`) and the 95 hard candidates (`hard_candidates.txt`). Estimate: about 1 hour on two full
nodes.

## 5. Experiments and order

The license allows 2 Jed jobs at a time. Every step lists its rough cost; all costs are estimates.

| # | Experiment | Problems | Cost | Strategies |
|---|---|---|---|---|
| E0 | Offline checks on pilot data | 5 pilot | none | S2, S3, S9 |
| E1 | Pilot final test (already queued) | 5 pilot | ~1 h | S5 |
| E2 | Calibration: defaults, 600 s, 1 seed | 195 candidates | ~1 h | selection |
| E3 | Main easy run, runtime, capping | ~15 easy | ~1-2 days | S1, S6, S7 |
| E4 | Main hard run, PDI | ~8 hard | ~1 day | S4, S7 |
| E5 | Final test of E3 and E4, together | all | ~0.5 day | all |

Conditions in E3 and E4: defaults, random search, SMAC, LLM, LLM with the noise note (S6), and LLM space +
random search (S7). The version (`seed1`, `seed3` or `retest`) is the one that wins E1. Each method gets the
same number of probe solves.

Timeline:

- Days 1-2: E0, implement capping (S1), the noise note (S6) and the LLM-space condition (S7); run E2.
- Day 2: E1 results decide the version.
- Days 3-6: E3 and E4 (one job each, so both fit within the license).
- Day 7: E5.
- Days 8-10: analysis and report. The methods section can be written during days 3-6.

## 6. What we report

- **Final gain per problem:** each method's mean score on the final seeds against the defaults, with a 95%
  bootstrap interval, plus a second default run to show the noise level.
- **Wins and losses:** on how many problems each method is better or worse than the defaults.
- **Tuning cost:** probe solve hours, retest solve hours, LLM time and LLM tokens per problem.
- **End-to-end view:** the tuning cost compared with the time saved per solve, i.e. how many solves of the
  same problem are needed before tuning pays off.

## 7. Open decisions

These belong to the team and are not settled here.

1. The number of final seeds. The pilot uses 4. Pilot point 1 suggests 8 would be safer; this doubles the
   final test's cost.
2. Whether to keep all three versions in E3, or only the E1 winner.
3. Whether to add Gurobi's own tuning tool as a baseline. `docs/ROADMAP.md` lists it, but it is not built.
4. Whether S7 and S8 fit the report's story. They test the LLM as a helper to a search method, not as the
   tuner itself.
5. Whether 10 days is enough for both E3 and E4. If not, E3 (easy) comes first, because it builds on the pilot.
