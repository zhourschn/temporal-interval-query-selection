"""Offline full-information controls for the seven existing actions, trained on 512 blocks."""

from pathlib import Path
from itertools import combinations
import hashlib, json, sys, struct
import numpy as np
from selector import ACTIONS, FEATURES
from analyse import samples

PAIRS = list(combinations(range(7), 2))
LOCK = "56c4f77e450bace040d5536fdc809850ada045c20ce62c988f88901ba6e45370"


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def leaf_vector(tree, x):
    i = 0
    while True:
        f, c, a, b = tree[i]
        if f < 0:
            return c
        i = a if x[f] <= c else b


def winner(values, kind):
    if kind == "Cost":
        return min(range(7), key=values.__getitem__)
    votes = [0] * 7
    for (i, j), v in zip(PAIRS, values, strict=True):
        votes[i if v >= 0.5 else j] += 1
    return max(range(7), key=votes.__getitem__)


def infer(forest, x, kind):
    # Round to float32 as in the native implementation before comparing with split thresholds.
    x = struct.unpack("<17f", struct.pack("<17f", *x))
    vectors = [leaf_vector(t, x) for t in forest]
    return ACTIONS[winner([sum(v) / len(vectors) for v in zip(*vectors)], kind)]


def export_tree(t):
    v = t.tree_
    nodes = []
    for i, left in enumerate(v.children_left):
        if left < 0:
            nodes.append([-1, v.value[i, :, 0].tolist(), 0, 0])
        else:
            nodes.append(
                [int(v.feature[i]), float(v.threshold[i]), int(left), int(v.children_right[i])]
            )
    return nodes


def fit(root, output):
    from sklearn.ensemble import RandomForestRegressor
    import sklearn

    assert sha(root / "locked.json") == LOCK
    rows, x, t = samples(root / "train")
    assert len(rows) == 512 and {int(b["seed"]) for b in rows} == set(range(21100, 21116))
    y = np.log(t / t.min(1, keepdims=True))
    z = np.array([(t[:, i] <= t[:, j]).astype(float) for i, j in PAIRS]).T
    model = {
        "sklearn": sklearn.__version__,
        "source_sha256": sha(root / "train" / "blocks.csv"),
        "actions": ACTIONS,
        "features": FEATURES,
    }
    for pos, (k, a) in enumerate([("Cost", y), ("Vote", z)]):
        reg = RandomForestRegressor(
            n_estimators=64, min_samples_leaf=8, random_state=790 + pos, n_jobs=1, max_features=1.0
        ).fit(x, a)
        tabs = [export_tree(f) for f in reg.estimators_]
        model[k] = tabs
        for part in ["train", "matched", "scale", "shift", "transfer"]:
            _, v, _ = samples(root / part)
            expected = [ACTIONS[winner(row.tolist(), k)] for row in reg.predict(v)]
            assert expected == [infer(tabs, row, k) for row in v], (k, part)
        print(k, len(tabs), "trees verified against 2048 rows")
    if output.exists():
        raise FileExistsError(output)
    output.write_text(json.dumps(model, separators=(",", ":")), encoding="utf8")
    print(sha(output))


if __name__ == "__main__":
    fit(Path(sys.argv[1]), Path(sys.argv[2]))
