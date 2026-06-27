#!/usr/bin/env python3
"""
engine/tools/report.py

PATTERN: Tool Use — deterministic rendering, not reasoning

The Hardener agent decides WHAT the report says (which attack points
mattered, how to phrase the hardened version, what the verdict means).
This tool decides nothing about content — it only takes structured data
the Hardener hands it and turns it into pixels: a score-progression line
chart, a per-round rebutted/conceded/strengthened bar chart, and a single
styled PDF combining both charts with the Hardener's markdown text.

Why charts are generated as real PNGs (matplotlib) rather than ASCII bars:
a battle report is the artifact a user keeps and shows other people — it
should look like a real analysis document, not a terminal transcript
pasted into markdown. Why PDF (via markdown -> HTML -> WeasyPrint) rather
than leaving it as a .md file: same reason — a PDF has fixed typography,
embeds the chart images directly, and opens the same way on any machine
without needing a markdown renderer installed.

CLI:
    python3 engine/tools/report.py build --session-json /tmp/session.json --out outputs/redteam_171234.pdf

Where session.json has this shape (the Hardener constructs this from
memory.py dump before calling this tool):
{
  "input_summary": "...",
  "max_rounds": 3,
  "rounds": [
    {
      "round": 1,
      "score": 6.5,
      "verdict": "CONTINUE",
      "attack_points": [{"category": "...", "claim": "...", "why_fails": "..."}],
      "defense_points": [{"status": "REBUTTED", "attack_claim": "...", "response": "..."}],
      "resolved": ["..."], "unresolved": ["..."],
      "judge_feedback": "..."
    },
    ...
  ],
  "final_verdict": "CONVERGED at round 2",
  "hardened_markdown": "## Hardened Version\n...\n## What Changed\n...",
  "session_stats": {"rounds_run": 2, "rebutted": 4, "conceded": 2, "strengthened": 1},
  "is_financial": false
}

`is_financial: true` stamps a fixed disclaimer banner at the top of the
PDF ("not investment advice"). This lives here, in code, rather than
relying only on the Hardener remembering to write the line itself —
defense in depth for a claim category where getting the framing wrong
has real consequences.
"""

import argparse
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import markdown as md_lib
from weasyprint import HTML, CSS

OUTPUTS_DIR = (Path(__file__).parent / ".." / ".." / "outputs").resolve()

_STATUS_COLORS = {"REBUTTED": "#2563eb", "CONCEDED": "#dc2626", "STRENGTHENED": "#16a34a"}
_VERDICT_COLOR = {"CONVERGE": "#16a34a", "CONTINUE": "#d97706"}


_BG = "#fafafa"


def _style_axes(ax, fig) -> None:
    fig.patch.set_facecolor(_BG)
    ax.set_facecolor(_BG)
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color("#d1d5db")
    ax.tick_params(colors="#374151", labelsize=8)
    ax.grid(axis="y", color="#e5e7eb", linewidth=0.7, zorder=0)


def _score_chart(rounds: list[dict], threshold: float, out_path: Path) -> None:
    fig, ax = plt.subplots(figsize=(5.0, 3.6), dpi=180)
    xs = [r["round"] for r in rounds]
    ys = [r["score"] for r in rounds]
    colors = [_VERDICT_COLOR.get(r.get("verdict", "CONTINUE"), "#d97706") for r in rounds]

    _style_axes(ax, fig)
    ax.plot(xs, ys, color="#1f2937", linewidth=2.2, zorder=2)
    ax.scatter(xs, ys, c=colors, s=160, zorder=3, edgecolors="white", linewidths=2)
    for x, y in zip(xs, ys):
        ax.annotate(f"{y:.1f}", (x, y), textcoords="offset points", xytext=(0, 12),
                    ha="center", fontsize=10, fontweight="bold", color="#1f2937")

    ax.axhline(threshold, color="#9ca3af", linestyle="--", linewidth=1.3, zorder=1)
    ax.annotate(f"threshold ({threshold})", (xs[-1], threshold),
                textcoords="offset points", xytext=(-4, 6), ha="right", fontsize=8, color="#6b7280")

    pad = 0.6 if len(xs) > 1 else 0.9
    ax.set_xlim(min(xs) - pad, max(xs) + pad)
    ax.set_ylim(0, 11)
    ax.set_xticks(xs)
    ax.set_xticklabels([f"R{x}" for x in xs], fontsize=9)
    ax.set_ylabel("Judge score", fontsize=9, color="#374151")
    ax.yaxis.set_major_locator(mticker.MultipleLocator(2))
    ax.set_title("Score Progression", fontsize=12, fontweight="bold", loc="left", color="#111827", pad=10)
    fig.tight_layout()
    fig.savefig(out_path, facecolor=_BG)
    plt.close(fig)


