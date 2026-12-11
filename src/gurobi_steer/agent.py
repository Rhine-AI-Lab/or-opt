"""Tool-calling agent loop against an OpenAI-compatible endpoint (local vLLM).

A hosted endpoint needs its key in the environment variable LLM_API_KEY (see .env.example).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from openai import BadRequestError, OpenAI

from .env import AGGREGATE_LABELS, Episode, describe_params
from .params import SCREEN
from .probing import seed_files

PROMPTS = Path(__file__).resolve().parents[2] / "prompts"


@dataclass
class LLMConfig:
    base_url: str = "http://127.0.0.1:8000/v1"
    model: str = "qwen38-27b"
    temperature: float = 0.6
    top_p: float = 0.95
    max_tokens: int = 8192
    thinking: bool = True
    seed: int = 0
    timeout: float = 3600.0  # a shared vLLM server can queue a request for over 15 minutes


def _prompt(name: str) -> tuple[str, str]:
    text = (PROMPTS / name).read_text()
    return text, hashlib.sha256(text.encode()).hexdigest()[:12]


def probe_seed_texts(ep: Episode) -> tuple[str, str]:
    """The two seed-dependent phrases of the iterative mode; single-seed wording is the original prompt's."""
    if not ep.budget.multi_seed:
        return "one fixed seed", "Each probe result comes from a single seed, so small differences in the score can be noise."
    n, how = len(ep.budget.probe_seeds), AGGREGATE_LABELS[ep.budget.aggregate]
    return (f"once on each of {n} fixed solver seeds",
            f"The probe score is the {how} over the {n} seeds, and the score on each seed is shown too. "
            f"Gurobi's performance varies from seed to seed, so prefer configurations that are good on all seeds, "
            f"and treat small differences in the score as noise.")


def model_structure(ep: Episode) -> str:
    """The outputs of model_summary and list_groups, given up front: almost every agent called both first."""
    return (f"The model's structure, as the `model_summary` and `list_groups` tools report it "
            f"(you do not need to call them):\n\n```json\n{ep.call('model_summary', {})}\n```\n\n"
            f"```json\n{ep.call('list_groups', {})}\n```\n\n")


def render_prompts(ep: Episode) -> tuple[str, str, dict]:
    system, h_sys = _prompt("system.md")
    mode_file = "mode_iterative.md" if ep.iterative else "mode_single_shot.md"
    mode, h_mode = _prompt(mode_file)
    task, h_task = _prompt("task.md")
    mode = mode.replace("{{MAX_TURNS}}", str(ep.budget.max_turns)).replace("{{MAX_PROBES}}", str(ep.budget.max_probes))
    seeds_text, noise_text = probe_seed_texts(ep)
    mode = mode.replace("{{PROBE_SEEDS}}", seeds_text).replace("{{PROBE_NOISE}}", noise_text)
    if ep.iterative and ep.budget.parallel > 1:
        mode += (f"\nIn this run, test up to {ep.budget.parallel} configurations at once with `probe_batch`: they are solved at "
                 f"the same time, so a call with {ep.budget.parallel} configurations takes about as long as one probe. Each "
                 f"configuration counts as one probe.\n")
    objective_file = f"objective_{ep.objective}.md"
    objective, h_obj = _prompt(objective_file)
    objective = objective.strip()
    if ep.reference is not None:
        objective = (objective.replace("{{TARGET}}", f"{ep.reference['target']:.10g}")
                              .replace("{{SENSE}}", "minimize" if ep.reference["sense"] == 1 else "maximize"))
    if ep.reference is not None:
        objective = objective.replace("{{TARGET_KIND}}", ep.reference.get("kind", "the best objective value known"))
    limit = ep.budget.probe_time
    system = (system.replace("{{OBJECTIVE}}", objective).replace("{{PARAMETER_POOL}}", describe_params())
                    .replace("{{MODE_SECTION}}", mode)
                    .replace("{{TIME_LIMIT}}", f"{limit:g}").replace("{{PAR2}}", f"{2 * limit:g}"))
    description = ""
    if ep.show_description and ep.instance.description:
        description = f"Problem description:\n{ep.instance.description}\n\n"
    user = (task.replace("{{INSTANCE_NAME}}", ep.instance.name)
                .replace("{{DESCRIPTION}}", description)
                .replace("{{FEATURES}}", json.dumps(ep.instance.features, indent=1))
                .replace("{{STRUCTURE}}", model_structure(ep)))
    hashes = {"system.md": h_sys, objective_file: h_obj, mode_file: h_mode, "task.md": h_task}
    return system, user, hashes


