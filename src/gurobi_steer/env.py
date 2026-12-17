"""Agent–solver episode environment (protocol A: GRIMIP-comparable, parameters only).

One episode = one agent configuring Gurobi for one instance. The agent observes
the model through read-only inspection tools, optionally probes configurations
with real solves (iterative mode), and submits one parameter configuration.
Only parameters cross into the final evaluation, so no solver-found solution
can leak from probes into the evaluated run.

Every tool call and its exact returned text is logged by the agent loop; this
module records probes (with full worker results) and configuration changes.
"""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import gurobipy as gp

from .events import EventLog
from .metrics import _tol
from .model_tools import ModelInspector
from .params import GRIMIP_POOL, describe_pool, validate_params
from .probing import aggregate, probe_specs, run_specs, scores_of, seed_files
from .runner import SolverPool


@dataclass
class Instance:
    name: str
    model_path: Path
    features: dict  # GRIMIP static + dynamic features (30 s default run)
    description: str | None = None


@dataclass
class Budget:
    max_turns: int = 40
    max_probes: int = 0  # 0 = single-shot
    probe_time: float = 300.0
    probe_seeds: tuple[int, ...] = (0,)  # every probe solves the configuration on each of these seeds
    aggregate: str = "mean"  # how per-seed probe scores combine (probing.AGGREGATES)
    parallel: int = 1  # > 1: the agent may probe up to this many configurations at once (probe_batch)

    @property
    def multi_seed(self) -> bool:
        return len(self.probe_seeds) > 1


