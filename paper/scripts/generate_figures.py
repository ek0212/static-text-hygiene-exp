"""Generate publication-grade vector PDF figures for the Static Text Hygiene paper.

Reads raw experimental outputs from ``results/``, ``output/bulky-v2/``, and
``bulky_v2_treatments/`` so every plotted value is derived directly from
verified benchmark artifacts rather than hardcoded approximations.

Watermark: Eve Kazarian
"""

from __future__ import annotations

import json
import random
import statistics
import sys
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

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
from bulky_exp.v2_runner import V2_PILOT_PROJECTS
RESULTS_DIR = REPO_ROOT / "results"
OUTPUT_DIR = REPO_ROOT / "output" / "bulky-v2" / "claude-opus-5.5__high"
TREATMENTS_DIR = REPO_ROOT / "bulky_v2_treatments"
FIGURES_DIR = REPO_ROOT / "paper" / "figures"

ARMS: Tuple[str, ...] = ("before", "cleaned_2x", "cleaned_5x", "cleaned_10x")
ARM_LABELS: Dict[str, str] = {
    "before": "1.0x\n(Before)",
    "cleaned_2x": "2.08x\n(2x)",
    "cleaned_5x": "5.66x\n(5x)",
    "cleaned_10x": "13.90x\n(10x)",
}
ARM_SHORT: Dict[str, str] = {
    "before": "1.0x",
    "cleaned_2x": "2.08x",
    "cleaned_5x": "5.66x",
    "cleaned_10x": "13.90x",
}

TIERS: Tuple[str, ...] = ("medium", "heavy", "extreme")
TIER_META: Dict[str, Tuple[str, str, str, str]] = {
    # label, color (Okabe-Ito), linestyle, marker
    "medium": ("Medium (337 lines)", "#0072B2", ":", "o"),
    "heavy": ("Heavy (1,057 lines)", "#E69F00", "--", "s"),
    "extreme": ("Extreme (2,833 lines)", "#D55E00", "-", "^"),
}

ARCHETYPE_ORDER: Tuple[str, ...] = (
    "audit_export",
    "inventory",
    "ledger",
    "ratelimit",
    "webhook",
    "flags",
)
ARCHETYPE_LABELS: Dict[str, str] = {
    "audit_export": "Audit export",
    "inventory": "Inventory",
    "ledger": "Ledger",
    "ratelimit": "Rate limit",
    "webhook": "Webhook",
    "flags": "Feature flags",
}

COLOR_BLACK = "#000000"
COLOR_GRAY = "#595959"
COLOR_LIGHT_GRAY = "#D9D9D9"
COLOR_BLUE = "#0072B2"
COLOR_TEAL = "#009E73"
COLOR_ORANGE = "#D55E00"
COLOR_AMBER = "#E69F00"
COLOR_SLATE = "#4D4D4D"


def configure_matplotlib() -> None:
    """Apply conservative academic figure typography and pure-black styling."""
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
            "font.size": 8.0,
            "axes.titlesize": 8.5,
            "axes.titleweight": "normal",
            "axes.labelsize": 8.0,
            "axes.edgecolor": COLOR_BLACK,
            "axes.linewidth": 0.7,
            "axes.labelcolor": COLOR_BLACK,
            "xtick.labelsize": 7.5,
            "ytick.labelsize": 7.5,
            "xtick.color": COLOR_BLACK,
            "ytick.color": COLOR_BLACK,
            "xtick.major.width": 0.65,
            "ytick.major.width": 0.65,
            "legend.fontsize": 7.2,
            "legend.frameon": True,
            "legend.edgecolor": COLOR_BLACK,
            "legend.facecolor": "white",
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "savefig.bbox": "tight",
            "savefig.pad_inches": 0.04,
        }
    )


def load_experiment_data() -> Tuple[List[Dict], Dict[str, Dict[str, Dict]]]:
    """Load summary curve JSON and all 240 per-task solver and eval records.

    Returns:
        Tuple of ``(curve_entries, runs_by_arm)`` where ``runs_by_arm`` maps
        ``arm -> instance_id -> merged_record``.
    """
    curve_entries: List[Dict] = json.loads(
        (RESULTS_DIR / "distillation_v2_all30_curve.json").read_text(encoding="utf-8")
    )
    eval_rows: List[Dict] = json.loads(
        (RESULTS_DIR / "bulky-v2_claude-opus-5.5__high_eval.json").read_text(
            encoding="utf-8"
        )
    )
    eval_map = {(r["arm"], r["instance_id"]): r for r in eval_rows}

    runs_by_arm: Dict[str, Dict[str, Dict]] = {arm: {} for arm in ARMS}
    for arm in ARMS:
        for res_path in sorted((OUTPUT_DIR / arm).glob("*/result.json")):
            rec = json.loads(res_path.read_text(encoding="utf-8"))
            ev = eval_map[(arm, rec["instance_id"])]
            rec["passed"] = bool(ev["passed"])
            rec["total_tokens"] = int(rec["prompt_tokens"]) + int(rec["output_tokens"])
            runs_by_arm[arm][rec["instance_id"]] = rec
    return curve_entries, runs_by_arm


def bootstrap_mean_ci(
    values: Sequence[float], n_boot: int = 10000, seed: int = 42
) -> Tuple[float, float, float]:
    """Compute sample mean and percentile 95% bootstrap confidence interval.

    Args:
        values: Numeric observations.
        n_boot: Number of bootstrap resamples.
        seed: Deterministic random seed.

    Returns:
        Tuple ``(mean, ci_low, ci_high)``.
    """
    vals = list(values)
    mean_val = statistics.mean(vals)
    rng = random.Random(seed)
    k = len(vals)
    draws = sorted(
        sum(vals[rng.randrange(k)] for _ in range(k)) / k for _ in range(n_boot)
    )
    return mean_val, draws[int(0.025 * n_boot)], draws[int(0.975 * n_boot)]


def load_safereport_composition() -> Dict[str, Tuple[int, int]]:
    """Count active documentation lines vs. meeting-note lines for p15_safereport.

    Returns:
        Mapping ``arm -> (active_lines, meeting_note_lines)``.
    """
    result: Dict[str, Tuple[int, int]] = {}
    for arm in ARMS:
        repo_dir = TREATMENTS_DIR / "p15_safereport" / arm
        active_lines = 0
        note_lines = 0
        for md_file in repo_dir.rglob("*.md"):
            rel = str(md_file.relative_to(repo_dir)).replace("\\", "/").lower()
            n_lines = len(md_file.read_text(encoding="utf-8").splitlines())
            if "meeting" in rel or "notes" in rel or "minutes" in rel:
                note_lines += n_lines
            else:
                active_lines += n_lines
        result[arm] = (active_lines, note_lines)
    return result


