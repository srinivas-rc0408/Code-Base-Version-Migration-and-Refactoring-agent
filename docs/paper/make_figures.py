"""Draw the paper's two figures into docs/paper/figures/. Run by scripts/build_paper.sh.

Figure 2 is computed from runs/benchmark/results.json; no value is typed here.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("svg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

HERE = Path(__file__).resolve().parent
FIGURES = HERE / "figures"
RESULTS = HERE.parents[1] / "runs/benchmark/results.json"

INK, MUTED, RULE = "#1f1f1f", "#555555", "#d9d9d9"
ON, OFF = "#257de0", "#f47230"  # colour-blind-safe pair; "off" is also hatched for print

plt.rcParams.update({"font.family": "DejaVu Sans", "svg.hashsalt": "mra", "hatch.linewidth": 0.6})


def save(fig: plt.Figure, name: str) -> None:
    fig.savefig(FIGURES / name, metadata={"Date": None}, facecolor="white")  # same bytes each run
    plt.close(fig)
    svg = FIGURES / name
    svg.write_text("\n".join(line.rstrip() for line in svg.read_text().splitlines()) + "\n")


def architecture() -> None:
    fig, ax = plt.subplots(figsize=(7.1, 3.15))
    fig.subplots_adjust(0, 0, 1, 1)
    ax.set(xlim=(0, 142), ylim=(0, 63))
    ax.axis("off")

    def box(x: float, y: float, w: float, h: float, name: str, note: str, fill: str) -> None:
        style = "round,pad=0,rounding_size=1.2"
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=style, fc=fill, ec=INK, lw=0.8))
        ax.text(x + w / 2, y + h - 3.3, name, ha="center", va="center", size=7.4, weight="bold")
        ax.text(x + w / 2, y + (h - 5) / 2, note, ha="center", va="center", size=5.7, color=MUTED)

    def arrow(*points: tuple[float, float], dashed: bool = False) -> None:
        style = {"color": INK, "lw": 0.9, "ls": (0, (3, 2)) if dashed else "-"}
        if len(points) > 2:
            ax.plot(*zip(*points[:-1], strict=True), solid_capstyle="butt", **style)
        ends = {"arrowstyle": "-|>", "shrinkA": 0, "shrinkB": 0, "mutation_scale": 7, **style}
        ax.annotate("", xy=points[-1], xytext=points[-2], arrowprops=ends)

    def label(x: float, y: float, text: str, ha: str = "center") -> None:
        ax.text(x, y, text, ha=ha, va="center", size=5.7, color=INK)

    node, service, plain = "#e6f0fc", "#f3f3f3", "#ffffff"
    ax.add_patch(plt.Rectangle((23, 19.5), 95, 41, fc="none", ec=MUTED, lw=0.7, ls=(0, (4, 3))))
    ax.text(24.5, 58, "LangGraph state machine over MigrationState", size=5.9, color=MUTED)
    box(1, 37, 18, 14, "Input", "repository,\nmigration contract", plain)
    box(26, 37, 18, 14, "MAP", "call sites,\nimport graph", node)
    box(49, 37, 18, 14, "PLAN", "ordered\nedit batches", node)
    box(72, 37, 18, 14, "EDIT", "libcst codemod\non batch k", node)
    box(96, 37, 19, 14, "TEST", "pytest and ruff,\nstructured report", node)
    box(96, 21.5, 19, 11, "CORRECT", "classify, locate, patch", node)
    box(122, 37, 19, 14, "Verdict", "GREEN / YELLOW /\nRED, patch, PDF", plain)
    box(26, 2, 33, 11, "Checkpointer (SQLite)", "every transition: the audit log", service)
    box(66, 2, 33, 11, "Docker sandbox", "repository copy, no network", service)
    box(105, 2, 36, 11, "Model router", "role chains, privacy, redaction", service)
    for x in (19, 44, 67):
        arrow((x, 44), (x + (7 if x == 19 else 5), 44))
    arrow((90, 44), (96, 44))
    arrow((115, 44), (122, 44))
    arrow((105.5, 51), (105.5, 55), (81, 55), (81, 51))
    label(93, 56.7, "green, batches remain")
    arrow((101, 37), (101, 32.5))
    arrow((110, 32.5), (110, 37))
    label(99.8, 34.8, "red, attempts left", "right")
    arrow((42.5, 19.5), (42.5, 13), dashed=True)
    arrow((82.5, 19.5), (82.5, 13), dashed=True)
    arrow((108, 21.5), (108, 13), dashed=True)
    label(119.5, 34.4, "all done, or\nattempts used up", "left")
    save(fig, "architecture.svg")


def loop_ablation() -> None:
    cells = {(a["config"], a["task_id"]): a for a in json.loads(RESULTS.read_text())["aggregates"]}
    tasks = sorted({task for _, task in cells})
    fig, axes = plt.subplots(1, 2, figsize=(7.1, 1.85), sharey=True)
    fig.subplots_adjust(left=0.04, right=0.998, top=0.78, bottom=0.11, wspace=0.06)
    panels = (("m1_recall_mean", "M1 recall (%)"), ("m2_pass_rate_mean", "M2 tests passing (%)"))
    for ax, (field, title) in zip(axes, panels, strict=True):
        for shift, config, name, colour, hatch in (
            (-0.17, "baseline", "Recovery loop on", ON, ""),
            (0.17, "no-recovery", "Recovery loop off", OFF, "////"),
        ):
            values = [cells[config, task][field] for task in tasks]
            places = [i + shift for i in range(len(tasks))]
            style = {"color": colour, "hatch": hatch, "edgecolor": "white", "lw": 0}
            ax.bar(places, values, 0.31, label=name, zorder=2, **style)
            for x, value in zip(places, values, strict=True):
                ax.text(
                    x, value + 2, f"{round(value, 1):g}", ha="center", size=5.6, color=INK, zorder=3
                )
        ax.set_title(title, loc="left", size=6.8, color=INK, pad=5)
        ax.set(ylim=(0, 112), yticks=(0, 50, 100))
        ax.set_xticks(range(len(tasks)), [task.split("_")[0] for task in tasks])
        ax.grid(axis="y", color=RULE, lw=0.5, zorder=0)
        ax.tick_params(length=0, labelsize=6.2, labelcolor=MUTED)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.spines["bottom"].set_color(MUTED)
    fig.legend(
        *axes[0].get_legend_handles_labels(),
        loc="upper left",
        bbox_to_anchor=(0.03, 1.02),
        ncols=2,
        frameon=False,
        fontsize=6.4,
        handlelength=1.3,
        columnspacing=1.6,
    )
    save(fig, "loop_ablation.svg")


if __name__ == "__main__":
    FIGURES.mkdir(exist_ok=True)
    architecture()
    loop_ablation()
