#!/usr/bin/env python3
"""
engine/memory.py

PATTERN: Shared Memory Scratchpad

The central communication layer for every agent in a RedTeam Crucible session.
Agents never talk to each other directly — they read and write structured
keys in this scratchpad, and that's the *only* channel between them. The
Defender's only view into what the Attacker said is memory["attack_round_N"].
The Judge's only view into the debate is both agents' memory keys. The
Hardener's only view into the whole session is everything in here.

This is deliberately a CLI, not a library you import into a long-running
Python process — Claude Code subagents are separate Claude invocations
dispatched via the Task tool, each with its own fresh context. They don't
share Python interpreter state. So the only way for them to share state is
through a file on disk. This module is that file's gatekeeper.

Usage (from any agent, via Bash):
    python3 engine/memory.py write input "some text"
    python3 engine/memory.py write input --from-file /tmp/big_input.txt
    python3 engine/memory.py read input
    python3 engine/memory.py list
    python3 engine/memory.py dump
    python3 engine/memory.py reset

For anything long or containing shell-hostile characters — a code file,
a multi-paragraph attack brief, anything with backticks/quotes/`$` —
use `write <key> --from-file <path>` instead of passing the value as an
inline argument. Passing thousands of characters of Python through argv,
with its quotes and `$` and backslashes, is exactly the kind of thing
that silently truncates or corrupts under shell quoting; reading the
value from a file sidesteps that entirely.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_PERSIST_PATH = Path(__file__).parent / "memory" / "memory.json"


class SharedMemory:
    """
    Dict-backed shared scratchpad with JSON persistence on every write.
    Every CLI invocation loads the full store, applies one operation,
    and persists — that's the synchronization primitive across the
    independent Claude subagent processes that read/write this file.
    """

    def __init__(self, persist_path: Path = DEFAULT_PERSIST_PATH):
        self._persist_path = Path(persist_path)
        self._persist_path.parent.mkdir(parents=True, exist_ok=True)
        self._store: dict = self._load()

    def _load(self) -> dict:
        if self._persist_path.exists():
            try:
                with open(self._persist_path) as f:
                    return json.load(f)
            except json.JSONDecodeError:
                pass
        return {"_session_start": datetime.now(timezone.utc).isoformat()}

    def write(self, key: str, value) -> None:
        self._store[key] = value
        self._store[f"_updated_{key}"] = datetime.now(timezone.utc).isoformat()
        self._persist()

    def read(self, key: str):
        return self._store.get(key, None)

    def list_keys(self) -> list[str]:
        return sorted(k for k in self._store.keys() if not k.startswith("_"))

    def dump(self) -> dict:
        return dict(self._store)

    def reset(self) -> None:
        self._store = {"_session_start": datetime.now(timezone.utc).isoformat()}
        self._persist()

    def _persist(self) -> None:
        with open(self._persist_path, "w") as f:
            json.dump(self._store, f, indent=2, default=str)


def _main() -> int:
    if len(sys.argv) < 2:
        print(json.dumps({"status": "error", "result": "usage: memory.py <read|write|list|dump|reset> [args]"}))
        return 1

    mem = SharedMemory()
    cmd = sys.argv[1]

    try:
        if cmd == "write":
            if len(sys.argv) < 4:
                print(json.dumps({"status": "error", "result": "usage: memory.py write <key> <value> | write <key> --from-file <path>"}))
                return 1
            key = sys.argv[2]
            if sys.argv[3] == "--from-file":
                if len(sys.argv) < 5:
                    print(json.dumps({"status": "error", "result": "usage: memory.py write <key> --from-file <path>"}))
                    return 1
                file_path = Path(sys.argv[4])
                if not file_path.exists():
                    print(json.dumps({"status": "error", "result": f"file not found: {file_path}"}))
                    return 1
                value = file_path.read_text()
            else:
                value = sys.argv[3]
            mem.write(key, value)
            print(json.dumps({"status": "success", "result": f"wrote key '{key}' ({len(value)} chars)"}))

        elif cmd == "read":
            if len(sys.argv) < 3:
                print(json.dumps({"status": "error", "result": "usage: memory.py read <key>"}))
                return 1
            key = sys.argv[2]
            value = mem.read(key)
            if value is None:
                print(json.dumps({"status": "error", "result": f"key '{key}' not found"}))
            else:
                print(json.dumps({"status": "success", "result": value}))

        elif cmd == "list":
            print(json.dumps({"status": "success", "result": mem.list_keys()}))

        elif cmd == "dump":
            print(json.dumps({"status": "success", "result": mem.dump()}, indent=2, default=str))

        elif cmd == "reset":
            mem.reset()
            print(json.dumps({"status": "success", "result": "memory reset"}))

        else:
            print(json.dumps({"status": "error", "result": f"unknown command: {cmd}"}))
            return 1

    except Exception as e:
        print(json.dumps({"status": "error", "result": f"memory operation failed: {e}"}))
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(_main())
