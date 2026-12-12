"""Run worker solves in parallel with identical, pinned resources.

Each solve is a host process in its own systemd user scope with exactly one
physical core (never its SMT sibling) and the same memory cap, using the
interpreter of a given Gurobi version. Slots are spread over the machine's
8-core L3 groups.

Why not Docker: the academic WLS license allows 2 concurrent sessions and
counts every container as a separate machine (even with host network/UTS),
while all processes on the host share one session. Verified 2026-10-15.

Inside a Slurm job (one node per job) each solve is a job step instead, pinned to
one of the job's cores with the same memory cap; everything else is unchanged.
Three concurrent steps on one node worked with that license (2026-11-30).
"""
from __future__ import annotations

import json
import math
import os
import queue
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def in_slurm_job() -> bool:
    return "SLURM_JOB_ID" in os.environ


def default_cores(per_group: int = 2, group_size: int = 8, n_groups: int = 24, reserved_groups: tuple = (23,)) -> list[int]:
    """Physical cores spread evenly over L3 groups, skipping groups reserved for the host/LLM server.

    In a Slurm job: the job's own cores at the same spacing (every 4th by default).
    """
    step = group_size // per_group
    if in_slurm_job():
        return sorted(os.sched_getaffinity(0))[::step]
    return [g * group_size + k * step for g in range(n_groups) if g not in reserved_groups for k in range(per_group)]


PYTHON_FOR_GUROBI = {
    "11.0.1": REPO / ".venv-grb11" / "bin" / "python",
    "13.0.2": REPO / ".venv" / "bin" / "python",
}
WALL_FACTOR, WALL_GRACE_S = 2.0, 600.0  # kill a worker after 2 x time limit + 10 min (model reading included)
SLURM_KILL_GRACE_S = 300.0  # Slurm rounds step limits up to minutes and enforces them late


def job_memory_mb() -> int | None:
    """Memory of the Slurm job on this node, in MB, or None if Slurm did not say."""
    if "SLURM_MEM_PER_NODE" in os.environ:
        return int(os.environ["SLURM_MEM_PER_NODE"])
    if "SLURM_MEM_PER_CPU" in os.environ and "SLURM_CPUS_ON_NODE" in os.environ:
        return int(os.environ["SLURM_MEM_PER_CPU"]) * int(os.environ["SLURM_CPUS_ON_NODE"])
    return None


def launch_prefix(core: int, memory: str, timeout: float) -> list[str]:
    """Command prefix that runs a worker on one core with a memory cap."""
    if in_slurm_job():
        # A step may not ask for more memory than the job has (e.g. a 4-CPU job with 4G per CPU).
        job_mb = job_memory_mb()
        if job_mb and memory.endswith("G") and int(memory[:-1]) * 1024 > job_mb:
            memory = f"{job_mb}M"
        # --overlap lets a step use any core of the job, so taskset can keep the solves spaced apart.
        # --time makes Slurm end the step itself: killing srun can leave the solve running.
        return ["srun", "--overlap", "--nodes=1", "--ntasks=1", "--cpu-bind=none", "--input=none",
                f"--mem={memory}", f"--time={math.ceil(timeout / 60)}", "taskset", "-c", str(core)]
    if os.environ.get("OROPT_NO_SYSTEMD"):
        return ["taskset", "-c", str(core)]  # machines without a user systemd session: no memory cap
    return ["systemd-run", "--user", "--scope", "--quiet",
            "-p", f"MemoryMax={memory}", "-p", "MemorySwapMax=0", "-p", f"AllowedCPUs={core}",
            "taskset", "-c", str(core)]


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
    memory: str = "8G"  # the largest solve in the batches used 2.3 GB; 36 x 8G fits in a 72-core job

    def __post_init__(self):
        if in_slurm_job() and os.environ.get("SLURM_JOB_NUM_NODES", "1") != "1":
            raise RuntimeError("the solver pool uses the cores of one node: submit the job with --nodes=1")
        job_mb = job_memory_mb() if in_slurm_job() else None
        if job_mb and self.memory.endswith("G") and int(self.memory[:-1]) * 1024 * len(self.cores) > job_mb:
            # Every solve is a Slurm step with its own memory request. If all of them together ask for more than the
            # job has, Slurm holds some steps back, and a held solve can wait until our wall-clock limit kills it.
            self.memory = f"{job_mb // len(self.cores)}M"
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
            # Wall-clock backstop: a solve that ignores TimeLimit (e.g. stuck in memory reclaim) is killed.
            timeout = WALL_FACTOR * spec["time_limit"] + WALL_GRACE_S
            cmd = [*launch_prefix(core, self.memory, timeout),
                   str(PYTHON_FOR_GUROBI[self.gurobi_version]), "-m", "gurobi_steer.worker", str(spec_file)]
            env = {**os.environ, "PYTHONPATH": str(REPO / "src")}
            if in_slurm_job():
                timeout += SLURM_KILL_GRACE_S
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
