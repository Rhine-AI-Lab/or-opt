"""The LLM narrows the search space once per instance; SMAC then searches inside it (run_smac.py --space OUT).

    python scripts/methods/run_narrow.py --instances @BATCH --features runs/.../features30 --objective pdi --time-limit 300 \
        --base-url http://127.0.0.1:18000/v1 --out runs/.../narrow/space

The LLM sees what the iterative agent sees before its first probe (objective, parameter list with defaults,
features, model structure) but runs no probe. It answers with `choose_space`: 2-5 parameters, each with the
values worth trying. Gurobi's default of each is always added, so probe 0 (the defaults) is inside the space.
A space with fewer than MIN_COMBOS combinations, or one that names unknown parameters or values, is refused
with the reason and the LLM tries again. OUT/<instance>.json holds the space ("params": null when no valid
space came back; run_smac.py then searches the full space). OUT/<instance>/events.jsonl logs the LLM calls.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from openai import BadRequestError, OpenAI

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from gurobi_steer.agent import LLMConfig, model_structure  # noqa: E402
from gurobi_steer.env import Budget, Episode, Instance, describe_params  # noqa: E402
from gurobi_steer.events import EventLog  # noqa: E402
from gurobi_steer.params import GRIMIP_POOL, GUROBI_DEFAULTS  # noqa: E402
from run_agent import load_features  # noqa: E402
from run_config import expand_instances  # noqa: E402

PROMPTS = Path(__file__).resolve().parents[2] / "prompts"
MIN_PARAMS, MAX_PARAMS, MAX_VALUES, MIN_COMBOS = 2, 5, 8, 20
MAX_TURNS = 4

TOOL = {"type": "function", "function": {
    "name": "choose_space",
    "description": "Give the parameters worth tuning for this instance and, for each, the values worth trying.",
    "parameters": {"type": "object", "additionalProperties": False, "required": ["params", "rationale"], "properties": {
        "params": {"type": "object", "description": "Parameter name -> list of values to try, from the allowed pool."},
        "rationale": {"type": "string"}}}}}


def check_space(params) -> tuple[dict | None, str]:
    """The space with Gurobi's defaults added, or None and the reason it was refused."""
    if not isinstance(params, dict) or not MIN_PARAMS <= len(params) <= MAX_PARAMS:
        return None, f"give between {MIN_PARAMS} and {MAX_PARAMS} parameters"
    space = {}
    for name, values in params.items():
        if name not in GRIMIP_POOL:
            return None, f"{name} is not in the allowed pool"
        if not isinstance(values, list) or not 1 <= len(values) <= MAX_VALUES:
            return None, f"{name}: give a list of 1 to {MAX_VALUES} values"
        try:
            clean = [GRIMIP_POOL[name].validate(v) for v in values]
        except ValueError as exc:
            return None, str(exc)
        space[name] = sorted(set(clean) | {GUROBI_DEFAULTS[name]})
    combos = math.prod(len(v) for v in space.values())
    if combos < MIN_COMBOS:
        return None, (f"the space has only {combos} combinations (Gurobi's defaults included); it needs at least "
                      f"{MIN_COMBOS}, so add parameters or values")
    return space, ""


def prompts(ep: Episode, objective: str, limit: float) -> tuple[str, str]:
    goal = (PROMPTS / f"objective_{objective}.md").read_text().strip()
    goal = goal.replace("{{TIME_LIMIT}}", f"{limit:g}").replace("{{PAR2}}", f"{2 * limit:g}")
    system = (
        "You are an expert in mixed-integer programming and the Gurobi optimizer. A search program will tune "
        "Gurobi's parameters for one specific MIP instance, with 15 test solves. Your job is to choose where it "
        "searches: the few parameters that matter most for this instance, and the values worth trying for each.\n\n"
        f"## Objective\n\n{goal}\n\n## Allowed parameters\n\n{describe_params()}\n\n## Your answer\n\n"
        f"Call `choose_space` once, with {MIN_PARAMS} to {MAX_PARAMS} parameters and, for each, up to {MAX_VALUES} "
        f"values. Gurobi's default of each parameter is added for you. The space must have at least {MIN_COMBOS} "
        "combinations. Parameters you leave out stay at Gurobi's defaults in every test. Base your choice on the "
        "structure of this instance. You cannot run the solver yourself.")
    features = json.dumps(ep.instance.features, indent=1)
    user = (f"Instance: {ep.instance.name}\n\nInstance features. Static features come from the model; dynamic features "
            f"come from a 30-second run with Gurobi defaults (1 thread):\n\n```json\n{features}\n```\n\n"
            f"{model_structure(ep)}Choose the search space for this instance.")
    return system, user


