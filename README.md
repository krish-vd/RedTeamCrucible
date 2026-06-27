# RedTeam Crucible

RedTeam Crucible is a multi-agent adversarial reasoning system that runs entirely
as native Claude Code subagents and slash commands. Feed it any text, plan,
argument, or idea, and a squad of specialized Claude agents — Attacker,
Defender, Judge, Hardener — attack it, defend it, and loop against each
other in shared memory until a Judge declares it hardened and a final,
sharper version is produced.

No API key. No `anthropic` SDK call anywhere in the runtime path. The
agents are real `.claude/agents/*.md` subagents; the orchestration is a
real `.claude/skills/redteam/SKILL.md` slash command; the only "tools" are
small, deterministic, dependency-light Python CLIs the agents invoke over
Bash. See `CLAUDE.md` for the full constitution and `docs/ARCHITECTURE.md`
/ `docs/PATTERNS.md` for the design rationale.

## Architecture at a glance

```
        /redteam "your argument"
                  │
           ┌──────▼───────┐
           │ ORCHESTRATOR │   (the SKILL.md itself — this Claude Code
           └──────┬───────┘    session sequencing dispatches)
                  │
   ┌──────────────────────────────┐
   │      ADVERSARIAL LOOP        │  max 3 rounds
   │  ATTACKER → DEFENDER → JUDGE │  (Evaluator-Optimizer)
   │  score < threshold? loop     │
   └──────────────┬───────────────┘
                  │ CONVERGE
           ┌──────▼───────┐
           │   HARDENER   │  reads full transcript, writes
           └──────┬───────┘  outputs/redteam_<timestamp>.pdf
                  ▼
        outputs/redteam_*.pdf
```

Full diagram with shared-memory key flow in `docs/ARCHITECTURE.md`.

## Installation

```bash
git clone https://github.com/krish-vd/RedTeamCrucible.git
cd RedTeamCrucible

# Python 3.11+ required (engine/ uses modern type-hint syntax).
# This repo was built and tested against Python 3.14 via Homebrew:
#   brew install python@3.14
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# WeasyPrint (PDF report rendering) needs native libs Homebrew provides:
brew install pango gdk-pixbuf

cp .env.example .env   # optional — only needed for the standalone
                       # automation path described in CLAUDE.md; the
                       # Claude Code subagent path needs no key at all
```

Then open this directory in Claude Code. That's the entire setup.

## Usage

### Inside Claude Code (the real way to run this)

```
/redteam "AI will create more jobs than it destroys"
/redteam "Python is better than Rust for all use cases"
/attack "Remote work increases productivity"
/defend "Startups should raise as much money as possible"
/judge
```

- `/redteam [text]` — full pipeline: Attacker → Defender → Judge (up to 3
  rounds) → Hardener → polished PDF battle report (real charts: score
  progression, per-round attack/defense breakdown) in `outputs/`
- `/attack [text]` — Attacker only, isolated; fastest way to stress-test
  an idea without the full loop
- `/defend [text]` — Defender only; runs a quick internal Attacker pass so
  there's something to respond to, then shows you only the steelmanned
  defense
- `/judge` — scores whatever attack/defense round is currently in memory

All four commands accept long or special-character input — including
pasted code or whole files — via `--from-file`, so a Python module or a
multi-paragraph thesis never has to survive being passed as a raw shell
argument (see "Loop engineering," point 5, below).

### Financial reasoning

The Attacker and Defender personas carry a dedicated set of failure modes
for investment theses, trading arguments, and financial-instrument claims:
what's already priced in, missing time horizons, valuation/narrative
conflation, instrument-specific mechanics (assignment risk, theta decay,
leverage path-dependency), correlation-stability assumptions, and
survivorship bias in comparables. The system never recommends a trade —
it stress-tests the *reasoning* in a thesis, and any report on financial
input carries a fixed, code-level "not investment advice" disclaimer
(`engine/tools/report.py`, independent of what the agent itself writes).

### Via the CLI (session prep + inspection, not agent execution)

The agents themselves only run inside a live Claude Code session — there's
no standalone Python process driving them (see "Loop engineering" below
for why). `main.py` handles the parts that genuinely are plain Python:

```bash
.venv/bin/python3 main.py "Nuclear energy is the only viable path to net zero"
.venv/bin/python3 main.py --rounds 2 --threshold 8 "This business plan will succeed"
.venv/bin/python3 main.py --status        # dump current shared-memory state
.venv/bin/python3 main.py --trace          # render logs/session.log
.venv/bin/python3 main.py --trace --follow # tail it live while /redteam runs
```

## Patterns implemented

- **Orchestrator-Workers** — `.claude/skills/redteam/SKILL.md` plans the
  pipeline and dispatches each specialist subagent via the Task tool,
  without itself reasoning about debate content.
- **Adversarial Agent Loop** — the Attacker's persona requires it to read
  the Defender's *previous* round and the Judge's feedback before writing
  a new attack; the Defender always reads the *current* round's attack.
  Real back-and-forth, not parallel monologues.
