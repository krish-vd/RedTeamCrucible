---
description: >
  Full RedTeam Crucible adversarial pipeline. Takes any text, argument, plan, or
  idea and runs it through Attacker -> Defender -> Judge (up to 3 rounds,
  Evaluator-Optimizer loop) -> Hardener, producing a polished PDF battle
  report with real charts (score progression, per-round attack/defense
  breakdown) plus the hardened final output, saved to outputs/. Use when
  the user wants their idea, argument, plan, or code genuinely
  stress-tested end to end, not just a quick critique.
argument-hint: [text, argument, plan, code paste, or a file path like src/module.py]
---

# RedTeam Crucible — Full Adversarial Pipeline

You are acting as the **Orchestrator** for this run. You do not evaluate the
content of the debate yourself — that's the agents' job. Your job is to
sequence dispatches, read scores back from shared memory, and decide
whether to loop or converge. This is the Orchestrator-Workers pattern: you
plan and dispatch, specialist subagents do the actual reasoning.

Input to red-team:

$ARGUMENTS

If `$ARGUMENTS` is empty, ask the user what they want red-teamed and stop.

## Step 0 — Initialize session

First decide how to load the input:

- **If `$ARGUMENTS` is (or names) an existing file path** — e.g. the user
  ran `/redteam src/big_module.py` or pasted a path — read that file
  yourself with the `Read` tool, write its contents to a scratch file under
  `/tmp` (or reuse the original path directly if it's already on disk),
  and load it into memory with `--from-file`. This is the required path
  for heavy code or any input long enough that passing it inline as a
  shell argument risks truncation or quote-corruption (Python code is
  full of `"`, `'`, `` ` ``, `$`, and braces — exactly what breaks naive
  argv passing):

  ```bash
  python3 engine/memory.py reset
  python3 engine/memory.py write input --from-file <path-to-file>
  python3 engine/tools/session_log.py ORCHESTRATOR session_start "file: <path-to-file>"
  ```

- **Otherwise** (`$ARGUMENTS` is short inline text/argument/plan) — use the
  simple inline form:

  ```bash
  python3 engine/memory.py reset
  python3 engine/memory.py write input "$ARGUMENTS"
  python3 engine/tools/session_log.py ORCHESTRATOR session_start "$(echo "$ARGUMENTS" | head -c 100)"
  ```

As a rule of thumb: if `$ARGUMENTS` exceeds roughly 500 characters, or
contains multiple lines, or is clearly source code, write it to a scratch
file first (even if the user pasted it inline rather than naming a path)
and use `--from-file` rather than the inline form — don't risk losing or
corrupting part of the input to shell quoting.

If the user (or a prior `python3 main.py --rounds N --threshold T` call)
specified non-default round/threshold values, use those; otherwise default
`max_rounds=3` and `threshold=7.0`. Note them in memory for the Hardener
and your own reference:

```bash
python3 engine/memory.py write max_rounds <max_rounds>
python3 engine/memory.py write convergence_threshold <threshold>
```

Print a short banner to the user: project name, the input being red-teamed
(truncated if long), and "Pipeline: Attacker -> Defender -> Judge (max
<max_rounds> rounds) -> Hardener".

## Step 1 — Adversarial rounds (max <max_rounds>)

For `round_num` from 1 to `<max_rounds>` — run this loop and **stop early**
the first time a round's Judge score is >= `<threshold>`:

1. `python3 engine/memory.py write current_round <round_num>`
2. Announce: `--- Round <round_num>/3 ---`
3. **Dispatch the `attacker` subagent** via the Task tool. Tell it: "Run
   as the Attacker for round <round_num>. Read memory key 'input'
   (and 'defense_round_<round_num-1>' plus 'judge_feedback_<round_num-1>'
   if round_num > 1). Write your attack brief to memory key
   'attack_round_<round_num>'." Wait for it to finish.
4. **Dispatch the `defender` subagent** via the Task tool. Tell it: "Run
   as the Defender for round <round_num>. Read memory key
   'attack_round_<round_num>' and respond to every point. Write your
   defense to memory key 'defense_round_<round_num>'." Wait for it to
   finish.
5. **Dispatch the `judge` subagent** via the Task tool. Tell it: "Score
   round <round_num>. Read 'attack_round_<round_num>' and
   'defense_round_<round_num>'. Write JSON to memory key
   'judge_score_<round_num>' and feedback to
   'judge_feedback_<round_num>'." Wait for it to finish.
6. Read back the score: `python3 engine/memory.py read judge_score_<round_num>`
   and parse the `score` field.
7. Print a verdict line to the user:
   `Round <round_num> score: <X>/10 — <CONTINUE | CONVERGE>`
8. If score >= `<threshold>`, or this was the last allowed round, stop the
   loop and move to Step 2. Otherwise continue to the next round number.

Each round, the Attacker reads the previous round's Defender output and
Judge feedback before attacking — this is what makes it a genuine back-
and-forth instead of three independent monologues. Do not skip giving the
Attacker that context on rounds 2 and 3.

## Step 2 — Harden

Regardless of whether convergence was reached by score or by hitting the
round cap, dispatch the **`hardener`** subagent via the Task tool. Tell it:
"Read the full debate transcript from memory (use `memory.py dump` or
`memory.py list` then read each key). Produce the hardened version of the
original input. Build the session JSON describing every round (attack
points, defense points, judge verdicts) and run `engine/tools/report.py
build` to generate a full visual PDF battle report at
outputs/redteam_<unix-timestamp>.pdf, with the score-progression chart and
defense-composition chart included. Write the hardened text alone to
memory key 'final_output'."

## Step 3 — Session summary

Compute and write final session stats:

```bash
python3 engine/memory.py write session_stats "rounds=<N> final_score=<X> verdict=<CONVERGED|HARDENED_MAX_ROUNDS>"
python3 engine/tools/session_log.py ORCHESTRATOR session_complete "rounds=<N> score=<X>"
```

Print a final summary table to the user:

```
RedTeam Crucible Session Summary
──────────────────────────
Rounds run:          <N> / 3
Final Judge score:   <X>/10
Verdict:             <CONVERGED at round N | HARDENED (max rounds reached)>
Report saved to:     outputs/redteam_<timestamp>.pdf
```

Then show the user the hardened output's "What Changed" bullets inline
(read them back from memory's `final_output` key) so they get the
headline result in the terminal without having to open the PDF — but
make clear the PDF has the full round-by-round charts and tables, since
that's the artifact actually worth opening and sharing.
