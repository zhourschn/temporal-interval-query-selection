import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.text import Text
from pathlib import Path
import csv, sys, numpy as np, itertools
from analyse import SETS, LABELS

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 10.5,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "text.color": "black",
        "savefig.dpi": 360,
        "axes.labelcolor": "black",
        "axes.linewidth": 0.8,
    }
)


def csvdata(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def save(fig, out):
    fig.canvas.draw()
    rend = fig.canvas.get_renderer()
    bounds = fig.bbox
    labels = [
        (t.get_text(), t.get_window_extent(rend))
        for t in fig.findobj(Text)
        if t.get_visible() and t.get_text()
    ]
    labels = [(t, b) for t, b in labels if b.overlaps(bounds)]
    bad = [
        s
        for s, b in labels
        if b.x0 < -1 or b.y0 < -1 or b.x1 > bounds.x1 + 1 or b.y1 > bounds.y1 + 1
    ]
    collisions = [
        (s, t)
        for (s, b), (t, c) in itertools.combinations(labels, 2)
        if min(b.x1, c.x1) - max(b.x0, c.x0) > 2 and min(b.y1, c.y1) - max(b.y0, c.y0) > 2
    ]
    print(out.name, "text geometry", len(labels), bad, collisions)
    assert not bad and not collisions
    fig.savefig(out)
    plt.close(fig)


def make(p):
    fig, ax = plt.subplots(figsize=(6.15, 2.7), layout="constrained")
    for y, (title, days) in enumerate(
        [("Even gaps", [2, 6, 10, 14]), ("Two clusters", [2, 3, 13, 14])]
    ):
        top = 5.2 - y * 3
        ax.text(-1, top + 0.36, title, weight="bold", va="bottom")
        ax.scatter(days, [top] * len(days), marker="v", s=28, c="k")
        covered = sorted(set(v for d in days for v in range(d - 2, d + 1)))
        for d in range(15):
            ax.add_patch(
                plt.Rectangle(
                    (d - 0.43, top - 1.1),
                    0.86,
                    0.63,
                    facecolor=(".28" if d in covered else "white"),
                    edgecolor="black",
                    lw=0.7,
                )
            )
        ax.text(15.1, top - 0.8, f"{len(covered)} / 15", ha="left", va="center")
    ax.set_ylim(0.85, 6.35)
    ax.set_xlim(-1.2, 17.8)
    ax.set_yticks([])
    ax.set_xticks(range(0, 15, 2))
    ax.set_xlabel("Possible booking start day")
    ax.spines["left"].set_visible(False)
    save(fig, p / "coverage.png")
    m = csvdata(p / "results.csv")
    fig, ax = plt.subplots(figsize=(6.15, 2.8), layout="constrained")
    xx = np.array([float(x["gm"]) for x in m])
    lo = np.array([float(x["lo"]) for x in m])
    hi = np.array([float(x["hi"]) for x in m])
    pos = np.arange(4)
    ax.errorbar(xx, pos, xerr=[xx - lo, hi - xx], fmt="ko", ms=5, lw=1.15, capsize=3)
    ax.axvline(1, color="k", ls=":", lw=1)
    ax.set_yticks(pos, LABELS)
    ax.set_ylim(3.5, -0.5)
    ax.set_xlabel("Fixed / adaptive elapsed time")
    a = min(1, lo.min())
    b = max(1, hi.max())
    pad = (b - a) * 0.11
    ax.set_xlim(a - pad, b + pad)
    ax.set_xticks(np.linspace(a, b, 5).round(2))
    ax.grid(axis="x", lw=0.45, color=".8")
    ax.set_axisbelow(True)
    save(fig, p / "performance.png")
    g = csvdata(p / "amortization.csv")
    fig, ax = plt.subplots(figsize=(6.15, 3.25), layout="constrained")
    pos = np.arange(4)
    for j, k in enumerate(SETS):
        y = [float(row["ratio"]) for row in g if row["split"] == k]
        ax.plot(
            pos,
            y,
            marker=["o", "s", "^", "D"][j],
            color="black",
            lw=1.1,
            ms=5.5,
            ls=["-", "--", "-.", ":"][j],
            mfc=["white", "black"][j % 2],
            label=LABELS[j],
        )
    ax.set_xticks(pos, ["32", "100", "1,000", "10,000"])
    ax.set_ylabel("Fixed / amortized cost")
    ax.set_xlabel("Queries per statistics refresh")
    ax.axhline(1, lw=0.9, color=".3", ls=":")
    ax.set_axisbelow(True)
    ax.grid(axis="y", lw=0.5, color=".8")
    ax.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1),
        ncol=4,
        fontsize=9.5,
        frameon=False,
        columnspacing=1.15,
    )
    ax.set_yticks([v for v in ax.get_yticks() if ax.get_ylim()[0] <= v <= ax.get_ylim()[1]])
    save(fig, p / "refresh.png")


if __name__ == "__main__":
    make(Path(sys.argv[1]))