def _balance_chart(rounds: list[dict], out_path: Path) -> None:
    labels = ["REBUTTED", "CONCEDED", "STRENGTHENED"]
    fig, ax = plt.subplots(figsize=(5.0, 3.6), dpi=180)
    _style_axes(ax, fig)

    xs = [r["round"] for r in rounds]
    bottoms = [0.0] * len(xs)
    for status in labels:
        vals = []
        for r in rounds:
            counts = {"REBUTTED": 0, "CONCEDED": 0, "STRENGTHENED": 0}
            for dp in r.get("defense_points", []):
                s = dp.get("status", "").upper()
                if s in counts:
                    counts[s] += 1
            vals.append(counts[status])
        ax.bar([f"R{x}" for x in xs], vals, bottom=bottoms,
               label=status.capitalize(), color=_STATUS_COLORS[status], width=0.5, zorder=2)
        bottoms = [b + v for b, v in zip(bottoms, vals)]

    ax.set_ylabel("Attack points", fontsize=9, color="#374151")
    ax.set_title("Defense Composition", fontsize=12, fontweight="bold", loc="left", color="#111827", pad=10)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=3, frameon=False, fontsize=8)
    ax.yaxis.set_major_locator(mticker.MaxNLocator(integer=True))
    fig.tight_layout()
    fig.savefig(out_path, facecolor=_BG)
    plt.close(fig)


def _round_section_html(r: dict, is_first: bool = False) -> str:
    attack_rows = "".join(
        f"<tr><td>{i+1}</td><td>{a.get('category','')}</td>"
        f"<td>&ldquo;{a.get('claim','')}&rdquo;</td><td>{a.get('why_fails','')}</td></tr>"
        for i, a in enumerate(r.get("attack_points", []))
    )
    defense_rows = "".join(
        f'<tr><td>{i+1}</td><td><span class="badge badge-{d.get("status","").lower()}">'
        f'{d.get("status","")}</span></td>'
        f"<td>&ldquo;{d.get('attack_claim','')}&rdquo;</td><td>{d.get('response','')}</td></tr>"
        for i, d in enumerate(r.get("defense_points", []))
    )
    resolved = ", ".join(r.get("resolved", [])) or "none"
    unresolved = ", ".join(r.get("unresolved", [])) or "none"
    verdict_class = "verdict-converge" if r.get("verdict") == "CONVERGE" else "verdict-continue"
    block_class = "round-block-first" if is_first else "round-block"

    return f"""
    <div class="{block_class}">
    <h2>Round {r['round']}</h2>
    <h3>The Attack</h3>
    <table>
      <thead><tr><th>#</th><th>Category</th><th>Claim Attacked</th><th>Why It Fails</th></tr></thead>
      <tbody>{attack_rows}</tbody>
    </table>
    <h3>The Defense</h3>
    <table>
      <thead><tr><th>#</th><th>Status</th><th>Attacker's Point</th><th>Response</th></tr></thead>
      <tbody>{defense_rows}</tbody>
    </table>
    <h3>Judge's Verdict</h3>
    <div class="judge-box {verdict_class}">
      <p class="judge-score">Score: {r['score']}/10 &mdash; {r.get('verdict','')}</p>
      <p><strong>Resolved:</strong> {resolved}</p>
      <p><strong>Unresolved:</strong> {unresolved}</p>
      <p class="judge-feedback">{r.get('judge_feedback','')}</p>
    </div>
    </div>
    """