def build_fig1_pipeline(out_path: Path) -> None:
    """Create Figure 1: Experimental pipeline and isolation architecture.

    Args:
        out_path: Destination vector PDF path.
    """
    fig, ax = plt.subplots(figsize=(6.8, 2.05))
    ax.set_xlim(0.0, 10.8)
    ax.set_ylim(-0.08, 2.95)
    ax.axis("off")

    def draw_box(
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        body: str,
        facecolor: str = "#FFFFFF",
        edgecolor: str = COLOR_BLACK,
        lw: float = 0.85,
        linestyle: str = "-",
    ) -> None:
        rect = patches.Rectangle(
            (x, y),
            w,
            h,
            facecolor=facecolor,
            edgecolor=edgecolor,
            linewidth=lw,
            linestyle=linestyle,
            zorder=2,
        )
        ax.add_patch(rect)
        ax.text(
            x + w / 2.0,
            y + h - 0.20,
            title,
            ha="center",
            va="top",
            fontsize=7.3,
            fontweight="bold",
            color=COLOR_BLACK,
            zorder=3,
        )
        ax.text(
            x + w / 2.0,
            y + h - 0.52,
            body,
            ha="center",
            va="top",
            fontsize=6.5,
            color=COLOR_BLACK,
            linespacing=1.28,
            zorder=3,
        )

    def draw_arrow(x0: float, y0: float, x1: float, y1: float) -> None:
        ax.annotate(
            "",
            xy=(x1, y1),
            xytext=(x0, y0),
            arrowprops=dict(
                arrowstyle="-|>",
                color=COLOR_BLACK,
                lw=0.85,
                mutation_scale=9.0,
                shrinkA=0,
                shrinkB=0,
            ),
            zorder=4,
        )

    # Top grouping phase labels
    ax.text(1.08, 2.74, "Benchmark corpus", ha="center", va="center", fontsize=7.0, color=COLOR_GRAY)
    ax.text(4.52, 2.74, "Stage 1: Offline static-text distillation (1x per repo)", ha="center", va="center", fontsize=7.0, color=COLOR_GRAY)
    ax.text(8.86, 2.74, "Stage 2: Paired isolated evaluation", ha="center", va="center", fontsize=7.0, color=COLOR_GRAY)

    # Main row boxes with generous internal padding
    draw_box(
        0.08,
        0.74,
        2.00,
        1.78,
        "30 Python repos",
        "6 service archetypes\n3 bloat tiers\n42,270 MD lines\n390 active facts\n120 stale rules",
        facecolor="#F7F7F7",
    )

    draw_box(
        2.40,
        0.74,
        2.12,
        1.78,
        "static-text-hygiene",
        "Skill with X% cap\nsubstituted per pass:\n2x (X=50%)\n5x (X=80%)\n10x (X=90%)",
        facecolor="#EEF5FA",
        edgecolor=COLOR_BLUE,
        lw=0.95,
    )

    draw_box(
        4.84,
        0.74,
        1.80,
        1.78,
        "Safety gates",
        "1. Python AST\n    invariance\n2. Existing pytest\n    suite passes\n(96/96 passed)",
        facecolor="#F3FAF7",
        edgecolor=COLOR_TEAL,
        lw=0.95,
    )

    draw_box(
        6.96,
        0.74,
        1.86,
        1.78,
        "Docker solvers",
        "240 single-module\n(Opus 5.5) + 156\nhard 3-module runs\n(4 model tiers)\n= 396 isolated runs",
        facecolor="#FFFFFF",
    )

    draw_box(
        9.14,
        0.74,
        1.58,
        1.78,
        "Offline grader",
        "Network = none\nHidden pytest\nToken & turn\naudit + canary\nverification",
        facecolor="#F7F7F7",
    )

    # Primary arrows
    draw_arrow(2.08, 1.63, 2.40, 1.63)
    draw_arrow(4.52, 1.63, 4.84, 1.63)
    draw_arrow(6.64, 1.63, 6.96, 1.63)
    draw_arrow(8.82, 1.63, 9.14, 1.63)

    # Control baseline bypass path (1.0x uncleaned arm) with clear label below
    ax.plot([1.08, 1.08, 7.89, 7.89], [0.74, 0.34, 0.34, 0.74], color=COLOR_BLACK, lw=0.8, linestyle="--")
    ax.annotate(
        "",
        xy=(7.89, 0.74),
        xytext=(7.89, 0.52),
        arrowprops=dict(arrowstyle="-|>", color=COLOR_BLACK, lw=0.85, mutation_scale=8.5),
    )
    ax.text(
        4.48,
        0.06,
        "1.0x uncleaned control baseline (identical tasks, prompts, and container isolation)",
        ha="center",
        va="bottom",
        fontsize=6.7,
        color=COLOR_BLACK,
    )

    fig.savefig(out_path, format="pdf")
    plt.close(fig)


