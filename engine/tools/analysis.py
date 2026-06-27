#!/usr/bin/env python3
"""
engine/tools/analysis.py

PATTERN: Tool Use (structural scaffolding, not nested LLM calls)

In the original spec, tools like `reasoning_chain` and `steelman` were meant
to be mini Claude API calls nested inside an agent's own Claude API call.
RedTeam Crucible runs without an API key, and more importantly the "agent" calling
this tool already IS a full Claude reasoning process (a Claude Code subagent)
— it doesn't need to call itself recursively to think. What it DOES need is
deterministic scaffolding: a forced enumeration pass, a fallacy checklist, a
rubric that turns "this debate felt pretty good" into an auditable score.

So every tool here is a real, inspectable, non-LLM Python routine. The agent
supplies its own reasoning as structured input; the tool's job is to impose
a discipline on that reasoning so two different invocations of the Attacker
can't silently drift into vagueness. Claude does the thinking; this module
makes the thinking show its work.

All tools return {"status": "success"|"error", "result": ...} per the
RedTeam Crucible tool contract, and are invoked from the CLI as:

    python3 engine/tools/analysis.py extract_claims --text "..." --label attack
    python3 engine/tools/analysis.py check_logic --argument "..."
    python3 engine/tools/analysis.py find_contradictions --text "..." [--strict]
    python3 engine/tools/analysis.py score_argument --attack "..." --defense "..." --round 1
"""

import argparse
import json
import re
import sys

# ── extract_claims ───────────────────────────────────────────────────────────

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")
_BULLET_LINE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")


def extract_claims(text: str, label: str) -> dict:
    """
    Enumerate atomic claims from text. Splits on explicit bullet/numbered
    lines first (treats each as one claim); falls back to sentence
    splitting for prose paragraphs. This is intentionally a dumb, auditable
    segmenter — the agent is responsible for the semantic judgment of what
    each claim MEANS, this tool just guarantees nothing gets silently merged
    or dropped during enumeration.
    """
    lines = [l for l in text.splitlines() if l.strip()]
    claims: list[str] = []

    bullet_lines = [l for l in lines if _BULLET_LINE.match(l)]
    if len(bullet_lines) >= 2:
        for l in lines:
            if _BULLET_LINE.match(l):
                claims.append(_BULLET_LINE.sub("", l).strip())
            elif claims and l.strip():
                # continuation line of the previous bullet
                claims[-1] = (claims[-1] + " " + l.strip()).strip()
    else:
        for para in re.split(r"\n\s*\n", text):
            para = para.strip()
            if not para:
                continue
            for sent in _SENTENCE_SPLIT.split(para):
                sent = sent.strip()
                if len(sent) > 3:
                    claims.append(sent)

    numbered = [{"id": i + 1, "claim": c, "label": label} for i, c in enumerate(claims)]
    return {"status": "success", "result": {"label": label, "count": len(numbered), "claims": numbered}}


# ── find_contradictions ──────────────────────────────────────────────────────

_NEGATION_MARKERS = [
    (r"\balways\b", r"\bnever\b"),
    (r"\bnever\b", r"\balways\b"),
    (r"\ball\b", r"\bnone\b|\bno\b"),
    (r"\bnone\b", r"\ball\b|\bevery\b"),
    (r"\bmust\b", r"\bmay not\b|\bshould not\b|\bcannot\b"),
    (r"\bguarantee[sd]?\b", r"\bno guarantee\b|\bcannot guarantee\b|\bmight not\b"),
    (r"\bincreas(e|es|ed|ing)\b", r"\bdecreas(e|es|ed|ing)\b|\breduc(e|es|ed|ing)\b"),
    (r"\bproven\b", r"\bunproven\b|\bunclear\b|\binconclusive\b"),
]

_HEDGE_WORDS = re.compile(
    r"\b(always|never|all|none|every|guarantee[sd]?|definitely|certainly|"
    r"impossible|undeniably|obviously|clearly|must|cannot fail|100%)\b",
    re.IGNORECASE,
)


