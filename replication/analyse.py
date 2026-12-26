"""Compute paired outcomes with resampling at the level of whole table seeds."""

import sys, json, csv, math
from pathlib import Path
from collections import Counter
import numpy as np
from selector import ACTIONS, FEATURES, predict, fit

SETS = ["matched", "scale", "shift", "transfer"]
LABELS = ["Matched", "Scale", "Shift", "PG 17"]


def samples(folder):
    with (folder / "blocks.csv").open() as f:
        r = list(csv.DictReader(f))
    x = np.array([[float(b[k]) for k in FEATURES] for b in r])
    t = np.array([[int(b[m]) for m in ACTIONS] for b in r], dtype=float)
    return r, x, t


def save(path, rows):
    with path.open("w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def ci(x, y, seeds):
    v = np.log(x / y)
    u = np.array([v[seeds == s].mean() for s in sorted(set(seeds))])
    n = len(u)
    ix = np.random.default_rng(60509).integers(0, n, size=(10000, n))
    lo, hi = np.exp(np.quantile(u[ix].mean(axis=1), [0.025, 0.975]))
    return float(np.exp(u.mean())), float(lo), float(hi)


def analysis(root, out):
    out.mkdir(exist_ok=True, parents=True)
    model = json.loads((root / "locked.json").read_text())
    # Secondary diagnostic with the same tree search and 0/1 loss rather than cost.
    _, x, t = samples(root / "train")
    cls = fit(x, (t > t.min(axis=1, keepdims=True)).astype(float), range(len(FEATURES)), 4)
    model["ZeroOne"] = cls
    (out / "zero_one.json").write_text(json.dumps(cls, indent=2), encoding="utf8")
    fixed = model["Fixed"]["action"]
    agg = []
    abl = []
    group = []
    per = []
    perseed = []
    allactions = []
    over = []
    for split in SETS:
        r, x, t = samples(root / split)
        seeds = np.array([int(b["seed"]) for b in r])
        n = len(r)
        assert n == 384
        ix = np.arange(n)
        best = t.min(axis=1)
        base = t[:, ACTIONS.index(fixed)]
        live = np.array([int(b["Adaptive"]) for b in r])
        d = np.array([int(b["dispatch_ns"]) for b in r])
        retrospective = ACTIONS[np.argmin(np.log(t).mean(axis=0))]
        cat = json.loads((root / split / "catalog.json").read_text())
        refresh = np.array([c["ns"] for c in cat.values()])
        picked = {}
        cost = {}
        for k, tree in model.items():
            a = np.array([ACTIONS.index(predict(tree, row)) for row in x])
            picked[k] = a
            cost[k] = t[ix, a]
        assert all(ACTIONS[i] == b["chosen"] for i, b in zip(picked["Full"], r))
        for key, v in cost.items():
            rel, l, h = ci(v, cost["Full"], seeds)
            abl.append(
                dict(
                    split=split,
                    policy=key,
                    oracle_gm=np.exp(np.log(v / best).mean()),
                    p95=np.quantile(v / best, 0.95),
                    versus_full=rel,
                    lo=l,
                    hi=h,
                    hit=int((v == best).sum()),
                    changes=int((picked[key] != picked["Full"]).sum()),
                    ratio_of_sums=v.sum() / cost["Full"].sum(),
                )
            )
        for k, v in list(zip(ACTIONS, t.T)) + [("Adaptive", live), ("Oracle", best)]:
            a, l, h = ci(v, live, seeds)
            allactions.append(
                dict(
                    split=split,
                    method=k,
                    median_ms=np.median(v) / 1e6,
                    total_ms=v.sum() / 1e6,
                    vs_live=a,
                    lo=l,
                    hi=h,
                    oracle_gm=np.exp(np.log(v / best).mean()),
                    oracle_p95=np.quantile(v / best, 0.95),
                    wins=(v < live).sum(),
                )
            )
        a, l, h = ci(base, live, seeds)
        slow = live / best
        totdiff = (base - live).mean()
        refresh_mean = refresh.mean()
        nreq = math.ceil(refresh_mean / totdiff) if totdiff > 0 else None
        aggregate = dict(
            split=split,
            train_best=fixed,
            test_best=retrospective,
            gm=a,
            lo=l,
            hi=h,
            gm_saved_pct=100 * (1 - 1 / a),
            wins=(live < base).sum(),
            base_ms=base.sum() / 1e6,
            adaptive_ms=live.sum() / 1e6,
            total_saved_pct=100 * (1 - live.sum() / base.sum()),
            oracle_gm=np.exp(np.log(slow).mean()),
            oracle_p95=np.quantile(slow, 0.95),
            oracle_replay_gm=np.exp(np.log(cost["Full"] / best).mean()),
            dispatch_us=np.median(d) / 1e3,
            dispatch_p95_us=np.quantile(d, 0.95) / 1e3,
            refresh_ms=refresh_mean / 1e6,
            break_even=nreq,
            chosen=str(Counter([b["chosen"] for b in r])),
            observed_min=str(Counter([ACTIONS[j] for j in t.argmin(1)])),
        )
        agg.append(aggregate)
        print(split, aggregate)
        for facet in ["extra", "gist", "shape", "profile", "size"]:
            for level in sorted({b[facet] for b in r}):
                m = np.array([b[facet] == level for b in r])
                aa, ll, hh = ci(base[m], live[m], seeds[m])
                group.append(
                    dict(
                        split=split,
                        facet=facet,
                        level=level,
                        n=sum(m),
                        fixed_live=aa,
                        low=ll,
                        high=hh,
                        vs_oracle=np.exp(np.log(slow[m]).mean()),
                        total_ratio=base[m].sum() / live[m].sum(),
                    )
                )
        for s in sorted(set(seeds)):
            m = seeds == s
            perseed.append(
                dict(
                    split=split,
                    seed=s,
                    log_ratio=np.log(base[m] / live[m]).mean(),
                    sum_base=base[m].sum(),
                    sum_live=live[m].sum(),
                    ns_refresh=cat[str(s)]["ns"],
                )
            )
        # Count all summary refresh charges once per static table. Marginal inference already timed.
        for volume in [32, 100, 1000, 10000]:
            over.append(
                dict(
                    split=split,
                    requests=volume,
                    base_mean_us=base.mean() / 1e3,
                    live_us=(live.mean() + refresh_mean / volume) / 1e3,
                    ratio=base.mean() / (live.mean() + refresh_mean / volume),
                )
            )
        for i, b in enumerate(r):
            per.append(
                dict(
                    split=split,
                    id=b["id"],
                    seed=b["seed"],
                    shape=b["shape"],
                    gist=b["gist"],
                    extra=b["extra"],
                    oracle=ACTIONS[t[i].argmin()],
                    oracle_ns=best[i],
                    baseline=base[i],
                    live=live[i],
                    **{k: ACTIONS[pick[i]] for k, pick in picked.items()},
                )
            )
    for k, tbl in [
        ("results", agg),
        ("ablation", abl),
        ("subgroups", group),
        ("actions", allactions),
        ("amortization", over),
        ("per_seed", perseed),
        ("decisions", per),
    ]:
        save(out / (k + ".csv"), tbl)
    return agg, abl, group, allactions


if __name__ == "__main__":
    analysis(Path(sys.argv[1]), Path(sys.argv[2]))
