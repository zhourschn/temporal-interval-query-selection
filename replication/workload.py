"""Synthetic workloads. No production inputs, configuration or connections."""

from datetime import date, timedelta
from calendar import monthrange
import random, re
from bisect import bisect_left, bisect_right
from dataclasses import dataclass

DAY = timedelta(days=1)
BASE = date(2024, 1, 1)
DEFAULTS = {
    "morning": (510, 720),
    "afternoon": (870, 1050),
    "evening": (1140, 1290),
    "full_day": (510, 1050),
    "split": (510, 1050),
}
CLOCK = re.compile(r"(?:[01]?\d|2[0-3]):[0-5]\d|24:00")


def parse(s, default):
    s = (s or "").strip().replace("：", ":")
    if not CLOCK.fullmatch(s):
        return default
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def period(s, e, p):
    a, b = DEFAULTS.get(p, (510, 1050))
    l = parse(s, a)
    r = parse(e, b)
    return (l, r) if l < r else (a, b)


def hh(t):
    return f"{t // 60:02}:{t % 60:02}"


def make_rows(seed, size, profile):
    rng = random.Random(seed)
    for i in range(1, size + 1):
        a = BASE + DAY * rng.randrange(730)
        span = rng.choices(
            [1, 3, 14, 42], weights=([90, 8, 2, 0] if profile == "ordinary" else [60, 20, 15, 5])
        )[0]
        b = a + (span - 1) * DAY
        rooms = rng.sample(range(1, 97), rng.choices((1, 2, 4), (80, 15, 5))[0])
        if profile == "stress" and rng.random() < 0.08 and 1 not in rooms:
            rooms[0] = 1
        status = rng.choices(["approved", "pending", "cancelled", "rejected"], [62, 18, 12, 8])[0]
        p = rng.choice(list(DEFAULTS))
        if rng.random() < 0.25:
            s = e = None
            left, right = DEFAULTS[p]
        else:
            left = rng.randrange(16, 42) * 30
            right = left + rng.choice([30, 60, 90, 180])
            s = hh(left)
            e = hh(right)
        yield (i, a, b, rooms, status, s, e, p, left, right)


@dataclass(frozen=True)
class Request:
    dates: tuple
    rooms: tuple
    clock: tuple
    label: str

    @property
    def minutes(self):
        return period(*self.clock)


def expand(start, freq, k):
    if freq == "monthly":
        days = []
        for i in range(k):
            y, m = divmod(start.month - 1 + i, 12)
            y += start.year
            m += 1
            days.append(date(y, m, min(start.day, monthrange(y, m)[1])))
        return tuple(days)
    return tuple(
        start + DAY * j * {"daily": 1, "weekly": 7, "biweekly": 14}[freq] for j in range(k)
    )


SHAPES = {
    "D1": ("daily", 1),
    "D12": ("daily", 12),
    "W12": ("weekly", 12),
    "B12": ("biweekly", 12),
    "M12": ("monthly", 12),
    "D60": ("daily", 60),
    "W52": ("weekly", 52),
}


def requests(seed, profile):
    rng = random.Random(seed + 78131)
    for rep in range(2):
        start = BASE + DAY * rng.randrange(45, 345)
        rooms = (rng.randrange(2, 97) if profile == "ordinary" else 1,)
        if rep:
            rooms = rooms + tuple(rng.sample([r for r in range(2, 97) if r not in rooms], 2))
        clock = [(None, None, "morning"), ("11:30", "14:30", "full_day")][rep]
        for key, (freq, k) in SHAPES.items():
            ds = expand(start, freq, k)
            assert ds[-1] <= BASE + 729 * DAY and (ds[-1] - ds[0]).days < 400
            yield rep, Request(ds, rooms, clock, key)


def oracle(rows, q):
    # Independent scan over the requested days; endpoints are known at generation.
    allowed = set(q.rooms)
    l, r = q.minutes
    return {
        (d, i)
        for i, a, b, rs, st, s, e, p, x, y in rows
        if st in ("pending", "approved")
        and rs
        and not allowed.isdisjoint(rs)
        and max(x, l) < min(y, r)
        for d in q.dates
        if a <= d <= b
    }


ACTIVE = "approval_status IN ('approved','pending') AND room_ids && %s::int[]"
COLS = "id,start_date,end_date,start_time,end_time,time_period"
RANGE = "daterange(start_date,end_date,'[]')"
METHODS = ("Loop", "Pipe", "Join", "Span", "Any", "Multi")
SCHEMA = """CREATE TABLE booking(id integer PRIMARY KEY,start_date date NOT NULL,end_date date NOT NULL,room_ids int[],approval_status text NOT NULL,start_time text,end_time text,time_period text, CHECK(start_date<=end_date))"""


def queries(method, q):
    d = q.dates
    rooms = list(q.rooms)
    head = f"SELECT {COLS} FROM booking WHERE {ACTIVE} AND "
    if method in ("Loop", "Pipe"):
        return [(head + "start_date<=%s AND end_date>=%s", (rooms, x, x)) for x in d]
    if method == "Join":
        return [
            (
                f"SELECT {COLS},day FROM unnest(%s::date[]) AS t(day) JOIN booking ON start_date<=day AND end_date>=day WHERE {ACTIVE}",
                (list(d), rooms),
            )
        ]
    if method == "Span":
        return [(head + "start_date<=%s AND end_date>=%s", (rooms, d[-1], d[0]))]
    if method == "Any":
        return [(head + RANGE + " @> ANY(%s::date[])", (rooms, list(d)))]
    if method == "Multi":
        # Bound value from date.isoformat(), never interpolated into the SQL string.
        union = "{" + ",".join(f"[{x.isoformat()},{x.isoformat()}]" for x in d) + "}"
        return [(head + RANGE + " && %s::datemultirange", (rooms, union))]
    raise ValueError(method)


def run(db, method, q, extra=0):
    qs = queries("Multi" if method == "Guard" else method, q)
    if method == "Guard":
        sql, params = qs[0]
        clause = RANGE + " && %s::datemultirange"
        assert sql.endswith(clause)
        qs = [(sql[: -len(clause)] + "(" + clause + ") IS TRUE", params)]
    if extra:
        assert extra == 1024 and all(sql.count(" FROM ") == 1 for sql, _ in qs)
        qs = [(sql.replace(" FROM ", ",detail FROM ", 1), params) for sql, params in qs]
    days = q.dates
    left, right = q.minutes
    pairs = set()
    n = 0

    def accept(i, s, e, p):
        x, y = period(s, e, p)
        return left < y and x < right

    if method in ("Loop", "Pipe"):
        if method == "Pipe":
            with db.pipeline():
                cursors = [db.execute(sql, vals) for sql, vals in qs]
            groups = (c.fetchall() for c in cursors)
        else:
            groups = (db.execute(sql, vals).fetchall() for sql, vals in qs)
        for d, rows in zip(days, groups, strict=True):
            n += len(rows)
            for row in rows:
                i, a, b, s, e, p = row[:6]
                if accept(i, s, e, p):
                    pairs.add((d, i))
    else:
        rows = db.execute(*qs[0]).fetchall()
        n = len(rows)
        if method == "Join":
            for row in rows:
                i, a, b, s, e, p, d = row[:7]
                if accept(i, s, e, p):
                    pairs.add((d, i))
        else:
            for row in rows:
                i, a, b, s, e, p = row[:6]
                lo = bisect_left(days, a)
                hi = bisect_right(days, b)
                if lo < hi and accept(i, s, e, p):
                    for j in range(lo, hi):
                        pairs.add((days[j], i))
    return pairs, n, len(qs)
