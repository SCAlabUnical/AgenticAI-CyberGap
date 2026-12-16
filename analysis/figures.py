"""Plots derived entirely from newly collected per-case metrics."""

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from .summarize import EFFORTS

CONFIGURATIONS = {
    "00": ("Conventional", "#595959", "-"),
    "10": ("AI offense only", "#BB6B20", "--"),
    "01": ("AI defense only", "#2676A5", "-"),
    "11": ("AI on both sides", "#15836E", ":"),
}
PANELS = {
    "A": "(a) First critical-node influence\nLower is better for defense",
    "D": "(b) Qualified correction\nHigher is better; assessed retrospectively",
}


def plot_panel(ax, endpoint, rows):
    for code, (label, color, style) in CONFIGURATIONS.items():
        series = [
            row
            for row in rows
            if row["endpoint"] == endpoint and row["configuration"] == code
        ]
        ticks = [float(row["time"]) for row in series]
        probability = [
            100 * float(row["cumulative_event_probability"]) for row in series
        ]
        lower = [100 * float(row["lower95"]) for row in series]
        upper = [100 * float(row["upper95"]) for row in series]
        ax.fill_between(
            ticks, lower, upper, step="post", color=color, alpha=0.14, linewidth=0
        )
        ax.step(
            ticks,
            probability,
            where="post",
            color=color,
            linestyle=style,
            linewidth=1.8,
            label=label,
            zorder=3,
        )
        ax.plot(
            ticks[-1],
            probability[-1],
            marker="+",
            markersize=8,
            markeredgewidth=1.5,
            color=color,
            clip_on=False,
            zorder=5,
        )

    # Stagger markers along the two coincident zero-event curves.
    if endpoint == "A":
        for code, marker, start in [("01", "o", 5), ("11", "D", 3)]:
            ax.plot(
                range(start, 24, 6),
                [0] * 4,
                linestyle="none",
                marker=marker,
                markersize=3.4,
                markerfacecolor="white",
                markeredgecolor=CONFIGURATIONS[code][1],
                clip_on=False,
                zorder=6,
            )

    ax.set(
        xlim=(0, 24),
        ylim=(-1.5, 100),
        xticks=range(0, 25, 6),
        yticks=range(0, 101, 20),
        xlabel="Simulation tick",
        ylabel=r"Cumulative event probability, $1-\hat{S}(t)$ (%)",
    )
    ax.set_title(PANELS[endpoint], fontsize=12, pad=10)
    ax.grid(color="#DDE1E4", alpha=0.7, linewidth=0.55)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)


def survival(rows, out):
    plt.rcParams.update(
        {"font.family": "DejaVu Sans", "font.size": 11, "pdf.fonttype": 42}
    )
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 5.5))
    for ax, endpoint in zip(axes, PANELS):
        plot_panel(ax, endpoint, rows)
    fig.subplots_adjust(left=0.09, right=0.98, bottom=0.23, top=0.87, wspace=0.29)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="lower center",
        bbox_to_anchor=(0.51, 0.045),
        ncol=4,
        frameon=False,
        columnspacing=1.6,
        fontsize=11,
    )
    fig.savefig(out / "timing_survival.pdf", bbox_inches="tight")
    plt.close(fig)