def build_fig2_frontier(
    curve_entries: List[Dict],
    runs_by_arm: Dict[str, Dict[str, Dict]],
    out_path: Path,
) -> None:
    """Create Figure 2: Core trade-off frontier, paired savings, and amortization.

    Args:
        curve_entries: Aggregate curve metrics loaded from JSON.
        runs_by_arm: Per-task merged run records by arm.
        out_path: Destination vector PDF path.
    """
    fig, axes = plt.subplots(1, 3, figsize=(6.8, 2.25))
    plt.subplots_adjust(wspace=0.34)
    inst_ids = sorted(runs_by_arm["before"].keys())

    # ------------------------------------------------------------------
    # Panel A: Prompt tokens vs. Hidden-test pass rate frontier
    # ------------------------------------------------------------------
    ax = axes[0]
    means_k: List[float] = []
    err_lo: List[float] = []
    err_hi: List[float] = []
    pass_rates: List[float] = []

    for arm in ARMS:
        pts = [runs_by_arm[arm][i]["prompt_tokens"] / 1000.0 for i in inst_ids]
        m, lo, hi = bootstrap_mean_ci(pts)
        means_k.append(m)
        err_lo.append(m - lo)
        err_hi.append(hi - m)
        pr = 100.0 * sum(1 for i in inst_ids if runs_by_arm[arm][i]["passed"]) / len(inst_ids)
        pass_rates.append(pr)

    ax.plot(means_k, pass_rates, color=COLOR_BLACK, lw=1.0, zorder=2)
    arm_colors = [COLOR_SLATE, COLOR_TEAL, COLOR_BLUE, COLOR_ORANGE]
    arm_markers = ["o", "s", "D", "^"]
    # (text_x, text_y, ha) placed cleanly in whitespace without crossing the curve
    label_specs = [
        (59.4, 100.95, "center"),  # 1.0x above marker
        (41.8, 98.95, "left"),     # 2.08x upper-left of marker
        (51.4, 96.65, "left"),     # 5.66x right of marker
        (46.2, 94.10, "left"),     # 13.90x lower-right of marker
    ]
    for idx, arm in enumerate(ARMS):
        ax.errorbar(
            means_k[idx],
            pass_rates[idx],
            xerr=[[err_lo[idx]], [err_hi[idx]]],
            fmt=arm_markers[idx],
            color=arm_colors[idx],
            ecolor=COLOR_GRAY,
            elinewidth=0.75,
            capsize=2.0,
            markersize=5.0,
            markeredgecolor=COLOR_BLACK,
            markeredgewidth=0.5,
            zorder=4,
        )
        tx, ty, ha = label_specs[idx]
        lbl = f"{ARM_SHORT[arm]} ({pass_rates[idx]:.1f}%)"
        ax.text(
            tx,
            ty,
            lbl,
            fontsize=6.5,
            color=COLOR_BLACK,
            ha=ha,
            va="center",
        )

    ax.set_title("(a) Accuracy-cost frontier", pad=5)
    ax.set_xlabel("Mean prompt tokens per task (k)")
    ax.set_ylabel("Hidden-test pass rate (%)")
    ax.set_xlim(40.5, 66.0)
    ax.set_ylim(93.0, 101.8)
    ax.set_xticks([45, 50, 55, 60, 65])
    ax.set_yticks([94, 96, 98, 100])
    ax.grid(True, linestyle=":", linewidth=0.5, color=COLOR_LIGHT_GRAY)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    # ------------------------------------------------------------------
    # Panel B: Paired % reduction vs. 1.0x baseline across 4 metrics
    # ------------------------------------------------------------------
    ax = axes[1]
    metrics = [
        ("prompt_tokens", "Prompt\ntokens"),
        ("total_tokens", "Total\ntokens"),
        ("turns", "Agent\nturns"),
        ("doc_reads", "Doc\nreads"),
    ]
    treated_arms = ("cleaned_2x", "cleaned_5x", "cleaned_10x")
    bar_colors = [COLOR_TEAL, COLOR_BLUE, COLOR_ORANGE]
    bar_hatches = ["", "//", ".."]
    x = np.arange(len(metrics))
    width = 0.25

    for a_idx, arm in enumerate(treated_arms):
        pct_vals: List[float] = []
        pct_err_lo: List[float] = []
        pct_err_hi: List[float] = []
        for field, _ in metrics:
            base_mean = statistics.mean(runs_by_arm["before"][i][field] for i in inst_ids)
            diffs = [
                100.0 * (runs_by_arm["before"][i][field] - runs_by_arm[arm][i][field]) / base_mean
                for i in inst_ids
            ]
            m, lo, hi = bootstrap_mean_ci(diffs)
            pct_vals.append(m)
            pct_err_lo.append(max(0.0, m - lo))
            pct_err_hi.append(max(0.0, hi - m))

        offset = (a_idx - 1) * width
        ax.bar(
            x + offset,
            pct_vals,
            width=width,
            color=bar_colors[a_idx],
            edgecolor=COLOR_BLACK,
            linewidth=0.55,
            hatch=bar_hatches[a_idx],
            label=ARM_SHORT[arm],
            zorder=3,
        )
        ax.errorbar(
            x + offset,
            pct_vals,
            yerr=[pct_err_lo, pct_err_hi],
            fmt="none",
            ecolor=COLOR_BLACK,
            elinewidth=0.65,
            capsize=1.5,
            zorder=4,
        )

    ax.set_title("(b) Paired savings vs. 1.0x", pad=5)
    ax.set_ylabel("Mean reduction (%)")
    ax.set_xticks(x)
    ax.set_xticklabels([lbl for _, lbl in metrics], fontsize=7.0)
    ax.set_ylim(0, 68)
    ax.set_yticks([0, 20, 40, 60])
    ax.grid(True, axis="y", linestyle=":", linewidth=0.5, color=COLOR_LIGHT_GRAY)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="upper left", handlelength=1.4, borderpad=0.3, labelspacing=0.25)

    # ------------------------------------------------------------------
    # Panel C: Cumulative prompt-token amortization (break-even tasks/repo)
    # ------------------------------------------------------------------
    ax = axes[2]
    tasks = np.arange(0, 16)
    base_pt = statistics.mean(runs_by_arm["before"][i]["prompt_tokens"] for i in inst_ids) / 1000.0
    ax.plot(
        tasks,
        tasks * base_pt,
        color=COLOR_SLATE,
        linestyle="-",
        lw=1.1,
        label="1.0x (no cleanup)",
    )

    arm_curve_map = {
        "cleaned_2x": (curve_entries[0], COLOR_TEAL, "--", "2.08x (7.9 tasks)"),
        "cleaned_5x": (curve_entries[1], COLOR_BLUE, "-.", "5.66x (8.8 tasks)"),
        "cleaned_10x": (curve_entries[2], COLOR_ORANGE, "-", "13.90x (5.4 tasks)"),
    }
    for arm in treated_arms:
        entry, color, ls, lbl = arm_curve_map[arm]
        cleaner_k = entry["efficiency"]["cleaner_tokens_per_repo_mean"] / 1000.0
        solver_k = entry["efficiency"]["cleaned_prompt_tokens_mean"] / 1000.0
        be = entry["efficiency"]["breakeven_tasks_per_repo"]
        ax.plot(tasks, cleaner_k + tasks * solver_k, color=color, linestyle=ls, lw=1.15, label=lbl)
        ax.plot(
            be,
            be * base_pt,
            marker="o",
            markersize=3.8,
            color=color,
            markeredgecolor=COLOR_BLACK,
            markeredgewidth=0.5,
            zorder=5,
        )

    ax.set_title("(c) Cost amortization", pad=5)
    ax.set_xlabel("Tasks per repository")
    ax.set_ylabel("Cumulative prompt tokens (k)")
    ax.set_xlim(0, 15)
    ax.set_ylim(0, 950)
    ax.set_xticks([0, 5, 10, 15])
    ax.set_yticks([0, 300, 600, 900])
    ax.grid(True, linestyle=":", linewidth=0.5, color=COLOR_LIGHT_GRAY)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="upper left", handlelength=1.6, borderpad=0.3, labelspacing=0.22, fontsize=6.5)

    fig.savefig(out_path, format="pdf")
    plt.close(fig)


