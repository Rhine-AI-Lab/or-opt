"""Multi-seed probes, the held-out seed check and the result cache, with a fake solver pool."""
import json
import math
from pathlib import Path
from unittest import mock

import pytest

from gurobi_steer.env import Budget, Episode, Instance
from gurobi_steer.probing import aggregate, check_seeds, holdout_check, probe_specs, seed_files
from gurobi_steer.runner import check_cached


class FakePool:
    """Runtime = table[(config, seed)]; 'crash' raises. Writes result and log files like the real worker."""

    def __init__(self, table):
        self.table, self.calls = table, []

    def run(self, spec):
        key = (json.dumps(spec["params"], sort_keys=True), spec["seed"])
        self.calls.append(key)
        runtime = self.table[key]
        if runtime == "crash":
            raise RuntimeError("worker failed")
        result = {"spec": spec, "status": 2 if runtime < spec["time_limit"] else 9, "runtime": runtime, "pdi": runtime / 10,
                  "pdi_horizon": spec["time_limit"], "obj_val": 1.0, "obj_bound": 1.0, "gap": 0.0, "node_count": 1,
                  "iter_count": 1, "trajectory": [[0.5, 1.0, 1.0]]}
        Path(spec["result_file"]).parent.mkdir(parents=True, exist_ok=True)
        Path(spec["result_file"]).write_text(json.dumps(result))
        Path(spec["log_file"]).write_text("Explored 1 nodes\n")
        return result


class Log:
    def __init__(self):
        self.events = []

    def write(self, kind, **fields):
        self.events.append((kind, fields))


D, C = "{}", json.dumps({"MIPFocus": 1})


def episode(tmp_path, pool, **budget):
    with mock.patch.object(Episode, "__post_init__", lambda self: None):
        return Episode(instance=Instance("x", tmp_path / "x.mps", {}), budget=Budget(max_probes=5, probe_time=100.0, **budget),
                       pool=pool, out_dir=tmp_path, log=Log(), objective="runtime")


def test_aggregate():
    assert aggregate([1.0, 2.0, 6.0]) == 3.0
    assert math.isclose(aggregate([0.0, 30.0], "gmean"), math.sqrt(10 * 40) - 10)
    with pytest.raises(ValueError):
        aggregate([], "mean")


def test_single_seed_keeps_original_layout(tmp_path):
    assert seed_files(tmp_path / "probe_03", [0]) == [tmp_path / "probe_03.json"]
    assert seed_files(tmp_path / "probe_03", [5, 6]) == [tmp_path / "probe_03__s5.json", tmp_path / "probe_03__s6.json"]
    spec = probe_specs("m.mps", {}, tmp_path / "probe_00", [0], 300.0)[0]
    assert list(spec) == ["model", "time_limit", "threads", "seed", "params", "result_file", "log_file"]
    assert spec["log_file"].endswith("probe_00.log")


def test_multi_seed_probe_reports_mean(tmp_path):
    pool = FakePool({(C, 5): 10.0, (C, 6): 20.0, (C, 7): 60.0})
    ep = episode(tmp_path, pool, probe_seeds=(5, 6, 7))
    ep.pending = {"MIPFocus": 1}
    text = ep.tool_probe()
    assert sorted(pool.calls) == [(C, 5), (C, 6), (C, 7)]
    assert ep.probes[0]["score"] == 30.0 and ep.probes[0]["seed_scores"] == {"5": 10.0, "6": 20.0, "7": 60.0}
    assert "MEAN OVER 3 SEEDS: solve time 30.0 s" in text and "seed 3: 60.0 s" in text
    assert "seed 5" not in text and "seed 7" not in text  # the agent sees seeds 1..n, not the real seed numbers
    assert (tmp_path / "probes" / "probe_00__s7.json").exists()


def test_probe_counts_only_if_every_seed_solves(tmp_path):
    pool = FakePool({(C, 5): 10.0, (C, 6): "crash"})
    ep = episode(tmp_path, pool, probe_seeds=(5, 6))
    ep.pending = {"MIPFocus": 1}
    assert ep.tool_probe().startswith("ERROR")
    assert ep.probes == [] and ep.log.events[-1][0] == "probe_failed"