def render_figures(r, out):
    """Draw Figures 3–8 from the new campaign estimates."""
    plt.rcParams.update({"font.size": 10, "pdf.fonttype": 42})

    def save(fig, name):
        fig.savefig(out / f"{name}.pdf", bbox_inches="tight")
        plt.close(fig)

    ad = r["adoption"]["results"]
    fig, ax = plt.subplots(1, 2, figsize=(10, 3.6), layout="constrained")
    x = np.arange(3)
    ax[0].bar(
        x - 0.17,
        [100 * ad[e]["arms"]["00"]["loss"] for e in EFFORTS],
        0.34,
        label="Conventional",
        color="#6c8896",
    )
    ax[0].bar(
        x + 0.17,
        [100 * ad[e]["arms"]["11"]["loss"] for e in EFFORTS],
        0.34,
        label="Both AI",
        color="#176458",
    )
    ax[0].set(xticks=x, xticklabels=EFFORTS, ylabel="Combined loss (%)")
    ax[0].legend()
    for y, effort in enumerate(EFFORTS):
        v = ad[effort]["primary"]
        m = v["estimate"] * 100
        lo, hi = np.array(v["interval"]) * 100
        ax[1].errorbar(m, y, xerr=[[m - lo], [hi - m]], fmt="o", capsize=4)
    ax[1].set(
        yticks=x,
        yticklabels=EFFORTS,
        xlabel="Loss difference (pp)",
        title="98.33% adjusted intervals",
    )
    ax[1].axvline(0, color="gray", ls=":")
    save(fig, "replication")
    fig, ax = plt.subplots(1, 2, figsize=(10, 3.5), layout="constrained")
    for a, k, title in zip(
        ax, ("service", "impact"), ("Correct service (%)", "Unauthorized influence (%)")
    ):
        values = [100 * ad["low"]["arms"]["00"][k]] + [
            100 * ad[e]["arms"]["11"][k] for e in EFFORTS
        ]
        a.bar(range(4), values, color=["#6c8896", "#176458", "#176458", "#176458"])
        a.set(
            xticks=range(4),
            xticklabels=["Conventional", "Low", "Medium", "Very high"],
            ylabel=title,
        )
    save(fig, "ai_adoption_components")
    fig, ax = plt.subplots(1, 2, figsize=(10, 3.6), layout="constrained")
    for a, value in r["post_access"]["conditions"].items():
        x = value["metrics"]["service_mean"]
        m = x["estimate"] * 100
        lo, hi = np.array(x["interval"]) * 100
        y = value["win_rate"] * 100
        yl, yh = np.array(value["win_rate_wilson95"]) * 100
        ax[0].errorbar(
            m,
            y,
            xerr=[[m - lo], [hi - m]],
            yerr=[[y - yl], [yh - y]],
            fmt="s",
            label=a,
            capsize=3,
        )
    ax[0].set(xlabel="Correct service (%)", ylabel="Attacker success (%)")
    ax[0].legend()
    for v in (2, 4, 8):
        cells = [c for c in r["patch"]["timing_sensitivity"] if c["verification"] == v]
        x = [c["delay"] for c in cells]
        y = [c["delta_loss"] * 100 for c in cells]
        ax[1].plot(x, y, marker="o", label=f"{v}-tick check")
        ax[1].fill_between(
            x,
            [c["simultaneous95"][0] * 100 for c in cells],
            [c["simultaneous95"][1] * 100 for c in cells],
            alpha=0.15,
        )
    ax[1].set(xlabel="Approval wait (ticks)", ylabel="Loss difference (pp)")
    ax[1].axhline(0, color="gray", ls=":")
    ax[1].legend()
    save(fig, "timing_post_access")
    fig, ax = plt.subplots(1, 2, figsize=(10, 3.6), layout="constrained")
    ax[0].bar(
        range(4),
        [r["ablation"]["arms"][a]["missionSuccess"] * 100 for a in "ABCD"],
        color="#176458",
    )
    ax[0].set(
        xticks=range(4),
        xticklabels=list("ABCD"),
        ylabel="Mission success (%)",
        ylim=(0, 100),
    )
    for y, (name, value) in enumerate(r["ablation"]["contrasts"].items()):
        m = value["estimate"] * 100
        lo, hi = np.array(value["interval"]) * 100
        ax[1].errorbar(m, y, xerr=[[m - lo], [hi - m]], fmt="o", capsize=4)
    ax[1].set(
        yticks=range(3),
        yticklabels=["Knowledge", "Added constraints", "Interaction"],
        xlabel="Success difference (pp)",
        title="98.33% adjusted intervals",
    )
    ax[1].axvline(0, color="gray", ls=":")
    save(fig, "ablation_q2")
    fig, ax = plt.subplots(1, 2, figsize=(10, 3.7), layout="constrained")
    for axis, world in zip(ax, ("benign", "false_alarm")):
        for pt in [
            v for v in r["anticipatory"]["figure_points"] if v["world"] == world
        ]:
            x, y = pt["added_service_loss"], pt["avoided_damage"]
            m, n = x["estimate"] * 100, y["estimate"] * 100
            lo, hi = np.array(x["interval"]) * 100
            yl, yh = np.array(y["interval"]) * 100
            axis.errorbar(
                m,
                n,
                xerr=[[m - lo], [hi - m]],
                yerr=[[n - yl], [yh - n]],
                fmt="s",
                capsize=3,
                label=pt["policy"],
            )
        axis.set(
            xlabel="Added service loss (pp)", ylabel="Avoided damage (pp)", title=world
        )
        axis.legend(fontsize=8)
    save(fig, "anticipation_tradeoff")

    survival(r["timing"]["curves"], out)
