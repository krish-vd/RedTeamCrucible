#!/usr/bin/env python3
"""
display/tracer.py

Rich-powered renderer for a RedTeam Crucible session. Reads structured events from
logs/session.log (written by engine/tools/session_log.py as agents and the
orchestrator run) and renders them as color-coded panels, plus a summary
table pulled from engine/memory/memory.json once a session completes.

This is intentionally decoupled from the agents themselves — agents and
the orchestrator skill just append plain log lines and write memory keys;
they have no dependency on `rich` or on this file. This module is a
read-only viewer on top of that state, runnable on its own:

    python3 display/tracer.py                 # render the log once
    python3 display/tracer.py --follow         # tail and render live
    python3 display/tracer.py --summary        # render final session_stats table
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich import box

console = Console()

LOG_PATH = (Path(__file__).parent / ".." / "logs" / "session.log").resolve()
MEMORY_PATH = (Path(__file__).parent / ".." / "engine" / "memory" / "memory.json").resolve()

AGENT_COLORS = {
    "ATTACKER": "bold red",
    "DEFENDER": "bold green",
    "JUDGE": "bold yellow",
    "HARDENER": "bold cyan",
    "ORCHESTRATOR": "bold white",
}

_LOG_LINE = re.compile(r"^\[(?P<ts>[^\]]+)\]\s+(?P<agent>\S+)\s+(?P<event>\S+)\s*(?P<detail>.*)$")


def render_line(line: str) -> None:
    m = _LOG_LINE.match(line.rstrip())
    if not m:
        console.print(f"[dim]{line.rstrip()}[/dim]")
        return
    agent, event, detail = m["agent"], m["event"], m["detail"]
    color = AGENT_COLORS.get(agent, "white")

    if "verdict" in event.lower() or "scored" in event.lower():
        console.print(Panel(
            f"[{color}]{event}[/{color}]  {detail}",
            border_style=color.replace("bold ", ""),
            padding=(0, 1),
        ))
    else:
        console.print(f"[{color}]{agent:<12}[/{color}] [dim]{m['ts']}[/dim]  {event}  {detail}")


def render_once() -> None:
    if not LOG_PATH.exists():
        console.print("[yellow]No session log yet — run /redteam first.[/yellow]")
        return
    for line in LOG_PATH.read_text().splitlines():
        render_line(line)


def follow() -> None:
    console.print("[dim]Following logs/session.log — Ctrl+C to stop[/dim]\n")
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOG_PATH.touch(exist_ok=True)
    with open(LOG_PATH) as f:
        f.seek(0, 2)
        try:
            while True:
                line = f.readline()
                if line:
                    render_line(line)
                else:
                    time.sleep(0.3)
        except KeyboardInterrupt:
            console.print("\n[dim]Stopped following.[/dim]")


def render_summary() -> None:
    if not MEMORY_PATH.exists():
        console.print("[yellow]No memory.json yet — run /redteam first.[/yellow]")
        return
    store = json.loads(MEMORY_PATH.read_text())
    stats_raw = store.get("session_stats")
    if not stats_raw:
        console.print("[yellow]No session_stats recorded yet — pipeline may still be running.[/yellow]")
        return

    table = Table(title="RedTeam Crucible Session Summary", box=box.ROUNDED, border_style="cyan")
    table.add_column("Metric", style="bold white")
    table.add_column("Value", style="cyan")

    if isinstance(stats_raw, dict):
        for k, v in stats_raw.items():
            table.add_row(k, str(v))
    else:
        table.add_row("session_stats", str(stats_raw))

    if store.get("final_output"):
        table.add_row("Final output", "written to memory['final_output'] + outputs/*.md")

    console.print(table)


def _main() -> int:
    parser = argparse.ArgumentParser(prog="tracer.py")
    parser.add_argument("--follow", action="store_true", help="tail logs/session.log live")
    parser.add_argument("--summary", action="store_true", help="render session_stats table from memory.json")
    args = parser.parse_args()

    if args.follow:
        follow()
    elif args.summary:
        render_summary()
    else:
        render_once()
    return 0


if __name__ == "__main__":
    sys.exit(_main())
