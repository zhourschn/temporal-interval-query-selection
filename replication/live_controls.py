"""Fresh exploratory tests of two low-cost selectors, the full tree and fixed Span."""

import random, sys, csv, json, hashlib
from time import perf_counter_ns as clock
from pathlib import Path
from cluster import cluster
from collect import cases, dataset, install, synopsis
from workload import run, oracle
from selector import predict, route, features
from experiment import index, write_json


def simple(tree, q, extra, gist):
    n = len(q.dates)
    w = (q.dates[-1] - q.dates[0]).days + 1
    return predict(tree, (n, w, n / w, len(q.rooms), int(gist), extra))


def density(tree, q):
    x = len(q.dates) / ((q.dates[-1] - q.dates[0]).days + 1)
    return predict(tree, (None, None, x))


def main(lock, out):
    assert __debug__
    trees = json.loads(lock.read_text())
    out.mkdir(exist_ok=False, parents=True)
    num = 0
    meta = {}
    pols = ("Full", "Request", "Density", "Span")
    with cluster() as (db, cfg), (out / "calls.csv").open("w", newline="") as f:
        assert db.execute("show server_version_num").fetchone()[0].startswith("16")
        w = csv.writer(f)
        w.writerow(
            "id,split,seed,shape,extra,gist,round,position,policy,method,ns,pairs,digest".split(",")
        )
        tables = [
            (split, start + k)
            for split, start in [("matched", 25100), ("shift", 26100)]
            for k in range(12)
        ]
        random.Random(90122).shuffle(tables)
        for split, seed in tables:
            rows, _ = dataset(seed, split)
            install(db, rows)
            cat = synopsis(db)
            meta[seed] = cat
            states = list(cases(seed, split))
            gold = {q: oracle(rows, q) for q, extra in states if not extra}
            rng = random.Random(seed + 980)
            for idx in rng.sample([False, True], 2):
                index(db, idx)
                db.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
                rng.shuffle(states)
                for q, extra in states:
                    num += 1
                    expected = gold[q]
                    sig = hashlib.sha256(str(sorted(expected)).encode()).hexdigest()[:20]
                    x = features(q, extra, idx, cat)
                    choices = {p: predict(trees[p], x) if p != "Span" else "Span" for p in pols}
                    for rep in range(-1, 5):
                        for pos, p in enumerate(rng.sample(pols, 4)):
                            t = clock()
                            if p == "Full":
                                m = route(trees[p], q, extra, idx, cat)
                            elif p == "Request":
                                m = simple(trees[p], q, extra, idx)
                            elif p == "Density":
                                m = density(trees[p], q)
                            else:
                                m = "Span"
                            got, _, _ = run(db, m, q, extra)
                            dt = clock() - t
                            if m != choices[p] or got != expected:
                                raise AssertionError((seed, q.label, p))
                            if rep >= 0:
                                w.writerow(
                                    [
                                        num,
                                        split,
                                        seed,
                                        q.label,
                                        extra,
                                        int(idx),
                                        rep,
                                        pos,
                                        p,
                                        m,
                                        dt,
                                        len(got),
                                        sig,
                                    ]
                                )
                db.execute("COMMIT")
                f.flush()
            print(split, seed, num, flush=True)
        write_json(
            out / "metadata.json",
            dict(
                postgres=db.execute("select version()").fetchone()[0],
                lock=hashlib.sha256(lock.read_bytes()).hexdigest(),
                blocks=num,
                timed=num * 20,
                catalog=meta,
            ),
        )


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