def find_contradictions(text: str, strict: bool = False) -> dict:
    """
    Heuristic contradiction + overconfidence scanner. Splits text into
    sentences, then checks each pair for known antonym/negation patterns
    appearing in proximity, and separately flags absolute/hedge-free
    language that the Attacker should target even with no direct
    contradiction (these are "load-bearing absolutes" — single points
    of failure for the whole claim).
    """
    sentences = [s.strip() for s in _SENTENCE_SPLIT.split(text) if s.strip()]
    pairs = []

    for i in range(len(sentences)):
        for j in range(i + 1, len(sentences)):
            a, b = sentences[i], sentences[j]
            for pat_a, pat_b in _NEGATION_MARKERS:
                if re.search(pat_a, a, re.IGNORECASE) and re.search(pat_b, b, re.IGNORECASE):
                    pairs.append({
                        "sentence_a": a, "sentence_b": b,
                        "reason": f"possible tension between '{pat_a}' and '{pat_b}' patterns",
                    })
                if strict and re.search(pat_a, b, re.IGNORECASE) and re.search(pat_b, a, re.IGNORECASE):
                    pairs.append({
                        "sentence_a": b, "sentence_b": a,
                        "reason": f"possible tension between '{pat_a}' and '{pat_b}' patterns (reverse order)",
                    })

    absolutes = []
    for s in sentences:
        hits = _HEDGE_WORDS.findall(s)
        if hits:
            absolutes.append({"sentence": s, "absolute_terms": list(set(h.lower() for h in hits))})

    return {
        "status": "success",
        "result": {
            "contradiction_pairs": pairs,
            "unqualified_absolutes": absolutes,
            "note": "Heuristic scan only — confirm each pair manually before citing as an attack point.",
        },
    }


# ── check_logic ───────────────────────────────────────────────────────────────

_FALLACY_PATTERNS = {
    "ad_hominem": re.compile(r"\b(you('re| are) (just|only|simply)|idiot|stupid|fool(ish)?|because (you|he|she|they) (is|are|'re))\b", re.IGNORECASE),
    "false_dichotomy": re.compile(r"\b(either .+ or|the only (two )?(options?|choices?) (are|is)|no other (way|option|choice))\b", re.IGNORECASE),
    "slippery_slope": re.compile(r"\b(will (inevitably|eventually) lead to|next thing you know|before long, .* will|a slippery slope)\b", re.IGNORECASE),
    "appeal_to_authority": re.compile(r"\b(experts? (agree|say|believe)|studies show|everyone knows|it is widely (accepted|believed))\b", re.IGNORECASE),
    "circular_reasoning": re.compile(r"\b(because it is|by definition|simply because|true because it'?s true)\b", re.IGNORECASE),
    "hasty_generalization": re.compile(r"\b(all .+ (are|do|will)|every single|always happens|never happens)\b", re.IGNORECASE),
    "strawman": re.compile(r"\b(so you'?re saying|what (you'?re|they'?re) really saying is|claims that .+ when (in fact|really))\b", re.IGNORECASE),
    "appeal_to_emotion": re.compile(r"\b(think of the (children|victims)|how (could|dare) you|imagine if)\b", re.IGNORECASE),
    "false_cause": re.compile(r"\b(caused by|because of .+ (therefore|thus|so)|after .+ therefore)\b", re.IGNORECASE),
    "no_true_scotsman": re.compile(r"\b(no (real|true) .+ would|isn'?t a (real|true))\b", re.IGNORECASE),
}

_FALLACY_EXPLANATIONS = {
    "ad_hominem": "Attacks the source/person rather than the argument's substance.",
    "false_dichotomy": "Presents only two options when more exist.",
    "slippery_slope": "Asserts an extreme escalation without justifying each intermediate step.",
    "appeal_to_authority": "Treats an unspecified consensus as proof rather than as evidence requiring its own scrutiny.",
    "circular_reasoning": "The conclusion is assumed in the premise.",
    "hasty_generalization": "Draws a universal claim from limited or unstated evidence.",
    "strawman": "Reframes the opposing position into a weaker version before attacking it.",
    "appeal_to_emotion": "Substitutes emotional pressure for logical support.",
    "false_cause": "Infers causation from correlation or sequence alone.",
    "no_true_scotsman": "Redefines a category to exclude inconvenient counterexamples.",
}


def check_logic(argument: str) -> dict:
    found = []
    for name, pattern in _FALLACY_PATTERNS.items():
        for m in pattern.finditer(argument):
            snippet = argument[max(0, m.start() - 40):m.end() + 40].strip()
            found.append({
                "fallacy": name,
                "matched_text": m.group(0),
                "context": f"...{snippet}...",
                "explanation": _FALLACY_EXPLANATIONS[name],
            })
    return {
        "status": "success",
        "result": {
            "fallacies_found": found,
            "count": len(found),
            "note": "Pattern-matched candidates only — verify each is a genuine fallacy in context, not just a matching phrase.",
        },
    }