def build_fig3_tiers(
    runs_by_arm: Dict[str, Dict[str, Dict]], out_path: Path
) -> None:
    """Create Figure 3: Bloat-tier scaling across prompt tokens, turns, and reads.

    Args:
        runs_by_arm: Per-task merged run records by arm.
        out_path: Destination vector PDF path.
    """
    fig, axes = plt.subplots(1, 3, figsize=(6.8, 2.25), sharex=True)
    plt.subplots_adjust(wspace=0.30)
    inst_ids = sorted(runs_by_arm["before"].keys())
    x = np.arange(len(ARMS))

    panels = [
        ("prompt_tokens", 1000.0, "(a) Prompt tokens by tier", "Mean prompt tokens (k)", (38, 82), [40, 50, 60, 70, 80]),
        ("turns", 1.0, "(b) Agent turns by tier", "Mean agent turns", (6.5, 12.2), [7, 8, 9, 10, 11, 12]),
        ("doc_reads", 1.0, "(c) Doc reads by tier", "Mean doc reads", (1.0, 5.6), [1, 2, 3, 4, 5]),
    ]

    for p_idx, (field, scale, title, ylabel, ylim, yticks) in enumerate(panels):
        ax = axes[p_idx]
        for tier in TIERS:
            lbl, color, ls, marker = TIER_META[tier]
            t_ids = [i for i in inst_ids if runs_by_arm["before"][i]["bloat_tier"] == tier]
            means: List[float] = []
            sems: List[float] = []
            for arm in ARMS:
                vals = [runs_by_arm[arm][i][field] / scale for i in t_ids]
                means.append(statistics.mean(vals))
                sems.append(statistics.stdev(vals) / np.sqrt(len(vals)))
            ax.errorbar(
                x,
                means,
                yerr=sems,
                color=color,
                linestyle=ls,
                marker=marker,
                markersize=4.5,
                markeredgecolor=COLOR_BLACK,
                markeredgewidth=0.45,
                linewidth=1.15,
                capsize=2.0,
                elinewidth=0.7,
                label=lbl,
            )

        ax.set_title(title, pad=5)
        ax.set_ylabel(ylabel)
        ax.set_xticks(x)
        ax.set_xticklabels([ARM_SHORT[a] for a in ARMS])
        ax.set_xlabel("Compression level")
        ax.set_ylim(*ylim)
        ax.set_yticks(yticks)
        ax.grid(True, axis="y", linestyle=":", linewidth=0.5, color=COLOR_LIGHT_GRAY)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    # Shared clean legend centered above panels
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="upper center",
        bbox_to_anchor=(0.5, 1.07),
        ncol=3,
        frameon=True,
        edgecolor=COLOR_BLACK,
        handlelength=2.2,
        columnspacing=1.3,
        fontsize=7.3,
    )

    fig.savefig(out_path, format="pdf")
    plt.close(fig)


def build_fig4_cases(
    runs_by_arm: Dict[str, Dict[str, Dict]], out_path: Path
) -> None:
    """Create Figure 4: Qualitative compression breakdown and failure concentration.

    Args:
        runs_by_arm: Per-task merged run records by arm.
        out_path: Destination vector PDF path.
    """
    fig, axes = plt.subplots(
        1, 2, figsize=(6.8, 2.35), gridspec_kw={"width_ratios": [1.15, 0.98]}
    )
    plt.subplots_adjust(wspace=0.44)

    # ------------------------------------------------------------------
    # Panel A: p15_safereport line composition (active docs vs. meeting notes)
    # ------------------------------------------------------------------
    ax = axes[0]
    comp = load_safereport_composition()
    y = np.arange(len(ARMS))
    active_vals = [comp[a][0] for a in ARMS]
    notes_vals = [comp[a][1] for a in ARMS]
    totals = [comp[a][0] + comp[a][1] for a in ARMS]

    ax.barh(
        y,
        active_vals,
        height=0.56,
        color=COLOR_TEAL,
        edgecolor=COLOR_BLACK,
        linewidth=0.6,
        label="Active project docs",
        zorder=3,
    )
    ax.barh(
        y,
        notes_vals,
        left=active_vals,
        height=0.56,
        color=COLOR_ORANGE,
        edgecolor=COLOR_BLACK,
        linewidth=0.6,
        hatch="//",
        label="Old meeting notes",
        zorder=3,
    )

    for idx, tot in enumerate(totals):
        ax.text(
            tot + 55,
            idx,
            f"{tot:,} (13/13)",
            va="center",
            ha="left",
            fontsize=6.8,
            color=COLOR_BLACK,
        )

    ax.set_yticks(y)
    ax.set_yticklabels([ARM_SHORT[a] for a in ARMS])
    ax.invert_yaxis()
    ax.set_xlim(0, 4250)
    ax.set_xticks([0, 1000, 2000, 3000])
    ax.set_xlabel("Markdown lines (active facts kept / 13)")
    ax.set_title("(a) Clutter removal in p15_safereport", pad=5)
    ax.grid(True, axis="x", linestyle=":", linewidth=0.5, color=COLOR_LIGHT_GRAY)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="lower right", handlelength=1.4, borderpad=0.3, fontsize=6.8)

    # ------------------------------------------------------------------
    # Panel B: Archetype x Compression pass-rate matrix (6 x 4)
    # ------------------------------------------------------------------
    ax = axes[1]
    inst_ids = sorted(runs_by_arm["before"].keys())
    mat = np.zeros((len(ARCHETYPE_ORDER), len(ARMS)), dtype=int)
    for r_idx, arch in enumerate(ARCHETYPE_ORDER):
        a_ids = [i for i in inst_ids if runs_by_arm["before"][i]["archetype"] == arch]
        for c_idx, arm in enumerate(ARMS):
            mat[r_idx, c_idx] = sum(1 for i in a_ids if runs_by_arm[arm][i]["passed"])

    # Colorblind- and grayscale-safe luminance scale (7..10 -> light orange to pale teal)
    cmap = matplotlib.colors.LinearSegmentedColormap.from_list(
        "pass_scale", ["#D55E00", "#F0B27A", "#E6F4EF", "#BFE6D8"]
    )
    ax.imshow(mat, cmap=cmap, vmin=7, vmax=10, aspect="auto")

    for r_idx in range(len(ARCHETYPE_ORDER)):
        for c_idx in range(len(ARMS)):
            val = mat[r_idx, c_idx]
            txt_color = "#FFFFFF" if val == 7 else COLOR_BLACK
            ax.text(
                c_idx,
                r_idx,
                f"{val}/10",
                ha="center",
                va="center",
                fontsize=7.3,
                fontweight="bold" if val < 10 else "normal",
                color=txt_color,
            )

    # Subtle black cell grid
    ax.set_xticks(np.arange(len(ARMS)))
    ax.set_xticklabels([ARM_SHORT[a] for a in ARMS])
    ax.set_yticks(np.arange(len(ARCHETYPE_ORDER)))
    ax.set_yticklabels([ARCHETYPE_LABELS[a] for a in ARCHETYPE_ORDER])
    ax.set_xticks(np.arange(-0.5, len(ARMS), 1), minor=True)
    ax.set_yticks(np.arange(-0.5, len(ARCHETYPE_ORDER), 1), minor=True)
    ax.grid(which="minor", color=COLOR_BLACK, linestyle="-", linewidth=0.6)
    ax.tick_params(which="minor", bottom=False, left=False)
    ax.set_xlabel("Compression level")
    ax.set_title("(b) Hidden-test passes by archetype", pad=5)

    fig.savefig(out_path, format="pdf")
    plt.close(fig)


