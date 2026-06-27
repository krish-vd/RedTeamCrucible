# RedTeam Crucible — Agent Constitution

## What This Project Is

RedTeam Crucible is an adversarial multi-agent system built entirely on native Claude
Code primitives — subagents and skills. It takes any input (text, argument,
plan, decision, code) and runs it through a structured attack → defend →
judge loop until a Judge agent declares it hardened, at which point a
Hardener agent synthesizes everything into a final, bulletproof version.

There is no external LLM API call anywhere in this system. Every "agent" is
a real Claude Code subagent (dispatched via the Task tool from a skill), and
every "tool" the agents use is a real, deterministic Python CLI invoked over
Bash. The reasoning is genuinely Claude's; the scaffolding around it
(memory, scoring, contradiction scanning, fallacy detection, file I/O) is
auditable code, not another opaque model call. This matters: it means
every step of the pipeline is inspectable, reproducible, and runs with zero
API cost or key.

## Agent Roster

| Agent     | Role                                              | Tools (via Bash)                                          | Writes To Memory      |
|-----------|---------------------------------------------------|-------------------------------------------------------------|------------------------|
| Attacker  | Finds every flaw, gap, contradiction, edge case   | `engine/tools/analysis.py {find_contradictions,check_logic}`, `engine/memory.py` | `attack_round_N`      |
| Defender  | Reads Attacker output, responds to each point      | `engine/tools/analysis.py extract_claims`, `engine/memory.py`           | `defense_round_N`     |
| Judge     | Scores the round, decides continue or converge     | `engine/tools/analysis.py {extract_claims,score_argument}`, `engine/memory.py` | `judge_score_N`, `judge_feedback_N` |
| Hardener  | Reads full transcript, produces hardened output + PDF battle report | `engine/memory.py`, `engine/tools/report.py build` | `final_output`        |

Each subagent is defined in `.claude/agents/*.md` with its own persona,
system prompt, and **explicit tool allowlist** — an agent is only ever told
about the Bash invocations relevant to its role (tool gating by convention,
since Claude Code subagents read their own frontmatter `tools:` field).

## Slash Commands

- `/redteam [your text]` — Full pipeline: Attacker → Defender → loop up to 3 rounds → Judge → Hardener → visual PDF battle report (charts + round-by-round tables) in `outputs/`
- `/attack [your text]` — Attacker agent only, isolated
- `/defend [your text]` — Defender agent only, isolated
- `/judge` — Judge reads current memory state and scores the most recent round

## Memory Schema

Shared scratchpad lives at `engine/memory/memory.json`, accessed exclusively
through `engine/memory.py` (`read` / `write` / `list` / `dump` / `reset`).
No agent edits this file directly — always through the CLI, so every write
is timestamped and the file never gets corrupted by a partial edit.

- `input` — original user text
- `current_round` — round number currently in progress
- `attack_round_N` — Attacker output for round N (N = 1, 2, 3)
- `defense_round_N` — Defender output for round N
- `judge_score_N` — Judge's structured JSON score + verdict for round N
- `judge_feedback_N` — Judge's specific feedback for the next round
- `final_output` — Hardener's final bulletproof version
- `session_stats` — rounds run, tool calls, convergence score, time taken

## Coding Conventions

- Python 3.11+, type hints everywhere, stdlib only (no `anthropic` SDK — this
  project intentionally has zero third-party LLM dependencies)
- Every tool CLI prints exactly one JSON object on stdout:
  `{"status": "success" | "error", "result": ...}`
- Tool CLIs exit 0 on success, 1 on error — agents should treat a non-zero
  Bash exit code as a tool failure even if stdout looks plausible
- `outputs/` writes are sandboxed in `engine/tools/files.py` — no path
  traversal outside that directory, even if an agent's prompt is hijacked
- Max loop iterations per agent: governed by Claude Code's own subagent
  turn limits; max adversarial rounds: 3 by default (enforced in `/redteam`
  skill logic, not a config flag, since there's no orchestrator process)

## Pattern Glossary

- **Agentic Tool Loop**: each subagent's own Claude reasoning loop — it
  decides which Bash tool to invoke, reads the JSON result, and continues
  until it has nothing left to verify before writing its memory key
- **Orchestrator-Workers**: the `/redteam` SKILL.md is the orchestrator. It
  doesn't reason about the *content* of the debate — it sequences agent
  dispatches, reads back the Judge's score from memory, and decides whether
  to loop or move to the Hardener
- **Adversarial Loop**: Attacker reads `defense_round_{N-1}` before writing
  `attack_round_N` (for N > 1); Defender always reads `attack_round_N`
  before writing `defense_round_N`. Neither agent is ever blind to the
  other's most recent move
- **Evaluator-Optimizer**: Judge scores 1–10 after each round; score < 7
  loops back to another Attacker/Defender round (max 3 total); score ≥ 7
  converges and dispatches the Hardener
- **Shared Memory Scratchpad**: `engine/memory.py` — the only channel
  through which independently-dispatched subagents exchange state, since
  each subagent invocation has no other shared process memory

## Why No API Key Is Needed

The original design for this kind of system calls `anthropic.Anthropic()`
directly from a Python orchestration loop, running Claude as a library
dependency. RedTeam Crucible instead treats Claude Code itself as the runtime:
slash commands are the orchestrator, subagents are the workers, and Bash
is the tool-execution layer. This is a strictly more idiomatic use of
Claude Code's actual primitives, and it means anyone can clone this repo
and run `/redteam "..."` with zero setup beyond having Claude Code itself.
