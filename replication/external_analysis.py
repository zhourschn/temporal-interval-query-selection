"""Rebuild all transfer exhibits without network, raw municipal inputs or scikit-learn."""

from collections import defaultdict, Counter
from pathlib import Path
import sys, json, statistics, csv
import numpy as np
from selector import ACTIONS, predict
from learned_controls import infer, LOCK, sha
from analyse import samples, save, ci, SETS

POLICIES = ("Full", "Request", "Density", "Cost", "Vote")
ALL = ACTIONS + POLICIES


def data(path):
    with path.open(encoding="utf8") as f:
        return list(csv.DictReader(f))


def geo(x):
    return float(np.exp(np.log(x).mean()))


def replay(root, out):
    forest = json.loads((root / "learners.json").read_text())
    trees = json.loads((root / "locked.json").read_text())
    record = []
    for split in SETS:
        rec, x, t = samples(root / split)
        minima = t.min(1)
        base = t[:, 3]
        ss = np.array([int(a["seed"]) for a in rec])
        ix = np.arange(len(rec))
        for name in POLICIES:
            pick = [
                infer(forest[name], v, name)
                if name in ("Cost", "Vote")
                else predict(trees[name], v)
                for v in x
            ]
            choice = t[ix, [ACTIONS.index(v) for v in pick]]
            ratio, lo, hi = ci(base, choice, ss)
            record.append(
                dict(
                    split=split,
                    method=name,
                    relative=geo(choice / minima),
                    p95=np.quantile(choice / minima, 0.95),
                    fixed_over_selected=ratio,
                    lo=lo,
                    hi=hi,
                    hits=sum(choice == minima),
                )
            )
    save(out / "learning_replay.csv", record)


def compute(root, out):
    assert __debug__
    out.mkdir(exist_ok=True, parents=True)
    replay(root, out)
    summary = []
    sub = []
    mids = []
    compare = []
    same = {}
    stat = []
    for build in ["16", "17"]:
        d = root / ("ext" + build)
        m = json.loads((d / "metadata.json").read_text())
        assert (
            m["lock"] == LOCK == sha(root / "locked.json")
            and m["forests"] == sha(root / "learners.json")
            and not m["pilot"]
        )
        assert m["engine"].startswith("PostgreSQL " + build + ".")
        blocks = data(d / "cases.csv")
        rows = data(d / "timings.csv")
        assert len(blocks) == 576 and len(rows) == 20736
        g = defaultdict(list)
        for b in rows:
            g[(b["dataset"], b["block"])].append(b)
        for k in ["pool", "park"]:
            a = [b for b in blocks if b["dataset"] == k]
            assert len(a) == 288
            ids = np.array([int(b["resource_group"]) for b in a])
            assert set(Counter(ids).values()) == {12} and len(set(ids)) == 24
            if build == "16":
                same[k] = a
            else:
                assert a == same[k]
            for b in a:
                v = g[k, b["block"]]
                assert len(v) == 36 and len({(r["rep"], r["pos"]) for r in v}) == 36
                assert {r["digest"] for r in v} == {b["digest"]} and {r["pairs"] for r in v} == {
                    b["pairs"]
                }
                for method in ALL:
                    r = [z for z in v if z["policy"] == method]
                    assert (
                        len(r) == 3
                        and {x["rep"] for x in r} == {"0", "1", "2"}
                        and {x["action"] for x in r} == {b.get(method, method)}
                    )
            t = {
                method: np.array(
                    [
                        statistics.median(
                            int(v["ns"]) for v in g[k, b["block"]] if v["policy"] == method
                        )
                        for b in a
                    ]
                )
                for method in ALL
            }
            base = t["Span"]
            best = np.min(np.stack([t[x] for x in ACTIONS]), axis=0)
            constant = min(ACTIONS, key=lambda x: geo(t[x]))
            assert len(best) == 288
            for j, b in enumerate(a):
                mids.append(
                    dict(
                        build=build,
                        dataset=k,
                        block=b["block"],
                        pair=b["resource_group"],
                        pattern=b["pattern"],
                        gist=b["gist"],
                        extra=b["extra"],
                        **{x: t[x][j] for x in ALL},
                    )
                )
            for method in ALL:
                v = t[method]
                ratio, l, h = ci(base, v, ids)
                fixed, fl, fh = ci(t[constant], v, ids)
                r = np.array([t[b.get(method, method)][j] for j, b in enumerate(a)])
                summary.append(
                    dict(
                        build=build,
                        dataset=k,
                        method=method,
                        n=len(v),
                        span_over_live=ratio,
                        lo=l,
                        hi=h,
                        pct=100 * (1 - 1 / ratio),
                        base_ms=base.sum() / 1e6,
                        sum_ms=v.sum() / 1e6,
                        median_us=np.median(v) / 1e3,
                        wins=(base > v).sum(),
                        constant=constant,
                        constant_over_live=fixed,
                        clo=fl,
                        chi=fh,
                        live_over_min=geo(v / best),
                        p95=np.quantile(v / best, 0.95),
                        replay_over_min=geo(r / best),
                        hits=(r == best).sum(),
                        loss_gt25=int((v / base > 1.25).sum()),
                    )
                )
                if method in POLICIES:
                    for facet in ["pattern", "extra", "gist"]:
                        for level in sorted(set(b[facet] for b in a)):
                            ix = np.array([b[facet] == level for b in a])
                            av, ll, hh = ci(base[ix], v[ix], ids[ix])
                            sub.append(
                                dict(
                                    build=build,
                                    dataset=k,
                                    method=method,
                                    facet=facet,
                                    level=level,
                                    n=ix.sum(),
                                    span_over_live=av,
                                    lo=ll,
                                    hi=hh,
                                    aggregate_ratio=base[ix].sum() / v[ix].sum(),
                                )
                            )
                    av, ll, hh = ci(v, t["Request"], ids)
                    compare.append(
                        dict(
                            build=build,
                            dataset=k,
                            method=method,
                            over_request=av,
                            lo=ll,
                            hi=hh,
                            changes=sum(b[method] != b["Request"] for b in a),
                        )
                    )
            for tag in ["Donor", "Dense", "Monthly"]:
                rr = [b for b in a if b["pattern"] == tag]
                assert len(rr) == 96
                stat.append(
                    dict(
                        build=build,
                        dataset=k,
                        pattern=tag,
                        median_span=np.median([int(b["duration"]) for b in rr]),
                        positive=sum(int(b["pairs"]) > 0 for b in rr),
                        matches=sum(int(b["pairs"]) for b in rr),
                        groups=len(rr),
                    )
                )
    for n, v in [
        ("calendar_results", summary),
        ("calendar_subsets", sub),
        ("calendar_medians", mids),
        ("calendar_policy", compare),
        ("calendar_stats", stat),
    ]:
        save(out / (n + ".csv"), v)
    for row in summary:
        if row["method"] in POLICIES:
            print(
                row["build"],
                row["dataset"],
                row["method"],
                row["constant"],
                *[
                    round(float(row[v]), 4)
                    for v in [
                        "span_over_live",
                        "lo",
                        "hi",
                        "pct",
                        "constant_over_live",
                        "live_over_min",
                        "replay_over_min",
                        "wins",
                    ]
                ],
            )