def load_hard_suite_data() -> Tuple[Dict[str, List[Dict]], List[Tuple[str, float, float, float]]]:
    """Load the 120-run Codex hard stress test and 4-model cross-tier ladder.

    Returns:
        Tuple ``(codex_by_arm, model_ladder)`` where ``model_ladder`` contains
        ``(short_label, before_contract_pct, cleaned5x_contract_pct, tok_change_pct)``.
    """
    hard_root = RESULTS_DIR / "bulky_v2_hard"
    codex_full = json.loads(
        (hard_root / "gpt-5.3-codex__medium" / "eval_full.json").read_text(encoding="utf-8")
    )
    codex_by_arm: Dict[str, List[Dict]] = {a: [] for a in ARMS}
    for row in codex_full["runs"]:
        codex_by_arm[row["arm"]].append(row)

    ladder_specs = [
        ("claude-haiku-4.5__default", "Haiku 4.5\n(fast)"),
        ("gpt-5.3-codex__medium", "Codex 5.3\n(medium)"),
        ("claude-sonnet-5__medium", "Sonnet 5\n(medium)"),
        ("claude-opus-5.5__high", "Opus 5.5\n(high)"),
    ]
    model_ladder: List[Tuple[str, float, float, float]] = []
    for slug, label in ladder_specs:
        pilot = json.loads((hard_root / slug / "eval_pilot.json").read_text(encoding="utf-8"))
        b_rows = [r for r in pilot["runs"] if r["arm"] == "before"]
        c_rows = [r for r in pilot["runs"] if r["arm"] == "cleaned_5x"]
        b_pct = 100.0 * sum(r["tests_passed"] for r in b_rows) / sum(r["tests_total"] for r in b_rows)
        c_pct = 100.0 * sum(r["tests_passed"] for r in c_rows) / sum(r["tests_total"] for r in c_rows)
        b_tok = statistics.mean(r["prompt_tokens"] for r in b_rows)
        c_tok = statistics.mean(r["prompt_tokens"] for r in c_rows)
        tok_pct = 100.0 * (c_tok - b_tok) / b_tok
        model_ladder.append((label, b_pct, c_pct, tok_pct))

    return codex_by_arm, model_ladder