_CSS = """
@page { size: Letter; margin: 1.5cm 1.6cm; }
* { box-sizing: border-box; }
body { font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; color: #111827; font-size: 10.5pt; line-height: 1.45; margin: 0; }

.cover-band { background: #111827; color: white; margin: -1.5cm -1.6cm 16pt -1.6cm; padding: 22pt 1.6cm 18pt 1.6cm; }
.cover-band h1 { font-size: 24pt; margin: 0 0 4pt 0; color: white; letter-spacing: -0.3pt; }
.cover-band .kicker { font-size: 8.5pt; color: #9ca3af; text-transform: uppercase; letter-spacing: 1.2pt; margin: 0 0 6pt 0; }
.cover-band .subtitle { color: #d1d5db; font-size: 11pt; margin: 0; line-height: 1.5; }

h2 { font-size: 14pt; border-bottom: 2px solid #111827; padding-bottom: 3pt; margin-top: 20pt; page-break-after: avoid; }
h3 { font-size: 11.5pt; color: #374151; margin-top: 12pt; margin-bottom: 6pt; page-break-after: avoid; }
table { width: 100%; border-collapse: collapse; margin-bottom: 10pt; font-size: 9pt; page-break-inside: auto; }
tr { page-break-inside: avoid; }
th { background: #111827; color: white; text-align: left; padding: 5pt 7pt; }
td { padding: 5pt 7pt; border-bottom: 1px solid #e5e7eb; vertical-align: top; }
tr:nth-child(even) td { background: #f9fafb; }
.badge { padding: 2pt 6pt; border-radius: 3pt; font-size: 8pt; font-weight: bold; color: white; white-space: nowrap; }
.badge-rebutted { background: #2563eb; }
.badge-conceded { background: #dc2626; }
.badge-strengthened { background: #16a34a; }
.judge-box { border-left: 4px solid #9ca3af; padding: 8pt 12pt; background: #f9fafb; margin-bottom: 8pt; page-break-inside: avoid; }
.judge-box.verdict-converge { border-left-color: #16a34a; }
.judge-box.verdict-continue { border-left-color: #d97706; }
.judge-score { font-weight: bold; font-size: 11pt; margin: 0 0 4pt 0; }
.judge-feedback { color: #374151; font-style: italic; }

.stat-grid { display: flex; gap: 10pt; margin: 0 0 16pt 0; }
.stat-box { flex: 1; background: #1f2937; color: white; padding: 9pt 6pt; border-radius: 5pt; text-align: center; }
.stat-box .stat-value { font-size: 19pt; font-weight: bold; display: block; line-height: 1.1; }
.stat-box .stat-label { font-size: 7.5pt; color: #9ca3af; text-transform: uppercase; letter-spacing: 0.5pt; }

.chart-grid { display: flex; gap: 12pt; margin: 0 0 18pt 0; page-break-inside: avoid; }
.chart-grid .chart-cell { flex: 1; background: #fafafa; border: 1px solid #e5e7eb; border-radius: 6pt; padding: 6pt; }
.chart-grid img { width: 100%; display: block; }

.round-block { page-break-before: always; }
.round-block-first { page-break-before: avoid; }

.final-banner { background: #111827; color: white; padding: 14pt; border-radius: 6pt; margin: 14pt 0; page-break-inside: avoid; }
.final-banner.converged { background: #14532d; }
.final-banner .label { font-size: 9pt; color: #9ca3af; text-transform: uppercase; letter-spacing: 0.5pt; }
.final-banner .value { font-size: 16pt; font-weight: bold; }
hr { border: none; border-top: 1px solid #e5e7eb; margin: 18pt 0; }
.hardened-body { background: #f9fafb; border: 1px solid #e5e7eb; border-radius: 6pt; padding: 14pt 18pt; page-break-inside: auto; }
.hardened-body pre { white-space: pre-wrap; font-family: "SF Mono", Consolas, monospace; font-size: 8.5pt; }
.disclaimer { background: #fef3c7; border: 1px solid #f59e0b; border-radius: 5pt; padding: 8pt 12pt; margin: 0 0 16pt 0; font-size: 9pt; color: #78350f; page-break-inside: avoid; }
"""