def narrow(model: Path, args, cfg: LLMConfig, out: Path) -> dict:
    name = model.name.split(".")[0]
    result_file = out / f"{name}.json"
    if result_file.exists():
        return json.loads(result_file.read_text())
    log = EventLog(out / name / "events.jsonl")
    ep = Episode(instance=Instance(name=name, model_path=model, features=load_features(Path(args.features).resolve(), name)),
                 budget=Budget(max_probes=0, probe_time=args.time_limit), pool=None, out_dir=out / name, log=log,
                 objective=args.objective)
    system, user = prompts(ep, args.objective, args.time_limit)
    log.write("narrow_start", instance=name, system=system, user=user, llm=vars(cfg))
    client = OpenAI(base_url=cfg.base_url, api_key=os.environ.get("LLM_API_KEY", "local"), timeout=cfg.timeout, max_retries=2)
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    answer = {"instance": name, "params": None, "rationale": None, "turns": 0}
    for turn in range(1, MAX_TURNS + 1):
        answer["turns"] = turn
        start = time.time()
        try:
            response = client.chat.completions.create(
                model=cfg.model, messages=messages, tools=[TOOL], temperature=cfg.temperature, top_p=cfg.top_p,
                max_tokens=cfg.max_tokens, seed=cfg.seed + turn,
                extra_body={"chat_template_kwargs": {"enable_thinking": cfg.thinking}})
        except BadRequestError as exc:
            log.write("llm_error", turn=turn, error=str(exc))
            break
        msg = response.choices[0].message
        extra = msg.model_extra or {}
        calls = msg.tool_calls or []
        log.write("llm_call", turn=turn, latency_s=round(time.time() - start, 3), content=msg.content,
                  reasoning=extra.get("reasoning_content") or extra.get("reasoning"),
                  tool_calls=[{"name": c.function.name, "arguments": c.function.arguments} for c in calls],
                  finish_reason=response.choices[0].finish_reason, prompt_tokens=response.usage.prompt_tokens,
                  completion_tokens=response.usage.completion_tokens)
        messages.append({"role": "assistant", "content": msg.content or "",
                         **({"tool_calls": [{"id": c.id, "type": "function", "function": {
                             "name": c.function.name, "arguments": c.function.arguments}} for c in calls]} if calls else {})})
        if not calls:
            messages.append({"role": "user", "content": "Please answer by calling `choose_space`."})
            continue
        for c in calls:
            try:
                args_ = json.loads(c.function.arguments or "{}")
                space, why = check_space(args_.get("params"))
            except json.JSONDecodeError as exc:
                space, why, args_ = None, f"arguments are not valid JSON: {exc}", {}
            if space is not None:
                answer.update(params=space, rationale=args_.get("rationale"))
                break
            messages.append({"role": "tool", "tool_call_id": c.id, "content": f"ERROR: {why}. Call `choose_space` again."})
        if answer["params"] is not None:
            break
    log.write("narrow_end", **answer)
    result_file.write_text(json.dumps(answer, indent=1))
    return answer


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--instances", required=True)
    parser.add_argument("--features", required=True)
    parser.add_argument("--objective", default="pdi")
    parser.add_argument("--time-limit", type=float, default=300.0)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    parser.add_argument("--model", default=LLMConfig.model)
    parser.add_argument("--max-tokens", type=int, default=16384)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    cfg = LLMConfig(max_tokens=args.max_tokens, base_url=args.base_url, model=args.model)

    def one(model):
        try:
            return narrow(model, args, cfg, out)
        except Exception:  # noqa: BLE001 - one instance failing must not stop the others
            print(f"{model.name}: failed\n{traceback.format_exc()}", file=sys.stderr, flush=True)
            return None

    with ThreadPoolExecutor(max_workers=args.concurrency) as ex:
        answers = list(ex.map(one, expand_instances(args.instances)))
    ok = sum(1 for a in answers if a and a["params"])
    print(f"spaces: {ok} chosen, {len(answers) - ok} without a valid space (full space)", file=sys.stderr)


if __name__ == "__main__":
    main()
