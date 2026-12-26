"""Run from a clean environment with Python 3.12 and the pinned dependencies."""

from cluster import cluster
from workload import (
    BASE,
    DAY,
    RANGE,
    SCHEMA,
    METHODS,
    Request,
    run,
    oracle,
    make_rows,
    requests,
    queries,
)
import random
from pathlib import Path
from time import perf_counter_ns
import platform, sys, os, json, csv, itertools, hashlib, psycopg, psutil, argparse

HOLD = "approval_status IN ('approved','pending')"


def load(db, rows):
    db.execute("DROP TABLE IF EXISTS booking")
    db.execute(SCHEMA)
    with db.cursor().copy("COPY booking FROM STDIN") as cp:
        for row in rows:
            cp.write_row(row[:8])
    db.execute("CREATE INDEX dates ON booking(start_date,end_date)")
    db.execute(f"CREATE INDEX rooms ON booking USING gin(room_ids) WHERE {HOLD}")
    db.execute("VACUUM ANALYZE booking")


def index(db, dual):
    db.execute("DROP INDEX IF EXISTS periods")
    if dual:
        db.execute(f"CREATE INDEX periods ON booking USING gist ({RANGE}) WHERE {HOLD}")
    db.execute("ANALYZE booking")


def write_json(p, x):
    p.write_text(json.dumps(x, indent=2, default=str), encoding="utf8")


def trace(db, cfg):
    # The second session commits an unrelated statement's new match between reads.
    result = {}
    a = BASE
    b = a + 7 * DAY
    q = Request((a, b), (1,), ("09:00", "10:00", "morning"), "W2")
    with psycopg.connect(**cfg, autocommit=True) as writer:
        for iso in ["READ COMMITTED", "REPEATABLE READ"]:
            db.execute("TRUNCATE booking")
            db.execute("BEGIN ISOLATION LEVEL " + iso + " READ ONLY")
            before = run(db, "Multi", q)[0]
            one = run(db, "Loop", Request((a,), q.rooms, q.clock, "D1"))[0]
            writer.execute(
                "INSERT INTO booking VALUES(1,%s,%s,'{1}','pending','09:00','09:30','morning')",
                (b, b),
            )
            two = run(db, "Loop", Request((b,), q.rooms, q.clock, "D1"))[0]
            after = run(db, "Multi", q)[0]
            db.execute("COMMIT")
            fresh = run(db, "Multi", q)[0]
            result[iso] = [len(x) for x in (before, one, two, after, fresh)]
    assert result == {"READ COMMITTED": [0, 0, 1, 1, 1], "REPEATABLE READ": [0, 0, 0, 0, 1]}
    return {
        "order": [
            "batch_before",
            "loop_first",
            "loop_second_after_insert",
            "batch_after",
            "next_transaction",
        ],
        "counts": result,
    }


def check(db, cfg):
    rows = []
    for i, (rs, status, times, dates) in enumerate(
        itertools.product(
            [None, [], [1], [1, 2], [3]],
            ["approved", "pending", "cancelled", "rejected"],
            [
                ("08:00", "09:00", "morning", 480, 540),
                ("10:00", "12:00", "morning", 600, 720),
                ("9:00", "09:01", "full_day", 540, 541),
                ("23:59", "24:00", "evening", 1439, 1440),
                (None, None, "split", 510, 1050),
                ("11:00", "08:00", "afternoon", 870, 1050),
                ("bad", "10:00", "morning", 510, 600),
                ("09：00", None, "morning", 540, 720),
            ],
            [(0, 0), (0, 7), (1, 6), (-1, 0), (7, 8)],
        ),
        1,
    ):
        rows.append((i, BASE + dates[0] * DAY, BASE + dates[1] * DAY, rs, status, *times))
    load(db, rows)
    n = 0
    for dual, rooms, clock, dates in itertools.product(
        [False, True],
        [(), (1,), (3, 2), (99,)],
        [("09:00", "10:00", "morning"), (None, None, "evening"), ("23:59", "24:00", "evening")],
        [(BASE,), (BASE, BASE + DAY * 7)],
    ):
        if n in (0, 24):
            index(db, dual)
        q = Request(dates, rooms, clock, "boundary")
        expected = oracle(rows, q)
        for method in METHODS:
            assert run(db, method, q)[0] == expected, (method, q)
        n += 1
    return {
        "fixtures": len(rows),
        "cases": n,
        "comparisons": n * len(METHODS),
        "visibility": trace(db, cfg),
    }