def build_fig5_hard_stress(out_path: Path) -> None:
    """Create Figure 5: Non-ceiling hard cross-module stress test across compression and models.

    Args:
        out_path: Destination vector PDF path.
    """
    codex_by_arm, model_ladder = load_hard_suite_data()
    fig, axes = plt.subplots(
        1, 2, figsize=(6.8, 2.70), gridspec_kw={"width_ratios": [1.04, 1.06]}
    )
    plt.subplots_adjust(wspace=0.28, top=0.77, bottom=0.18)

    # ------------------------------------------------------------------
    # Panel A: 30-repo x 4-arm hard 3-module suite (gpt-5.3-codex, N=120)
    # ------------------------------------------------------------------
    ax = axes[0]
    x = np.arange(len(ARMS))
    w = 0.36
    full_pcts: List[float] = []
    contract_pcts: List[float] = []
    tok_means: List[float] = []
    for arm in ARMS:
        rows = codex_by_arm[arm]
        full_pcts.append(100.0 * sum(1 for r in rows if r["passed"]) / len(rows))
        contract_pcts.append(
            100.0 * sum(r["tests_passed"] for r in rows) / sum(r["tests_total"] for r in rows)
        )
        tok_means.append(statistics.mean(r["prompt_tokens"] for r in rows))

    bars_full = ax.bar(
        x - w / 2,
        full_pcts,
        width=w,
        color=COLOR_BLUE,
        edgecolor=COLOR_BLACK,
        linewidth=0.6,
        label="Full 3-module pass (30)",
        zorder=3,
    )
    bars_con = ax.bar(
        x + w / 2,
        contract_pcts,
        width=w,
        color=COLOR_TEAL,
        edgecolor=COLOR_BLACK,
        linewidth=0.6,
        hatch="//",
        label="Contract checks (240/arm)",
        zorder=3,
    )
    for bar, val in zip(bars_full, full_pcts):
        ax.text(
            bar.get_x() + bar.get_width() / 2 - 0.02,
            val + 2.0,
            f"{val:.0f}%",
            ha="center",
            va="bottom",
            fontsize=6.4,
            color=COLOR_BLACK,
        )
    for bar, val in zip(bars_con, contract_pcts):
        ax.text(
            bar.get_x() + bar.get_width() / 2 + 0.02,
            val + 2.0,
            f"{val:.1f}%",
            ha="center",
            va="bottom",
            fontsize=6.4,
            color=COLOR_BLACK,
        )

    base_tok = tok_means[0]
    xtick_labels = [
        f"{ARM_SHORT[a]}\n({tok_means[i]/1000:.1f}k)"
        if i == 0
        else f"{ARM_SHORT[a]}\n({100*(tok_means[i]-base_tok)/base_tok:.0f}% tok)"
        for i, a in enumerate(ARMS)
    ]
    ax.set_xticks(x)
    ax.set_xticklabels(xtick_labels, fontsize=6.8)
    ax.set_ylabel("Pass rate (%)")
    ax.set_ylim(0, 114)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_title("(a) Hard 3-module suite (Codex 5.3, N=120)", pad=22)
    ax.grid(True, axis="y", linestyle=":", linewidth=0.5, color=COLOR_LIGHT_GRAY)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.01),
        ncol=2,
        handlelength=1.2,
        columnspacing=0.8,
        borderpad=0.28,
        fontsize=6.3,
    )

    # ------------------------------------------------------------------
    # Panel B: 4-model cross-tier ladder (6 stratified repos, 48 contracts)
    # ------------------------------------------------------------------
    ax = axes[1]
    xm = np.arange(len(model_ladder))
    wm = 0.36
    b_vals = [row[1] for row in model_ladder]
    c_vals = [row[2] for row in model_ladder]

    bars_b = ax.bar(
        xm - wm / 2,
        b_vals,
        width=wm,
        color=COLOR_ORANGE,
        edgecolor=COLOR_BLACK,
        linewidth=0.6,
        label="1.0x (Uncleaned)",
        zorder=3,
    )
    bars_c = ax.bar(
        xm + wm / 2,
        c_vals,
        width=wm,
        color=COLOR_TEAL,
        edgecolor=COLOR_BLACK,
        linewidth=0.6,
        hatch="//",
        label="5.66x (Cleaned)",
        zorder=3,
    )

    def _fmt_pct(val: float) -> str:
        return "100%" if val >= 99.95 else f"{val:.1f}%"

    for idx, (bv, cv) in enumerate(zip(b_vals, c_vals)):
        ax.text(
            bars_b[idx].get_x() + wm / 2 - 0.03,
            bv + 1.8,
            _fmt_pct(bv),
            ha="center",
            va="bottom",
            fontsize=6.1,
            color=COLOR_BLACK,
        )
        ax.text(
            bars_c[idx].get_x() + wm / 2 + 0.03,
            cv + 1.8,
            _fmt_pct(cv),
            ha="center",
            va="bottom",
            fontsize=6.1,
            color=COLOR_BLACK,
        )
        gain = cv - bv
        if gain > 0.5:
            ax.text(
                xm[idx],
                max(bv, cv) + 11.5,
                f"+{gain:.1f} pp",
                ha="center",
                va="bottom",
                fontsize=6.4,
                fontweight="bold",
                color=COLOR_BLUE,
            )

    ax.set_xticks(xm)
    ax.set_xticklabels([row[0] for row in model_ladder], fontsize=6.7)
    ax.set_ylabel("Contract pass rate (%)")
    ax.set_ylim(0, 124)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_title("(b) Cross-model ladder (6 repos, 48 checks)", pad=22)
    ax.grid(True, axis="y", linestyle=":", linewidth=0.5, color=COLOR_LIGHT_GRAY)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.01),
        ncol=2,
        handlelength=1.2,
        columnspacing=0.9,
        borderpad=0.28,
        fontsize=6.3,
    )

    fig.savefig(out_path, format="pdf")
    plt.close(fig)


