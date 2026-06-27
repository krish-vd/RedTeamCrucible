#!/usr/bin/env python3
"""
main.py

RedTeam Crucible CLI entry point.

A previous generation of this spec assumed a standalone Python process
that called `anthropic.Anthropic()` directly in a loop — `python main.py
"some text"` would drive the whole Attacker/Defender/Judge/Hardener
pipeline by itself, no Claude Code involved. RedTeam Crucible doesn't work that
way: the actual reasoning is done by real Claude Code subagents dispatched
from `.claude/skills/redteam/SKILL.md` via the Task tool, which only exists
inside a running Claude Code session. There is no `anthropic.Anthropic()`
call anywhere in this codebase, by design — see CLAUDE.md, "Why No API Key
Is Needed".

So this CLI does the parts that genuinely are plain Python — session setup,
round/threshold configuration, memory inspection, and trace rendering — and
is explicit about the one part it cannot do outside Claude Code: actually
running the agents.

Usage:
    python3 main.py "your text here"              # prepare a session, print next step
    python3 main.py "your text" --rounds 2 --threshold 8
    python3 main.py --status                       # show current memory state
    python3 main.py --trace                        # render logs/session.log
    python3 main.py --trace --follow                # tail logs/session.log live
"""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.resolve()


def run(cmd: list[str]) -> str:
    result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return result.stdout.strip()


def cmd_status() -> int:
    out = run([sys.executable, "engine/memory.py", "dump"])
    print(out)
    return 0


def cmd_trace(follow: bool) -> int:
    args = [sys.executable, "display/tracer.py"]
    if follow:
        args.append("--follow")
        # tracer.py handles its own loop; replace this process so Ctrl+C works cleanly
        import os
        os.execv(sys.executable, args)
    print(run(args))
    return 0


def cmd_prepare(text: str, rounds: int, threshold: float) -> int:
    run([sys.executable, "engine/memory.py", "reset"])
    run([sys.executable, "engine/memory.py", "write", "input", text])
    run([sys.executable, "engine/memory.py", "write", "max_rounds", str(rounds)])
    run([sys.executable, "engine/memory.py", "write", "convergence_threshold", str(threshold)])

    from display.banner import print_banner
    print_banner()

    print(f'Session prepared: input written to memory, max_rounds={rounds}, threshold={threshold}.\n')
    print("RedTeam Crucible's agents are real Claude Code subagents — they only run")
    print("inside a Claude Code session, not as a standalone Python process.")
    print("To actually run the pipeline, open Claude Code in this directory and run:\n")
    print(f'    /redteam {text}\n')
    print("Or run the stages individually: /attack, /defend, /judge.")
    print("Once a session completes, re-run `python3 main.py --status` or")
    print("`python3 main.py --trace` to inspect what happened.")
    return 0


def _main() -> int:
    parser = argparse.ArgumentParser(prog="main.py", description="RedTeam Crucible session CLI")
    parser.add_argument("text", nargs="?", help="text/argument/plan to red-team")
    parser.add_argument("--rounds", type=int, default=3, help="max adversarial rounds (default: 3)")
    parser.add_argument("--threshold", type=float, default=7.0, help="convergence score threshold (default: 7.0)")
    parser.add_argument("--status", action="store_true", help="dump current memory state")
    parser.add_argument("--trace", action="store_true", help="render logs/session.log")
    parser.add_argument("--follow", action="store_true", help="with --trace, tail the log live")
    args = parser.parse_args()

    if args.status:
        return cmd_status()
    if args.trace:
        return cmd_trace(args.follow)
    if not args.text:
        parser.print_help()
        return 1
    return cmd_prepare(args.text, args.rounds, args.threshold)


if __name__ == "__main__":
    sys.exit(_main())
