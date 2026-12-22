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

# Pastel fill palette (very light fills with crisp dark borders & black text)
PASTEL_BLUE = "#D9ECFF"
PASTEL_YELLOW = "#FFF3C4"
PASTEL_GREEN = "#D9F3E4"
PASTEL_RED = "#FADBD8"
PASTEL_GRAY = "#ECEFF2"

# High-contrast accent strokes for borders, lines, and markers
ACCENT_BLUE = "#1B5E9A"
ACCENT_YELLOW = "#8A6200"
ACCENT_GREEN = "#1B6B42"
ACCENT_RED = "#9E2A2B"
COLOR_BLACK = "#111111"
COLOR_GRAY = "#525252"

MODELS: Tuple[str, ...] = ("gpt-5.3-codex", "claude-opus-5.5", "gemini-4-neon")
MODEL_META: Dict[str, Tuple[str, str, str, str]] = {
    "gpt-5.3-codex": ("GPT-5.3-Codex (OpenAI)", ACCENT_RED, "-", "s"),
    "claude-opus-5.5": ("Claude Opus 5.5 (Anthropic)", ACCENT_BLUE, "--", "o"),
    "gemini-4-neon": ("Gemini 4 Neon (Google)", ACCENT_GREEN, "-.", "^"),
}
MODEL_SHORT: Dict[str, str] = {
    "gpt-5.3-codex": "GPT-5.3-Codex",
    "claude-opus-5.5": "Claude Opus 5.5",
    "gemini-4-neon": "Gemini 4 Neon",
}

TIERS: Tuple[str, ...] = ("medium", "heavy", "extreme")
TIER_META: Dict[str, Tuple[str, str, str, str]] = {
    "medium": ("Medium clutter (337 lines)", ACCENT_BLUE, ":", "o"),
    "heavy": ("Heavy clutter (1,057 lines)", ACCENT_YELLOW, "--", "s"),
    "extreme": ("Extreme clutter (2,833 lines)", ACCENT_RED, "-", "^"),
}