# ── score_argument ───────────────────────────────────────────────────────────

def score_argument(attack_text: str, defense_text: str, round_number: int) -> dict:
    """
    Deterministic rubric scaffold for the Judge. This does NOT replace the
    Judge's own semantic judgment of who won which point — it computes
    objective signals (coverage ratio, concession ratio, hedge density)
    that the Judge should weigh alongside its own reading, and reports
    them transparently so the score isn't a black box.
    """
    attack_claims = extract_claims(attack_text, "attack")["result"]["claims"]
    n_attack_points = max(len(attack_claims), 1)

    rebutted = len(re.findall(r"\bREBUTTED\b", defense_text, re.IGNORECASE))
    conceded = len(re.findall(r"\bCONCEDED\b", defense_text, re.IGNORECASE))
    strengthened = len(re.findall(r"\bSTRENGTHENED\b", defense_text, re.IGNORECASE))
    labeled_responses = rebutted + conceded + strengthened

    coverage_ratio = min(labeled_responses / n_attack_points, 1.0) if n_attack_points else 0.0
    concession_ratio = (conceded / labeled_responses) if labeled_responses else 0.0

    # Coverage drives the base score; healthy (non-zero, non-total) concession
    # ratio is rewarded as intellectual honesty per the constitution, while
    # zero concessions on a heavy attack is penalized as likely denial.
    base = 1.0 + coverage_ratio * 7.0
    honesty_bonus = 1.0 if 0.05 <= concession_ratio <= 0.6 else 0.0
    denial_penalty = 1.0 if (labeled_responses >= 3 and conceded == 0) else 0.0

    raw_score = base + honesty_bonus - denial_penalty
    score = round(max(1.0, min(10.0, raw_score)), 1)
    verdict = "CONVERGE" if score >= 7.0 else "CONTINUE"

    return {
        "status": "success",
        "result": {
            "round": round_number,
            "score": score,
            "verdict": verdict,
            "signals": {
                "attack_points_detected": n_attack_points,
                "labeled_responses_detected": labeled_responses,
                "coverage_ratio": round(coverage_ratio, 2),
                "rebutted": rebutted,
                "conceded": conceded,
                "strengthened": strengthened,
                "concession_ratio": round(concession_ratio, 2),
                "honesty_bonus_applied": bool(honesty_bonus),
                "denial_penalty_applied": bool(denial_penalty),
            },
            "note": (
                "Quantitative signals only. The Judge agent must still read both "
                "texts and override this score if the labels don't reflect actual "
                "argument quality (e.g. mislabeled or superficial responses)."
            ),
        },
    }


# ── CLI ───────────────────────────────────────────────────────────────────────

def _main() -> int:
    parser = argparse.ArgumentParser(prog="analysis.py")
    sub = parser.add_subparsers(dest="tool", required=True)

    p1 = sub.add_parser("extract_claims")
    p1.add_argument("--text", required=True)
    p1.add_argument("--label", required=True, choices=["attack", "defense"])

    p2 = sub.add_parser("find_contradictions")
    p2.add_argument("--text", required=True)
    p2.add_argument("--strict", action="store_true")

    p3 = sub.add_parser("check_logic")
    p3.add_argument("--argument", required=True)

    p4 = sub.add_parser("score_argument")
    p4.add_argument("--attack", required=True)
    p4.add_argument("--defense", required=True)
    p4.add_argument("--round", required=True, type=int)

    args = parser.parse_args()

    try:
        if args.tool == "extract_claims":
            out = extract_claims(args.text, args.label)
        elif args.tool == "find_contradictions":
            out = find_contradictions(args.text, args.strict)
        elif args.tool == "check_logic":
            out = check_logic(args.argument)
        elif args.tool == "score_argument":
            out = score_argument(args.attack, args.defense, args.round)
        else:
            out = {"status": "error", "result": f"unknown tool {args.tool}"}
    except Exception as e:
        out = {"status": "error", "result": f"tool execution failed: {e}"}

    print(json.dumps(out, indent=2))
    return 0 if out.get("status") == "success" else 1


if __name__ == "__main__":
    sys.exit(_main())
