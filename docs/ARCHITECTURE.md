# RedTeam Crucible — Architecture

## System Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                          USER INPUT                              │
│              /redteam "your argument or text"                    │
└──────────────────────────────┬────────────────────────────────────┘
                               │
                        ┌──────▼───────┐
                        │ ORCHESTRATOR │  .claude/skills/redteam/SKILL.md
                        │ (this skill  │  Plans the pipeline, dispatches
                        │  IS the      │  subagents via the Task tool,
                        │  Claude Code │  reads scores back from memory,
                        │  session)    │  decides loop vs. converge
                        └──────┬───────┘
                               │
              ┌─────────────────────────────────┐
              │         ADVERSARIAL LOOP         │  max N rounds
              │                                  │  (default 3)
              │   ┌──────────┐   reads memory   │
              │   │ ATTACKER ├──────────────────┐│  Reads Defender's
              │   │ subagent │  attack_round_N  ││  previous output +
              │   └────┬─────┘                  ││  Judge feedback
              │        │ writes attack_round_N   ││  (round > 1 only)
              │        ▼                         │
              │   ┌──────────┐                  │
              │   │ DEFENDER ├── reads attack_   │
              │   │ subagent │    round_N        │
              │   └────┬─────┘                  │
              │        │ writes defense_round_N  │
              │        ▼                         │
              │   ┌──────────┐                  │
              │   │  JUDGE   ├── reads both      │
              │   │ subagent │    attack+defense │
              │   └────┬─────┘                  │
              │        │ score < threshold →     │
              │        │   CONTINUE (next round) │
              │        │ score ≥ threshold →     │
              │        │   CONVERGE              │
              └────────┼─────────────────────────┘
                       │ CONVERGE (or max rounds hit)
                       ▼
                ┌──────────────┐
                │   HARDENER   │  subagent — reads full transcript
                │   subagent   │  (memory.py dump), produces hardened
                └──────┬───────┘  output + "What Changed" section
                       │
                       ▼
              outputs/redteam_<timestamp>.pdf
```

## Why subagents, not a Python orchestration loop

The most common version of this architecture runs as a standalone Python
process: one `while` loop calling `anthropic.Anthropic()` directly, manually
managing `tool_use` / `tool_result` turns, with the four agents being just
four different system prompts fed into the same loop. RedTeam Crucible deliberately
does **not** do that. Instead:

- The **Orchestrator** is the `/redteam` slash command itself — a
  `SKILL.md` file that the running Claude Code session interprets directly.
  There's no separate orchestrator process; the session you're already in
  *is* the orchestrator, sequencing dispatches.
- Each **worker agent** (Attacker, Defender, Judge, Hardener) is a real
  Claude Code subagent — a `.claude/agents/*.md` file with its own system
  prompt, model, and **tool allowlist** — dispatched via the Task tool.
  Each dispatch is a fresh, isolated Claude invocation with no memory of
  the orchestrator's context except what's explicitly passed in the prompt
  and what it reads back from shared memory.
- The **agentic tool-use loop** still exists, exactly as in the textbook
  pattern — but it's Claude Code's own subagent execution loop doing it,
  not a hand-rolled `while response.stop_reason == "tool_use"` loop in
  application code. Each subagent decides which Bash tool to call, reads
  the JSON result, and keeps going until it's satisfied — that's the same
  loop, just running on infrastructure that already exists rather than
  being reimplemented.

This buys two things that matter for evaluating the design: **zero API
key / zero billing dependency** or other to run the whole system, and a
much more honest demonstration of these architecture patterns *as Claude
Code's own primitives express them*, rather than as patterns bolted onto a
generic chat completion API.

## Shared Memory Flow

```
engine/memory/memory.json (live during session, JSON-persisted on every write)
├── input                    ← Written by Orchestrator at session start
├── max_rounds               ← Round cap for this session (default 3)
├── convergence_threshold    ← Score threshold for CONVERGE (default 7.0)
├── current_round            ← Updated by Orchestrator each round
├── attack_round_1           ← Written by Attacker, read by Defender + Judge
├── defense_round_1          ← Written by Defender, read by Judge + Attacker(round 2)
├── judge_score_1            ← Written by Judge, read by Orchestrator
├── judge_feedback_1         ← Written by Judge, read by Attacker(round 2)
├── attack_round_2           ← Attacker reads defense_round_1 + judge_feedback_1 first
├── defense_round_2
├── judge_score_2
├── ...
├── final_output             ← Written by Hardener
└── session_stats            ← Written by Orchestrator at the very end
```

No agent ever talks to another agent directly. The only channel is this
file, accessed exclusively through `engine/memory.py`'s `read` / `write` /
`list` / `dump` CLI — this is deliberate: it means the full session state is
always a single inspectable JSON file, every write is timestamped
(`_updated_<key>`), and a corrupted or partial write can never come from two
agents racing on the same in-memory object, because there isn't one —
each subagent is a separate process reading/writing the file fresh each
time.

## Patterns Implemented

### 1. Agentic Tool-Use Loop
Each subagent (Attacker, Defender, Judge, Hardener) runs Claude Code's
native subagent loop: read its system prompt and tool allowlist from
`.claude/agents/*.md`, decide which Bash tool to invoke next
(`engine/memory.py`, `engine/tools/analysis.py`, `engine/tools/files.py`),
inspect the JSON `{"status", "result"}` it gets back, and continue until
its task (writing its memory key) is done. See `CLAUDE.md` →
"Pattern Glossary" for the exact mapping.

### 2. Orchestrator-Workers
`.claude/skills/redteam/SKILL.md` is the orchestrator. It does not reason
about the *content* of the debate at all — it only sequences dispatches,
reads the Judge's numeric score back from memory, and applies the
loop-or-converge decision rule. All domain reasoning happens inside the
dispatched worker subagents, which the orchestrator treats as black boxes
that read and write specific memory keys.

### 3. Adversarial Agent Loop
Implemented as an explicit memory-read requirement in the Attacker's own
persona (`.claude/agents/attacker.md`, Step 2): on round N > 1, the
Attacker is instructed to read `defense_round_{N-1}` and
`judge_feedback_{N-1}` *before* writing its new attack. This is what makes
consecutive rounds a genuine back-and-forth rather than three independent
monologues graded afterward — the Attacker's round-2 brief is built in
direct response to what survived round 1.

### 4. Evaluator-Optimizer Loop
The Judge subagent scores each round 1–10 using a hybrid of a deterministic
signal (`engine/tools/analysis.py score_argument` — coverage ratio,
concession ratio, denial penalty) and its own semantic reading of both
texts, explicitly instructed to override the computed number when the
labels don't reflect real argument quality. The Orchestrator reads this
score back and applies the threshold rule mechanically — score honesty
lives in the Judge; the stop/continue decision lives in the Orchestrator.

### 5. Shared Memory Scratchpad
`engine/memory.py` + `engine/memory/memory.json`. The only way any two
agents in a RedTeam Crucible session learn what each other did. Every agent's
persona file states exactly which keys it reads and which it writes —
nothing is implicit.
