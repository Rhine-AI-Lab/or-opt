"""Serve one or-opt episode to a terminal agent (Codex, Claude Code, ...) through the `orc` command.

The agent no longer talks to agent.py. It runs shell commands (`orc summary`,
`orc set MIPFocus=1`, `orc probe`, `orc submit -m ...`) and each command becomes
one tool call of the same gurobi_steer.env.Episode that run_agent.py uses, so the
rules (parameter pool, probe budget, probe seeds, logging) are unchanged.

    python scripts/codex/orc_backend.py --instance data/.../bc1.mps.gz --features runs/debug_features30 \
        --mode iterative --max-probes 5 --time-limit 10 --cores 0 1 --out runs/orc_bc1 --eval-seeds 1 2 3 4

Before serving, the backend runs the harness probes itself, as run_agent.py does: probe 0 with
Gurobi's defaults, or with --screen DIR the screen's 9 probes (solves copied from DIR, a
run_search.py --method screen output). Their results go into TASK.md. It then writes
OUT/episodes/<instance>/work/ (the agent's folder: TASK.md and an `orc` executable) and
waits for commands on http://127.0.0.1:PORT. A finished episode is not run again; an
unfinished one is set aside and started from zero. Start the agent in OUT/work and
tell it to follow TASK.md. When the agent submits, or the command budget runs
out, the backend writes OUT/episodes/<instance>/episode.json in run_agent.py's
format, evaluates the configuration on --eval-seeds if given (OUT/eval/,
OUT/summary.json), and exits. Ctrl+C ends the episode early: the best probe,
else the pending configuration, is submitted for it.
"""
from __future__ import annotations

import argparse
import json
import signal
import statistics
import sys
import threading
import time
import traceback
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from gurobi_steer.agent import _git_commit, default_probe_note, render_prompts, screen_probe_note  # noqa: E402
from gurobi_steer.env import Budget, Episode, Instance  # noqa: E402
from gurobi_steer.events import EventLog  # noqa: E402
from gurobi_steer.metrics import OBJECTIVES, all_scores  # noqa: E402
from gurobi_steer.probing import AGGREGATES, check_seeds  # noqa: E402
from gurobi_steer.runner import SolverPool  # noqa: E402

HERE = Path(__file__).resolve().parent

# Tool names in the prompts -> the orc command the agent types instead.
COMMANDS = [
    ("read_description", "./orc description"),
    ("model_summary", "./orc summary"),
    ("list_groups", "./orc groups"),
    ("show_rows", "./orc rows 'PATTERN' -n 5"),
    ("show_columns", "./orc cols 'PATTERN' -n 5"),
    ("set_params", "./orc set MIPFocus=1 Cuts=2"),
    ("show_config", "./orc config"),
    ("probe", "./orc probe"),
    ("history", "./orc history"),
    ("submit", "./orc submit -m \"rationale\" [--probe-id K]"),
]


def load_features(features_dir: Path, name: str) -> dict:
    result = json.loads((features_dir / "results" / f"{name}__s0.json").read_text())
    return {"static": result["static_features"], "dynamic_30s": result["dynamic_features"]}


