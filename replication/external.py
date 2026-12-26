"""Cross-calendar validation with disjoint donor and target resources. No fitting."""

import sys, random, json, csv, hashlib, psycopg
from collections import defaultdict
from datetime import date
from pathlib import Path
from time import perf_counter_ns as clock
from cluster import cluster
from collect import install, synopsis
from experiment import index, write_json
from selector import ACTIONS, features, route
from workload import Request, hh, expand, run, DAY, oracle
from live_controls import simple, density
from learned_controls import infer, LOCK, sha

POLICIES = ("Full", "Request", "Density", "Cost", "Vote")
ALL = ACTIONS + POLICIES


def calendar(folder, k):
    desc = json.loads((folder / (k + ".json")).read_text())
    src = folder / (k + ".csv")
    assert sha(src) == desc["sha256"]
    rows = []
    stored = defaultdict(lambda: defaultdict(list))
    with src.open() as f:
        for i, row in enumerate(csv.DictReader(f), 1):
            place = int(row["place"])
            a = date.fromisoformat(row["begin"])
            b = date.fromisoformat(row["end"])
            l = int(row["left"])
            r = int(row["right"])
            stored[place][a].append((l, r))
            rows.append((i, a, b, [place], "approved", hh(l), hh(r), "full_day", l, r))
    assert len(rows) == desc["retained"]
    seed = 7171 if k == "pool" else 7172
    rng = random.Random(seed)
    start = min(x[1] for x in rows)
    end = max(x[1] for x in rows)
    horizon = (end - start).days + 1
    eligible = {}
    for room, groups in stored.items():
        days = sorted(groups)
        spans = [
            tuple(days[i : i + 12])
            for i in range(len(days) - 11)
            if (days[i + 11] - days[i]).days < 365
        ]
        if spans:
            eligible[room] = spans
    rank = sorted(eligible, key=lambda i: (-sum(map(len, stored[i].values())), i))
    assert len(rank) >= 48
    picks = [rank[round(i * (len(rank) - 1) / 47)] for i in range(48)]
    assert len(set(picks)) == 48
    items = []
    adjusted = 0
    for pair, (target, donor) in enumerate(zip(picks[::2], picks[1::2]), 1):
        options = eligible[donor]
        possible = [x for x in options if expand(x[0], "monthly", 12)[-1] <= end]
        ds = rng.choice(possible or options)
        a = ds[0]
        left, right = rng.choice(stored[donor][a])
        assert target != donor
        while expand(a, "monthly", 12)[-1] > end:
            a -= DAY
        adjusted += int(a != ds[0])
        assert a >= start
        for tag, days in [
            ("Donor", ds),
            ("Dense", expand(a, "daily", 12)),
            ("Monthly", expand(a, "monthly", 12)),
        ]:
            q = Request(days, (target,), (hh(left), hh(right), "full_day"), tag)
            for extra in (0, 1024):
                items.append((pair, q, extra))
    rng.shuffle(rows)
    meta = dict(
        eligible=len(rank),
        records=len(rows),
        sites=len(stored),
        horizon=horizon,
        one_day=sum(x[1] == x[2] for x in rows),
        adjusted=adjusted,
        source=desc,
    )
    return rows, items, meta


def decide(p, trees, forests, q, extra, idx, cat):
    if p == "Request":
        return simple(trees[p], q, extra, idx)
    if p == "Full":
        return route(trees[p], q, extra, idx, cat)
    if p == "Density":
        return density(trees[p], q)
    if p in ("Cost", "Vote"):
        return infer(forests[p], features(q, extra, idx, cat), p)
    return p


def benchmark(root, inputs, out, engine, small=False):
    assert __debug__ and sha(root / "locked.json") == LOCK
    trees = json.loads((root / "locked.json").read_text())
    forests = json.loads((root / "learners.json").read_text())
    assert forests["source_sha256"] == sha(root / "train" / "blocks.csv")
    out.mkdir(parents=True, exist_ok=False)
    meta = dict(
        lock=LOCK, forests=sha(root / "learners.json"), pilot=small, driver=psycopg.__version__
    )
    with (
        cluster() as (db, _),
        (out / "timings.csv").open("w", newline="") as h,
        (out / "cases.csv").open("w", newline="") as ch,
    ):
        info = db.execute("select version()").fetchone()[0]
        assert info.startswith("PostgreSQL " + engine + ".")
        meta["engine"] = info
        w = csv.writer(h)
        w.writerow(
            "dataset,block,rep,pos,policy,action,ns,nrows,statements,pairs,digest".split(",")
        )
        cw = csv.writer(ch)
        cw.writerow(
            "dataset,block,resource_group,pattern,duration,density,gist,extra,coverage,postings,est_span,est_exact,pairs,digest,Full,Request,Density,Cost,Vote".split(
                ","
            )
        )
        for k in ["pool", "park"]:
            rows, items, report = calendar(inputs, k)
            meta[k] = report
            print(k, "table", report["records"], "eligible", report["eligible"], flush=True)
            if small:
                items = items[:6]
            install(db, rows)
            cat = synopsis(db)
            cat["horizon"] = report["horizon"]
            report["refresh_ns"] = cat["ns"]
            report["mean_duration"] = cat["mean"]
            truth = {q: oracle(rows, q) for _, q, extra in items if not extra}
            serial = 0
            count = 0
            rng = random.Random(4562 if k == "pool" else 4572)
            for idx in rng.sample([False, True], 2):
                index(db, idx)
                db.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
                rng.shuffle(items)
                for pair, q, extra in items:
                    serial += 1
                    x = features(q, extra, idx, cat)
                    gold = truth[q]
                    sig = hashlib.sha256(str(sorted(gold)).encode()).hexdigest()[:20]
                    choices = {p: decide(p, trees, forests, q, extra, idx, cat) for p in POLICIES}
                    cw.writerow(
                        [
                            k,
                            serial,
                            pair,
                            q.label,
                            x[1],
                            x[2],
                            int(idx),
                            extra,
                            x[-1],
                            x[7],
                            x[11],
                            x[12],
                            len(gold),
                            sig,
                            *choices.values(),
                        ]
                    )
                    for rep in range(-1, 3):
                        nr = {}
                        for pos, p in enumerate(rng.sample(ALL, len(ALL))):
                            t = clock()
                            action = decide(p, trees, forests, q, extra, idx, cat)
                            got, n, stmts = run(db, action, q, extra)
                            ns = clock() - t
                            if got != gold or action != choices.get(p, p):
                                raise AssertionError((k, serial, p))
                            nr[p] = n
                            if rep >= 0:
                                w.writerow(
                                    [k, serial, rep, pos, p, action, ns, n, stmts, len(got), sig]
                                )
                                count += 1
                        assert (
                            nr["Loop"]
                            == nr["Pipe"]
                            == nr["Join"]
                            >= nr["Any"]
                            == nr["Multi"]
                            == nr["Guard"]
                            and nr["Any"] <= nr["Span"]
                        )
                print(k, idx, serial, count, flush=True)
                db.execute("COMMIT")
                h.flush()
                ch.flush()
            report.update(blocks=serial, timings=count)
    write_json(out / "metadata.json", meta)


if __name__ == "__main__":
    benchmark(*map(Path, sys.argv[1:4]), sys.argv[4], "--pilot" in sys.argv)