@dataclass
class Episode:
    instance: Instance
    budget: Budget
    pool: SolverPool
    out_dir: Path
    log: EventLog
    show_description: bool = False
    objective: str = "pdi"  # see metrics.py
    reference: dict | None = None  # {"target", "sense"} for ttb / quality
    pending: dict = field(default_factory=dict)
    probes: list = field(default_factory=list)
    submitted: dict | None = None

    def __post_init__(self):
        env = gp.Env(empty=True)
        env.setParam("OutputFlag", 0)
        env.start()
        self._model = gp.read(str(self.instance.model_path), env)
        self.inspector = ModelInspector(self._model)

    @property
    def iterative(self) -> bool:
        return self.budget.max_probes > 0

    # -- tool schemas --------------------------------------------------
    def tool_schemas(self) -> list[dict]:
        def tool(name, description, properties=None, required=()):
            return {"type": "function", "function": {
                "name": name, "description": description,
                "parameters": {"type": "object", "properties": properties or {}, "required": list(required),
                               "additionalProperties": False}}}

        pattern = {"pattern": {"type": "string", "description": "Name pattern: * matches any characters and ? one character; brackets match themselves. "
                                                "E.g. 'worker_used_*', 'x_3_*' or 'x[r,*]'"},
                   "limit": {"type": "integer", "minimum": 1, "maximum": 20}}
        tools = [
            tool("model_summary", "Size, variable types, coefficient statistics and constraint classes of the model."),
            tool("list_groups", "Variable and constraint groups by name template (numbers replaced by #), with counts, types, bounds, objective ranges and constraint classes."),
            tool("show_rows", "Print matching constraints in algebraic form.", pattern, ["pattern"]),
            tool("show_columns", "Show matching variables: type, bounds, objective coefficient and the constraints they appear in.", pattern, ["pattern"]),
            tool("set_params", "Replace the pending Gurobi parameter configuration. Parameters not listed stay at Gurobi defaults. An empty object means all defaults.",
                 {"params": {"type": "object", "description": "Parameter name -> value, from the allowed pool."}}, ["params"]),
            tool("show_config", "Show the pending configuration."),
        ]
        if self.show_description and self.instance.description:
            tools.insert(0, tool("read_description", "Natural-language description of the problem."))
        if self.iterative:
            probe_params = {"params": {"type": "object", "description": "Parameter name -> value, from the allowed pool. "
                                       "Replaces the pending configuration before solving."}}
            if self.budget.multi_seed:
                n, how = len(self.budget.probe_seeds), AGGREGATE_LABELS[self.budget.aggregate]
                tools.append(tool("probe", f"Solve this instance for {self.budget.probe_time:.0f} s (1 thread) on each of {n} solver "
                                  f"seeds and report the {how} {OBJECTIVE_LABELS[self.objective]} over the seeds, the score on each "
                                  f"seed, and the gap, bounds and a log excerpt of the first seed. {PROBE_PARAMS_TEXT} "
                                  f"Uses one of {self.budget.max_probes} probes.", probe_params))
                tools.append(tool("history", f"Table of all probes so far: configuration and {how} {SHORT[self.objective]} over the {n} seeds."))
            else:
                tools.append(tool("probe", f"Solve this instance for {self.budget.probe_time:.0f} s (1 thread) and report the "
                                  f"{OBJECTIVE_LABELS[self.objective]}, gap, bounds and a log excerpt. {PROBE_PARAMS_TEXT} "
                                  f"Uses one of {self.budget.max_probes} probes.", probe_params))
                tools.append(tool("history", f"Table of all probes so far: configuration and {SHORT[self.objective]}."))
            if self.budget.parallel > 1:
                tools.append(tool("probe_batch", f"Probe up to {self.budget.parallel} configurations at once: they are solved "
                                  f"at the same time, so the call takes about as long as one probe. Each configuration "
                                  f"counts as one probe, and each gets the same report as `probe`.",
                                  {"configs": {"type": "array", "maxItems": self.budget.parallel, "minItems": 1,
                                               "items": {"type": "object"},
                                               "description": "Configurations: parameter name -> value, from the allowed pool."}},
                                  ["configs"]))
            tools.append(tool("submit", "Submit the final configuration and end the episode. Give probe_id to submit a probed configuration, otherwise the pending configuration is submitted.",
                              {"probe_id": {"type": "integer", "minimum": 0}, "rationale": {"type": "string"}}, ["rationale"]))
        else:
            tools.append(tool("submit", "Submit the pending configuration as your final answer and end the episode.",
                              {"rationale": {"type": "string"}}, ["rationale"]))
        return tools

    # -- dispatch ----------------------------------------------------------
    def call(self, name: str, args: dict) -> str:
        handler = getattr(self, f"tool_{name}", None)
        if handler is None or name not in {t["function"]["name"] for t in self.tool_schemas()}:
            return f"ERROR: unknown tool {name}"
        try:
            return _cap_output(handler(**args))
        except TypeError as exc:
            return f"ERROR: bad arguments for {name}: {exc}"
        except ValueError as exc:
            return f"ERROR: {exc}"

    def tool_read_description(self) -> str:
        return self.instance.description or ""

    def tool_model_summary(self) -> str:
        return json.dumps(self.inspector.summary(), indent=1)

    def tool_list_groups(self) -> str:
        return json.dumps(self.inspector.groups(), indent=1)

    def tool_show_rows(self, pattern: str, limit: int = 5) -> str:
        rows = self.inspector.show_rows(pattern, min(limit, 20))
        return "\n".join(rows) if rows else f"no constraint matches {pattern!r}"

    def tool_show_columns(self, pattern: str, limit: int = 5) -> str:
        cols = self.inspector.show_columns(pattern, min(limit, 20))
        return "\n".join(cols) if cols else f"no variable matches {pattern!r}"

    def tool_set_params(self, params: dict) -> str:
        clean = validate_params(params, GRIMIP_POOL)
        self.log.write("config_change", before=self.pending, after=clean)
        self.pending = clean
        return f"pending configuration: {json.dumps(clean) if clean else '{} (Gurobi defaults)'}"

    def tool_show_config(self) -> str:
        return json.dumps(self.pending) if self.pending else "{} (Gurobi defaults)"

    def tool_probe(self, params: dict | None = None) -> str:
        if params is not None:  # set and probe in one call, which saves the agent one reply per probe
            self.tool_set_params(params)
        if len(self.probes) >= self.budget.max_probes:
            return "ERROR: probe budget exhausted; call submit."
        for p in self.probes:
            if p["params"] == self.pending:
                return (f"ERROR: this configuration was already probed as probe {p['probe_id']} (score "
                        f"{fmt_score(self.objective, p['score'], self.budget.probe_time)}); it was not probed again "
                        "and no probe was used. Try a different configuration.")
        k = len(self.probes)
        specs = probe_specs(self.instance.model_path, self.pending, self.out_dir / "probes" / f"probe_{k:02d}",
                            list(self.budget.probe_seeds), self.budget.probe_time, **self.probe_extra())
        results = run_specs(self.pool, specs)
        per_seed = scores_of(results, self.objective, self.reference)
        if per_seed is None:  # crashed or killed solve: report it, it does not count as a probe
            errors = [str(r)[-500:] for r in results if isinstance(r, Exception)]
            self.log.write("probe_failed", params=self.pending, error=errors[0] if len(errors) == 1 else errors)
            # The next probe gets the same number, so it must not find this one's results or logs.
            probe_dir = self.out_dir / "probes"
            failed_dir = probe_dir / f"failed_{len(list(probe_dir.glob('failed_*'))):02d}"
            failed_dir.mkdir(parents=True)
            for f in probe_dir.glob(f"probe_{k:02d}[_.]*"):
                f.rename(failed_dir / f.name)
            return ("ERROR: the solve with this configuration failed (crashed, out of memory or killed by the "
                    "wall-clock limit); it was not counted as a probe. Try a different configuration.")
        value = aggregate(per_seed, self.budget.aggregate)
        pdi = aggregate([r["pdi"] for r in results], self.budget.aggregate)
        entry = {"probe_id": k, "params": dict(self.pending), "score": value, "pdi": pdi}
        event = dict(probe_id=k, params=self.pending, objective=self.objective, score=value, pdi=pdi)
        if self.budget.multi_seed:
            seeds = list(self.budget.probe_seeds)
            entry["seed_scores"] = dict(zip(map(str, seeds), per_seed))
            event.update(seed_scores=entry["seed_scores"], result_files=[s["result_file"] for s in specs])
        else:
            event["result_file"] = specs[0]["result_file"]
        self.probes.append(entry)
        self.log.write("probe", **event)
        report = probe_report(k, self.pending, results[0], Path(specs[0]["log_file"]),
                              self.budget.max_probes - len(self.probes), self.objective, value if not self.budget.multi_seed else per_seed[0])
        if not self.budget.multi_seed:
            return report
        lines = report.split("\n")
        limit = self.budget.probe_time
        summary = [f"{AGGREGATE_LABELS[self.budget.aggregate].upper()} OVER {len(per_seed)} SEEDS: {SHORT[self.objective]} "
                   f"{fmt_score(self.objective, value, limit)} (lower is better)",
                   "per seed: " + ", ".join(f"seed {i + 1}: {fmt_score(self.objective, v, limit)}" for i, v in enumerate(per_seed))]
        summary += self.seed_comparisons(entry) + ["details below are for seed 1:"]
        return "\n".join(lines[:1] + summary + lines[1:])

    def probe_extra(self) -> dict:
        if self.objective == "ttb":  # the score is fixed once the target is reached
            target, sense = self.reference["target"], self.reference["sense"]
            return {"best_obj_stop": target + sense * _tol(target)}
        return {}

    def tool_probe_batch(self, configs: list) -> str:
        """Solve the new configurations at the same time in a staging folder, then record each as a normal probe."""
        if not isinstance(configs, list) or not configs:
            return "ERROR: configs must be a non-empty list of configurations."
        if len(configs) > self.budget.parallel:
            return f"ERROR: at most {self.budget.parallel} configurations per call; nothing was probed."
        clean = [validate_params(c, GRIMIP_POOL) for c in configs]
        todo = []
        for c in clean:
            if c not in todo and all(p["params"] != c for p in self.probes):
                todo.append(c)
        todo = todo[:max(self.budget.max_probes - len(self.probes), 0)]
        staging = self.out_dir / "probes" / f"batch_{len(self.probes):02d}"
        seeds = list(self.budget.probe_seeds)
        specs = [spec for i, c in enumerate(todo)
                 for spec in probe_specs(self.instance.model_path, c, staging / f"config_{i}", seeds, self.budget.probe_time,
                                         **self.probe_extra())]
        run_specs(self.pool, specs)
        reports = []
        for c in clean:
            if c in todo:  # put the staged results where tool_probe looks, so it does not solve them again
                dest_prefix = self.out_dir / "probes" / f"probe_{len(self.probes):02d}"
                for src, dest in zip(seed_files(staging / f"config_{todo.index(c)}", seeds), seed_files(dest_prefix, seeds)):
                    if src.exists() and not dest.exists():
                        shutil.copy(src, dest)
                        if src.with_suffix(".log").exists():
                            shutil.copy(src.with_suffix(".log"), dest.with_suffix(".log"))
            reports.append(self.tool_probe(params=c))
        return "\n\n".join(f"=== configuration {i + 1} of {len(clean)} ===\n{r}" for i, r in enumerate(reports))

    def seed_comparisons(self, entry: dict) -> list[str]:
        """Per-seed facts against the defaults and the best earlier probe, so the agent need not compare by eye."""
        earlier = self.probes[:-1]
        refs = [p for p in earlier if p["params"] == {}][:1]
        if earlier:
            best = min(earlier, key=lambda p: p["score"])
            if best not in refs:
                refs.append(best)
        lines = []
        for ref in refs:
            label = "the defaults" if ref["params"] == {} else "the best earlier probe"
            facts = [f"seed {i + 1}: {compare_text(self.objective, entry['seed_scores'][k], ref['seed_scores'][k], self.budget.probe_time)}"
                     for i, k in enumerate(entry["seed_scores"])]
            lines.append(f"compared with probe {ref['probe_id']} ({label}): " + ", ".join(facts))
        return lines

    def tool_history(self) -> str:
        if not self.probes:
            return "no probes yet"
        best = min(p["score"] for p in self.probes)
        lines = [f"probe {p['probe_id']}: {SHORT[self.objective]} {fmt_score(self.objective, p['score'], self.budget.probe_time)}"
                 f"{'  <- best' if p['score'] == best else ''}  params {json.dumps(p['params'])}"
                 for p in self.probes]
        return "\n".join(lines)

    def tool_submit(self, rationale: str, probe_id: int | None = None) -> str:
        if probe_id is not None:
            if not 0 <= probe_id < len(self.probes):
                return f"ERROR: no probe {probe_id}"
            params = self.probes[probe_id]["params"]
        else:
            params = self.pending
        self.submitted = {"params": params, "probe_id": probe_id, "rationale": rationale, "auto": False}
        return "submitted"

    def auto_submit(self, reason: str) -> None:
        """Budget ran out without submit: take the best probe, else the pending configuration."""
        if self.probes:
            best = min(self.probes, key=lambda p: p["score"])
            params, probe_id = best["params"], best["probe_id"]
        else:
            params, probe_id = self.pending, None
        self.submitted = {"params": params, "probe_id": probe_id, "rationale": None, "auto": True, "reason": reason}