def benchmark(db, out, small):
    plans = {}
    settings = []
    serial = 0
    with (out / "timings.csv").open("w", encoding="utf8", newline="") as file:
        w = csv.writer(file)
        w.writerow(
            "block,seed,size,profile,idx,variant,shape,k,width,rep,order,method,ns,rows,statements,pairs,days,digest".split(
                ","
            )
        )
        seeds = range(8101, 8102 if small else 8111)
        for seed in seeds:
            rng = random.Random(90 + seed)
            datasets = list(itertools.product([5000, 40000], ["ordinary", "stress"]))
            rng.shuffle(datasets)
            for size, profile in datasets:
                rows = list(make_rows(seed, size, profile))
                load(db, rows)
                cases = list(requests(seed, profile))
                truth = {q: oracle(rows, q) for v, q in cases}
                for idx in rng.sample(["GIN", "Both"], 2):
                    index(db, idx == "Both")
                    rng.shuffle(cases)
                    settings.append(
                        [
                            seed,
                            size,
                            profile,
                            idx,
                            db.execute(
                                "SELECT pg_indexes_size('booking'),pg_table_size('booking')"
                            ).fetchone(),
                        ]
                    )
                    db.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
                    for variant, q in cases:
                        serial += 1
                        gold = truth[q]
                        digest = hashlib.sha256(str(sorted(gold)).encode()).hexdigest()[:16]
                        days = len({d for d, _ in gold})
                        width = (q.dates[-1] - q.dates[0]).days + 1
                        for rep in range(-1, 1 if small else 3):
                            counts = {}
                            for order, m in enumerate(rng.sample(METHODS, len(METHODS))):
                                start = perf_counter_ns()
                                got, n, stmts = run(db, m, q)
                                ns = perf_counter_ns() - start
                                if got != gold:
                                    raise ValueError((m, q, got ^ gold))
                                counts[m] = n
                                if rep >= 0:
                                    w.writerow(
                                        [
                                            serial,
                                            seed,
                                            size,
                                            profile,
                                            idx,
                                            variant,
                                            q.label,
                                            len(q.dates),
                                            width,
                                            rep,
                                            order,
                                            m,
                                            ns,
                                            n,
                                            stmts,
                                            len(gold),
                                            days,
                                            digest,
                                        ]
                                    )
                            assert (
                                counts["Multi"] == counts["Any"] <= counts["Span"]
                                and counts["Loop"]
                                == counts["Join"]
                                == counts["Pipe"]
                                >= counts["Multi"]
                            )
                        if seed == 8101 and variant == 0:
                            for m in METHODS:
                                if m == "Pipe":
                                    continue
                                sql, vals = queries(m, q)[0]
                                key = f"{size}-{profile}-{idx}-{q.label}-{m}"
                                plans[key] = db.execute(
                                    "EXPLAIN (ANALYZE, BUFFERS, SETTINGS, FORMAT JSON) " + sql, vals
                                ).fetchone()[0][0]
                    db.execute("COMMIT")
                    file.flush()
                print("finished", seed, size, profile, serial, flush=True)
    write_json(out / "plans.json", plans)
    write_json(out / "storage.json", settings)
    return serial


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    if not __debug__:
        raise ValueError("Assertions must be enabled")
    with cluster() as (db, cfg):
        meta = {
            "python": sys.version,
            "os": platform.platform(),
            "logical_cpu": os.cpu_count(),
            "processor": platform.processor(),
            "memory": psutil.virtual_memory().total,
            "postgres": db.execute("select version()").fetchone()[0],
            "psycopg": psycopg.__version__,
            "libpq": psycopg.pq.version(),
            "pilot": args.pilot,
            "settings": dict(
                db.execute(
                    "select name,setting from pg_settings where name in ('plan_cache_mode','work_mem','random_page_cost','jit','max_parallel_workers_per_gather','shared_buffers','autovacuum','block_size')"
                ).fetchall()
            ),
        }
        write_json(out / "environment.json", meta)
        write_json(out / "checks.json", check(db, cfg))
        print("checks passed", flush=True)
        n = benchmark(db, out, args.pilot)
        write_json(
            out / "complete.json",
            {"blocks": n, "timed": n * len(METHODS) * (1 if args.pilot else 3)},
        )


if __name__ == "__main__":
    main()
