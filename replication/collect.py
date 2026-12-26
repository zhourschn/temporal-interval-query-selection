"""Synthetic deployment trials. Independent, local cluster per split."""

import random, sys, csv, json, statistics, hashlib, platform, os, psycopg, psutil
from pathlib import Path
from time import perf_counter_ns as clock
from cluster import cluster
from experiment import index, check, write_json, HOLD
from workload import make_rows, Request, DAY, BASE, SCHEMA, oracle, run, expand
from selector import ACTIONS, FEATURES, features, predict, route

STARTS = {
    "train": 21100,
    "matched": 22100,
    "scale": 23100,
    "shift": 24100,
    "transfer": 22100,
    "pilot": 25000,
}
SHAPES = [
    ("daily", 1),
    ("daily", 12),
    ("daily", 24),
    ("weekly", 6),
    ("weekly", 24),
    ("biweekly", 12),
    ("monthly", 12),
    ("monthly", 6),
]


def dataset(seed, split):
    n = 50000 if split == "scale" else 20000 if split == "shift" or seed % 4 >= 2 else 4000
    profile = "ordinary" if seed % 2 == 0 else "stress"
    rng = random.Random(seed + 801)
    rows = list(make_rows(seed, n, profile))
    if split == "shift":
        # Periodic bursts and room popularity coupled to the date. No real records.
        new = []
        for i, a, b, rs, *etc in rows:
            span = (b - a).days
            if rng.random() < 0.70:
                d = rng.choice([95, 185, 275, 365, 455, 545, 635]) + rng.randint(-7, 7)
                a = BASE + d * DAY
                if rng.random() < 0.20 and 2 not in rs:
                    rs[0] = 2
            new.append((i, a, a + DAY * span, rs, *etc))
        rows = new
    return rows, profile