def _git_commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                              cwd=PROMPTS.parent).stdout.strip() or None
    except OSError:
        return None


def default_probe_note(ep: Episode) -> str:
    """Run a probe of Gurobi's defaults and return the text that tells the agent its result."""
    ep.pending = {}
    report = ep.tool_probe()
    if not ep.probes:  # the defaults failed, so nothing was counted
        return f"\n\nA probe of Gurobi's defaults was run for you but failed, so it was not counted:\n{report}"
    return f"\n\nProbe 0, Gurobi's defaults, was run for you and counts as one of your probes:\n{report}"


def screen_probe_note(ep: Episode, screen_dir: Path) -> str:
    """Probe the screen's configurations for the agent and return the text that tells it their results.

    The screen's solves in screen_dir (run_search.py --method screen) are copied in first, so nothing is solved
    twice; a configuration whose solves are missing there is solved now.
    """
    probe_dir = ep.out_dir / "probes"
    probe_dir.mkdir(parents=True, exist_ok=True)
    reports = []
    for i, params in enumerate(SCREEN):
        k = len(ep.probes)  # a failed probe is not counted, so later ones move up a number
        sources = seed_files(screen_dir / f"probe_{i:02d}", list(ep.budget.probe_seeds))
        for src, dest in zip(sources, seed_files(probe_dir / f"probe_{k:02d}", list(ep.budget.probe_seeds))):
            if src.exists() and not dest.exists():
                shutil.copy(src, dest)
                shutil.copy(src.with_suffix(".log"), dest.with_suffix(".log"))
        ep.pending = dict(params)
        reports.append(ep.tool_probe())
    ep.pending = {}
    return (f"\n\nThese {len(SCREEN)} probes were run for you and count as probes: Gurobi's defaults, then {len(SCREEN) - 1} "
            f"one-parameter changes that Gurobi's parameter guidelines recommend for common situations.\n\n" + "\n\n".join(reports))


NUDGE = "Please continue by calling one of the tools. Call `submit` when you are done."
NOTES_CHARS = 30000  # about 8k tokens: the end of a cut-off reply's reasoning, where its latest conclusions are


def cut_off_nudge(reasoning: str) -> str:
    notes = reasoning if len(reasoning) <= NOTES_CHARS else "[...] " + reasoning[-NOTES_CHARS:]
    return ("Your last reply reached the length limit while you were still thinking, before you called a tool, so it "
            "had no effect. These are your notes from that reply:\n\n<notes>\n" + notes + "\n</notes>\n\n"
            "Continue from these notes instead of starting the analysis again, and call a tool in this reply.")