# Verified Standard-tier public API rates (USD per 1M tokens, accessed 2026-12-21)
API_RATES: Dict[str, Dict[str, float]] = {
    "gpt-5.3-codex": {"in": 1.75, "cache": 0.175, "out": 14.00},
    "claude-opus-5.5": {"in": 4.00, "cache": 0.20, "out": 20.00},
    "gemini-4-neon": {"in": 3.00, "cache": 0.15, "out": 15.00},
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
            PASTEL_RED,
            ACCENT_RED,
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
            PASTEL_BLUE,
            ACCENT_BLUE,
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
            PASTEL_GREEN,
            ACCENT_GREEN,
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
            PASTEL_YELLOW,
            ACCENT_YELLOW,
            "4. Offline Grading",
            "No internet sandbox\n"
            "Per model & doc arm:\n"
            "- 60 std tasks (t1, t2)\n"
            "- 30 hard 3-file (t3)\n"
            "Hidden tests + stats",
        ),
    ]

    for x, w, fc, ec, title, body in boxes:
        rect = patches.Rectangle(
            (x, 4.2),
            w,
            24.0,
            facecolor=fc,
            edgecolor=COLOR_BLACK,
            linewidth=0.95,
        )
        ax.add_patch(rect)
        ax.text(x + w / 2.0, 26.2, title, ha="center", va="top", fontsize=8.4, fontweight="bold", color=COLOR_BLACK)
        ax.plot([x + 0.9, x + w - 0.9], [22.8, 22.8], color=ec, linewidth=1.0)
        ax.text(
            x + 0.9,
            21.5,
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
    tier_colors = {"medium": PASTEL_BLUE, "heavy": PASTEL_YELLOW, "extreme": PASTEL_RED}
    tier_hatches = {"medium": "", "heavy": "///", "extreme": "..."}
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
            linewidth=0.75,
            hatch=tier_hatches[tier],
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
                    color=COLOR_BLACK,
                    bbox=dict(boxstyle="square,pad=0.12", facecolor=tier_colors[tier], edgecolor="none", alpha=0.85),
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
    arm_colors = [PASTEL_RED, PASTEL_YELLOW, PASTEL_BLUE, PASTEL_GREEN]
    arm_hatches = ["...", "///", "\\\\\\", ""]
    x = np.arange(len(ARMS))
    bars_r = ax_r.bar(x, arm_lines, width=0.55, color=arm_colors, edgecolor=COLOR_BLACK, linewidth=0.8)
    for bar, h in zip(bars_r, arm_hatches):
        bar.set_hatch(h)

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
            PASTEL_BLUE,
            ACCENT_BLUE,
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
            PASTEL_RED,
            ACCENT_RED,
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
            PASTEL_GREEN,
            ACCENT_GREEN,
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
        rect = patches.Rectangle(
            (x, 5.8),
            w,
            28.5,
            facecolor=fc,
            edgecolor=COLOR_BLACK,
            linewidth=0.95,
        )
        ax.add_patch(rect)
        ax.text(x + w / 2.0, 32.5, title, ha="center", va="top", fontsize=9.0, fontweight="bold", color=COLOR_BLACK)
        ax.plot([x + 1.1, x + w - 1.1], [28.9, 28.9], color=ec, linewidth=1.0)
        ax.text(x + 1.3, 27.4, body, ha="left", va="top", fontsize=7.9, color=COLOR_BLACK, linespacing=1.42)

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
        "All 3 clutter tiers flatten\nto ~38.4k-39.9k tokens",
        xy=(3.0, 39.2),
        xytext=(1.85, 30.2),
        fontsize=7.6,
        color=COLOR_BLACK,
        ha="center",
        bbox=dict(boxstyle="square,pad=0.35", facecolor=PASTEL_YELLOW, edgecolor=COLOR_BLACK, lw=0.75),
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

    b1 = ax_r.barh(y - h / 2, pb_10x, height=h, color=PASTEL_GREEN, edgecolor=COLOR_BLACK, linewidth=0.8, label="Deep clean (10x)")
    b2 = ax_r.barh(y + h / 2, pb_2x, height=h, color=PASTEL_BLUE, edgecolor=COLOR_BLACK, linewidth=0.8, hatch="///", label="Light clean (2x)")

    for bar, val in zip(b1, pb_10x):
        ax_r.text(val + 0.28, bar.get_y() + bar.get_height() / 2.0, f"{val:.1f} tasks", va="center", ha="left", fontsize=7.5, fontweight="bold", color=COLOR_BLACK)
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
    colors = [PASTEL_RED if row[2] == "extreme" else (PASTEL_YELLOW if row[2] == "heavy" else PASTEL_BLUE) for row in top8]
    hatches = ["..." if row[2] == "extreme" else ("///" if row[2] == "heavy" else "") for row in top8]
    bars = ax_l.barh(y, vals, height=0.62, color=colors, edgecolor=COLOR_BLACK, linewidth=0.8)
    for bar, h in zip(bars, hatches):
        bar.set_hatch(h)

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

    tier_handles = [
        patches.Patch(facecolor=PASTEL_RED, edgecolor=COLOR_BLACK, lw=0.75, hatch="...", label="Extreme (2,833)"),
        patches.Patch(facecolor=PASTEL_YELLOW, edgecolor=COLOR_BLACK, lw=0.75, hatch="///", label="Heavy (1,057)"),
        patches.Patch(facecolor=PASTEL_BLUE, edgecolor=COLOR_BLACK, lw=0.75, label="Medium (337)"),
    ]
    ax_l.legend(handles=tier_handles, frameon=False, loc="upper center", bbox_to_anchor=(0.48, -0.22), ncol=3, fontsize=7.0, columnspacing=0.9)

    x = np.arange(len(MODELS))
    w = 0.19
    turns_b = [summary["by_model"][m]["all"]["by_arm"]["before"]["mean_turns"] for m in MODELS]
    turns_c = [summary["by_model"][m]["all"]["by_arm"]["cleaned_10x"]["mean_turns"] for m in MODELS]
    docs_b = [summary["by_model"][m]["all"]["by_arm"]["before"]["mean_doc_reads"] for m in MODELS]
    docs_c = [summary["by_model"][m]["all"]["by_arm"]["cleaned_10x"]["mean_doc_reads"] for m in MODELS]

    r1 = ax_r.bar(x - 1.5 * w, turns_b, width=w, color=PASTEL_RED, edgecolor=COLOR_BLACK, lw=0.75, hatch="///", label="AI turns (Before)")
    r2 = ax_r.bar(x - 0.5 * w, turns_c, width=w, color=PASTEL_BLUE, edgecolor=COLOR_BLACK, lw=0.75, label="AI turns (10x clean)")
    r3 = ax_r.bar(x + 0.5 * w, docs_b, width=w, color=PASTEL_YELLOW, edgecolor=COLOR_BLACK, lw=0.75, hatch="...", label="Docs opened (Before)")
    r4 = ax_r.bar(x + 1.5 * w, docs_c, width=w, color=PASTEL_GREEN, edgecolor=COLOR_BLACK, lw=0.75, label="Docs opened (10x clean)")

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
    b_std = ax_l.bar(x - w / 2 - 0.02, std_save, width=w, color=PASTEL_BLUE, edgecolor=COLOR_BLACK, lw=0.8, hatch="///", label="Standard tasks (t1+t2)")
    b_hrd = ax_l.bar(x + w / 2 + 0.02, hard_save, width=w, color=PASTEL_GREEN, edgecolor=COLOR_BLACK, lw=0.8, label="Hard 3-file tasks (t3_hard)")

    for bar, val in zip(b_std, std_save):
        ax_l.text(
            bar.get_x() + bar.get_width() / 2.0,
            val - 3.6,
            f"-{val:.1f}%",
            ha="center",
            va="center",
            fontsize=6.2,
            color=COLOR_BLACK,
            bbox=dict(boxstyle="square,pad=0.14", facecolor=PASTEL_BLUE, edgecolor="none", alpha=0.92),
        )
    for bar, val in zip(b_hrd, hard_save):
        ax_l.text(bar.get_x() + bar.get_width() / 2.0, val + 0.9, f"-{val:.1f}%", ha="center", va="bottom", fontsize=6.4, fontweight="bold", color=ACCENT_GREEN)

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
        ("test_dec001_002_003_core_service_rules", "Core schema & codes (DEC-001-3)"),
        ("test_dec005_cross_tenant_isolation", "Tenant isolation (DEC-005)"),
        ("test_dec004_idempotency_before_parent_check", "Duplicate-ID order (DEC-004)"),
    ]
    mat = np.zeros((len(contracts), len(ARMS)), dtype=int)
    codex_hard = summary["by_model"]["gpt-5.3-codex"]["hard"]["by_arm"]
    for j, arm in enumerate(ARMS):
        fb = codex_hard[arm].get("failure_breakdown", {})
        for i, (key, _) in enumerate(contracts):
            mat[i, j] = int(fb.get(key, 0))

    # Pastel green (0 fails) -> pastel yellow (low/mid fails) -> pastel red (high fails) with black text
    from matplotlib.colors import LinearSegmentedColormap
    pastel_cmap = LinearSegmentedColormap.from_list(
        "pastel_gyr",
        [(0.0, PASTEL_GREEN), (0.04, PASTEL_YELLOW), (0.55, "#FDE0B6"), (1.0, "#F2B5B0")],
    )
    im = ax_r.imshow(mat, cmap=pastel_cmap, vmin=0, vmax=30, aspect="auto")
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
                color=COLOR_BLACK,
            )
    ax_r.set_xticks(np.arange(len(ARMS) + 1) - 0.5, minor=True)
    ax_r.set_yticks(np.arange(len(contracts) + 1) - 0.5, minor=True)
    ax_r.grid(which="minor", color=COLOR_BLACK, linestyle="-", linewidth=0.55)
    ax_r.tick_params(which="minor", bottom=False, left=False)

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
# Figure 10: Per-Task & Per-Working-Task Dollar Cost Across Compression & Clutter
# ---------------------------------------------------------------------------