OBJECTIVE_LABELS = {
    "pdi": "primal-dual integral (PDI, lower is better)",
    "runtime": "solve time to proven optimality (lower is better)",
    "ttb": "time to reach the target objective value (lower is better)",
    "quality": "final solution quality: primal gap of the best solution to the target value (lower is better)",
}
AGGREGATE_LABELS = {"mean": "mean", "gmean": "shifted geometric mean"}
SHORT = {"pdi": "PDI", "runtime": "solve time", "ttb": "time to target", "quality": "final primal gap"}


def fmt_score(objective: str, value: float, limit: float) -> str:
    if objective == "pdi":
        return f"{value:.3f}"
    if objective in ("ttb", "runtime"):
        return f"{value:.1f} s" if value <= limit else f"{value:.0f} (not reached; penalty)"
    return f"{value:.6f}"


def compare_text(objective: str, new: float, ref: float, limit: float) -> str:
    """'28.5% faster (143.1 s vs 200.3 s)': lower is better for every objective."""
    better, worse = ("faster", "slower") if objective in ("runtime", "ttb") else ("better", "worse")
    values = f"({fmt_score(objective, new, limit)} vs {fmt_score(objective, ref, limit)})"
    if new == ref:
        return f"the same {values}"
    if ref == 0:
        return f"{worse} {values}"
    change = (ref - new) / abs(ref) * 100
    return f"{abs(change):.1f}% {better if change > 0 else worse} {values}"