def figure(path):
    from plots import plt, save as store

    rows = data(path / "calendar_results.csv")
    fig, axes = plt.subplots(
        1, 2, figsize=(6.15, 3.50), layout="constrained", sharey=True, sharex=True
    )
    values = [float(a[key]) for a in rows if a["method"] in POLICIES for key in ["lo", "hi"]]
    lo = min(0.98, min(values))
    hi = max(1.02, max(values))
    gap = (hi - lo) * 0.12
    for ax, k, lab in zip(axes, ["pool", "park"], ["Winnipeg", "Chicago"]):
        ax.set_title(lab, fontsize=11)
        ax.axvline(1, ls=":", color="black", lw=1)
        ax.grid(axis="x", color=".85", lw=0.4)
        ax.set_axisbelow(True)
        for j, pg in enumerate(["16", "17"]):
            rr = [
                x
                for x in rows
                if x["dataset"] == k and x["build"] == pg and x["method"] in POLICIES
            ]
            assert [x["method"] for x in rr] == list(POLICIES)
            x, l, h = [np.array([float(t[y]) for t in rr]) for y in ["span_over_live", "lo", "hi"]]
            ax.errorbar(
                x,
                np.arange(5) + (0.11 if j else -0.11),
                xerr=[x - l, h - x],
                fmt="s" if j else "o",
                mfc="white" if j else "black",
                mec="black",
                color="k",
                capsize=2,
                ms=4,
                lw=1,
                label="PG " + pg,
            )
        ax.set_yticks(range(5), POLICIES)
        ax.set_ylim(4.55, -0.55)
        ax.set_xlim(lo - gap, hi + gap)
        ticks = np.linspace(lo, hi, 4).round(2)
        ax.set_xticks(ticks)
    fig.supxlabel("Span / policy time", fontsize=10)
    axes[1].legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.10),
        ncol=2,
        frameon=False,
        fontsize=9,
        handletextpad=0.25,
        columnspacing=0.6,
    )
    store(fig, path / "calendar.png")


if __name__ == "__main__":
    root, out = map(Path, sys.argv[1:])
    compute(root, out)
    figure(out)