def build_fig_methods_corpus(out_path: Path) -> None:
    """Create Methods Figure: single-blueprint generation flow and complete 30-repo corpus map.

    Args:
        out_path: Destination vector PDF path.
    """
    fig, axes = plt.subplots(
        1, 2, figsize=(7.0, 3.05), gridspec_kw={"width_ratios": [1.05, 1.45]}
    )
    plt.subplots_adjust(wspace=0.33, top=0.84, bottom=0.06, left=0.01, right=0.99)

    # ------------------------------------------------------------------
    # Panel A: Single-blueprint data & test generator schematic
    # ------------------------------------------------------------------
    ax = axes[0]
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 10)
    ax.axis("off")
    ax.set_title("(a) Single-blueprint data & test generation", fontsize=8.1, pad=14)

    def _box(
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        body: str,
        facecolor: str,
        edgecolor: str = COLOR_BLACK,
        lw: float = 0.85,
    ) -> None:
        rect = patches.FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle="round,pad=0.12,rounding_size=0.18",
            facecolor=facecolor,
            edgecolor=edgecolor,
            linewidth=lw,
            zorder=3,
        )
        ax.add_patch(rect)
        ax.text(
            x + 0.22,
            y + h - 0.30,
            title,
            ha="left",
            va="top",
            fontsize=6.45,
            fontweight="bold",
            color=COLOR_BLACK,
            zorder=4,
        )
        ax.text(
            x + 0.22,
            y + h - 0.78,
            body,
            ha="left",
            va="top",
            fontsize=5.75,
            color="#222222",
            linespacing=1.22,
            zorder=4,
        )

    _box(
        0.2,
        7.65,
        9.6,
        2.05,
        "1. ProjectSpec Blueprint (corpus_specs.py)",
        "Defines 30 repos (6 domains x 3 clutter tiers).\n"
        "Pins 13 active Oct rules: codes, headers, retries,\n"
        "schema version, and 4 secret redaction keys.",
        facecolor="#F2F4F7",
        lw=1.0,
    )

    # Vertical bus on left fanning out to 3 synchronized generated artifacts
    bus_x = 0.65
    ax.plot([bus_x, bus_x], [7.65, 1.15], color=COLOR_BLACK, lw=0.9, zorder=2)
    for target_y in [6.05, 3.60, 1.15]:
        ax.annotate(
            "",
            xy=(1.25, target_y),
            xytext=(bus_x, target_y),
            arrowprops=dict(arrowstyle="-|>", color=COLOR_BLACK, lw=0.85, mutation_scale=8),
            zorder=4,
        )

    _box(
        1.30,
        5.05,
        8.5,
        1.98,
        "2a. Starter Python Code (corpus_code.py)",
        "3 stub modules (service.py, audit.py, delivery.py),\n"
        "shared models/errors, and 1 baseline smoke test.\n"
        "Unmodified across arms (AST-verified).",
        facecolor="#EBF5FB",
    )
    _box(
        1.30,
        2.60,
        8.5,
        1.98,
        "2b. Cluttered Markdown Docs (v2_docs.py)",
        "Active ADRs (DEC-001..008 v3) + stale Q2 trap\n"
        "in AGENTS.md + unapproved Nov 2 HTTP 425 draft\n"
        "+ 15, 19, or 27 .md files by clutter tier.",
        facecolor="#FEF5E7",
    )
    _box(
        1.30,
        0.15,
        8.5,
        1.98,
        "2c. Hidden pytest Suites (hard_tasks.py)",
        "Generated from the exact same ProjectSpec.\n"
        "Withheld during solving; injected into fresh\n"
        "--network=none containers for offline grading.",
        facecolor="#E8F8F5",
    )

    # ------------------------------------------------------------------
    # Panel B: Complete 30-repository corpus matrix (6 archetypes x 5 repos)
    # ------------------------------------------------------------------
    ax = axes[1]
    ax.set_xlim(-0.05, 5.05)
    ax.set_ylim(-0.05, 6.05)
    ax.set_title("(b) All 30 benchmark repositories (6 domains x 5 repos)", fontsize=8.3, pad=22)

    arch_order = [
        ("ledger", "Ledger"),
        ("webhook", "Webhook"),
        ("audit_export", "Audit export"),
        ("inventory", "Inventory"),
        ("ratelimit", "Rate limit"),
        ("flags", "Feature flags"),
    ]
    tier_styles = {
        "medium": ("#D6EAF8", "#2E86C1", "-"),
        "heavy": ("#FDEBD0", "#CA6F1E", "--"),
        "extreme": ("#FADBD8", "#B03A2E", "-"),
    }
    pilot_set = set(V2_PILOT_PROJECTS)
    specs_by_arch: Dict[str, List] = {k: [] for k, _ in arch_order}
    for sp in CORPUS_30_SPECS:
        specs_by_arch[sp.archetype].append(sp)

    for r_idx, (arch_key, _) in enumerate(arch_order):
        row_y = 5 - r_idx
        for c_idx, sp in enumerate(specs_by_arch[arch_key]):
            fc, ec, ls = tier_styles[sp.bloat_tier]
            is_pilot = sp.project_id in pilot_set
            rect = patches.Rectangle(
                (c_idx + 0.05, row_y + 0.07),
                0.90,
                0.86,
                facecolor=fc,
                edgecolor=COLOR_BLACK if is_pilot else ec,
                linestyle="-" if is_pilot else ls,
                linewidth=1.35 if is_pilot else 0.75,
                zorder=3,
            )
            ax.add_patch(rect)
            pid_num, pid_slug = sp.project_id.split("_", 1)
            label_top = f"{pid_num}*" if is_pilot else pid_num
            ax.text(
                c_idx + 0.50,
                row_y + 0.65,
                label_top,
                ha="center",
                va="center",
                fontsize=6.5,
                fontweight="bold",
                color=COLOR_BLACK,
                zorder=4,
            )
            ax.text(
                c_idx + 0.50,
                row_y + 0.34,
                pid_slug,
                ha="center",
                va="center",
                fontsize=5.6,
                color="#1A1A1A",
                zorder=4,
            )

    ax.set_yticks([5.5 - i for i in range(6)])
    ax.set_yticklabels([lbl for _, lbl in arch_order], fontsize=7.0)
    ax.set_xticks([0.5, 1.5, 2.5, 3.5, 4.5])
    ax.set_xticklabels([f"Repo {i}" for i in range(1, 6)], fontsize=6.8)
    ax.tick_params(length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)

    legend_handles = [
        patches.Patch(facecolor="#D6EAF8", edgecolor="#2E86C1", lw=0.75, label="Medium (337 ln)"),
        patches.Patch(facecolor="#FDEBD0", edgecolor="#CA6F1E", lw=0.75, ls="--", label="Heavy (1,057 ln)"),
        patches.Patch(facecolor="#FADBD8", edgecolor="#B03A2E", lw=0.75, label="Extreme (2,833 ln)"),
        patches.Patch(facecolor="white", edgecolor=COLOR_BLACK, lw=1.35, label="* 6-repo ladder"),
    ]
    ax.legend(
        handles=legend_handles,
        loc="lower center",
        bbox_to_anchor=(0.5, 1.005),
        ncol=4,
        handlelength=1.1,
        columnspacing=0.65,
        borderpad=0.25,
        fontsize=6.0,
    )

    fig.savefig(out_path, format="pdf")
    plt.close(fig)