def run_episode(ep: Episode, cfg: LLMConfig, screen_dir: Path | None = None) -> dict:
    client = OpenAI(base_url=cfg.base_url, api_key=os.environ.get("LLM_API_KEY", "local"), timeout=cfg.timeout, max_retries=2)
    system, user, prompt_hashes = render_prompts(ep)
    tools = ep.tool_schemas()
    messages: list[dict] = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    ep.log.write("episode_start", instance=ep.instance.name, model_path=str(ep.instance.model_path),
                 budget=asdict(ep.budget), llm=asdict(cfg), prompt_hashes=prompt_hashes, git_commit=_git_commit(),
                 show_description=ep.show_description, objective=ep.objective, reference=ep.reference, system=system, user=user, tools=tools)
    if ep.iterative:
        # Probe 0 is always the defaults, as for random search and SMAC, so the agent has a score to beat.
        note = screen_probe_note(ep, screen_dir) if screen_dir else default_probe_note(ep)
        ep.log.write("screen_probes" if screen_dir else "default_probe", note=note)
        messages[1]["content"] += note

    totals = {"llm_s": 0.0, "tool_s": 0.0, "prompt_tokens": 0, "completion_tokens": 0}
    turns = 0
    notes_at = None  # index in messages of the nudge that carries a cut-off reply's notes
    while ep.submitted is None and turns < ep.budget.max_turns:
        turns += 1
        start = time.time()
        try:
            response = client.chat.completions.create(
                model=cfg.model, messages=messages, tools=tools, temperature=cfg.temperature, top_p=cfg.top_p,
                max_tokens=cfg.max_tokens, seed=cfg.seed + turns,
                extra_body={"chat_template_kwargs": {"enable_thinking": cfg.thinking}},
            )
        except BadRequestError as exc:  # e.g. context length exceeded: end the episode, keep its probes
            ep.log.write("llm_error", turn=turns, error=str(exc))
            ep.auto_submit(reason=f"LLM request rejected: {str(exc)[:200]}")
            break
        latency = time.time() - start
        msg = response.choices[0].message
        extra = msg.model_extra or {}
        reasoning = extra.get("reasoning_content") or extra.get("reasoning")
        usage = response.usage
        totals["llm_s"] += latency
        totals["prompt_tokens"] += usage.prompt_tokens
        totals["completion_tokens"] += usage.completion_tokens
        tool_calls = [{"id": tc.id, "type": "function", "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                      for tc in (msg.tool_calls or [])]
        ep.log.write("llm_call", turn=turns, latency_s=round(latency, 3), content=msg.content, reasoning=reasoning,
                     tool_calls=tool_calls, finish_reason=response.choices[0].finish_reason,
                     prompt_tokens=usage.prompt_tokens, completion_tokens=usage.completion_tokens)
        assistant = {"role": "assistant", "content": msg.content or ""}
        if tool_calls:
            assistant["tool_calls"] = tool_calls
        messages.append(assistant)

        if not tool_calls:
            nudge = NUDGE
            if response.choices[0].finish_reason == "length" and reasoning:
                # The reply ran out of tokens while thinking. Without its notes the next reply starts the analysis
                # again, so pass them back; only the latest notes stay in the context.
                nudge = cut_off_nudge(reasoning)
                if notes_at is not None:
                    messages[notes_at]["content"] = NUDGE
                notes_at = len(messages)
            messages.append({"role": "user", "content": nudge})
            ep.log.write("nudge", turn=turns, content=nudge)
            continue
        for tc in tool_calls:
            name = tc["function"]["name"]
            start = time.time()
            try:
                args = json.loads(tc["function"]["arguments"] or "{}")
                result = ep.call(name, args) if isinstance(args, dict) else "ERROR: arguments must be a JSON object"
            except json.JSONDecodeError as exc:
                args, result = tc["function"]["arguments"], f"ERROR: arguments are not valid JSON: {exc}"
            elapsed = time.time() - start
            totals["tool_s"] += elapsed
            ep.log.write("tool_call", turn=turns, call_id=tc["id"], name=name, arguments=args,
                         result=result, elapsed_s=round(elapsed, 3))
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": result})
            if ep.submitted is not None:
                break

    if ep.submitted is None:
        ep.auto_submit(reason=f"turn budget ({ep.budget.max_turns}) exhausted")
    summary = {
        "instance": ep.instance.name,
        "mode": "iterative" if ep.iterative else "single_shot",
        "objective": ep.objective,
        "submitted": ep.submitted,
        "turns": turns,
        "probes": ep.probes,
        "totals": totals,
        "prompt_hashes": prompt_hashes,
    }
    ep.log.write("episode_end", **summary)
    (ep.out_dir / "episode.json").write_text(json.dumps(summary, indent=1))
    return summary
