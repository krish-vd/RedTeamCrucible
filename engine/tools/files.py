#!/usr/bin/env python3
"""
engine/tools/files.py

PATTERN: Tool Use — sandboxed file I/O

file_write / file_read are deliberately confined to outputs/ — no agent,
however well-intentioned its prompt, gets a tool that can write or read
arbitrary paths on the host. This is the same boundary-at-the-tool-layer
principle as any production tool-use system: don't trust the prompt to
keep the model in its lane, make the tool incapable of leaving it.

CLI:
    python3 engine/tools/files.py write --filename redteam_123.md --content "..." [--mode append]
    python3 engine/tools/files.py read --filename redteam_123.md
"""

import argparse
import json
import sys
from pathlib import Path

OUTPUTS_DIR = (Path(__file__).parent / ".." / ".." / "outputs").resolve()


def _safe_path(filename: str) -> Path:
    candidate = (OUTPUTS_DIR / filename).resolve()
    if OUTPUTS_DIR not in candidate.parents and candidate != OUTPUTS_DIR:
        raise ValueError(f"path escapes outputs/ sandbox: {filename}")
    return candidate


def file_write(filename: str, content: str, mode: str = "write") -> dict:
    path = _safe_path(filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a" if mode == "append" else "w") as f:
        f.write(content)
    return {"status": "success", "result": f"wrote {len(content)} chars to outputs/{filename}"}


def file_read(filename: str) -> dict:
    path = _safe_path(filename)
    if not path.exists():
        return {"status": "error", "result": f"outputs/{filename} does not exist"}
    return {"status": "success", "result": path.read_text()}


def _main() -> int:
    parser = argparse.ArgumentParser(prog="files.py")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("write")
    p1.add_argument("--filename", required=True)
    p1.add_argument("--content", required=True)
    p1.add_argument("--mode", default="write", choices=["write", "append"])

    p2 = sub.add_parser("read")
    p2.add_argument("--filename", required=True)

    args = parser.parse_args()

    try:
        if args.cmd == "write":
            out = file_write(args.filename, args.content, args.mode)
        else:
            out = file_read(args.filename)
    except Exception as e:
        out = {"status": "error", "result": f"file operation failed: {e}"}

    print(json.dumps(out, indent=2))
    return 0 if out.get("status") == "success" else 1


if __name__ == "__main__":
    sys.exit(_main())
