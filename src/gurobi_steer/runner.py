"""Run worker solves in parallel Docker containers with identical, pinned resources.

Each container gets exactly one physical core (never its SMT sibling), the same
memory limit and the same image. Slots are spread over the machine's 8-core L3
groups. The repository is mounted read-only at its own path and the run
directory read-write, so specs can use host paths unchanged.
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
LICENSE = Path.home() / "gurobi.lic"


def default_cores(per_group: int = 2, group_size: int = 8, n_groups: int = 24, reserved_groups: tuple = (23,)) -> list[int]:
    """Physical cores spread evenly over L3 groups, skipping groups reserved for the host/LLM server."""
    step = group_size // per_group
    return [g * group_size + k * step for g in range(n_groups) if g not in reserved_groups for k in range(per_group)]


@dataclass
class SolverPool:
    image: str
    cores: list[int] = field(default_factory=default_cores)
    memory: str = "16g"

    def __post_init__(self):
        self._free: queue.Queue[int] = queue.Queue()
        for core in self.cores:
            self._free.put(core)

    def run(self, spec: dict) -> dict:
        """Run one spec; returns the worker result (cached if the result file already exists)."""
        result_file = Path(spec["result_file"])
        if result_file.exists():
            return json.loads(result_file.read_text())
        result_file.parent.mkdir(parents=True, exist_ok=True)
        spec_file = result_file.with_suffix(".spec.json")
        spec_file.write_text(json.dumps(spec, indent=1))
        core = self._free.get()
        try:
            cmd = [
                "docker", "run", "--rm",
                f"--cpuset-cpus={core}", "--cpus=1", f"--memory={self.memory}",
                "--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/tmp",
                "-e", f"PYTHONPATH={REPO / 'src'}",
                "-v", f"{LICENSE}:/licenses/gurobi.lic:ro",
                "-v", f"{REPO}:{REPO}:ro",
                "-v", f"{result_file.parent}:{result_file.parent}",
                self.image, "python", "-m", "gurobi_steer.worker", str(spec_file),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0 or not result_file.exists():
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