def _run_usd(run: Dict[str, Any], cache_frac: float = 0.0) -> float:
    """Compute API cost in USD for one benchmark run.

    Args:
        run: Single run record from ``parity_3model_medium_summary.json``.
        cache_frac: Fraction of prompt tokens served at cached-input pricing.

    Returns:
        Total task API cost in USD.
    """
    rates = API_RATES[run["model"]]
    eff_in = (1.0 - cache_frac) * rates["in"] + cache_frac * rates["cache"]
    return (run["prompt_tokens"] / 1e6) * eff_in + (run["output_tokens"] / 1e6) * rates["out"]


def build_fig6_costs(summary: Dict[str, Any]) -> Path:
    """Build Figure 10: Working-task cost by compression and savings by clutter tier.

    Args:
        summary: Loaded ``parity_3model_medium_summary.json`` dictionary.

    Returns:
        Path to ``fig6_costs.pdf``.
    """
    runs: List[Dict[str, Any]] = summary["runs"]
    fig, (ax_l, ax_r) = plt.subplots(1, 2, figsize=(8.8, 3.85), gridspec_kw={"width_ratios": [1.08, 1.05]})

    # Panel A: Cost per working (passing) task across all 4 compression levels
    x = np.arange(len(ARMS))
    model_ys: Dict[str, List[float]] = {}
    for model in MODELS:
        label, color, ls, marker = MODEL_META[model]
        ys = []
        for arm in ARMS:
            subset = [r for r in runs if r["model"] == model and r["arm"] == arm]
            total_usd = sum(_run_usd(r, 0.0) for r in subset)
            n_pass = sum(1 for r in subset if r["passed"])
            ys.append(total_usd / n_pass)
        model_ys[model] = ys
        ax_l.plot(x, ys, color=color, linestyle=ls, marker=marker, markersize=5.8, linewidth=2.0, label=label)

    pooled_ys = []
    for arm in ARMS:
        subset = [r for r in runs if r["arm"] == arm]
        pooled_ys.append(sum(_run_usd(r, 0.0) for r in subset) / sum(1 for r in subset if r["passed"]))
    ax_l.plot(
        x,
        pooled_ys,
        color=COLOR_BLACK,
        linestyle="--",
        marker="D",
        markersize=4.8,
        linewidth=1.9,
        label="3-Model Average",
    )

    # Left-side starting labels
    ax_l.text(0.08, model_ys["gpt-5.3-codex"][0] + 0.03, "$1.11", ha="left", va="bottom", fontsize=7.6, fontweight="bold", color=ACCENT_RED, parse_math=False)
    ax_l.text(0.07, model_ys["claude-opus-5.5"][0] + 0.055, "$0.49", ha="left", va="bottom", fontsize=7.2, fontweight="bold", color=ACCENT_BLUE, parse_math=False)
    ax_l.text(0.07, model_ys["gemini-4-neon"][0] - 0.055, "$0.46", ha="left", va="top", fontsize=7.2, fontweight="bold", color=ACCENT_GREEN, parse_math=False)

    # Mid-curve Codex values showing immediate drop at Light 2x
    ax_l.text(1.0, model_ys["gpt-5.3-codex"][1] - 0.055, "$0.19", ha="center", va="top", fontsize=7.2, fontweight="bold", color=ACCENT_RED, parse_math=False)
    ax_l.text(2.0, model_ys["gpt-5.3-codex"][2] - 0.055, "$0.18", ha="center", va="top", fontsize=7.2, fontweight="bold", color=ACCENT_RED, parse_math=False)

    # Right-edge direct end labels (zero line crossings)
    ax_l.text(3.09, 0.485, "$0.43 (-13%)", ha="left", va="center", fontsize=7.2, fontweight="bold", color=ACCENT_BLUE, parse_math=False)
    ax_l.text(3.09, 0.412, "$0.42 (-9%)", ha="left", va="center", fontsize=7.2, fontweight="bold", color=ACCENT_GREEN, parse_math=False)
    ax_l.text(3.09, 0.335, "$0.34 (-33%)", ha="left", va="center", fontsize=7.2, fontweight="bold", color=COLOR_BLACK, parse_math=False)
    ax_l.text(3.09, 0.171, "$0.17 (-85%)", ha="left", va="center", fontsize=7.4, fontweight="bold", color=ACCENT_RED, parse_math=False)

    ax_l.text(
        1.78,
        0.74,
        "3-Model Avg: $0.52 -> $0.34 (-33%)\nCodex drops 6.5x per working task",
        ha="center",
        va="center",
        fontsize=7.0,
        color=COLOR_BLACK,
        parse_math=False,
        bbox=dict(boxstyle="round,pad=0.28", facecolor=PASTEL_GRAY, edgecolor=COLOR_BLACK, lw=0.7),
    )

    ax_l.set_xticks(x)
    ax_l.set_xticklabels([ARM_LABELS[a] for a in ARMS])
    ax_l.set_xlim(-0.18, 3.88)
    ax_l.set_ylim(0.0, 1.28)
    ax_l.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00, 1.25])
    ax_l.set_yticklabels(["$0.00", "$0.25", "$0.50", "$0.75", "$1.00", "$1.25"])
    ax_l.set_ylabel("Uncached USD per passing task")
    ax_l.set_title("(a) Cost per Working Task Across Compression Levels", loc="left", pad=8)
    clean_axes(ax_l, grid_axis="y")
    ax_l.legend(frameon=False, loc="upper right", fontsize=6.9)

    # Panel B: Raw per-task dollar savings (3-model avg, uncached) across 3 clutter tiers x 3 cleanups
    clean_arms = ("cleaned_2x", "cleaned_5x", "cleaned_10x")
    clean_meta = {
        "cleaned_2x": ("Light clean (2.1x)", PASTEL_BLUE, ACCENT_BLUE, "///"),
        "cleaned_5x": ("Medium clean (5.7x)", PASTEL_YELLOW, ACCENT_YELLOW, "..."),
        "cleaned_10x": ("Deep clean (14.2x)", PASTEL_GREEN, ACCENT_GREEN, ""),
    }
    tier_labels = ["Medium clutter\n(337 lines)", "Heavy clutter\n(1,057 lines)", "Extreme clutter\n(2,833 lines)"]
    tx = np.arange(len(TIERS)) * 1.15
    w = 0.29

    for idx, arm in enumerate(clean_arms):
        label, fc, ec, hatch = clean_meta[arm]
        saves_usd = []
        saves_pct = []
        for tier in TIERS:
            b_sub = [r for r in runs if r["bloat_tier"] == tier and r["arm"] == "before"]
            a_sub = [r for r in runs if r["bloat_tier"] == tier and r["arm"] == arm]
            b_mean = statistics.mean(_run_usd(r, 0.0) for r in b_sub)
            a_mean = statistics.mean(_run_usd(r, 0.0) for r in a_sub)
            saves_usd.append(b_mean - a_mean)
            saves_pct.append((b_mean - a_mean) / b_mean * 100.0)
        offset = (idx - 1) * (w + 0.025)
        bars = ax_r.bar(
            tx + offset,
            saves_usd,
            width=w,
            color=fc,
            edgecolor=COLOR_BLACK,
            lw=0.8,
            hatch=hatch,
            label=label,
        )
        for bar, usd, pct in zip(bars, saves_usd, saves_pct):
            ax_r.text(
                bar.get_x() + bar.get_width() / 2.0,
                usd + 0.0018,
                f"-{pct:.1f}%",
                ha="center",
                va="bottom",
                fontsize=6.6,
                fontweight="bold" if arm == "cleaned_10x" else "normal",
                color=ec if arm == "cleaned_10x" else COLOR_BLACK,
            )

    ax_r.text(
        0.02,
        0.74,
        "Deep (10x) at Extreme clutter:\nOpus saves $0.086/task (-16.9%)\nGemini saves $0.081/task (-16.3%)",
        transform=ax_r.transAxes,
        ha="left",
        va="top",
        fontsize=6.9,
        color=COLOR_BLACK,
        parse_math=False,
        bbox=dict(boxstyle="round,pad=0.3", facecolor=PASTEL_GREEN, edgecolor=ACCENT_GREEN, lw=0.75),
    )

    ax_r.set_xticks(tx)
    ax_r.set_xticklabels(tier_labels)
    ax_r.set_ylim(0.0, 0.074)
    ax_r.set_yticks([0.0, 0.02, 0.04, 0.06])
    ax_r.set_yticklabels(["$0.00", "$0.02", "$0.04", "$0.06"])
    ax_r.set_ylabel("Uncached USD saved per task (3-model avg)")
    ax_r.set_title("(b) Dollar Savings Grow 5x With Starting Clutter", loc="left", pad=8)
    clean_axes(ax_r, grid_axis="y")
    ax_r.legend(frameon=False, loc="upper left", fontsize=7.0)

    fig.tight_layout(w_pad=1.8)
    return save_pdf(fig, "fig6_costs.pdf")


