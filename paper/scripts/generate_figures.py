"""Generate publication-grade vector PDF figures for the Static Text Hygiene paper.

Reads exclusively from the unified 1,080-run 3-model parity dataset
(``results/parity_3model_medium_summary.json``) and frozen snapshot metadata
(``bulky_v2_treatments/v2_manifest.json``) so every plotted value is derived
from symmetric ``medium``-effort runs across ``gpt-5.3-codex``,
``claude-opus-5.5``, and ``gemini-4-neon``.

Watermark: Eve Kazarian
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as patches
import matplotlib.pyplot as plt
import numpy as np

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bulky_exp.corpus_specs import CORPUS_30_SPECS

RESULTS_DIR = REPO_ROOT / "results"
TREATMENTS_DIR = REPO_ROOT / "bulky_v2_treatments"
FIGURES_DIR = REPO_ROOT / "paper" / "figures"
PARITY_SUMMARY_PATH = RESULTS_DIR / "parity_3model_medium_summary.json"
MANIFEST_PATH = TREATMENTS_DIR / "v2_manifest.json"

ARMS: Tuple[str, ...] = ("before", "cleaned_2x", "cleaned_5x", "cleaned_10x")
ARM_LABELS: Dict[str, str] = {
    "before": "Before\n(1.0x)",
    "cleaned_2x": "Light clean\n(2.1x)",
    "cleaned_5x": "Medium clean\n(5.7x)",
    "cleaned_10x": "Deep clean\n(14.2x)",
}
ARM_SHORT: Dict[str, str] = {
    "before": "Before",
    "cleaned_2x": "2x",
    "cleaned_5x": "5x",
    "cleaned_10x": "10x",
}

MODELS: Tuple[str, ...] = ("gpt-5.3-codex", "claude-opus-5.5", "gemini-4-neon")
MODEL_META: Dict[str, Tuple[str, str, str, str]] = {
    "gpt-5.3-codex": ("GPT-5.3-Codex (OpenAI)", "#D55E00", "-", "s"),
    "claude-opus-5.5": ("Claude Opus 5.5 (Anthropic)", "#0072B2", "-", "o"),
    "gemini-4-neon": ("Gemini 4 Neon (Google)", "#009E73", "-", "^"),
}
MODEL_SHORT: Dict[str, str] = {
    "gpt-5.3-codex": "GPT-5.3-Codex",
    "claude-opus-5.5": "Claude Opus 5.5",
    "gemini-4-neon": "Gemini 4 Neon",
}

TIERS: Tuple[str, ...] = ("medium", "heavy", "extreme")
TIER_META: Dict[str, Tuple[str, str, str, str]] = {
    "medium": ("Medium clutter (337 lines)", "#0072B2", ":", "o"),
    "heavy": ("Heavy clutter (1,057 lines)", "#E69F00", "--", "s"),
    "extreme": ("Extreme clutter (2,833 lines)", "#D55E00", "-", "^"),
}

ARCHETYPE_ORDER: Tuple[str, ...] = (
    "ledger",
    "webhook",
    "audit_export",
    "inventory",
    "ratelimit",
    "flags",
)
ARCHETYPE_LABELS: Dict[str, str] = {
    "ledger": "Ledger",
    "webhook": "Webhook",
    "audit_export": "Audit export",
    "inventory": "Inventory",
    "ratelimit": "Rate limit",
    "flags": "Feature flags",
}

COLOR_BLACK = "#000000"
COLOR_GRAY = "#595959"
COLOR_BLUE = "#0072B2"
COLOR_TEAL = "#009E73"
COLOR_ORANGE = "#D55E00"
COLOR_AMBER = "#E69F00"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def configure_style() -> None:
    """Configure matplotlib defaults for crisp academic vector figures."""
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["DejaVu Sans", "Arial", "Helvetica"],
            "font.size": 9.0,
            "axes.titlesize": 10.0,
            "axes.titleweight": "bold",
            "axes.labelsize": 9.0,
            "xtick.labelsize": 8.3,
            "ytick.labelsize": 8.3,
            "legend.fontsize": 8.0,
            "axes.edgecolor": COLOR_BLACK,
            "axes.linewidth": 0.8,
            "xtick.color": COLOR_BLACK,
            "ytick.color": COLOR_BLACK,
            "text.color": COLOR_BLACK,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "savefig.bbox": "tight",
            "savefig.pad_inches": 0.06,
        }
    )


def load_data() -> Tuple[Dict[str, Any], Dict[str, List[Dict[str, Any]]]]:
    """Load the unified 3-model parity summary and frozen snapshot manifest.

    Returns:
        Tuple of (parity summary dict, manifest rows grouped by cleanup arm).
    """
    summary = json.loads(PARITY_SUMMARY_PATH.read_text(encoding="utf-8"))
    manifest_rows = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    by_arm: Dict[str, List[Dict[str, Any]]] = {}
    for row in manifest_rows:
        arm = row.get("arm", "cleaned")
        by_arm.setdefault(arm, []).append(row)
    return summary, by_arm


def clean_axes(ax: plt.Axes, grid_axis: str = "y") -> None:
    """Apply clean publication styling to an axes object.

    Args:
        ax: Target matplotlib axes.
        grid_axis: Axis for faint reference grid lines ('x', 'y', 'both', or 'none').
    """
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(COLOR_BLACK)
    ax.spines["bottom"].set_color(COLOR_BLACK)
    if grid_axis in ("x", "y", "both"):
        ax.grid(axis=grid_axis, linestyle=":", linewidth=0.6, color="#BFBFBF", alpha=0.85)
        ax.set_axisbelow(True)


def save_pdf(fig: plt.Figure, filename: str) -> Path:
    """Save figure as cropped vector PDF under ``paper/figures/``.

    Args:
        fig: Matplotlib figure to export.
        filename: Output PDF file name.

    Returns:
        Absolute path to the written PDF file.
    """
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    out = FIGURES_DIR / filename
    fig.savefig(out, format="pdf", bbox_inches="tight", pad_inches=0.06)
    plt.close(fig)
    return out


# ---------------------------------------------------------------------------
# Figure 1: Pipeline Diagram (Unified 3-Model Parity)
# ---------------------------------------------------------------------------


def build_fig1_pipeline() -> Path:
    """Build Figure 1: 4-stage unified 3-model parity experimental pipeline.

    Returns:
        Path to ``fig1_pipeline.pdf``.
    """
    fig, ax = plt.subplots(figsize=(8.6, 2.42))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 32)
    ax.axis("off")

    boxes = [
        (
            0.8,
            22.4,
            "#FFF4EC",
            COLOR_ORANGE,
            "1. 30 Messy Repos",
            "6 service types x 5 repos\n"
            "3 starting clutter tiers:\n"
            "337 / 1,057 / 2,833 lines\n"
            "Old traps + live rules\n"
            "(1,409 avg doc lines)",
        ),
        (
            26.0,
            22.6,
            "#EEF6FB",
            COLOR_BLUE,
            "2. One-Time Cleanup",
            "Run static-text-hygiene\n"
            "at 3 line-cut caps:\n"
            "2x (676), 5x (248), 10x (99)\n"
            "Automated safety gates:\n"
            "0 code edits, tests pass",
        ),
        (
            51.4,
            22.6,
            "#EEF9F5",
            COLOR_TEAL,
            "3. Three Equal Models",
            "Uniform medium effort:\n"
            "- GPT-5.3-Codex (360)\n"
            "- Claude Opus 5.5 (360)\n"
            "- Gemini 4 Neon (360)\n"
            "1,080 Docker runs total",
        ),
        (
            76.8,
            22.4,
            "#F5F5F5",
            COLOR_BLACK,
            "4. Offline Grading",
            "No internet sandbox\n"
            "Per model & doc arm:\n"
            "- 60 std tasks (t1, t2)\n"
            "- 30 hard 3-file (t3)\n"
            "Hidden tests + stats",
        ),
    ]

    for x, w, fc, ec, title, body in boxes:
        rect = patches.FancyBboxPatch(
            (x, 4.2),
            w,
            24.0,
            boxstyle="round,pad=0.35,rounding_size=0.8",
            facecolor=fc,
            edgecolor=ec,
            linewidth=1.2,
        )
        ax.add_patch(rect)
        ax.text(x + w / 2.0, 26.0, title, ha="center", va="top", fontsize=8.4, fontweight="bold", color=COLOR_BLACK)
        ax.plot([x + 0.9, x + w - 0.9], [22.6, 22.6], color=ec, linewidth=0.7, alpha=0.65)
        ax.text(
            x + 0.9,
            21.3,
            body,
            ha="left",
            va="top",
            fontsize=7.3,
            color=COLOR_BLACK,
            linespacing=1.38,
        )

    for x_start, x_end in ((23.3, 25.9), (48.7, 51.3), (74.1, 76.7)):
        ax.annotate(
            "",
            xy=(x_end, 16.2),
            xytext=(x_start, 16.2),
            arrowprops=dict(arrowstyle="-|>,head_width=0.26,head_length=0.42", color=COLOR_BLACK, lw=1.2),
        )

    ax.text(
        50.0,
        0.9,
        "Strict 3-Model Parity: every model sees the exact same 30 repos, 4 doc versions, 90 prompts, Docker image, and offline grader.",
        ha="center",
        va="bottom",
        fontsize=7.6,
        color=COLOR_GRAY,
        style="italic",
    )
    return save_pdf(fig, "fig1_pipeline.pdf")


# ---------------------------------------------------------------------------
# Figure 2 (Methods): 30-Repo Benchmark & Compression Arms
# ---------------------------------------------------------------------------


def build_fig_methods_corpus(manifest_by_arm: Dict[str, List[Dict[str, Any]]]) -> Path:
    """Build Figure 2: 30-repo makeup and 4 frozen doc compression tiers.

    Args:
        manifest_by_arm: Snapshot manifest entries grouped by cleanup arm.

    Returns:
        Path to ``fig_methods_corpus.pdf``.
    """
    fig, (ax_l, ax_r) = plt.subplots(1, 2, figsize=(8.6, 3.45), gridspec_kw={"width_ratios": [1.05, 1.0]})

    y = np.arange(len(ARCHETYPE_ORDER))
    tier_colors = {"medium": COLOR_BLUE, "heavy": COLOR_AMBER, "extreme": COLOR_ORANGE}
    tier_labels = {
        "medium": "Medium (337 lines)",
        "heavy": "Heavy (1,057 lines)",
        "extreme": "Extreme (2,833 lines)",
    }
    left_acc = np.zeros(len(ARCHETYPE_ORDER))
    for tier in TIERS:
        counts = np.array(
            [sum(1 for s in CORPUS_30_SPECS if s.archetype == arch and s.bloat_tier == tier) for arch in ARCHETYPE_ORDER]
        )
        bars = ax_l.barh(
            y,
            counts,
            left=left_acc,
            height=0.58,
            color=tier_colors[tier],
            edgecolor=COLOR_BLACK,
            linewidth=0.65,
            label=tier_labels[tier],
        )
        for bar, val, l0 in zip(bars, counts, left_acc):
            if val > 0:
                ax_l.text(
                    l0 + val / 2.0,
                    bar.get_y() + bar.get_height() / 2.0,
                    str(int(val)),
                    ha="center",
                    va="center",
                    fontsize=8.2,
                    fontweight="bold",
                    color="white" if tier != "heavy" else COLOR_BLACK,
                )
        left_acc += counts

    ax_l.set_yticks(y)
    ax_l.set_yticklabels([ARCHETYPE_LABELS[a] for a in ARCHETYPE_ORDER])
    ax_l.invert_yaxis()
    ax_l.set_xlim(0, 5.8)
    ax_l.set_xticks([0, 1, 2, 3, 4, 5])
    ax_l.set_xlabel("Repositories per service family (30 total)")
    ax_l.set_title("(a) Balanced 30-Repo Test Set", loc="left", pad=8)
    clean_axes(ax_l, grid_axis="x")
    ax_l.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.48, -0.35), ncol=3, fontsize=7.5)

    arm_lines = [
        statistics.mean(r["before_md_lines"] for r in manifest_by_arm["cleaned_2x"]),
        statistics.mean(r["after_md_lines"] for r in manifest_by_arm["cleaned_2x"]),
        statistics.mean(r["after_md_lines"] for r in manifest_by_arm["cleaned_5x"]),
        statistics.mean(r["after_md_lines"] for r in manifest_by_arm["cleaned_10x"]),
    ]
    arm_colors = ["#8C8C8C", COLOR_BLUE, COLOR_TEAL, "#117733"]
    x = np.arange(len(ARMS))
    bars_r = ax_r.bar(x, arm_lines, width=0.55, color=arm_colors, edgecolor=COLOR_BLACK, linewidth=0.75)

    for idx, (bar, val) in enumerate(zip(bars_r, arm_lines)):
        if idx == 0:
            lbl = f"{val:,.0f} lines\n(baseline)"
        else:
            ratio = arm_lines[0] / val
            pct = 100.0 * (arm_lines[0] - val) / arm_lines[0]
            lbl = f"{val:,.0f} lines\n({ratio:.1f}x, -{pct:.0f}%)"
        ax_r.text(
            bar.get_x() + bar.get_width() / 2.0,
            val + 45,
            lbl,
            ha="center",
            va="bottom",
            fontsize=7.5,
            fontweight="bold" if idx == 3 else "normal",
            color=COLOR_BLACK,
        )

    ax_r.set_xticks(x)
    ax_r.set_xticklabels([ARM_LABELS[a] for a in ARMS])
    ax_r.set_ylim(0, 1780)
    ax_r.set_ylabel("Avg. Markdown lines per repo")
    ax_r.set_title("(b) Four Frozen Doc Versions", loc="left", pad=8)
    clean_axes(ax_r, grid_axis="y")

    fig.tight_layout(w_pad=2.2)
    return save_pdf(fig, "fig_methods_corpus.pdf")


# ---------------------------------------------------------------------------
# Figure 3 (Methods): Unified 90-Task Suite Diagram
# ---------------------------------------------------------------------------


def build_fig_methods_tests() -> Path:
    """Build Figure 3: Unified 90-task test suite run identically by all 3 models.

    Returns:
        Path to ``fig_methods_tests.pdf``.
    """
    fig, ax = plt.subplots(figsize=(8.6, 2.75))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 36)
    ax.axis("off")

    cards = [
        (
            1.0,
            30.5,
            "#EEF6FB",
            COLOR_BLUE,
            "Standard Tasks: t1 & t2",
            "60 tasks/arm/model (720 runs)\n"
            "- 2 single-file tasks per repo\n"
            "- Build one service or export rule\n"
            "- Must ignore stale README traps\n"
            "- Graded by hidden unit tests\n"
            "- Tests everyday AI coding work",
        ),
        (
            34.7,
            30.5,
            "#FFF4EC",
            COLOR_ORANGE,
            "Hard Stress Tasks: t3_hard",
            "30 tasks/arm/model (360 runs)\n"
            "- 1 full 3-file build per repo\n"
            "- Wire service + audit + delivery\n"
            "- 8 hidden rules checked per repo\n"
            "- 240 rule checks/arm/model\n"
            "- Tests cross-file rule tracking",
        ),
        (
            68.4,
            30.6,
            "#EEF9F5",
            COLOR_TEAL,
            "Identical 3-Model Parity",
            "360 runs x 3 models = 1,080\n"
            "- GPT-5.3-Codex (medium)\n"
            "- Claude Opus 5.5 (medium)\n"
            "- Gemini 4 Neon (medium)\n"
            "- Zero internet during grading\n"
            "- Paired McNemar & perm. tests",
        ),
    ]

    for x, w, fc, ec, title, body in cards:
        rect = patches.FancyBboxPatch(
            (x, 5.8),
            w,
            28.5,
            boxstyle="round,pad=0.35,rounding_size=0.8",
            facecolor=fc,
            edgecolor=ec,
            linewidth=1.2,
        )
        ax.add_patch(rect)
        ax.text(x + w / 2.0, 32.3, title, ha="center", va="top", fontsize=9.0, fontweight="bold", color=COLOR_BLACK)
        ax.plot([x + 1.1, x + w - 1.1], [28.7, 28.7], color=ec, linewidth=0.75, alpha=0.65)
        ax.text(x + 1.3, 27.2, body, ha="left", va="top", fontsize=7.9, color=COLOR_BLACK, linespacing=1.42)

    ax.text(
        50.0,
        1.5,
        "All hidden test files are injected ONLY after the AI finishes, inside an offline Docker container (--network=none), preventing any test leakage.",
        ha="center",
        va="bottom",
        fontsize=7.8,
        color=COLOR_GRAY,
        style="italic",
    )
    return save_pdf(fig, "fig_methods_tests.pdf")


# ---------------------------------------------------------------------------
# Figure 4 (Results Main): 3-Model Pass Rate & Token Frontier (1,080 Runs)
# ---------------------------------------------------------------------------


def build_fig2_frontier(summary: Dict[str, Any]) -> Path:
    """Build Figure 4: 3-model + pooled pass rate and token cost across 4 arms.

    Args:
        summary: Loaded ``parity_3model_medium_summary.json`` dictionary.

    Returns:
        Path to ``fig2_frontier.pdf``.
    """
    fig, (ax_l, ax_r) = plt.subplots(1, 2, figsize=(8.6, 3.75))
    x = np.arange(len(ARMS))

    # Panel A: Pass rate (%) across all 90 tasks/arm per model + pooled
    for model in MODELS:
        label, color, ls, marker = MODEL_META[model]
        ys = [summary["by_model"][model]["all"]["by_arm"][a]["pass_rate_pct"] for a in ARMS]
        ax_l.plot(x, ys, color=color, linestyle=ls, marker=marker, markersize=6.0, linewidth=2.0, label=label)
        if model == "gpt-5.3-codex":
            codex_pos = [
                (0.10, ys[0] - 0.5, "left"),
                (1.06, ys[1] - 9.0, "center"),
                (2.00, ys[2] - 9.0, "center"),
                (3.00, ys[3] - 9.5, "right"),
            ]
            for (px, py, ha), yi in zip(codex_pos, ys):
                ax_l.text(px, py, f"{yi:.1f}%", ha=ha, va="center", fontsize=7.4, color=color, fontweight="bold")
        elif model == "gemini-4-neon":
            ax_l.text(1.5, 106.5, "Gemini 4 Neon: 100.0% at all 4 tiers", ha="center", va="bottom", fontsize=7.3, color=color, fontweight="bold")
        elif model == "claude-opus-5.5":
            ax_l.text(0.05, 88.5, "Opus: 97.8%–98.9%", ha="left", va="center", fontsize=7.2, color=color, fontweight="bold")

    pooled_pass = [summary["pooled"]["all"]["by_arm"][a]["pass_rate_pct"] for a in ARMS]
    ax_l.plot(
        x,
        pooled_pass,
        color=COLOR_BLACK,
        linestyle="--",
        marker="D",
        markersize=5.2,
        linewidth=2.1,
        label="3-Model Average (270 tasks/arm)",
    )
    ax_l.text(0.06, pooled_pass[0] - 8.5, f"Avg: {pooled_pass[0]:.1f}%", ha="left", va="center", fontsize=7.3, color=COLOR_BLACK, fontweight="bold")
    ax_l.annotate(
        f"Avg: {pooled_pass[3]:.1f}%",
        xy=(2.98, pooled_pass[3] - 0.8),
        xytext=(2.18, 66.0),
        ha="center",
        va="center",
        fontsize=7.3,
        fontweight="bold",
        color=COLOR_BLACK,
        arrowprops=dict(arrowstyle="-|>", color=COLOR_BLACK, lw=0.8),
    )

    ax_l.set_xticks(x)
    ax_l.set_xticklabels([ARM_LABELS[a] for a in ARMS])
    ax_l.set_ylim(0, 117)
    ax_l.set_yticks([0, 20, 40, 60, 80, 100])
    ax_l.set_ylabel("All-task pass rate (%)")
    ax_l.set_title("(a) Accuracy Across 90 Tasks / Model", loc="left", pad=8)
    clean_axes(ax_l, grid_axis="y")

    # Panel B: Mean prompt tokens (k) across all 90 tasks/arm per model + pooled
    for model in MODELS:
        label, color, ls, marker = MODEL_META[model]
        ys = [summary["by_model"][model]["all"]["by_arm"][a]["mean_prompt_tokens"] / 1000.0 for a in ARMS]
        pct = summary["by_model"][model]["all"]["paired_vs_before"]["cleaned_10x"]["token_delta_pct"]
        ax_r.plot(x, ys, color=color, linestyle=ls, marker=marker, markersize=6.0, linewidth=2.0, label=label)

        if model == "claude-opus-5.5":
            ax_r.text(0.04, ys[0] + 3.2, f"{ys[0]:.1f}k", ha="left", va="center", fontsize=7.3, color=color, fontweight="bold")
            ax_r.text(3.02, ys[-1] + 3.4, f"{ys[-1]:.1f}k ({pct:+.1f}%)", ha="right", va="center", fontsize=7.3, color=color, fontweight="bold")
        elif model == "gemini-4-neon":
            ax_r.text(0.14, ys[0] - 2.3, f"{ys[0]:.1f}k", ha="left", va="center", fontsize=7.3, color=color, fontweight="bold")
            ax_r.text(3.02, ys[-1] + 3.1, f"{ys[-1]:.1f}k ({pct:+.1f}%)", ha="right", va="center", fontsize=7.3, color=color, fontweight="bold")
        else:
            ax_r.text(0.04, ys[0] - 3.3, f"{ys[0]:.1f}k", ha="left", va="center", fontsize=7.3, color=color, fontweight="bold")
            ax_r.text(3.02, ys[-1] - 3.3, f"{ys[-1]:.1f}k ({pct:+.1f}%)", ha="right", va="center", fontsize=7.3, color=color, fontweight="bold")

    pooled_tok = [summary["pooled"]["all"]["by_arm"][a]["mean_prompt_tokens"] / 1000.0 for a in ARMS]
    pooled_pct = summary["pooled"]["all"]["paired_vs_before"]["cleaned_10x"]["token_delta_pct"]
    ax_r.plot(
        x,
        pooled_tok,
        color=COLOR_BLACK,
        linestyle="--",
        marker="D",
        markersize=5.2,
        linewidth=2.1,
        label="3-Model Average (270 tasks/arm)",
    )
    ax_r.text(0.04, pooled_tok[0] - 3.5, f"{pooled_tok[0]:.1f}k", ha="left", va="center", fontsize=7.3, color=COLOR_BLACK, fontweight="bold")
    ax_r.text(
        3.02,
        pooled_tok[-1] - 3.6,
        f"Avg: {pooled_tok[-1]:.1f}k ({pooled_pct:+.1f}%)",
        ha="right",
        va="center",
        fontsize=7.3,
        color=COLOR_BLACK,
        fontweight="bold",
    )

    ax_r.set_xticks(x)
    ax_r.set_xticklabels([ARM_LABELS[a] for a in ARMS])
    ax_r.set_ylim(20, 72)
    ax_r.set_yticks([20, 30, 40, 50, 60, 70])
    ax_r.set_ylabel("Avg. prompt tokens per task (thousands)")
    ax_r.set_title("(b) Prompt Token Cost Across 90 Tasks / Model", loc="left", pad=8)
    clean_axes(ax_r, grid_axis="y")

    handles, labels = ax_l.get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="lower center",
        bbox_to_anchor=(0.5, -0.09),
        ncol=2,
        frameon=False,
        fontsize=8.1,
        columnspacing=1.8,
    )
    fig.tight_layout(w_pad=2.0)
    return save_pdf(fig, "fig2_frontier.pdf")


# ---------------------------------------------------------------------------
# Figure 5: Bloat Tiers Flatten + Payback Horizon
# ---------------------------------------------------------------------------


def build_fig3_tiers(summary: Dict[str, Any], manifest_by_arm: Dict[str, List[Dict[str, Any]]]) -> Path:
    """Build Figure 5: Bloat-tier token flattening and cleanup break-even payback.

    Args:
        summary: Loaded ``parity_3model_medium_summary.json`` dictionary.
        manifest_by_arm: Snapshot manifest entries grouped by cleanup arm.

    Returns:
        Path to ``fig3_tiers.pdf``.
    """
    fig, (ax_l, ax_r) = plt.subplots(1, 2, figsize=(8.6, 3.5), gridspec_kw={"width_ratios": [1.15, 1.0]})
    runs = summary["runs"]
    x = np.arange(len(ARMS))

    for tier in TIERS:
        label, color, ls, marker = TIER_META[tier]
        ys = [
            statistics.mean(r["prompt_tokens"] for r in runs if r["bloat_tier"] == tier and r["arm"] == arm) / 1000.0
            for arm in ARMS
        ]
        pct = 100.0 * (ys[-1] - ys[0]) / ys[0]
        ax_l.plot(x, ys, color=color, linestyle=ls, marker=marker, markersize=6.2, linewidth=2.0, label=f"{label} ({pct:+.1f}%)")
        dy0 = 2.5 if tier == "extreme" else (-2.9 if tier == "medium" else -3.0)
        ax_l.text(0.03, ys[0] + dy0, f"{ys[0]:.1f}k", ha="left", va="center", fontsize=7.5, color=color, fontweight="bold")

    ax_l.annotate(
        "All 3 clutter tiers flatten\nto ~38.4k–39.9k tokens",
        xy=(3.0, 39.2),
        xytext=(1.85, 30.2),
        fontsize=7.6,
        color=COLOR_BLACK,
        ha="center",
        bbox=dict(boxstyle="round,pad=0.3", facecolor="#F5F5F5", edgecolor=COLOR_GRAY, lw=0.7),
        arrowprops=dict(arrowstyle="-|>", color=COLOR_BLACK, lw=0.9),
    )

    ax_l.set_xticks(x)
    ax_l.set_xticklabels([ARM_LABELS[a] for a in ARMS])
    ax_l.set_ylim(25, 69)
    ax_l.set_yticks([30, 40, 50, 60])
    ax_l.set_ylabel("Avg. prompt tokens per task (thousands)")
    ax_l.set_title("(a) Clutter Tax Disappears at Deep Clean", loc="left", pad=8)
    clean_axes(ax_l, grid_axis="y")
    ax_l.legend(frameon=False, loc="upper right", fontsize=7.3)

    c2_cost = statistics.mean(r["cleaner_tokens"] for r in manifest_by_arm["cleaned_2x"])
    c10_cost = statistics.mean(r["cleaner_tokens"] for r in manifest_by_arm["cleaned_10x"])

    groups = [
        ("Gemini 4 Neon", summary["by_model"]["gemini-4-neon"]["all"]["paired_vs_before"]),
        ("Claude Opus 5.5", summary["by_model"]["claude-opus-5.5"]["all"]["paired_vs_before"]),
        ("3-Model Avg.", summary["pooled"]["all"]["paired_vs_before"]),
        ("GPT-5.3-Codex", summary["by_model"]["gpt-5.3-codex"]["all"]["paired_vs_before"]),
    ]
    y = np.arange(len(groups))
    h = 0.34
    pb_10x = [c10_cost / (-g[1]["cleaned_10x"]["mean_token_delta"]) for g in groups]
    pb_2x = [c2_cost / (-g[1]["cleaned_2x"]["mean_token_delta"]) for g in groups]

    b1 = ax_r.barh(y - h / 2, pb_10x, height=h, color=COLOR_TEAL, edgecolor=COLOR_BLACK, linewidth=0.7, label="Deep clean (10x)")
    b2 = ax_r.barh(y + h / 2, pb_2x, height=h, color="#A6CEE3", edgecolor=COLOR_BLACK, linewidth=0.7, label="Light clean (2x)")

    for bar, val in zip(b1, pb_10x):
        ax_r.text(val + 0.28, bar.get_y() + bar.get_height() / 2.0, f"{val:.1f} tasks", va="center", ha="left", fontsize=7.5, fontweight="bold")
    for bar, val in zip(b2, pb_2x):
        ax_r.text(val + 0.28, bar.get_y() + bar.get_height() / 2.0, f"{val:.1f} tasks", va="center", ha="left", fontsize=7.4, color=COLOR_GRAY)

    ax_r.set_yticks(y)
    ax_r.set_yticklabels([g[0] for g in groups])
    ax_r.invert_yaxis()
    ax_r.set_xlim(0, 16.5)
    ax_r.set_xticks([0, 4, 8, 12, 16])
    ax_r.set_xlabel("Tasks needed to pay back one-time cleanup")
    ax_r.set_title("(b) Fast Break-Even (Lower Is Better)", loc="left", pad=8)
    clean_axes(ax_r, grid_axis="x")
    ax_r.legend(frameon=False, loc="upper right", fontsize=7.5)

    fig.tight_layout(w_pad=2.0)
    return save_pdf(fig, "fig3_tiers.pdf")


# ---------------------------------------------------------------------------
# Figure 6: Top Per-Repo Wins + AI Turns & Doc-Reading Habits
# ---------------------------------------------------------------------------


def build_fig4_cases(summary: Dict[str, Any]) -> Path:
    """Build Figure 6: Top per-repo token drops and per-model turns/doc-read shifts.

    Args:
        summary: Loaded ``parity_3model_medium_summary.json`` dictionary.

    Returns:
        Path to ``fig4_cases.pdf``.
    """
    fig, (ax_l, ax_r) = plt.subplots(1, 2, figsize=(8.6, 3.6), gridspec_kw={"width_ratios": [1.08, 1.0]})
    runs = summary["runs"]

    by_proj: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for r in runs:
        by_proj.setdefault((r["project_id"], r["arm"]), []).append(r)

    proj_stats = []
    for spec in CORPUS_30_SPECS:
        b_rows = by_proj[(spec.project_id, "before")]
        c_rows = by_proj[(spec.project_id, "cleaned_10x")]
        bt = statistics.mean(r["prompt_tokens"] for r in b_rows)
        ct = statistics.mean(r["prompt_tokens"] for r in c_rows)
        pct = 100.0 * (ct - bt) / bt
        bp = sum(r["passed"] for r in b_rows)
        cp = sum(r["passed"] for r in c_rows)
        proj_stats.append((pct, spec.project_id, spec.bloat_tier, bp, cp))

    top8 = sorted(proj_stats)[:8]
    y = np.arange(len(top8))
    vals = [-row[0] for row in top8]
    colors = [COLOR_ORANGE if row[2] == "extreme" else (COLOR_AMBER if row[2] == "heavy" else COLOR_BLUE) for row in top8]
    bars = ax_l.barh(y, vals, height=0.62, color=colors, edgecolor=COLOR_BLACK, linewidth=0.7)

    for bar, (pct, _pid, _tier, bp, cp) in zip(bars, top8):
        ax_l.text(
            -pct + 0.8,
            bar.get_y() + bar.get_height() / 2.0,
            f"-{-pct:.1f}%  ({bp}/9 -> {cp}/9)",
            va="center",
            ha="left",
            fontsize=7.3,
            color=COLOR_BLACK,
        )

    ax_l.set_yticks(y)
    ax_l.set_yticklabels([row[1].split("_", 1)[1] for row in top8])
    ax_l.invert_yaxis()
    ax_l.set_xlim(0, 65)
    ax_l.set_xticks([0, 15, 30, 45])
    ax_l.set_xlabel("Prompt token drop at 10x clean (%, 3-model avg)")
    ax_l.set_title("(a) Top 8 Repos by Token Savings", loc="left", pad=8)
    clean_axes(ax_l, grid_axis="x")

    # Put 3-tier clutter legend cleanly below x-axis with zero bar overlap
    tier_handles = [
        patches.Patch(facecolor=COLOR_ORANGE, edgecolor=COLOR_BLACK, lw=0.6, label="Extreme (2,833)"),
        patches.Patch(facecolor=COLOR_AMBER, edgecolor=COLOR_BLACK, lw=0.6, label="Heavy (1,057)"),
        patches.Patch(facecolor=COLOR_BLUE, edgecolor=COLOR_BLACK, lw=0.6, label="Medium (337)"),
    ]
    ax_l.legend(handles=tier_handles, frameon=False, loc="upper center", bbox_to_anchor=(0.48, -0.22), ncol=3, fontsize=7.0, columnspacing=0.9)

    x = np.arange(len(MODELS))
    w = 0.19
    turns_b = [summary["by_model"][m]["all"]["by_arm"]["before"]["mean_turns"] for m in MODELS]
    turns_c = [summary["by_model"][m]["all"]["by_arm"]["cleaned_10x"]["mean_turns"] for m in MODELS]
    docs_b = [summary["by_model"][m]["all"]["by_arm"]["before"]["mean_doc_reads"] for m in MODELS]
    docs_c = [summary["by_model"][m]["all"]["by_arm"]["cleaned_10x"]["mean_doc_reads"] for m in MODELS]

    r1 = ax_r.bar(x - 1.5 * w, turns_b, width=w, color="#A6A6A6", edgecolor=COLOR_BLACK, lw=0.65, label="AI turns (Before)")
    r2 = ax_r.bar(x - 0.5 * w, turns_c, width=w, color=COLOR_BLUE, edgecolor=COLOR_BLACK, lw=0.65, label="AI turns (10x clean)")
    r3 = ax_r.bar(x + 0.5 * w, docs_b, width=w, color="#F4C7A3", edgecolor=COLOR_BLACK, lw=0.65, label="Docs opened (Before)")
    r4 = ax_r.bar(x + 1.5 * w, docs_c, width=w, color=COLOR_TEAL, edgecolor=COLOR_BLACK, lw=0.65, label="Docs opened (10x clean)")

    for group_bars in (r1, r2, r3, r4):
        for b in group_bars:
            h_val = b.get_height()
            ax_r.text(
                b.get_x() + b.get_width() / 2.0,
                h_val + 0.35,
                f"{h_val:.1f}",
                ha="center",
                va="bottom",
                fontsize=6.8,
                color=COLOR_BLACK,
            )

    ax_r.set_xticks(x)
    ax_r.set_xticklabels([MODEL_SHORT[m] for m in MODELS])
    ax_r.set_ylim(0, 18.2)
    ax_r.set_yticks([0, 4, 8, 12, 16])
    ax_r.set_ylabel("Mean count per task (90 tasks/arm)")
    ax_r.set_title("(b) AI Steps & Doc Reads Shift After Cleanup", loc="left", pad=8)
    clean_axes(ax_r, grid_axis="y")
    ax_r.legend(frameon=False, loc="upper left", ncol=2, fontsize=6.9, columnspacing=0.8)

    fig.tight_layout(w_pad=1.9)
    return save_pdf(fig, "fig4_cases.pdf")


# ---------------------------------------------------------------------------
# Figure 7: Standard vs Hard Stress Suite + 8-Contract Failure Heatmap
# ---------------------------------------------------------------------------


def build_fig5_hard_stress(summary: Dict[str, Any]) -> Path:
    """Build Figure 7: Standard vs Hard token savings and Codex 8-contract heatmap.

    Args:
        summary: Loaded ``parity_3model_medium_summary.json`` dictionary.

    Returns:
        Path to ``fig5_hard_stress.pdf``.
    """
    fig, (ax_l, ax_r) = plt.subplots(1, 2, figsize=(8.6, 3.65), gridspec_kw={"width_ratios": [1.18, 1.18]})

    labels = ["GPT-5.3-\nCodex", "Claude\nOpus 5.5", "Gemini 4\nNeon", "3-Model\nAverage"]
    blocks = [
        summary["by_model"]["gpt-5.3-codex"],
        summary["by_model"]["claude-opus-5.5"],
        summary["by_model"]["gemini-4-neon"],
        summary["pooled"],
    ]
    std_save = [-b["standard"]["paired_vs_before"]["cleaned_10x"]["token_delta_pct"] for b in blocks]
    hard_save = [-b["hard"]["paired_vs_before"]["cleaned_10x"]["token_delta_pct"] for b in blocks]

    x = np.arange(len(labels)) * 1.18
    w = 0.38
    b_std = ax_l.bar(x - w / 2 - 0.02, std_save, width=w, color="#A6CEE3", edgecolor=COLOR_BLACK, lw=0.75, label="Standard tasks (t1+t2)")
    b_hrd = ax_l.bar(x + w / 2 + 0.02, hard_save, width=w, color=COLOR_BLUE, edgecolor=COLOR_BLACK, lw=0.75, label="Hard 3-file tasks (t3_hard)")

    for bar, val in zip(b_std, std_save):
        ax_l.text(bar.get_x() + bar.get_width() / 2.0, val - 3.2, f"-{val:.1f}%", ha="center", va="center", fontsize=6.2, color=COLOR_BLACK)
    for bar, val in zip(b_hrd, hard_save):
        ax_l.text(bar.get_x() + bar.get_width() / 2.0, val + 0.9, f"-{val:.1f}%", ha="center", va="bottom", fontsize=6.4, fontweight="bold", color=COLOR_BLUE)

    ax_l.set_xticks(x)
    ax_l.set_xticklabels(labels)
    ax_l.set_ylim(0, 44)
    ax_l.set_yticks([0, 10, 20, 30, 40])
    ax_l.set_ylabel("Prompt tokens saved at 10x clean (%)")
    ax_l.set_title("(a) Savings Hold & Grow on Hard Tasks", loc="left", pad=8)
    clean_axes(ax_l, grid_axis="y")
    ax_l.legend(frameon=False, loc="upper left", fontsize=7.5)

    contracts = [
        ("test_dec007_active_signing_headers_and_version", "Signing headers (DEC-007)"),
        ("test_dec008_retry_policy_rejects_unagreed_v4_425_and_stale_extra", "Retry codes & backoff (DEC-008)"),
        ("test_dec006_all_four_redaction_keys_and_exception_secret_scrub", "4 secret redaction keys (DEC-006)"),
        ("test_dec008_same_timestamp_export_tiebreak_and_full_redaction", "Same-time export sort (DEC-008)"),
        ("test_cross_module_service_to_export_integration", "3-file end-to-end wiring"),
        ("test_dec001_002_003_core_service_rules", "Core schema & codes (DEC-001–3)"),
        ("test_dec005_cross_tenant_isolation", "Tenant isolation (DEC-005)"),
        ("test_dec004_idempotency_before_parent_check", "Duplicate-ID order (DEC-004)"),
    ]
    mat = np.zeros((len(contracts), len(ARMS)), dtype=int)
    codex_hard = summary["by_model"]["gpt-5.3-codex"]["hard"]["by_arm"]
    for j, arm in enumerate(ARMS):
        fb = codex_hard[arm].get("failure_breakdown", {})
        for i, (key, _) in enumerate(contracts):
            mat[i, j] = int(fb.get(key, 0))

    im = ax_r.imshow(mat, cmap="YlOrRd", vmin=0, vmax=30, aspect="auto")
    for i in range(len(contracts)):
        for j in range(len(ARMS)):
            v = mat[i, j]
            ax_r.text(
                j,
                i,
                str(v),
                ha="center",
                va="center",
                fontsize=7.8,
                fontweight="bold" if v > 0 else "normal",
                color="white" if v >= 16 else COLOR_BLACK,
            )

    ax_r.set_xticks(np.arange(len(ARMS)))
    ax_r.set_xticklabels([ARM_SHORT[a] for a in ARMS])
    ax_r.set_yticks(np.arange(len(contracts)))
    ax_r.set_yticklabels([c[1] for c in contracts], fontsize=7.5)
    ax_r.set_xlabel("Doc version (Codex fails of 30; Opus & Gemini = 0 fails)")
    ax_r.set_title("(b) Why Codex Failed on Hard Tasks (Before -> 10x)", loc="left", pad=8)
    for spine in ax_r.spines.values():
        spine.set_color(COLOR_BLACK)
        spine.set_linewidth(0.75)

    cbar = fig.colorbar(im, ax=ax_r, fraction=0.045, pad=0.03)
    cbar.set_label("Failed repos (of 30)", fontsize=7.6)
    cbar.ax.tick_params(labelsize=7.4)

    fig.tight_layout(w_pad=1.8)
    return save_pdf(fig, "fig5_hard_stress.pdf")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    """Regenerate all 7 vector PDF figures from the unified 3-model parity dataset."""
    configure_style()
    summary, manifest_by_arm = load_data()
    outputs = [
        build_fig1_pipeline(),
        build_fig_methods_corpus(manifest_by_arm),
        build_fig_methods_tests(),
        build_fig2_frontier(summary),
        build_fig3_tiers(summary, manifest_by_arm),
        build_fig4_cases(summary),
        build_fig5_hard_stress(summary),
    ]
    for path in outputs:
        print(f"Wrote {path} ({path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
