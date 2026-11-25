"""One three-panel figure per contextualizer LLM, straight from cpas_scores.json. No API cost.

Every run directory under experiments/results/ that holds a cpas_scores.json gets a
figure, so a new sweep row needs no edit here. Axes are fixed across models (CPAS 0-5,
hallucination 0-100%) so the figures can be flipped through and compared by eye.

  (a) CPAS by tier and persona   — does context (tier C) help this model, for whom?
  (b) tier-C rubric dimensions   — where the score comes from (D / C / A / R)
  (c) tier-C hallucination rate  — what the lambda*H penalty takes back

Run: conda run -n xai python scripts/make_model_figures.py
"""
from __future__ import annotations

import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from figstyle import PALETTE, FigureStyle, apply_publication_style, finalize_figure, plt

from caie import PERSONA_LABEL

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "experiments" / "results"
OUT = ROOT / "docs" / "figures" / "per_model"

PERSONAS = ["operator", "data_scientist", "regulator"]
PERSONA_LABELS = [PERSONA_LABEL[p].replace(" ", "\n") for p in PERSONAS]
PERSONA_COLORS = [PALETTE["blue_main"], PALETTE["teal"], PALETTE["violet"]]
# Tier C is the proposed system (blue); A and B are the baselines it is compared against.
TIERS = {"A": ("A: alert only", PALETTE["neutral"]),
         "B": ("B: + SHAP", PALETTE["red_2"]),
         "C": ("C: + grid context", PALETTE["blue_main"])}
# Names as presented (deliverales deck, CPAS slide). The judge prompt calls D "Diagnostic
# accuracy" but scores it as grounding (D39), so "Domain grounding" is the accurate label.
DIMS = {"D": "Domain\ngrounding", "C": "Cascading\nimpact", "A": "Actionability",
        "R": "Role\nresonance"}
LAMBDA = 2.0  # pre-registered hallucination penalty; raw score = cpas + LAMBDA * H
BAR = dict(edgecolor=PALETTE["ink"], linewidth=1.2)


def mean(rows, key, **where):
    """Mean of `key` over the rows matching every field=value in `where`."""
    vals = [r[key] for r in rows if all(r[k] == v for k, v in where.items())]
    return st.mean(vals)


def grouped_bars(ax, series, group_labels):
    """series: list of (legend label, color, one value per group)."""
    width = 0.8 / len(series)
    for i, (label, color, values) in enumerate(series):
        offset = (i - (len(series) - 1) / 2) * width
        ax.bar([g + offset for g in range(len(group_labels))], values, width,
               color=color, label=label, **BAR)
    ax.set_xticks(range(len(group_labels)))
    ax.set_xticklabels(group_labels)
    ax.grid(alpha=0.3, axis="y")
    ax.set_axisbelow(True)


def make_figure(scores: dict) -> list[Path]:
    rows, threshold = scores["rows"], scores["threshold"]
    tier_c = [r for r in rows if r["tier"] == "C"]
    cpas_c = st.mean(r["cpas"] for r in tier_c)
    h_rate = 100 * st.mean(r["H"] for r in tier_c)
    pass_rate = 100 * st.mean((r["cpas"] + LAMBDA * r["H"]) >= threshold for r in tier_c)

    fig, (ax_tier, ax_dim, ax_h) = plt.subplots(
        1, 3, figsize=(19, 5.6), gridspec_kw={"width_ratios": [3, 4, 2]})

    grouped_bars(ax_tier, [(label, color, [mean(rows, "cpas", tier=t, persona=p)
                                           for p in PERSONAS])
                           for t, (label, color) in TIERS.items()], PERSONA_LABELS)
    ax_tier.axhline(threshold, color=PALETTE["mute"], ls=":", lw=1.5)
    ax_tier.set(ylim=(0, 5), ylabel="CPAS", title="(a) CPAS by tier")
    ax_tier.legend(fontsize=11, loc="upper center", ncol=3, columnspacing=0.8,
                   handlelength=1.2, bbox_to_anchor=(0.5, 1.0))

    grouped_bars(ax_dim, [(label.replace("\n", " "), color,
                           [mean(tier_c, d, persona=p) for d in DIMS])
                          for p, label, color in zip(PERSONAS, PERSONA_LABELS, PERSONA_COLORS)],
                 list(DIMS.values()))
    ax_dim.set(ylim=(0, 5.9), yticks=range(6), ylabel="judge score (1-5)",
               title="(b) Tier C: rubric dimensions")
    ax_dim.legend(fontsize=11, loc="upper center", ncol=3, columnspacing=0.8,
                  handlelength=1.2)

    h_by_persona = [100 * mean(tier_c, "H", persona=p) for p in PERSONAS]
    ax_h.bar(range(3), h_by_persona, 0.6, color=PALETTE["red_strong"], **BAR)
    for x, v in enumerate(h_by_persona):
        ax_h.annotate(f"{v:.0f}%", (x, v + 2), ha="center", fontsize=12)
    ax_h.set_xticks(range(3))
    ax_h.set_xticklabels(PERSONA_LABELS)
    ax_h.set(ylim=(0, 100), ylabel="narratives with a hallucination (%)",
             title="(c) Tier C: hallucination")
    ax_h.grid(alpha=0.3, axis="y")
    ax_h.set_axisbelow(True)

    fig.suptitle(f"Contextualizer LLM: {scores['synth_model']}     "
                 f"tier-C CPAS {cpas_c:.2f}  |  hallucination {h_rate:.0f}%  |  "
                 f"pass {pass_rate:.0f}%", fontsize=17, fontweight="bold")
    return finalize_figure(fig, OUT / f"model_{scores['run_tag']}", pad=1.2)


def main() -> None:
    apply_publication_style(FigureStyle(font_size=13, axes_linewidth=2.0))
    # ponytail: skips "_"-prefixed dirs (the legacy 15-scenario run has a different design)
    paths = sorted(p for p in RESULTS.glob("*/cpas_scores.json")
                   if not p.parent.name.startswith("_"))
    if not paths:
        sys.exit(f"no cpas_scores.json found under {RESULTS}")
    for path in paths:
        try:
            scores = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError) as err:
            sys.exit(f"cannot read {path}: {err}")
        # 30 scenarios x 3 personas x 3 tiers; a short file means an unfinished judging run
        assert len(scores["rows"]) == 270, f"{path}: {len(scores['rows'])} rows, expected 270"
        written = make_figure(scores)
        print("  " + ", ".join(str(w.relative_to(ROOT)) for w in written))


if __name__ == "__main__":
    main()