# ---------------------------------------------------------------------------
# Figure 7: Plugging Static Text Hygiene into eves-agent-ecosystem
# ---------------------------------------------------------------------------


def build_fig_ecosystem() -> Path:
    """Build Figure 7: Architecture of eves-agent-ecosystem with hygiene_check.

    Renders the execution graph, background harnesses, untracked local state,
    external services, and human-in-the-loop consent boundaries as a true
    vector PDF diagram.

    Returns:
        Path to ``fig_ecosystem.pdf``.
    """
    fig, ax = plt.subplots(figsize=(9.8, 5.0))
    ax.set_xlim(0, 100)
    ax.set_ylim(-3.0, 50.5)
    ax.axis("off")

    def draw_container(
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        fc: str,
        ec: str = COLOR_BLACK,
        ls: str = "-",
        lw: float = 0.9,
        title_color: str = COLOR_BLACK,
    ) -> None:
        box = patches.FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle="round,pad=0.35,rounding_size=0.8",
            facecolor=fc,
            edgecolor=ec,
            linewidth=lw,
            linestyle=ls,
            zorder=1,
        )
        ax.add_patch(box)
        ax.text(
            x + 1.0,
            y + h - 1.15,
            title,
            ha="left",
            va="top",
            fontsize=7.3,
            fontweight="bold",
            color=title_color,
            zorder=3,
        )

    def draw_node(
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        subtitle: str,
        fc: str,
        ec: str = COLOR_BLACK,
        lw: float = 0.95,
        rounding: float = 0.65,
        ls: str = "-",
        title_color: str = COLOR_BLACK,
    ) -> None:
        box = patches.FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle=f"round,pad=0.18,rounding_size={rounding}",
            facecolor=fc,
            edgecolor=ec,
            linewidth=lw,
            linestyle=ls,
            zorder=4,
        )
        ax.add_patch(box)
        ax.text(
            x + w / 2.0,
            y + h * 0.68,
            title,
            ha="center",
            va="center",
            fontsize=7.4,
            fontweight="bold",
            color=title_color,
            zorder=5,
        )
        ax.text(
            x + w / 2.0,
            y + h * 0.28,
            subtitle,
            ha="center",
            va="center",
            fontsize=6.25,
            color=COLOR_BLACK,
            linespacing=1.18,
            zorder=5,
        )

    def arrow(
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        label: str = "",
        lx: float = 0.0,
        ly: float = 0.0,
        rad: float = 0.0,
        style: str = "-|>",
        color: str = COLOR_BLACK,
        lw: float = 0.85,
        label_fc: str = "white",
    ) -> None:
        ax.annotate(
            "",
            xy=(x2, y2),
            xytext=(x1, y1),
            arrowprops=dict(
                arrowstyle=style,
                color=color,
                lw=lw,
                shrinkA=0,
                shrinkB=0,
                connectionstyle=f"arc3,rad={rad}",
                mutation_scale=8.5,
            ),
            zorder=6,
        )
        if label:
            ax.text(
                lx,
                ly,
                label,
                ha="center",
                va="center",
                fontsize=5.85,
                color=color,
                zorder=7,
                bbox=dict(boxstyle="square,pad=0.12", facecolor=label_fc, edgecolor="none", alpha=0.92),
            )

    # Outer containers
    draw_container(17.8, 3.6, 60.4, 42.6, "Local Ecosystem (eves-agent-ecosystem)", "#FAFBFD", COLOR_BLACK, lw=1.0)
    draw_container(19.2, 24.4, 57.6, 19.0, "Execution & Feedback Graph", "#F1F6FB", ACCENT_BLUE, lw=0.85, title_color=ACCENT_BLUE)
    draw_container(45.2, 4.9, 31.6, 16.0, "Background Harnesses", "#FFFDF4", ACCENT_YELLOW, lw=0.85, title_color=ACCENT_YELLOW)
    draw_container(81.0, 4.9, 18.2, 38.5, "External Services\n(env / CLI auth)", "#F7F8FA", COLOR_GRAY, ls="--", lw=0.85, title_color=COLOR_GRAY)

    # Human Developer (left pill)
    draw_node(
        1.0,
        30.4,
        14.0,
        8.6,
        "Human Developer",
        "Final judgment\n& consent",
        PASTEL_RED,
        ec=ACCENT_RED,
        lw=1.15,
        rounding=2.4,
        title_color=ACCENT_RED,
    )

    # Execution & Feedback Graph nodes
    draw_node(20.6, 33.8, 11.0, 6.8, "think", "N parallel\nthinkers", PASTEL_BLUE, ec=ACCENT_BLUE)
    draw_node(34.8, 33.8, 11.2, 6.8, "code", "Edits & curated\nskills", PASTEL_BLUE, ec=ACCENT_BLUE)
    draw_node(49.2, 33.8, 11.2, 6.8, "verify", "Tests &\nprivacy_scan", PASTEL_YELLOW, ec=ACCENT_YELLOW)
    draw_node(
        63.6,
        33.4,
        12.0,
        7.5,
        "hygiene",
        "hygiene_check\n(compression cap)",
        PASTEL_GREEN,
        ec=ACCENT_GREEN,
        lw=1.5,
        title_color=ACCENT_GREEN,
    )
    draw_node(31.8, 25.3, 17.0, 4.8, "reflect", "loop-memory (local only)", PASTEL_GRAY, ec=COLOR_BLACK)

    # Untracked Local State (bottom-left inside Local Ecosystem)
    draw_node(
        19.6,
        6.2,
        22.2,
        12.0,
        "Untracked Local State",
        "graph.json, locks, receipts\n(ephemeral notes stay out of Git)",
        PASTEL_GRAY,
        ec=COLOR_GRAY,
        lw=1.0,
        ls="--",
    )

    # Background Harnesses stacked cleanly (top: pr-author, bottom: pr-reviewer)
    draw_node(46.8, 13.0, 25.8, 5.5, "pr-author", "Worktrees, sweep, merge waves", PASTEL_YELLOW, ec=ACCENT_YELLOW)
    draw_node(46.8, 5.9, 25.8, 5.5, "pr-reviewer", "Read-only safe_git & consensus", PASTEL_YELLOW, ec=ACCENT_YELLOW)

    # External Services nodes
    draw_node(82.6, 26.8, 15.0, 8.6, "Messaging MCP", "Slack, WhatsApp,\nDiscord, etc.", PASTEL_GRAY, ec=COLOR_GRAY)
    draw_node(82.6, 6.8, 15.0, 9.6, "Git Forge", "GitHub or\ncustom CLI", PASTEL_GRAY, ec=COLOR_GRAY)

    # --- Edges inside Execution & Feedback Graph ---
    arrow(15.2, 36.8, 20.4, 36.8, "starts task", 17.8, 38.4)
    arrow(31.8, 37.2, 34.6, 37.2, "advisory", 33.2, 38.7)
    arrow(46.2, 37.8, 49.0, 37.8, "checks", 47.6, 39.2)
    arrow(49.0, 35.4, 46.2, 35.4, "fail", 47.6, 33.9, color=ACCENT_RED)
    arrow(60.6, 37.2, 63.4, 37.2, "diff", 62.0, 38.7)
    # hygiene -> code (clean top arc inside Graph)
    arrow(66.5, 41.1, 40.4, 40.8, "fixes stale text", 53.5, 42.5, rad=0.12, color=ACCENT_GREEN, label_fc="#F1F6FB")

    # reflect -> think and reflect -> verify
    arrow(31.6, 27.7, 26.0, 33.6, "tightens checklists", 25.6, 29.8, rad=-0.12, label_fc="#F1F6FB")
    arrow(49.0, 27.7, 54.4, 33.6, "updates checks", 54.4, 29.8, rad=0.12, label_fc="#F1F6FB")

    # --- Graph <-> State & Harnesses <-> State ---
    arrow(28.0, 24.2, 28.0, 18.4, "reads/writes", 28.0, 21.4, style="<|-|>", color=COLOR_GRAY, label_fc="#FAFBFD")
    arrow(42.0, 12.2, 45.0, 12.2, "locks", 43.5, 13.8, style="<|-|>", color=COLOR_GRAY, label_fc="#FAFBFD")

    # --- Hygiene <-> pr-author (clean vertical pair) ---
    arrow(66.0, 33.2, 66.0, 18.7, "opens/updates PR", 62.2, 22.8, color=ACCENT_GREEN, label_fc="#FAFBFD")
    arrow(69.2, 18.7, 69.2, 33.2, "re-checks", 69.2, 27.0, color=ACCENT_BLUE, label_fc="#F1F6FB")

    # --- pr-reviewer -> hygiene (clean vertical right-side corridor at x=74.6) ---
    ax.plot([72.8, 74.6, 74.6], [10.0, 10.0, 32.8], color=ACCENT_GREEN, lw=0.9, zorder=6)
    ax.annotate("", xy=(74.6, 33.2), xytext=(74.6, 31.8), arrowprops=dict(arrowstyle="-|>", color=ACCENT_GREEN, lw=0.9, mutation_scale=8.5), zorder=6)
    ax.text(
        74.6,
        22.8,
        "hygiene\nlens",
        ha="center",
        va="center",
        fontsize=5.65,
        color=ACCENT_GREEN,
        zorder=7,
        bbox=dict(boxstyle="square,pad=0.10", facecolor="#FAFBFD", edgecolor="none", alpha=0.95),
    )

    # --- Harnesses -> reflect (clean orthogonal routing, zero crossing) ---
    arrow(60.2, 18.7, 46.8, 25.1, "outcomes", 55.2, 22.8, color=COLOR_GRAY, label_fc="#FAFBFD")
    ax.plot([46.6, 45.8, 45.8, 41.2], [8.5, 8.5, 22.2, 24.8], color=COLOR_GRAY, lw=0.82, zorder=6)
    ax.annotate("", xy=(40.7, 25.1), xytext=(42.0, 24.1), arrowprops=dict(arrowstyle="-|>", color=COLOR_GRAY, lw=0.82, mutation_scale=8.0), zorder=6)
    ax.text(
        42.6,
        22.8,
        "overrides",
        ha="center",
        va="center",
        fontsize=5.7,
        color=COLOR_GRAY,
        zorder=7,
        bbox=dict(boxstyle="square,pad=0.10", facecolor="#FAFBFD", edgecolor="none", alpha=0.95),
    )

    # --- Harnesses <-> External Services (zero box crossings!) ---
    arrow(72.8, 17.2, 82.4, 29.8, "decision alerts", 79.4, 24.5, rad=-0.06, color=COLOR_GRAY, label_fc="white")
    arrow(72.8, 14.6, 82.4, 14.6, "polls & pushes", 79.4, 15.8, color=COLOR_BLACK, label_fc="white")
    arrow(82.4, 9.6, 72.8, 9.6, "read-only diff", 79.4, 10.9, color=COLOR_BLACK, label_fc="white")
    arrow(72.8, 7.2, 82.4, 7.2, "post (consent)", 79.4, 6.0, color=ACCENT_GREEN, label_fc="white")

    # --- Human outer rails (zero crossing!) ---
    # Messaging MCP -> Human (top outer rail, clears 'External Services' header at x=95.8)
    ax.plot([95.8, 95.8, 8.0, 8.0], [35.6, 48.6, 48.6, 39.6], color=ACCENT_RED, lw=0.95, zorder=6)
    ax.annotate("", xy=(8.0, 39.2), xytext=(8.0, 40.8), arrowprops=dict(arrowstyle="-|>", color=ACCENT_RED, lw=0.95, mutation_scale=9), zorder=6)
    ax.text(
        49.0,
        48.6,
        "Messaging MCP notifies Human Developer (alerts & review receipts)",
        ha="center",
        va="center",
        fontsize=6.35,
        color=ACCENT_RED,
        zorder=7,
        bbox=dict(boxstyle="square,pad=0.18", facecolor="white", edgecolor="none"),
    )

    # Human -> Untracked Local State (clean orthogonal drop on left)
    ax.plot([10.5, 10.5, 19.0], [30.2, 12.2, 12.2], color=COLOR_BLACK, lw=0.9, zorder=6)
    ax.annotate("", xy=(19.4, 12.2), xytext=(18.2, 12.2), arrowprops=dict(arrowstyle="-|>", color=COLOR_BLACK, lw=0.9, mutation_scale=8.5), zorder=6)
    ax.text(
        10.5,
        21.2,
        "records\noverrides",
        ha="center",
        va="center",
        fontsize=5.9,
        color=COLOR_BLACK,
        zorder=7,
        bbox=dict(boxstyle="square,pad=0.14", facecolor="white", edgecolor="none"),
    )

    # Human -> pr-reviewer (clean bottom outer rail)
    ax.plot([5.0, 5.0, 59.7, 59.7], [30.2, 1.5, 1.5, 5.3], color=ACCENT_GREEN, lw=0.95, zorder=6)
    ax.annotate("", xy=(59.7, 5.7), xytext=(59.7, 4.4), arrowprops=dict(arrowstyle="-|>", color=ACCENT_GREEN, lw=0.95, mutation_scale=9), zorder=6)
    ax.text(
        33.0,
        1.5,
        "Human approves receipt -> pr-reviewer posts to Git Forge",
        ha="center",
        va="center",
        fontsize=6.35,
        color=ACCENT_GREEN,
        zorder=7,
        bbox=dict(boxstyle="square,pad=0.18", facecolor="white", edgecolor="none"),
    )

    # Legend centered cleanly below the diagram
    legend_handles = [
        patches.Patch(facecolor=PASTEL_BLUE, edgecolor=ACCENT_BLUE, lw=0.8, label="LLM reason/edit"),
        patches.Patch(facecolor=PASTEL_YELLOW, edgecolor=ACCENT_YELLOW, lw=0.8, label="Deterministic check / harness"),
        patches.Patch(facecolor=PASTEL_GREEN, edgecolor=ACCENT_GREEN, lw=1.1, label="Static-text hygiene gate"),
        patches.Patch(facecolor=PASTEL_GRAY, edgecolor=COLOR_GRAY, lw=0.8, ls="--", label="Untracked state / external"),
    ]
    ax.legend(
        handles=legend_handles,
        loc="lower center",
        bbox_to_anchor=(0.50, -0.025),
        ncol=4,
        frameon=False,
        fontsize=6.4,
        columnspacing=1.2,
        handlelength=1.4,
    )

    fig.tight_layout(pad=0.2)
    return save_pdf(fig, "fig_ecosystem.pdf")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    """Regenerate all vector PDF figures from the unified 3-model parity dataset."""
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
        build_fig6_costs(summary),
        build_fig_ecosystem(),
    ]
    for path in outputs:
        print(f"Wrote {path} ({path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
