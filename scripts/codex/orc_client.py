#!/usr/bin/env python3
"""orc: the agent's command line to the or-opt backend (scripts/codex/orc_backend.py).

Standard library only, so it runs in a bare container. Every command is one
tool call of gurobi_steer.env.Episode, answered by the backend:

    orc summary                      model_summary
    orc groups                       list_groups
    orc rows PATTERN [-n N]          show_rows
    orc cols PATTERN [-n N]          show_columns
    orc description                  read_description (when the task provides one)
    orc set MIPFocus=1 Cuts=2        set_params (replaces the whole pending configuration)
    orc set                          set_params with {} (all Gurobi defaults)
    orc config                       show_config
    orc probe                        probe (iterative mode)
    orc history                      history (iterative mode)
    orc submit -m "why" [--probe-id K]   submit, ends the episode
    orc status                       probes and commands used so far

The backend address comes from $ORC_BACKEND, else the default written in below.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

BACKEND = os.environ.get("ORC_BACKEND", "__ORC_BACKEND__")
# Talk to the backend directly, whatever proxy the environment sets.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def request(path: str, payload: dict | None = None) -> dict:
    url = BACKEND.rstrip("/") + path
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with _OPENER.open(req) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read())
        except ValueError:
            return {"result": f"ERROR: backend answered HTTP {exc.code}"}
    except urllib.error.URLError as exc:
        sys.exit(f"orc: cannot reach the backend at {BACKEND} ({exc.reason}). Is the episode still running?")


def parse_value(text: str):
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        sys.exit(f"orc: {text!r} is not a number")


def parse_params(items: list[str]) -> dict:
    if len(items) == 1 and items[0].lstrip().startswith("{"):
        try:
            params = json.loads(items[0])
        except ValueError as exc:
            sys.exit(f"orc: not valid JSON: {exc}")
        if not isinstance(params, dict):
            sys.exit("orc: the JSON must be an object, e.g. '{\"MIPFocus\": 1}'")
        return params
    params = {}
    for item in items:
        name, sep, value = item.partition("=")
        if not sep or not name:
            sys.exit(f"orc: expected NAME=VALUE, got {item!r}")
        params[name.strip()] = parse_value(value.strip())
    return params


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="orc", description="Inspect the MIP instance, test Gurobi configurations and submit one.")
    sub = parser.add_subparsers(dest="cmd", required=True, metavar="COMMAND")
    sub.add_parser("summary", help="size, variable types, coefficient statistics and constraint classes")
    sub.add_parser("groups", help="variable and constraint groups by name template")
    for name, what in (("rows", "constraints"), ("cols", "variables")):
        p = sub.add_parser(name, help=f"show {what} whose name matches a shell-style pattern, e.g. 'x_3_*'")
        p.add_argument("pattern")
        p.add_argument("-n", "--limit", type=int, default=5, help="at most this many (1-20, default 5)")
    sub.add_parser("description", help="natural-language description of the problem, if the task has one")
    p = sub.add_parser("set", help="replace the pending configuration: orc set MIPFocus=1 Cuts=2 (no arguments = defaults)")
    p.add_argument("params", nargs="*")
    sub.add_parser("config", help="show the pending configuration")
    sub.add_parser("probe", help="solve the instance with the pending configuration and report its score")
    sub.add_parser("history", help="all probes so far and their scores")
    p = sub.add_parser("submit", help="submit the final configuration and end the episode")
    p.add_argument("-m", "--rationale", required=True, help="one or two sentences on why")
    p.add_argument("--probe-id", type=int, default=None, help="submit this probe's configuration instead of the pending one")
    sub.add_parser("status", help="probes and commands used so far")
    args = parser.parse_args(argv)

    if args.cmd == "status":
        print(json.dumps(request("/status"), indent=1))
        return
    tool, tool_args = {
        "summary": ("model_summary", {}),
        "groups": ("list_groups", {}),
        "description": ("read_description", {}),
        "config": ("show_config", {}),
        "probe": ("probe", {}),
        "history": ("history", {}),
    }.get(args.cmd, (None, None))
    if args.cmd in ("rows", "cols"):
        tool = "show_rows" if args.cmd == "rows" else "show_columns"
        tool_args = {"pattern": args.pattern, "limit": args.limit}
    elif args.cmd == "set":
        tool, tool_args = "set_params", {"params": parse_params(args.params)}
    elif args.cmd == "submit":
        tool, tool_args = "submit", {"rationale": args.rationale}
        if args.probe_id is not None:
            tool_args["probe_id"] = args.probe_id
    reply = request("/call", {"name": tool, "args": tool_args})
    print(reply.get("result", reply))
    if str(reply.get("result", "")).startswith("ERROR"):
        sys.exit(1)


if __name__ == "__main__":
    main()
