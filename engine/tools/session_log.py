#!/usr/bin/env python3
"""
engine/tools/session_log.py

Appends a structured trace line to logs/session.log. Every agent dispatch,
tool call, and judge verdict during a /redteam run gets logged here so a
full session can be reconstructed and audited after the fact — separate
from memory.json, which only holds final-state values, not the sequence
of events that produced them.

CLI:
    python3 engine/tools/session_log.py "ATTACKER" "round_1_start" "Beginning attack on input"
"""

import sys
from datetime import datetime, timezone
from pathlib import Path

LOG_PATH = (Path(__file__).parent / ".." / ".." / "logs" / "session.log").resolve()


def log(agent: str, event: str, detail: str = "") -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    line = f"[{ts}] {agent:<12} {event:<20} {detail}".rstrip()
    with open(LOG_PATH, "a") as f:
        f.write(line + "\n")
    print(line)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("usage: session_log.py <agent> <event> [detail]")
        sys.exit(1)
    log(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "")
