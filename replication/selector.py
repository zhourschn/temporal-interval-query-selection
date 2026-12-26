"""Decision logic has no database handle. No measured labels are used at prediction time."""

import csv, json, sys
from pathlib import Path
from time import perf_counter_ns
import numpy as np

ACTIONS = ("Loop", "Pipe", "Join", "Span", "Any", "Multi", "Guard")
BASIC = ("count", "span", "density", "rooms", "gist", "extra")
STATS = ("active", "room_hits", "room_share", "mean_length")
GEOM = ("pieces", "envelope", "union", "excess", "excess_bytes", "duplication", "fraction")
FEATURES = BASIC + STATS + GEOM
SPECS = {
    "Full": FEATURES,
    "NoWidth": tuple(x for x in FEATURES if x not in ("extra", "excess_bytes")),
    "NoGiST": tuple(x for x in FEATURES if x != "gist"),
    "NoGeometry": BASIC + STATS,
    "Request": BASIC,
    "Density": ("density",),
}


def features(q, extra, gist, meta):
    d = q.dates
    k = len(d)
    w = (d[-1] - d[0]).days + 1
    n = meta["active"]
    r = min(n, sum(meta["hits"].get(str(i), 0) for i in q.rooms))
    gaps = [(d[i] - d[i - 1]).days for i in range(1, k)]
    # For L-day intervals, a gap of g contributes min(g,L) NEW possible start days.
    trunc = meta["trunc"]
    mu = meta["mean"]
    a = w - 1 + mu
    b = mu + sum(trunc[min(g, len(trunc) - 1)] for g in gaps)
    scale = r / meta["horizon"]
    loss = max(0.0, (a - b) * scale)
    return (
        k,
        w,
        k / w,
        len(q.rooms),
        int(gist),
        extra,
        n,
        r,
        r / max(n, 1),
        mu,
        1 + sum(g > 1 for g in gaps),
        a * scale,
        b * scale,
        loss,
        loss * extra,
        k * mu / b,
        b / a,
    )


def predict(tree, x):
    while "cut" in tree:
        tree = tree["left"] if x[tree["col"]] <= tree["cut"] else tree["right"]
    return tree["action"]


def route(tree, q, extra, gist, meta):
    return predict(tree, features(q, extra, gist, meta))


def fit(X, L, cols, depth, leaf=20):
    """Direct policy tree. Every split must decrease summed log cost."""
    total = L.sum(0)
    n = len(X)
    j = int(total.argmin())
    c = float(total[j])
    node = {
        "n": n,
        "action": ACTIONS[j],
        "mean_log_loss": float(c / n),
        "costs": dict(zip(ACTIONS, (total / n).tolist())),
    }
    if depth == 0 or n < 2 * leaf:
        return node
    best = None
    gain = 0.002 * n
    for col in cols:
        ix = np.argsort(X[:, col], kind="stable")
        v = X[ix, col]
        split = np.flatnonzero(v[:-1] < v[1:]) + 1
        split = split[(split >= leaf) & (split <= n - leaf)]
        if len(split) == 0:
            continue
        sums = L[ix].cumsum(0)[split - 1]
        g = c - sums.min(1) - (total - sums).min(1)
        t = g.argmax()
        i = split[t]
        if g[t] > gain + 1e-10:
            gain = float(g[t])
            best = (col, float(v[i - 1] + (v[i] - v[i - 1]) / 2))
    if best is None:
        return node
    col, cut = best
    left = X[:, col] <= cut
    node.update(
        feature=FEATURES[col],
        col=int(col),
        cut=cut,
        improvement=gain / n,
        left=fit(X[left], L[left], cols, depth - 1, leaf),
        right=fit(X[~left], L[~left], cols, depth - 1, leaf),
    )
    return node


def train(train_dir, output):
    if output.exists():
        raise FileExistsError(output)
    meta = json.loads((train_dir / "summary.json").read_text())
    assert meta["split"] == "train" and meta["blocks"] == 512
    with (train_dir / "blocks.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert {int(a["seed"]) for a in rows} == set(range(21100, 21116))
    X = np.array([[float(a[x]) for x in FEATURES] for a in rows])
    T = np.array([[float(a[x]) for x in ACTIONS] for a in rows])
    L = np.log(T / T.min(axis=1, keepdims=True))
    policies = {}
    t = perf_counter_ns()
    for name, fields in SPECS.items():
        policies[name] = fit(
            X, L, [FEATURES.index(x) for x in fields], 1 if name == "Density" else 4
        )
    policies["Fixed"] = fit(X, L, [], 0)
    spent = perf_counter_ns() - t
    output.write_text(json.dumps(policies, indent=2), encoding="utf8")
    print("training ns, all trees", spent)
    for key, v in policies.items():
        choices = [predict(v, r) for r in X]
        print(key, v.get("feature"), {x: choices.count(x) for x in set(choices)})


if __name__ == "__main__":
    train(Path(sys.argv[1]), Path(sys.argv[2]))
