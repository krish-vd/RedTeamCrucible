---
description: >
  Judge agent. Reads the current memory state (most recent attack and
  defense round) and scores the debate 1-10 with a CONTINUE or CONVERGE
  verdict. Use after running /attack and /defend manually, when you want a
  score without running the full /redteam pipeline.
---

# RedTeam Crucible — Judge Only

Determine the round to score: read `python3 engine/memory.py read current_round`
(default to 1 if unset). Confirm both `attack_round_<N>` and
`defense_round_<N>` exist in memory:

```bash
python3 engine/memory.py read attack_round_<N>
python3 engine/memory.py read defense_round_<N>
```

If either is missing, tell the user to run `/attack` and `/defend` first
(or just `/redteam` for the full pipeline) and stop.

Otherwise, dispatch the **`judge`** subagent via the Task tool with: "Score
round <N>. Read 'attack_round_<N>' and 'defense_round_<N>'. Write JSON to
memory key 'judge_score_<N>' and feedback to 'judge_feedback_<N>'."

When it finishes, read back both keys and print to the user:

```
Judge Verdict — Round <N>
──────────────────────────
Score:    <X>/10
Verdict:  <CONTINUE | CONVERGE>

Resolved:
  - <point>
Unresolved:
  - <point>

Feedback for next round:
<judge_feedback_N content>
```
