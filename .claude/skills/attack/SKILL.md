---
description: >
  Attacker agent in isolation, no Defender or Judge. Takes any input and
  finds every flaw, contradiction, logical gap, and edge case. Fastest way
  to stress-test an idea without running the full /redteam pipeline.
argument-hint: [text, argument, or a file path like src/module.py to attack]
---

# RedTeam Crucible — Attack Only

Input to attack:

$ARGUMENTS

If `$ARGUMENTS` is empty, ask the user what they want attacked and stop.

Run from the RedTeam Crucible project root. If `$ARGUMENTS` names an
existing file (e.g. a `.py` file) or is long/multi-line/clearly source
code, read it with `Read` and load it via `--from-file` instead of inline
— inline argv passing risks truncation or quote-corruption on anything
substantial:

```bash
python3 engine/memory.py write input --from-file <path-to-file>
python3 engine/memory.py write current_round 1
```

Otherwise, for short inline text:

```bash
python3 engine/memory.py write input "$ARGUMENTS"
python3 engine/memory.py write current_round 1
```

Dispatch the **`attacker`** subagent via the Task tool with: "Run as the
Attacker for round 1 in isolation (no Defender will respond this time).
Read memory key 'input'. Write your attack brief to memory key
'attack_round_1'."

When it finishes, read back `python3 engine/memory.py read attack_round_1`
and print the full numbered attack brief directly to the user — don't just
summarize it, this skill's entire purpose is showing the raw attack.
