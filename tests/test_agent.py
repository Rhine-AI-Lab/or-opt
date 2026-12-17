"""The agent loop with a fake LLM: probe with params, the model structure up front, and a cut-off reply's notes."""
import json
from types import SimpleNamespace
from unittest import mock

from gurobi_steer import agent
from gurobi_steer.env import Budget, Episode, Instance
from test_probing import FakePool, Log


class FakeInspector:
    def summary(self):
        return {"n_vars": 3}

    def groups(self):
        return {"variable_groups": [{"template": "x#", "count": 3}]}


def episode(tmp_path, pool):
    with mock.patch.object(Episode, "__post_init__", lambda self: None):
        ep = Episode(instance=Instance("x", tmp_path / "x.mps", {}), budget=Budget(max_probes=5, probe_time=100.0),
                     pool=pool, out_dir=tmp_path, log=Log(), objective="runtime")
    ep.inspector = FakeInspector()
    return ep


def reply(reasoning=None, finish="stop", tool=None, args=None):
    calls = [SimpleNamespace(id=f"call_{tool}", function=SimpleNamespace(name=tool, arguments=json.dumps(args or {})))] if tool else []
    message = SimpleNamespace(content="", tool_calls=calls, model_extra={"reasoning_content": reasoning})
    return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason=finish)],
                           usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1))


def test_probe_with_params_sets_and_solves(tmp_path):
    ep = episode(tmp_path, FakePool({(json.dumps({"MIPFocus": 1}), 0): 5.0}))
    assert "MEAN" not in ep.tool_probe(params={"MIPFocus": 1})
    assert ep.pending == {"MIPFocus": 1} and ep.probes[0]["params"] == {"MIPFocus": 1}


def test_cut_off_notes_are_passed_back(tmp_path):
    ep = episode(tmp_path, FakePool({("{}", 0): 10.0, (json.dumps({"MIPFocus": 1}), 0): 5.0}))
    replies = [reply("first notes", "length"), reply("second notes", "length"),
               reply(tool="probe", args={"params": {"MIPFocus": 1}}), reply(tool="submit", args={"rationale": "r", "probe_id": 1})]
    sent = []

    def create(**kwargs):
        sent.append([dict(m) for m in kwargs["messages"]])
        return replies[len(sent) - 1]

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    with mock.patch.object(agent, "OpenAI", lambda **kwargs: client):
        summary = agent.run_episode(ep, agent.LLMConfig())
    assert '"n_vars": 3' in sent[0][1]["content"]  # model structure in the first message
    texts = [m["content"] for m in sent[2]]
    assert any("second notes" in t for t in texts)  # the latest notes come back
    assert not any("first notes" in t for t in texts)  # older notes are dropped
    assert summary["submitted"]["params"] == {"MIPFocus": 1} and len(summary["probes"]) == 2


def test_probe_report_compares_each_seed(tmp_path):
    D, C, C2 = "{}", json.dumps({"MIPFocus": 1}), json.dumps({"Cuts": 2})
    pool = FakePool({(D, 5): 50.0, (D, 6): 40.0, (D, 7): 30.0, (C, 5): 40.0, (C, 6): 40.0, (C, 7): 33.0,
                     (C2, 5): 20.0, (C2, 6): 44.0, (C2, 7): 30.0})
    with mock.patch.object(Episode, "__post_init__", lambda self: None):
        ep = Episode(instance=Instance("x", tmp_path / "x.mps", {}), budget=Budget(max_probes=5, probe_time=100.0, probe_seeds=(5, 6, 7)),
                     pool=pool, out_dir=tmp_path, log=Log(), objective="runtime")
    assert "compared with" not in ep.tool_probe(params={})  # nothing to compare the first probe with
    text = ep.tool_probe(params={"MIPFocus": 1})
    assert ("compared with probe 0 (the defaults): seed 1: 20.0% faster (40.0 s vs 50.0 s), "
            "seed 2: the same (40.0 s vs 40.0 s), seed 3: 10.0% slower (33.0 s vs 30.0 s)") in text
    text = ep.tool_probe(params={"Cuts": 2})  # the best earlier probe is now probe 1, not the defaults
    assert "compared with probe 0 (the defaults)" in text
    assert "compared with probe 1 (the best earlier probe): seed 1: 50.0% faster (20.0 s vs 40.0 s)" in text


def test_parameter_list_states_defaults():
    from gurobi_steer.params import describe_pool
    lines = {line.split(":")[0]: line for line in describe_pool().splitlines()}
    assert lines["- MIPFocus"].endswith("Gurobi default: 0.")
    assert "Gurobi default: -1 (automatic choice" in lines["- NodeMethod"]


def test_name_patterns_match_brackets():
    import fnmatch
    from gurobi_steer.model_tools import literal_brackets
    assert fnmatch.fnmatchcase("x[r,Client]", literal_brackets("x[r,Client]"))
    assert fnmatch.fnmatchcase("x[r,Client]", literal_brackets("x[r,*]"))
    assert not fnmatch.fnmatchcase("xr", literal_brackets("x[r]"))


def test_probe_batch_records_each_configuration(tmp_path):
    D, C1, C2 = "{}", json.dumps({"MIPFocus": 1}), json.dumps({"Cuts": 2})
    pool = FakePool({(D, 0): 10.0, (C1, 0): 5.0, (C2, 0): 7.0})
    with mock.patch.object(Episode, "__post_init__", lambda self: None):
        ep = Episode(instance=Instance("x", tmp_path / "x.mps", {}), budget=Budget(max_probes=3, probe_time=100.0, parallel=3),
                     pool=pool, out_dir=tmp_path, log=Log(), objective="runtime")
    assert "probe_batch" in {t["function"]["name"] for t in ep.tool_schemas()}
    assert ep.tool_probe_batch([{}, {}, {}, {}]).startswith("ERROR: at most 3")
    text = ep.tool_probe_batch([{}, {"MIPFocus": 1}, {"MIPFocus": 1}])  # a repeat is refused like in probe
    assert [p["params"] for p in ep.probes] == [{}, {"MIPFocus": 1}]
    assert "configuration 3 of 3" in text and "already probed" in text
    assert "budget exhausted" in ep.tool_probe_batch([{"Cuts": 2}, {"Cuts": 3}]).split("configuration 2 of 2")[1]
    assert (tmp_path / "probes" / "probe_02.json").exists() and len(ep.probes) == 3


def test_narrow_space_check():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/methods"))
    from run_narrow import check_space
    space, why = check_space({"MIPFocus": [1, 2], "Method": [2], "Heuristics": [0.2, 0.5, 0.8]})
    assert space == {"MIPFocus": [0, 1, 2], "Method": [-1, 2], "Heuristics": [0.05, 0.2, 0.5, 0.8]} and why == ""
    assert check_space({"MIPFocus": [1], "Method": [2]})[0] is None  # 2 x 2 = 4 combinations: too few
    assert "not in the allowed pool" in check_space({"Threads": [1], "Method": [2]})[1]
    assert check_space({"MIPFocus": [7], "Method": [2]})[0] is None  # value outside the allowed range


def test_smac_space_is_restricted():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/methods"))
    from run_smac import config_space
    cs = config_space(0, {"MIPFocus": [0, 1, 2], "Method": [-1, 2]})
    assert sorted(cs.keys()) == ["MIPFocus", "Method"]
    assert dict(cs.get_default_configuration()) == {"MIPFocus": 0, "Method": -1}
    assert len(list(config_space(0).keys())) == 15