def cases(seed, split):
    rng = random.Random(seed + 7788)
    default = "ordinary" if seed % 2 == 0 else "stress"
    for i, (freq, k) in enumerate(SHAPES):
        start = BASE + DAY * rng.randint(45, 310)
        days = expand(start, freq, k)
        label = freq[0].upper() + str(k)
        if split == "shift" and i >= 3:
            offsets = sorted(rng.sample(range(1, 369), k - 1))
            days = (start,) + tuple(start + x * DAY for x in offsets)
            label = "irregular" + str(i)
        assert days[-1] < BASE + 730 * DAY and days[0] >= BASE + 41 * DAY
        rs = rng.sample(range(3, 97), 1 if (seed // 2 + i) % 2 else 3)
        if default == "stress":
            rs[0] = 1
        if split == "shift" and (i + seed) % 3 != 0:
            rs[0] = 2
        q = Request(
            days,
            tuple(rs),
            rng.choice([(None, None, "morning"), ("11:30", "14:30", "full_day")]),
            label,
        )
        for extra in (0, 1024):
            yield q, extra


def install(db, rows):
    db.execute("DROP TABLE IF EXISTS booking")
    db.execute(SCHEMA)
    db.execute("ALTER TABLE booking ADD COLUMN detail text")
    with db.cursor().copy("COPY booking FROM STDIN") as cp:
        for row in rows:
            cp.write_row((*row[:8], f"{row[0]:08d}" * 128))
    db.execute("CREATE INDEX dates ON booking(start_date,end_date)")
    db.execute(f"CREATE INDEX rooms ON booking USING gin(room_ids) WHERE {HOLD}")
    db.execute("VACUUM ANALYZE booking")


def synopsis(db):
    t = clock()
    lengths = dict(
        db.execute(
            "SELECT end_date-start_date+1,count(*) FROM booking WHERE " + HOLD + " GROUP BY 1"
        ).fetchall()
    )
    n = sum(lengths.values())
    hits = {
        str(i): v
        for i, v in db.execute(
            "SELECT room,count(*) FROM booking CROSS JOIN LATERAL unnest(room_ids) AS r(room) WHERE "
            + HOLD
            + " GROUP BY 1"
        ).fetchall()
    }
    trunc = [
        sum(min(l, g) * count for l, count in lengths.items()) / n for g in range(max(lengths) + 1)
    ]
    return dict(active=n, hits=hits, trunc=trunc, mean=trunc[-1], horizon=730, ns=clock() - t)


def collect(split, out, model=None):
    if not __debug__:
        raise ValueError("Do not disable assertions")
    test = split not in ("train", "pilot")
    assert test == bool(model)
    policy = json.loads(model.read_text()) if test else None
    out.mkdir(exist_ok=False, parents=True)
    serial = 0
    metas = {}
    timer = clock()
    cnt = 0
    first = STARTS[split]
    num = {"train": 16, "pilot": 1}.get(split, 12)
    seeds = list(range(first, first + num))
    random.Random(121).shuffle(seeds)
    with (
        cluster() as (db, cfg),
        (out / "blocks.csv").open("w", newline="") as blocks,
        (out / "raw.csv").open("w", newline="") as calls,
    ):
        bw = csv.writer(blocks)
        rw = csv.writer(calls)
        bw.writerow(
            [
                "id",
                "seed",
                "size",
                "profile",
                "shape",
                "dates",
                "roomset",
                "window",
                *FEATURES,
                "span_rows",
                "union_rows",
                "pairs",
                "digest",
                *ACTIONS,
                "chosen",
                "Adaptive",
                "dispatch_ns",
            ]
        )
        rw.writerow("id,round,position,method,action,ns,rows,n_sql,pairs,digest".split(","))
        env = dict(
            postgres=db.execute("select version()").fetchone()[0],
            driver=psycopg.__version__,
            libpq=psycopg.pq.version(),
            os=platform.platform(),
            py=sys.version,
            cpu=platform.processor(),
            threads=os.cpu_count(),
            ram=psutil.virtual_memory().total,
            config=dict(
                db.execute(
                    "SELECT name,setting FROM pg_settings WHERE name IN ('shared_buffers','work_mem','block_size','jit','random_page_cost','max_parallel_workers_per_gather','autovacuum','plan_cache_mode')"
                ).fetchall()
            ),
        )
        write_json(out / "environment.json", env)
        write_json(out / "checks.json", check(db, cfg))
        for seed in seeds:
            rows, profile = dataset(seed, split)
            install(db, rows)
            meta = synopsis(db)
            metas[seed] = meta
            rng = random.Random(seed + 700)
            states = list(cases(seed, split))
            gold = {q: oracle(rows, q) for q, w in states if w == 0}
            for idx in rng.sample([False, True], 2):
                index(db, idx)
                db.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
                rng.shuffle(states)
                for q, extra in states:
                    serial += 1
                    truth = gold[q]
                    x = features(q, extra, idx, meta)
                    choice = predict(policy["Full"], x) if test else ""
                    methods = list(ACTIONS) + (["Adaptive"] if test else [])
                    dur = {m: [] for m in methods}
                    numrows = {}
                    digest = hashlib.sha256(str(sorted(truth)).encode()).hexdigest()[:20]
                    for rep in range(-1, 3):
                        for pos, m in enumerate(rng.sample(methods, len(methods))):
                            t = clock()
                            action = (
                                route(policy["Full"], q, extra, idx, meta) if m == "Adaptive" else m
                            )
                            got, n, stmts = run(db, action, q, extra)
                            elapsed = clock() - t
                            if got != truth or (m == "Adaptive" and choice != action):
                                raise ValueError((seed, q, m, got ^ truth))
                            numrows[m] = n
                            if rep >= 0:
                                dur[m].append(elapsed)
                                rw.writerow(
                                    [
                                        serial,
                                        rep,
                                        pos,
                                        m,
                                        action,
                                        elapsed,
                                        n,
                                        stmts,
                                        len(got),
                                        digest,
                                    ]
                                )
                                cnt += 1
                        assert (
                            numrows["Any"]
                            == numrows["Guard"]
                            == numrows["Multi"]
                            <= numrows["Span"]
                        )
                        assert (
                            numrows["Loop"] == numrows["Pipe"] == numrows["Join"] >= numrows["Any"]
                        )
                    overhead = []
                    if test:
                        for _ in range(31):
                            t = clock()
                            pick = route(policy["Full"], q, extra, idx, meta)
                            overhead.append(clock() - t)
                            assert pick == choice
                    bw.writerow(
                        [
                            serial,
                            seed,
                            len(rows),
                            profile,
                            q.label,
                            " ".join(str((d - BASE).days) for d in q.dates),
                            " ".join(map(str, q.rooms)),
                            q.clock[2],
                            *x,
                            numrows["Span"],
                            numrows["Multi"],
                            len(truth),
                            digest,
                            *[statistics.median(dur[m]) for m in ACTIONS],
                            choice,
                            statistics.median(dur["Adaptive"]) if test else "",
                            statistics.median(overhead) if test else "",
                        ]
                    )
                db.execute("COMMIT")
                blocks.flush()
                calls.flush()
            print(split, seed, len(rows), profile, serial, flush=True)
    write_json(out / "catalog.json", metas)
    write_json(
        out / "summary.json",
        dict(
            split=split,
            seeds=seeds,
            blocks=serial,
            timed=cnt,
            model_sha256=hashlib.sha256(model.read_bytes()).hexdigest() if model else None,
            elapsed_s=(clock() - timer) / 1e9,
        ),
    )


if __name__ == "__main__":
    collect(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]) if len(sys.argv) == 4 else None)
