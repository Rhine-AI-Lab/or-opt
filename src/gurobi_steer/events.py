"""Append-only per-episode event log (events.jsonl)."""
from __future__ import annotations

import json
import time
from pathlib import Path


class EventLog:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.seq = 0
        self.t0 = time.time()

    def write(self, kind: str, **payload) -> None:
        self.seq += 1
        event = {"seq": self.seq, "t": round(time.time() - self.t0, 3), "wall": time.time(), "type": kind, **payload}
        with open(self.path, "a") as handle:
            handle.write(json.dumps(event, default=str) + "\n")
