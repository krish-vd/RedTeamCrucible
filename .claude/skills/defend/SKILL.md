---
description: >
  Defender agent in isolation. Takes any input and produces the strongest
  possible steelmanned defense of it, as if an Attacker had already gone
  after it. Useful for strengthening your own argument before presenting
  it, without running the full /redteam pipeline.
argument-hint: [text or argument to defend]
---

# RedTeam Crucible — Defend Only

Input to defend:

$ARGUMENTS

If `$ARGUMENTS` is empty, ask the user what they want defended and stop.

The Defender agent is built to respond to a specific Attacker brief from
shared memory. Used standalone like this, you first need an attack brief
to respond to — so this skill runs a quick, single-pass Attacker dispatch
first, then the Defender, and shows the user only the defense (the point
of `/defend` is steelmanning the user's own argument, not critiquing it).

Run from the RedTeam Crucible project root:

```bash
python3 engine/memory.py write input "$ARGUMENTS"
python3 engine/memory.py write current_round 1
```

1. Dispatch the **`attacker`** subagent via the Task tool with: "Run as
   the Attacker for round 1. Read memory key 'input'. Write your attack
   brief to memory key 'attack_round_1'." (This step is internal scaffolding
   — don't show the raw attack brief to the user unless they ask; if they
   want the attack itself, point them to `/attack` instead.)
2. Dispatch the **`defender`** subagent via the Task tool with: "Run as
   the Defender for round 1. Read memory key 'attack_round_1' and respond
   to every point. Write your defense to memory key 'defense_round_1'."
3. Read back `python3 engine/memory.py read defense_round_1` and print the
   full defense to the user, with each point labeled REBUTTED / CONCEDED /
   STRENGTHENED as the Defender wrote it.