def task_text(ep: Episode, system: str, user: str) -> str:
    """The prompts of run_agent.py, plus how to call the tools from a terminal."""
    names = {t["function"]["name"] for t in ep.tool_schemas()}
    table = "\n".join(f"- `{tool}`: `{cmd}`" for tool, cmd in COMMANDS if tool in names)
    probe_note = ""
    if ep.iterative:
        n = len(ep.budget.probe_seeds)
        probe_note = (f" A probe solves for up to {ep.budget.probe_time:g} s on each of {n} seed{'s' if n > 1 else ''}, "
                      f"so `./orc probe` can take that long: wait for it to finish, do not interrupt it.")
    return f"""{system}

## How to act in this terminal

Wherever these instructions say "tool", run the matching command in this folder instead:

{table}

`./orc set` replaces the whole pending configuration, and `./orc set` with no arguments means all Gurobi defaults. Each command counts as one tool-calling turn. `./orc --help` lists the commands. Everything you need comes from `./orc`: do not read, search or change any other file or folder, and do not install anything.{probe_note} You are done when `./orc submit` prints `submitted`.

---

{user}
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--instance", required=True, help="the .mps(.gz) file")
    parser.add_argument("--features", required=True, help="run_config output dir of the 30 s default runs")
    parser.add_argument("--mode", choices=["single", "iterative"], default="iterative")
    parser.add_argument("--objective", choices=OBJECTIVES, default="pdi")
    parser.add_argument("--reference", default=None, help="JSON of per-instance reference values (build_reference.py)")
    parser.add_argument("--time-limit", type=float, default=300.0, help="probe and evaluation time limit (s)")
    parser.add_argument("--max-probes", type=int, default=50)
    parser.add_argument("--screen", default=None,
                        help="run_search.py --method screen output: its 9 probes are the episode's first probes")
    parser.add_argument("--max-calls", type=int, default=None, help="orc commands allowed (default 15 single, 120 iterative)")
    parser.add_argument("--probe-seeds", type=int, nargs="+", default=[0])
    parser.add_argument("--aggregate", choices=AGGREGATES, default="mean")
    parser.add_argument("--eval-seeds", type=int, nargs="*", default=[], help="evaluate the submitted configuration on these seeds")
    parser.add_argument("--gurobi", default="11.0.1")
    parser.add_argument("--cores", type=int, nargs="+", required=True, help="cores the solves may use, e.g. --cores 0 1")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if errors := check_seeds(args.probe_seeds, [], args.eval_seeds):
        parser.error("; ".join(errors))
    model = Path(args.instance).resolve()
    name = model.name.split(".")[0]
    out = Path(args.out).resolve()
    ep_dir = out / "episodes" / name
    if (ep_dir / "episode.json").exists():
        print(f"{ep_dir / 'episode.json'} exists: this episode is finished", file=sys.stderr)
        return
    if (ep_dir / "events.jsonl").exists():  # unfinished episode: set it aside and start again, as run_agent.py does
        stamp = int((ep_dir / "events.jsonl").stat().st_mtime)
        for part in ("events.jsonl", "probes", "work"):
            if (ep_dir / part).exists():
                (ep_dir / part).rename(ep_dir / f"{part}.aborted.{stamp}")
    reference = json.loads(Path(args.reference).read_text()) if args.reference else None
    if args.objective in ("ttb", "quality") and reference is None:
        parser.error(f"--objective {args.objective} needs --reference")
    ep_dir.mkdir(parents=True, exist_ok=True)
    (ep_dir / "config.json").write_text(json.dumps({**vars(args), "harness": "orc"}, indent=1))

    budget = Budget(max_turns=args.max_calls or (15 if args.mode == "single" else 120),
                    max_probes=0 if args.mode == "single" else args.max_probes, probe_time=args.time_limit,
                    probe_seeds=tuple(args.probe_seeds), aggregate=args.aggregate)
    pool = SolverPool(args.gurobi, cores=args.cores)
    instance = Instance(name=name, model_path=model, features=load_features(Path(args.features).resolve(), name))
    ep = Episode(instance=instance, budget=budget, pool=pool, out_dir=ep_dir, log=EventLog(ep_dir / "events.jsonl"),
                 objective=args.objective, reference=reference.get(name) if reference else None)

    system, user, hashes = render_prompts(ep)
    note = ""
    if ep.iterative:  # the harness probes, before the agent starts
        screen_dir = Path(args.screen).resolve() / "probes" / name if args.screen else None
        note = screen_probe_note(ep, screen_dir) if screen_dir else default_probe_note(ep)
        ep.log.write("screen_probes" if screen_dir else "default_probe", note=note)
    work = ep_dir / "work"
    work.mkdir(parents=True, exist_ok=True)
    task = task_text(ep, system, user + note)
    (work / "TASK.md").write_text(task)
    url = f"http://{args.host}:{args.port}"
    client = (HERE / "orc_client.py").read_text().replace("__ORC_BACKEND__", url)
    (work / "orc").write_text(client)
    (work / "orc").chmod(0o755)
    ep.log.write("episode_start", instance=name, model_path=str(model), budget=asdict(budget), harness="orc",
                 prompt_hashes=hashes, git_commit=_git_commit(), objective=args.objective, reference=ep.reference,
                 task=task, tools=ep.tool_schemas())

    state = {"calls": 0, "tool_s": 0.0, "t0": time.time()}
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *a):  # quiet: everything is in events.jsonl
            pass

        def reply(self, code: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/health":
                return self.reply(200, {"ok": True})
            if self.path == "/status":
                return self.reply(200, {"instance": name, "probes_used": len(ep.probes), "max_probes": budget.max_probes,
                                        "commands_used": state["calls"], "max_commands": budget.max_turns,
                                        "pending": ep.pending, "submitted": ep.submitted is not None})
            self.reply(404, {"result": "ERROR: unknown path"})

        def do_POST(self):
            if self.path != "/call":
                return self.reply(404, {"result": "ERROR: unknown path"})
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                tool, tool_args = body["name"], body.get("args") or {}
                if not isinstance(tool_args, dict):
                    raise ValueError
            except (ValueError, KeyError):
                return self.reply(400, {"result": "ERROR: expected {\"name\": ..., \"args\": {...}}"})
            with lock:  # one command at a time, as in the agent loop
                if ep.submitted is not None:
                    return self.reply(409, {"result": "ERROR: the episode is over; the configuration was already submitted."})
                state["calls"] += 1
                start = time.time()
                try:
                    result = ep.call(tool, tool_args)
                except Exception as exc:  # noqa: BLE001 - reported to the agent and logged
                    result = f"ERROR: the backend failed on {tool}: {exc}"
                    ep.log.write("error", tool=tool, traceback=traceback.format_exc())
                elapsed = time.time() - start
                state["tool_s"] += elapsed
                ep.log.write("tool_call", turn=state["calls"], name=tool, arguments=tool_args, result=result,
                             elapsed_s=round(elapsed, 3))
                if ep.submitted is None and state["calls"] >= budget.max_turns:
                    ep.auto_submit(reason=f"command budget ({budget.max_turns}) exhausted")
                    result += (f"\n\nThe command budget ({budget.max_turns}) is used up. The episode is over: "
                               "the best probed configuration (else the pending one) was submitted for you.")
                self.reply(200, {"result": result})
                if ep.submitted is not None:
                    threading.Thread(target=server.shutdown, daemon=True).start()

    server = HTTPServer((args.host, args.port), Handler)
    print(f"episode {name}: backend on {url}\n"
          f"agent folder: {work}\n"
          f"start the agent there and tell it: Follow the instructions in TASK.md.\n"
          f"Ctrl+C ends the episode early.", file=sys.stderr, flush=True)
    def stop(signum, frame):  # Ctrl+C, or `kill PID`: end the episode cleanly
        raise KeyboardInterrupt

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
    server.server_close()
    if ep.submitted is None:
        ep.auto_submit(reason="backend stopped before submit")

    summary = {"instance": name, "mode": "iterative" if ep.iterative else "single_shot", "objective": args.objective,
               "harness": "orc", "submitted": ep.submitted, "turns": state["calls"], "probes": ep.probes,
               "totals": {"llm_s": 0.0, "tool_s": state["tool_s"], "wall_s": time.time() - state["t0"],
                          "prompt_tokens": None, "completion_tokens": None},
               "prompt_hashes": hashes}
    ep.log.write("episode_end", **summary)
    (ep_dir / "episode.json").write_text(json.dumps(summary, indent=1))
    print(f"submitted {json.dumps(ep.submitted['params'])} -> {ep_dir / 'episode.json'}", file=sys.stderr)

    if args.eval_seeds:
        evaluate(pool, model, name, ep.submitted["params"], args, reference, out)


def evaluate(pool: SolverPool, model: Path, name: str, params: dict, args, reference: dict | None, out: Path) -> None:
    """The evaluation of run_agent.py for one instance: every eval seed, same time limit, 1 thread."""
    specs = []
    for seed in args.eval_seeds:
        stem = out / "eval" / f"{name}__s{seed}"
        specs.append(dict(model=str(model), time_limit=args.time_limit, threads=1, seed=seed, params=params,
                          result_file=f"{stem}.json", log_file=f"{stem}.log"))
    results = pool.run_all(specs, label=f"{out.name}-eval")
    ref = reference.get(name) if reference else None
    per_seed = {str(s["seed"]): (None if isinstance(r, Exception) else all_scores(r, ref)) for s, r in zip(specs, results)}
    metrics = ["pdi", "pdi_recorded", "final_gap", "runtime"] + (["ttb", "quality"] if reference else [])
    means = {}
    for m in metrics:
        vals = [v[m] for v in per_seed.values() if v is not None and v.get(m) is not None]
        means[m] = statistics.fmean(vals) if vals else None
    report = {"instance": name, "params": params, "eval_seeds": args.eval_seeds, "per_seed": per_seed, "mean": means}
    (out / "summary.json").write_text(json.dumps(report, indent=1))
    print(f"evaluation on seeds {args.eval_seeds}: " + ", ".join(f"{m} {v:.4g}" for m, v in means.items() if v is not None)
          + f"\n-> {out / 'summary.json'}", file=sys.stderr)


if __name__ == "__main__":
    main()