_FINANCIAL_DISCLAIMER = (
    "This report stress-tests the reasoning in an argument. It is not "
    "investment advice and is not a recommendation to buy, sell, or hold "
    "any security or instrument. The hardened version below reflects what "
    "survived adversarial scrutiny, not a financial recommendation."
)


def build(session_json_path: str, out_path: str) -> dict:
    data = json.loads(Path(session_json_path).read_text())
    rounds = data["rounds"]
    threshold = data.get("convergence_threshold", 7.0)
    stats = data.get("session_stats", {})

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    chart_dir = out.parent
    score_png = chart_dir / f"_score_chart_{out.stem}.png"
    balance_png = chart_dir / f"_balance_chart_{out.stem}.png"

    _score_chart(rounds, threshold, score_png)
    _balance_chart(rounds, balance_png)

    final_verdict = data.get("final_verdict", "")
    converged = "CONVERGED" in final_verdict.upper()
    banner_class = "converged" if converged else ""

    rounds_html = "".join(_round_section_html(r, is_first=(i == 0)) for i, r in enumerate(rounds))
    hardened_html = md_lib.markdown(data.get("hardened_markdown", ""), extensions=["tables", "fenced_code"])

    stat_boxes = "".join(
        f'<div class="stat-box"><span class="stat-value">{v}</span><span class="stat-label">{k.replace("_"," ")}</span></div>'
        for k, v in stats.items()
    )

    disclaimer_html = (
        f'<div class="disclaimer">&#9888; {_FINANCIAL_DISCLAIMER}</div>'
        if data.get("is_financial") else ""
    )

    html = f"""
    <html><head><meta charset="utf-8"></head><body>

    <div class="cover-band">
      <p class="kicker">Adversarial Reasoning Report</p>
      <h1>RedTeam Crucible &mdash; Battle Report</h1>
      <p class="subtitle">{data.get('input_summary','')}</p>
    </div>

    {disclaimer_html}

    <div class="stat-grid">{stat_boxes}</div>

    <div class="chart-grid">
      <div class="chart-cell"><img src="file://{score_png}"></div>
      <div class="chart-cell"><img src="file://{balance_png}"></div>
    </div>

    {rounds_html}

    <div class="final-banner {banner_class}">
      <div class="label">Final Verdict</div>
      <div class="value">{final_verdict}</div>
    </div>

    <hr>
    <div class="hardened-body">{hardened_html}</div>

    </body></html>
    """

    HTML(string=html).write_pdf(str(out), stylesheets=[CSS(string=_CSS)])
    score_png.unlink(missing_ok=True)
    balance_png.unlink(missing_ok=True)

    return {"status": "success", "result": f"wrote PDF report to {out}"}


def _main() -> int:
    parser = argparse.ArgumentParser(prog="report.py")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("build")
    p1.add_argument("--session-json", required=True)
    p1.add_argument("--out", required=True)
    args = parser.parse_args()

    try:
        out = build(args.session_json, args.out)
    except Exception as e:
        out = {"status": "error", "result": f"report build failed: {e}"}

    print(json.dumps(out, indent=2))
    return 0 if out.get("status") == "success" else 1


if __name__ == "__main__":
    sys.exit(_main())
