"""``sysml-agent [project.json] [--model M] [--provider ollama|openai] [--prompt TEXT]``

Chat with a local LLM that builds and simulates the model in a project file.
Without ``--prompt`` it is interactive; commands: ``/save [path]``, ``/reset``,
``/tools``, ``/quit``. With ``--prompt`` it answers once and exits (add
``--save`` to write the changed model).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _print_event(e: dict) -> None:
    if e["type"] == "tool":
        args = json.dumps(e["arguments"], ensure_ascii=False)
        status = "ok" if e["ok"] else "FAILED"
        detail = ""
        if not e["ok"] and isinstance(e["result"], dict):
            detail = f": {e['result'].get('error', '')}"
        print(f"  -> {e['name']} {args[:160]} [{status}{detail}]")
    elif e["type"] == "thought":
        print(f"  .. {e['text'].strip()}")
    elif e["type"] == "answer":
        print(f"\n{e['text'].strip()}\n")
    else:
        print(f"  !! {e['text']}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    from . import Agent, AssistantConfig, LLMError, mcp_executor, tool_specs
    from .toolset import TOOLSETS

    ap = argparse.ArgumentParser(prog="sysml-agent", description=__doc__.split("\n\n")[1])
    ap.add_argument("project", nargs="?", type=Path, help="project file to open (.json)")
    ap.add_argument("--provider", help="ollama (default) or openai (any OpenAI-compatible server)")
    ap.add_argument("--base-url", help="model server URL (default: the provider's local URL)")
    ap.add_argument("--model", help="model name, e.g. qwen2.5:7b")
    ap.add_argument("--toolset", choices=sorted(TOOLSETS), help="tools offered to the model")
    ap.add_argument("--prompt", help="answer this one message and exit")
    ap.add_argument("--save", type=Path, help="write the model here when done")
    ap.add_argument("--list-models", action="store_true", help="list the server's models")
    args = ap.parse_args(argv)

    from engine import from_json, to_json
    from mcp_server.core import SESSION

    try:
        cfg = AssistantConfig().update({k: v for k, v in {
            "provider": args.provider, "base_url": args.base_url, "model": args.model,
            "toolset": args.toolset}.items() if v is not None})
        provider = cfg.provider_instance()
        if args.list_models:
            print("\n".join(provider.models()))
            return 0
        if args.project:
            SESSION.set_repo(from_json(args.project.read_text(encoding="utf-8")))
    except (LLMError, OSError, ValueError) as ex:
        print(f"sysml-agent: {ex}", file=sys.stderr)
        return 2

    agent = Agent(provider, tool_specs(TOOLSETS[cfg.toolset]), mcp_executor)

    def save(path: Path | None) -> None:
        target = path or args.save or args.project
        if target is None:
            print("  (no file: give a path, e.g. /save model.json)")
            return
        target.write_text(to_json(SESSION.repo), encoding="utf-8")
        print(f"  saved {target}")

    if args.prompt:
        events = agent.chat(args.prompt, _print_event)
        if args.save:
            save(args.save)
        return 1 if any(e["type"] == "error" for e in events) else 0

    print(f"SysML assistant · {cfg.provider} {cfg.effective_url()} · model {cfg.model or '?'} · "
          f"{len(agent.tools)} tools. /save, /reset, /tools, /quit")
    while True:
        try:
            line = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            continue
        if line in ("/quit", "/exit"):
            return 0
        if line == "/reset":
            agent.reset()
            print("  conversation cleared")
            continue
        if line == "/tools":
            print("  " + ", ".join(t["name"] for t in agent.tools))
            continue
        if line.startswith("/save"):
            rest = line[5:].strip()
            save(Path(rest) if rest else None)
            continue
        agent.chat(line, _print_event)


if __name__ == "__main__":
    sys.exit(main())
