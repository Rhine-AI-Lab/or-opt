"""Run worker solves in parallel with identical, pinned resources.

Each solve is a host process in its own systemd user scope with exactly one
physical core (never its SMT sibling) and the same memory cap, using the
interpreter of a given Gurobi version. Slots are spread over the machine's
8-core L3 groups.

Why not Docker: the academic WLS license allows 2 concurrent sessions and
counts every container as a separate machine (even with host network/UTS),
while all processes on the host share one session. Verified 2026-10-15.
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def default_cores(per_group: int = 2, group_size: int = 8, n_groups: int = 24, reserved_groups: tuple = (23,)) -> list[int]:
    """Physical cores spread evenly over L3 groups, skipping groups reserved for the host/LLM server."""
    step = group_size // per_group
    return [g * group_size + k * step for g in range(n_groups) if g not in reserved_groups for k in range(per_group)]


PYTHON_FOR_GUROBI = {
    "11.0.1": REPO / ".venv-grb11" / "bin" / "python",
    "13.0.2": REPO / ".venv" / "bin" / "python",
}
WALL_FACTOR, WALL_GRACE_S = 2.0, 600.0  # kill a worker after 2 x time limit + 10 min (model reading included)


CACHE_KEYS = ("seed", "params", "time_limit")


def check_cached(cached: dict, wanted: dict, result_file: Path) -> None:
    """A cached result is reused only for the same (configuration, seed, limit, model): file names alone are not a key."""
    diff = [k for k in CACHE_KEYS if cached.get(k) != wanted.get(k)]
    if Path(cached.get("model", "")).name != Path(wanted["model"]).name:
        diff.append("model")
    if diff:
        raise RuntimeError(f"stale cached result {result_file}: {', '.join(diff)} differ from the requested solve")


@dataclass
class SolverPool:
    gurobi_version: str
    cores: list[int] = field(default_factory=default_cores)
    memory: str = "16G"

    def __post_init__(self):
        self._free: queue.Queue[int] = queue.Queue()
        for core in self.cores:
            self._free.put(core)

    def run(self, spec: dict) -> dict:
        """Run one spec; returns the worker result (cached if the result file already exists)."""
        result_file = Path(spec["result_file"])
        if result_file.exists():
            cached = json.loads(result_file.read_text())
            check_cached(cached.get("spec", {}), spec, result_file)
            return cached
        result_file.parent.mkdir(parents=True, exist_ok=True)
        spec_file = result_file.with_suffix(".spec.json")
        spec_file.write_text(json.dumps(spec, indent=1))
        core = self._free.get()
        try:
            if os.environ.get("SLURM_JOB_ID") or os.environ.get("OROPT_NO_SYSTEMD"):
                # Inside a Slurm job there is no user systemd session ("Failed to connect to bus").
                # Slurm's cgroup already caps the job's CPUs and memory; taskset still pins one core per solve.
                prefix = ["taskset", "-c", str(core)]
            else:
                prefix = [
                    "systemd-run", "--user", "--scope", "--quiet",
                    "-p", f"MemoryMax={self.memory}", "-p", "MemorySwapMax=0", "-p", f"AllowedCPUs={core}",
                    "taskset", "-c", str(core),
                ]
            cmd = [*prefix, str(PYTHON_FOR_GUROBI[self.gurobi_version]), "-m", "gurobi_steer.worker", str(spec_file)]
            env = {**os.environ, "PYTHONPATH": str(REPO / "src")}
            # Wall-clock backstop: a solve that ignores TimeLimit (e.g. stuck in memory reclaim) is killed.
            timeout = WALL_FACTOR * spec["time_limit"] + WALL_GRACE_S
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout)
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError(f"worker killed after {timeout:.0f}s wall clock (core {core})") from exc
            if proc.returncode != 0 or not result_file.exists():
                # Full error to the log: summary.csv only keeps the first ~200 characters.
                print(f"--- worker failed on core {core}, full error: ---\n{proc.stderr[-3000:]}", file=sys.stderr, flush=True)
                raise RuntimeError(f"worker failed (core {core}): {proc.stderr[-2000:]}")
        finally:
            self._free.put(core)
        return json.loads(result_file.read_text())

    def run_all(self, specs: list[dict], label: str = "") -> list[dict | Exception]:
        results: list[dict | Exception] = [None] * len(specs)  # type: ignore[list-item]
        start, done = time.time(), 0
        with ThreadPoolExecutor(max_workers=len(self.cores)) as pool:
            futures = {pool.submit(self.run, spec): i for i, spec in enumerate(specs)}
            for future in as_completed(futures):
                i = futures[future]
                try:
                    results[i] = future.result()
                except Exception as exc:  # recorded, not fatal for the batch
                    results[i] = exc
                done += 1
                if done % 10 == 0 or done == len(specs):
                    print(f"[{label}] {done}/{len(specs)} done, {time.time() - start:.0f}s", file=sys.stderr, flush=True)
        return results