- **Evaluator-Optimizer Loop** — the Judge scores each round 1–10 using a
  hybrid of a deterministic coverage/concession signal
  (`engine/tools/analysis.py score_argument`) and its own semantic
  reading, explicitly empowered to override the computed number. Score
  ≥ 7 converges; otherwise the loop repeats (max 3 rounds).
- **Agentic Tool-Use Loop** — every subagent dispatch is Claude Code's
  native tool_use → execute → tool_result loop, no hand-rolled
  reimplementation needed.
- **Shared Memory Scratchpad** — `engine/memory.py`, persisted to
  `engine/memory/memory.json`. The only channel between agents, since
  each subagent dispatch is a fresh, isolated Claude invocation with no
  shared process state.
- **Tool Use for rendering, not just reasoning** — `engine/tools/report.py`
  turns the Hardener's structured session data into real matplotlib
  charts (score progression, per-round attack/defense composition)
  embedded in a styled PDF via WeasyPrint. The Hardener decides *what*
  happened in the debate; the tool decides *how it looks on the page* —
  the same reasoning/mechanics split used everywhere else in this system.

See `docs/PATTERNS.md` for a full deep dive on each pattern, including
*why* it's built this way instead of the more common standalone-Python-
loop version.

## Example output

See `docs/DEMO.md` for a complete annotated walkthrough — real tool output
from `engine/tools/analysis.py`, a full attack brief, a full labeled
defense, the Judge's score computation (reproducible yourself, no Claude
Code needed, since the scoring tool is deterministic), and the Hardener's
final "What Changed" section.

## Loop engineering

The hard problem this project actually solves isn't "make four agents with
different prompts" — that part is easy. It's **turning a non-deterministic,
unbounded conversation between independent LLM calls into a loop that is
guaranteed to terminate, hard to silently break, and auditable after the
fact.** That's loop engineering: every design decision below exists to
constrain a process that would otherwise drift, loop forever, or produce
output nobody can explain.

**1. Termination is a number, not a feeling.** "Keep arguing until it
feels resolved" is not a stopping condition a machine can execute. Every
round produces exactly one number — the Judge's score — and the
Orchestrator's only job is comparing that number to a threshold. There is
no code path where the loop continues because an agent "felt like" another
round was needed, and no code path where it stops because an agent got
tired. `max_rounds` is a hard ceiling regardless of score, so even a Judge
that never converges cannot loop forever.

**2. The loop has memory, but no agent has memory.** Each Attacker,
Defender, and Judge dispatch is a fresh Claude invocation with zero
awareness of any other dispatch — it only knows what it reads out of
`engine/memory.json`. That sounds like a limitation; it's actually what
makes the loop inspectable. Nothing can be silently carried forward
through "context" that you can't see — every fact that crosses a round
boundary is a named, written key (`attack_round_2` reads
`defense_round_1` and `judge_feedback_1` explicitly, because the persona
*requires* it, not because the model happened to remember). You can stop
the loop after any round and reconstruct exactly what every agent knew.

**3. Scoring is hybrid on purpose.** A pure LLM judge is fast to build and
impossible to audit — you get a number with no way to check if it's
measuring what you think. A pure heuristic (`engine/tools/analysis.py
score_argument`) is fully auditable but trivially gameable — label every
rebuttal "REBUTTED" and the coverage ratio maxes out even if every
rebuttal is empty assertion. So the loop runs both: the heuristic produces
an anchor score from objective signals (coverage ratio, concession ratio,
a denial penalty), and the Judge is explicitly instructed to read the
actual text and override that number when the labels lie about quality.
Termination logic reads one final score either way — but that score had
to survive two independent checks to get there.

**4. Adversarial loops need a forced read, or they're not adversarial.**
The naive version of this system runs Attacker and Defender independently
each round and calls it a "debate." It isn't one — it's two monologues
scored after the fact. The actual engineering constraint, encoded directly
in `.claude/agents/attacker.md`, is that round N's Attacker is required to
read `defense_round_{N-1}` and `judge_feedback_{N-1}` *before* writing
anything. Round 2's attack is mechanically forced to respond to what
survived round 1 — the loop only counts as adversarial because that read
is non-optional, not because the prompt says "be adversarial."

**5. Input size is a loop-safety problem too.** Long or special-character
input (a Python file, a multi-paragraph argument) passed as a raw shell
argument risks silent truncation or quote corruption — `engine/memory.py
write <key> --from-file <path>` exists specifically so the loop's input
never depends on a shell correctly round-tripping arbitrary text. A loop
that's bulletproof in its control flow but silently mangles its own input
is not actually bulletproof.

See `docs/PATTERNS.md` for how each of these constraints maps onto a named
multi-agent pattern (Orchestrator-Workers, Evaluator-Optimizer, etc.), and
`docs/ARCHITECTURE.md` for the full memory-key flow across rounds.