def score_line(objective: str, value: float, result: dict) -> str:
    if objective == "pdi":
        return f"PDI = {value:.3f} (over {result['pdi_horizon']:.0f} s, lower is better)"
    if objective == "runtime":
        if value <= result["pdi_horizon"]:
            return f"SOLVE TIME = {value:.2f} s (optimality proven; lower is better)"
        return f"SOLVE TIME = not solved in {result['pdi_horizon']:.0f} s -> score {value:.0f} (lower is better)"
    if objective == "ttb":
        if value <= result["pdi_horizon"]:
            return f"TIME TO TARGET = {value:.2f} s (run stopped when the target was reached; lower is better)"
        return f"TIME TO TARGET = not reached in {result['pdi_horizon']:.0f} s -> score {value:.0f} (lower is better)"
    return f"FINAL PRIMAL GAP TO TARGET = {value:.6f} (best objective {result['obj_val']}; lower is better)"


def probe_report(k: int, params: dict, result: dict, log_file: Path, probes_left: int,
                 objective: str = "pdi", value: float | None = None) -> str:
    traj = result["trajectory"]
    first_inc = next((t for t, p, _ in traj if abs(p) < 1e100), None)
    # Up to 8 evenly spaced trajectory points keep the report short.
    step = max(1, len(traj) // 8)
    points = [f"t={t:.1f}s primal={p:.6g} dual={d:.6g}" for t, p, d in traj[::step] if abs(p) < 1e100 and abs(d) < 1e100][:8]
    excerpt = log_excerpt(log_file.read_text())
    status = {2: "optimal", 9: "time limit", 15: "stopped: target reached"}.get(result["status"], str(result["status"]))
    return "\n".join([
        f"probe {k} with params {json.dumps(params) if params else '{} (defaults)'}",
        score_line(objective, result["pdi"] if value is None else value, result),
        f"status {status}, runtime {result['runtime']:.1f}s, best objective {result['obj_val']}, best bound {result['obj_bound']}, final gap {result['gap']}",
        f"first incumbent at {first_inc if first_inc is None else round(first_inc, 2)} s, nodes {result['node_count']:.0f}, simplex iterations {result['iter_count']:.0f}",
        "trajectory: " + "; ".join(points),
        "log excerpt:", *excerpt,
        f"probes left: {probes_left}",
    ])


def log_excerpt(text: str, node_lines: int = 4) -> list[str]:
    """Presolve and root summary, the last node-log lines, termination and cut summary of a Gurobi log."""
    lines = text.splitlines()
    head = [l for l in lines if l.startswith(("Presolve removed", "Presolved:", "Root relaxation"))]
    nodes = [l for l in lines if l[:1] in (" ", "H", "*") and "%" in l]
    tail = [l for l in lines if l.startswith(("Explored", "Best objective"))]
    cuts = []
    if "Cutting planes:" in lines:
        i = lines.index("Cutting planes:")
        cuts = [lines[i]]
        for l in lines[i + 1:]:
            if not l.startswith("  "):
                break
            cuts.append(l)
    return head + nodes[-node_lines:] + tail + cuts


MAX_TOOL_CHARS = 30000  # ~8k tokens; keeps any single tool result well inside the context window


PROBE_PARAMS_TEXT = ("Pass `params` to set the configuration and solve it in one call (it replaces the pending "
                     "configuration); without `params`, the pending configuration is solved.")


def _cap_output(text: str) -> str:
    if len(text) <= MAX_TOOL_CHARS:
        return text
    return text[:MAX_TOOL_CHARS] + f"\n... [output truncated: {len(text) - MAX_TOOL_CHARS} more characters]"


def describe_params() -> str:
    return describe_pool(GRIMIP_POOL)
