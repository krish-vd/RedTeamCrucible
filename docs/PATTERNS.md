# RedTeam Crucible — Pattern Deep Dive

Each section below names the pattern, where it lives in this codebase, and
— critically — *why* it's implemented this way rather than the more common
"one Python loop calling the Anthropic API directly" version. If you've
seen agent architecture diagrams before, the shapes here will look
familiar; what's different is that every box in the diagram is a real,
runnable Claude Code primitive, not a stand-in for one.

---

## 1. Agentic Tool-Use Loop

**Canonical form:**
```
call model with tools → model emits tool_use → execute tool →
feed tool_result back → call model again → repeat until end_turn
```

**Where it lives:** every `.claude/agents/*.md` persona, run by Claude
Code's own subagent execution engine.

**How RedTeam Crucible implements it:** each agent's persona file (e.g.
`.claude/agents/attacker.md`) declares an explicit `tools: Bash, Read`
allowlist and a process the agent follows: read memory, run an analysis
tool, read the JSON result, reason about it, possibly run another tool,
then write its conclusion to memory. That *is* the tool-use loop —
Claude Code is already running it for every subagent dispatch; RedTeam Crucible
doesn't need to reimplement `while stop_reason == "tool_use"` in Python
because that loop is what a subagent dispatch already is.

**Why not hand-roll it:** a hand-rolled loop in `engine/loop.py` would
duplicate logic Claude Code already executes correctly, introduce a second
place bugs in turn-taking or context management could hide, and — the
practical reason — would need a direct Anthropic API key to run at all.
Treating the subagent dispatch itself as the loop means zero duplicated
infrastructure and zero additional dependency.

---

## 2. Orchestrator-Workers

**Canonical form:** one coordinator plans a pipeline and dispatches
specialized workers, aggregating their outputs without doing their
domain-specific reasoning itself.

**Where it lives:** `.claude/skills/redteam/SKILL.md`.

**How RedTeam Crucible implements it:** the skill file IS the orchestrator —
when a user runs `/redteam "..."`, the *currently running* Claude Code
session reads the skill's instructions and executes them: initialize
memory, dispatch `attacker` via the Task tool, dispatch `defender`, dispatch
`judge`, read the score back, decide whether to loop, eventually dispatch
`hardener`. The orchestrator's only domain knowledge is the loop-control
rule (`score >= threshold → stop`) — it never reads or evaluates the
actual attack/defense content itself. That judgment is fully delegated.

**Why this split matters:** it keeps the *evaluation* of debate quality
in exactly one place (the Judge), so the loop-control logic in the
orchestrator stays trivial and auditable — "read a number, compare to a
threshold" — instead of accumulating ad hoc judgment calls about whether
a round was "good enough" scattered across the pipeline.

---

## 3. Adversarial Agent Loop

**Canonical form:** two agents with opposing objectives genuinely respond
to each other's *current* output, not to a fixed snapshot of the original
problem — each round should look different from the last because each
side adapted.

**Where it lives:** `.claude/agents/attacker.md` Step 2, and the
`/redteam` skill's per-round dispatch instructions.

**How RedTeam Crucible implements it:** the Attacker's own persona requires it —
on every round after the first — to read `defense_round_{N-1}` and
`judge_feedback_{N-1}` from shared memory *before* writing its new attack.
This means round 2's attack brief is mechanically required to engage with
what survived round 1, not just restate round 1's points with different
wording. The Defender, symmetrically, always reads the *current* round's
attack before writing its defense — it never defends against a stale or
hypothetical attack.

**Why this is harder than it looks:** without the explicit memory-read
requirement baked into the persona (rather than left to the orchestrator's
discretion), it's easy to accidentally build three independent
Attacker/Defender pairs that each look locally coherent but never actually
build on each other — the debate equivalent of three separate first drafts
instead of one document going through three rounds of real revision.

---

## 4. Evaluator-Optimizer Loop

**Canonical form:** an evaluator scores output against a rubric; if the
score is below threshold, the system loops back for another optimization
pass; once above threshold, it stops and finalizes.

**Where it lives:** `.claude/agents/judge.md` + the per-round score-check
in `.claude/skills/redteam/SKILL.md` Step 1.6–1.8.

**How RedTeam Crucible implements it:** `engine/tools/analysis.py
score_argument` provides a deterministic anchor score from objective
signals (what fraction of attack points got *any* labeled response, what
fraction were honestly conceded vs. blanket-rebutted). The Judge subagent
is explicitly instructed to treat this as a starting point, not a verdict
— it reads both texts itself and can override the number if the labels
don't reflect real quality (e.g., a "REBUTTED" that's actually just
asserting the opposite without evidence). The Orchestrator then applies
the mechanical threshold rule against whatever final score the Judge
writes.

**Why hybrid scoring, not pure LLM judgment or pure heuristic:** a pure
heuristic score is gameable — label everything REBUTTED and the coverage
ratio looks perfect even if every rebuttal is empty assertion. A pure LLM
score with no structural signal is harder to audit and more prone to drift
across runs. Combining them means the Judge's number is both grounded in
something inspectable and still capable of correctly penalizing
superficial-but-well-labeled responses.

---

## 5. Shared Memory Scratchpad

**Canonical form:** a structured store that every agent in a multi-agent
system can read and write, serving as the only communication channel
between agents that otherwise share no process state.

**Where it lives:** `engine/memory.py`, persisted to
`engine/memory/memory.json`.

**How RedTeam Crucible implements it:** every subagent dispatch is a genuinely
separate Claude invocation — there is no shared Python object, no shared
conversation history, nothing. The *only* way the Defender knows what the
Attacker wrote is by running `python3 engine/memory.py read
attack_round_N` and getting back whatever the Attacker most recently
wrote to that exact key. This is stricter than it sounds: it forces every
cross-agent dependency in the system to be a named, written-down memory
key (documented in `CLAUDE.md`'s Memory Schema section) rather than an
implicit assumption about what context "must" have carried over.

**Why a file, not in-process state:** because there is no shared process.
Claude Code subagents are dispatched and torn down independently; the
file is the only thing that outlives a single dispatch. This also gives
the system a useful side effect for free: `engine/memory/memory.json` is
always a complete, inspectable record of exactly what every agent in the
session has seen and produced, viewable at any point mid-run with `python3
engine/memory.py dump`.
