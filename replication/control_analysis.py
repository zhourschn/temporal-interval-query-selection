from pathlib import Path
import csv, sys, json, hashlib
import numpy as np
from analyse import save, ci, SETS, samples


def analyse(root, out):
    out.mkdir(exist_ok=True, parents=True)
    with (root / "controls" / "calls.csv").open() as f:
        rows = list(csv.DictReader(f))
    meta = json.loads((root / "controls" / "metadata.json").read_text())
    assert (
        len(rows) == meta["timed"] == 15360
        and meta["lock"] == hashlib.sha256((root / "locked.json").read_bytes()).hexdigest()
    )
    groups = {}
    record = []
    tab = []
    error = []
    for r in rows:
        groups.setdefault(int(r["id"]), []).append(r)
    for i, g in groups.items():
        assert (
            len(g) == 20
            and len({(a["round"], a["policy"]) for a in g}) == 20
            and len({a["digest"] for a in g}) == 1
        )
        r = g[0]
        v = {
            p: np.median([int(a["ns"]) for a in g if a["policy"] == p])
            for p in ["Full", "Request", "Density", "Span"]
        }
        record.append(
            dict(
                id=i,
                split=r["split"],
                seed=r["seed"],
                shape=r["shape"],
                gist=r["gist"],
                extra=r["extra"],
                **v,
            )
        )
    assert len(record) == 768
    for split in ["matched", "shift"]:
        rr = [b for b in record if b["split"] == split]
        seeds = np.array([int(b["seed"]) for b in rr])
        assert len(rr) == 384 and len(set(seeds)) == 12
        for x, y in [
            ("Span", "Full"),
            ("Request", "Full"),
            ("Density", "Full"),
            ("Span", "Request"),
            ("Span", "Density"),
        ]:
            a = np.array([b[x] for b in rr])
            b = np.array([b[y] for b in rr])
            rel, l, h = ci(a, b, seeds)
            tab.append(
                dict(
                    split=split,
                    x=x,
                    y=y,
                    ratio=rel,
                    low=l,
                    high=h,
                    y_wins=int((b < a).sum()),
                    total_x_ms=a.sum() / 1e6,
                    total_y_ms=b.sum() / 1e6,
                    x_y_sum_ratio=a.sum() / b.sum(),
                )
            )
    for split in SETS:
        r, _, _ = samples(root / split)
        for est, obs in [("union", "union_rows"), ("envelope", "span_rows")]:
            e = np.array([float(b[est]) for b in r])
            o = np.array([float(b[obs]) for b in r])
            error.append(
                dict(
                    split=split,
                    candidate=est,
                    abs_error=np.abs(e - o).sum(),
                    total=o.sum(),
                    wape=np.abs(e - o).sum() / o.sum(),
                )
            )
    save(out / "controls_table.csv", tab)
    save(out / "controls_medians.csv", record)
    save(out / "cardinality.csv", error)
    for e in tab:
        print(e)


if __name__ == "__main__":
    analyse(*map(Path, sys.argv[1:]))
