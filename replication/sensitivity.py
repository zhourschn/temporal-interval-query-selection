"""Post hoc sensitivity to probe mix and projection, with no refitting or new actions."""

import sys, math
from pathlib import Path
import numpy as np
from analyse import ci, save
from external_analysis import data


def threshold(dense, donor, monthly):
    rest = (dense + donor) / 2
    if monthly <= rest:
        return float("nan")
    return min(1.0, max(0.0, -rest / (monthly - rest)))


def compute(root, out):
    out.mkdir(exist_ok=True, parents=True)
    tab = []
    lines = []
    rows = data(root / "calendar_medians.csv")
    for ver in ["16", "17"]:
        for city in ["pool", "park"]:
            for extra in ["all", "0", "1024"]:
                sel = [
                    x
                    for x in rows
                    if x["build"] == ver
                    and x["dataset"] == city
                    and (extra == "all" or x["extra"] == extra)
                ]
                g = np.array([int(x["pair"]) for x in sel])
                shape = np.array([x["pattern"] for x in sel])
                logs = np.array([math.log(float(x["Span"]) / float(x["Request"])) for x in sel])
                val = {p: logs[shape == p].mean() for p in ("Dense", "Donor", "Monthly")}
                d, h, m = val.values()
                cut = threshold(d, h, m)
                jack = []
                jackcuts = []
                for i in sorted(set(g)):
                    jack.append(math.exp(logs[g != i].mean()))
                    xx = [logs[(g != i) & (shape == p)].mean() for p in val]
                    jackcuts.append(threshold(*xx))
                rr, lo, hi = ci(np.exp(logs), np.ones(len(logs)), g)
                tab.append(
                    dict(
                        build=ver,
                        dataset=city,
                        extra=extra,
                        span_over_request=rr,
                        low=lo,
                        high=hi,
                        donor=math.exp(h),
                        dense=math.exp(d),
                        monthly=math.exp(m),
                        no_monthly=math.exp((h + d) / 2),
                        crossing=cut,
                        leave_out_min=min(jack),
                        leave_out_max=max(jack),
                        cut_min=min(jackcuts),
                        cut_max=max(jackcuts),
                    )
                )
                for share in np.linspace(0, 1, 101):
                    mix = (1 - share) * (d + h) / 2 + share * m
                    lines.append(
                        dict(
                            build=ver,
                            dataset=city,
                            extra=extra,
                            monthly_share=share,
                            span_over_request=math.exp(mix),
                            saving=100 * (1 - math.exp(-mix)),
                        )
                    )
    save(out / "mix.csv", tab)
    save(out / "curve.csv", lines)
    for a in tab:
        print(a["build"], a["dataset"], a["extra"], *[f"{v:.4f}" for v in list(a.values())[3:]])


def plot(out):
    from plots import plt, save as store

    rows = data(out / "curve.csv")
    fig, axes = plt.subplots(
        1, 2, figsize=(6.23, 3.35), layout="constrained", sharex=True, sharey=True
    )
    for ax, key, lab in zip(axes, ["pool", "park"], ["Winnipeg", "Chicago"]):
        for v, ls in [("16", "-"), ("17", "--")]:
            for ex, col in [("all", "black"), ("0", ".47")]:
                subset = [
                    a for a in rows if a["build"] == v and a["dataset"] == key and a["extra"] == ex
                ]
                x = [float(z["monthly_share"]) * 100 for z in subset]
                y = [float(z["saving"]) for z in subset]
                ax.plot(
                    x,
                    y,
                    ls=ls,
                    c=col,
                    lw=1.3,
                    label=("Both widths" if ex == "all" else "Narrow") + " · " + v,
                )
        ax.axhline(0, color="black", ls=":", lw=0.8)
        ax.axvline(100 / 3, color=".5", ls=":", lw=1)
        ax.set_title(lab, fontsize=11)
        ax.set_xlim(0, 100)
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.set_axisbelow(True)
        ax.grid(axis="y", color=".86", lw=0.4)
    axes[0].set_ylabel("Time saved vs Span (%)", fontsize=10)
    fig.supxlabel("Monthly probes (%)", fontsize=10)
    axes[0].set_yticks(
        [v for v in axes[0].get_yticks() if axes[0].get_ylim()[0] <= v <= axes[0].get_ylim()[1]]
    )
    store(fig, out / "mix.png")


if __name__ == "__main__":
    a, b = map(Path, sys.argv[1:])
    compute(a, b)
    plot(b)
