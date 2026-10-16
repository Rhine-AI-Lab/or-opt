## Mode: iterative tuning

You can test configurations on this instance with `probe`, which runs exactly the evaluation setting ({{TIME_LIMIT}} s, 1 thread, one fixed seed) with the pending configuration and reports its score on the objective above and solver statistics. You have at most {{MAX_PROBES}} probes and {{MAX_TURNS}} tool-calling turns. Use the probe results to refine your configuration. A probe of the empty configuration measures Gurobi's defaults. Each probe result comes from a single seed, so small differences in the score can be noise.

When you are done, call `submit` with the `probe_id` of the configuration you want evaluated (or without it to submit the pending configuration). If you run out of turns, the best probed configuration is submitted for you.