def test_single_seed_probe_is_unchanged(tmp_path):
    pool = FakePool({(D, 0): 42.0})
    ep = episode(tmp_path, pool)
    text = ep.tool_probe()
    assert ep.probes == [{"probe_id": 0, "params": {}, "score": 42.0, "pdi": 4.2}]
    assert "SOLVE TIME = 42.00 s" in text and "MEAN" not in text
    assert ep.log.events[-1][1]["result_file"].endswith("probes/probe_00.json")


@pytest.mark.parametrize("chosen, default, kept", [
    ((10.0, 20.0), (30.0, 30.0), True),   # better on average
    ((30.0, 30.0), (30.0, 30.0), False),  # a tie goes to the defaults
    ((10.0, 90.0), (40.0, 40.0), False),  # worse on average
    ((10.0, "crash"), (40.0, 40.0), False),
    ((50.0, 50.0), ("crash", 40.0), True),
])
def test_holdout_check(tmp_path, chosen, default, kept):
    table = {(C, 8): chosen[0], (C, 9): chosen[1], (D, 8): default[0], (D, 9): default[1]}
    record = holdout_check(FakePool(table), "m.mps", {"MIPFocus": 1}, [8, 9], "runtime", None, 100.0, tmp_path / "h")
    assert record["kept"] is kept
    assert record["params"] == ({"MIPFocus": 1} if kept else {})
    assert json.loads((tmp_path / "h" / "holdout.json").read_text())["kept"] is kept


def test_holdout_skips_defaults(tmp_path):
    pool = FakePool({})
    assert holdout_check(pool, "m.mps", {}, [8], "runtime", None, 100.0, tmp_path)["params"] == {}
    assert pool.calls == []


def test_holdout_results_are_cached_per_seed(tmp_path):
    table = {(C, 8): 10.0, (D, 8): 30.0}
    holdout_check(FakePool(table), "m.mps", {"MIPFocus": 1}, [8], "runtime", None, 100.0, tmp_path)
    assert sorted(p.name for p in tmp_path.glob("*.json")) == ["chosen__s8.json", "default__s8.json", "holdout.json"]


def test_cache_rejects_a_different_solve(tmp_path):
    spec = dict(model="/a/m.mps.gz", seed=0, params={}, time_limit=300.0)
    check_cached(spec, dict(spec, model="/elsewhere/m.mps.gz"), tmp_path)  # same instance, other mount: fine
    for change in ({"seed": 5}, {"params": {"Cuts": 3}}, {"time_limit": 600.0}, {"model": "/a/other.mps.gz"}):
        with pytest.raises(RuntimeError, match="stale cached result"):
            check_cached(spec, dict(spec, **change), tmp_path)


def test_set_aside_stale(tmp_path):
    from gurobi_steer.probing import set_aside_stale
    spec = probe_specs("m.mps", {"Cuts": 3}, tmp_path / "probe_01", [5, 6], 100.0)[0]
    assert set_aside_stale(spec) is None  # nothing cached
    Path(spec["result_file"]).write_text(json.dumps({"spec": dict(spec, params={"Cuts": 3})}))
    assert set_aside_stale(spec) is None  # cached result of this very solve: kept
    Path(spec["result_file"]).write_text(json.dumps({"spec": dict(spec, params={"MIPFocus": 1})}))
    moved = set_aside_stale(spec)
    assert moved.name == "probe_01__s5.stale0.json" and not Path(spec["result_file"]).exists()


def test_check_seeds():
    assert check_seeds([0], [], [0, 1, 2, 3, 4]) == []  # the original protocol
    assert check_seeds([5, 6, 7], [8], [1, 2, 3, 4]) == []
    assert check_seeds([5, 6], [6], [1]) and check_seeds([5], [1], [1, 2]) and check_seeds([5, 5], [], [1])