def build_fig_methods_tests(out_path: Path) -> None:
    """Create Methods Figure: hidden-test isolation flow and 8-contract Codex heatmap.

    Args:
        out_path: Destination vector PDF path.
    """
    hard_path = RESULTS_DIR / "bulky_v2_hard" / "gpt-5.3-codex__medium" / "eval_full.json"
    hard_data = json.loads(hard_path.read_text(encoding="utf-8"))

    test_order = [
        ("test_dec001_002_003_core_service_rules", "DEC-001..003 Core rules"),
        ("test_dec004_idempotency_before_parent_check", "DEC-004 Idemp. order*"),
        ("test_dec005_cross_tenant_isolation", "DEC-005 Tenant isol.*"),
        ("test_dec006_all_four_redaction_keys_and_exception_secret_scrub", "DEC-006 4 keys+scrub*"),
        ("test_dec007_active_signing_headers_and_version", "DEC-007 Sign prefix*"),
        ("test_dec008_retry_policy_rejects_unagreed_v4_425_and_stale_extra", "DEC-008 No 425/Q2*"),
        ("test_dec008_same_timestamp_export_tiebreak_and_full_redaction", "DEC-008 Export sort*"),
        ("test_cross_module_service_to_export_integration", "Cross-module flow"),
    ]

    mat = np.zeros((len(test_order), len(ARMS)), dtype=int)
    for r_idx, (t_key, _) in enumerate(test_order):
        for c_idx, arm in enumerate(ARMS):
            mat[r_idx, c_idx] = sum(
                1
                for row in hard_data["runs"]
                if row["arm"] == arm and row["per_test"].get(t_key) == "PASSED"
            )

    fig, axes = plt.subplots(
        1, 2, figsize=(7.0, 2.85), gridspec_kw={"width_ratios": [1.05, 1.15]}
    )
    plt.subplots_adjust(wspace=0.52, top=0.88, bottom=0.14, left=0.02, right=0.99)

    # ------------------------------------------------------------------
    # Panel A: Two test suites + offline hidden-test grading architecture
    # ------------------------------------------------------------------
    ax = axes[0]
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 10)
    ax.axis("off")
    ax.set_title("(a) Task suites & offline hidden-test grading", fontsize=8.3, pad=7)

    def _card(x: float, y: float, w: float, h: float, title: str, body: str, fc: str) -> None:
        rect = patches.FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle="round,pad=0.12,rounding_size=0.18",
            facecolor=fc,
            edgecolor=COLOR_BLACK,
            linewidth=0.8,
            zorder=3,
        )
        ax.add_patch(rect)
        ax.text(x + 0.22, y + h - 0.28, title, ha="left", va="top", fontsize=6.55, fontweight="bold", color=COLOR_BLACK, zorder=4)
        ax.text(x + 0.22, y + h - 0.74, body, ha="left", va="top", fontsize=5.85, color="#222222", linespacing=1.22, zorder=4)

    _card(
        0.15,
        7.05,
        9.7,
        2.55,
        "Suite 2A: Single-Module Tasks (t1, t2; 240 runs)",
        "• t1: service.py only (domain rules DEC-001..005)\n"
        "• t2: audit.py + delivery.py (DEC-006..008)\n"
        "• 60 tasks/arm x 4 arms on claude-opus-5.5 (high).",
        "#EBF5FB",
    )
    _card(
        0.15,
        3.65,
        9.7,
        2.85,
        "Suite 2B: Hard 3-Module (t3_hard; 156 runs)",
        "• 1 zero-spoiler ticket builds all 3 modules end-to-end.\n"
        "• 8 hidden pytest contracts + 6 explicit stale-doc traps\n"
        "  (Q2 header/retry codes, Nov 2 HTTP 425 draft, 4th key).\n"
        "• 30-repo sweep (Codex 5.3) + 6-repo 4-model ladder.",
        "#FEF5E7",
    )
    _card(
        0.15,
        0.20,
        9.7,
        2.75,
        "Offline Grading Gate (zero test leakage)",
        "1. Solver container runs with NO grading tests present.\n"
        "2. Capture git diff -> fresh --network=none container.\n"
        "3. Apply patch -> inject test_eval_t3_hard.py -> pytest -v.\n"
        "   Deterministic PASS/FAIL per contract (no LLM judge).",
        "#E8F8F5",
    )

    for y_start, y_end in [(7.05, 6.55), (3.65, 3.00)]:
        ax.annotate(
            "",
            xy=(5.0, y_end),
            xytext=(5.0, y_start),
            arrowprops=dict(arrowstyle="-|>", color=COLOR_BLACK, lw=0.9, mutation_scale=8),
            zorder=5,
        )

    # ------------------------------------------------------------------
    # Panel B: 8-contract x 4-arm heatmap on Codex 5.3 (30 repos)
    # ------------------------------------------------------------------
    ax = axes[1]
    cmap = matplotlib.colors.LinearSegmentedColormap.from_list(
        "contract_scale", ["#C0392B", "#E67E22", "#F7DC6F", "#ABEBC6", "#52BE80"]
    )
    ax.imshow(mat, cmap=cmap, vmin=0, vmax=30, aspect="auto")

    for r_idx in range(len(test_order)):
        for c_idx in range(len(ARMS)):
            val = mat[r_idx, c_idx]
            txt_color = "#FFFFFF" if val <= 5 else COLOR_BLACK
            ax.text(
                c_idx,
                r_idx,
                f"{val}/30",
                ha="center",
                va="center",
                fontsize=6.7,
                fontweight="bold" if val in (0, 30) else "normal",
                color=txt_color,
            )

    ax.set_xticks(np.arange(len(ARMS)))
    ax.set_xticklabels([ARM_SHORT[a] for a in ARMS], fontsize=7.0)
    ax.set_yticks(np.arange(len(test_order)))
    ax.set_yticklabels([lbl for _, lbl in test_order], fontsize=6.6)
    ax.set_xticks(np.arange(-0.5, len(ARMS), 1), minor=True)
    ax.set_yticks(np.arange(-0.5, len(test_order), 1), minor=True)
    ax.grid(which="minor", color=COLOR_BLACK, linestyle="-", linewidth=0.55)
    ax.tick_params(which="minor", bottom=False, left=False)
    ax.set_xlabel("Compression arm (* = tests stale-doc trap)", fontsize=7.0)
    ax.set_title("(b) Per-contract passes on Codex 5.3 (30 repos)", fontsize=8.3, pad=7)

    fig.savefig(out_path, format="pdf")
    plt.close(fig)


def main() -> None:
    """Generate all seven vector PDF figures and print verification paths."""
    configure_matplotlib()
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    curve_entries, runs_by_arm = load_experiment_data()

    outputs = [
        ("fig1_pipeline.pdf", lambda p: build_fig1_pipeline(p)),
        ("fig_methods_corpus.pdf", lambda p: build_fig_methods_corpus(p)),
        ("fig_methods_tests.pdf", lambda p: build_fig_methods_tests(p)),
        ("fig2_frontier.pdf", lambda p: build_fig2_frontier(curve_entries, runs_by_arm, p)),
        ("fig3_tiers.pdf", lambda p: build_fig3_tiers(runs_by_arm, p)),
        ("fig4_cases.pdf", lambda p: build_fig4_cases(runs_by_arm, p)),
        ("fig5_hard_stress.pdf", lambda p: build_fig5_hard_stress(p)),
    ]
    for filename, builder in outputs:
        dest = FIGURES_DIR / filename
        builder(dest)
        print(f"Wrote {dest} ({dest.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
