"""Fetch a minimal set of public columns from two official Socrata data APIs.
The article package distributes no individual municipal rows. Use a new directory.
"""

from datetime import date, datetime
from pathlib import Path
import hashlib, json, sys, csv, io, collections, urllib.request, urllib.parse

SOURCES = {
    "park": (
        "data.cityofchicago.org",
        "pk66-w54g",
        "park_number,reservation_start_date,reservation_end_date",
        "permit_status='Approved' AND reservation_start_date >= '2016-01-01T00:00:00.000' AND reservation_start_date < '2026-01-01T00:00:00.000'",
    ),
    "pool": (
        "data.winnipeg.ca",
        "j4s8-s9ap",
        "center,item_name,start_date,end_date,start_time,end_time,activity_status",
        None,
    ),
}


def read_public(k, fields=None):
    domain, code, sel, where = SOURCES[k]
    u = f"https://{domain}/resource/{code}.csv?"
    q = {"$select": fields or sel}
    if where:
        q["$where"] = where
    if not fields:
        q["$order"] = sel

    def get(limit, offset=0):
        url = u + urllib.parse.urlencode({**q, "$limit": limit, "$offset": offset})
        with urllib.request.urlopen(url, timeout=75) as resp:
            assert "csv" in resp.headers["Content-Type"]
            return list(csv.DictReader(io.StringIO(resp.read().decode("utf-8-sig"))))

    if fields:
        return get(1)
    n = int(read_public(k, "count(*) as n")[0]["n"])
    rows = []
    for off in range(0, n, 25000):
        rows.extend(get(25000, off))
    assert len(rows) == n and set(rows[0]) == set(sel.split(","))
    return rows


def hm(t):
    d = datetime.strptime(t.strip(), "%I:%M %p")
    return d.hour * 60 + d.minute


def fetch(out):
    out.mkdir(exist_ok=False, parents=True)
    for k in ["pool", "park"]:
        raw = read_public(k)
        cnt = collections.Counter()
        kept = []
        statuses = collections.Counter()
        for rec in raw:
            try:
                if k == "park":
                    field = rec["park_number"].strip()
                    a = date.fromisoformat(rec["reservation_start_date"][:10])
                    b = date.fromisoformat(rec["reservation_end_date"][:10])
                    s, e = 0, 1440
                else:
                    status = rec["activity_status"].strip()
                    statuses[status] += 1
                    field = (rec["center"].strip(), rec["item_name"].strip())
                    a = date.fromisoformat(rec["start_date"][:10])
                    b = date.fromisoformat(rec["end_date"][:10])
                    s, e = hm(rec["start_time"]), hm(rec["end_time"])
                    if "cancel" in status.lower():
                        cnt["cancel"] += 1
                        continue
                    if a != b:
                        cnt["multi_day"] += 1
                        continue
                    if not all(field):
                        cnt["missing_site"] += 1
                        continue
                if not field:
                    cnt["missing_site"] += 1
                    continue
                if a > b or s >= e:
                    cnt["invalid_interval"] += 1
                    continue
                kept.append((field, a, b, s, e))
            except (KeyError, ValueError):
                cnt["unparsed"] += 1
        labels = {v: i + 1 for i, v in enumerate(sorted({v[0] for v in kept}))}
        entries = sorted((labels[f], a.isoformat(), b.isoformat(), s, e) for f, a, b, s, e in kept)
        name = out / (k + ".csv")
        with name.open("w", newline="", encoding="ascii") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["place", "begin", "end", "left", "right"])
            w.writerows(entries)
        meta = dict(
            source=SOURCES[k],
            retrieved=len(raw),
            excluded=dict(cnt),
            retained=len(entries),
            places=len(labels),
            begin=min(x[1] for x in entries),
            end=max(x[2] for x in entries),
            duplicate_tuples=len(entries) - len(set(entries)),
            sha256=hashlib.sha256(name.read_bytes()).hexdigest(),
            statuses=dict(statuses),
        )
        assert len(entries) + sum(cnt.values()) == len(raw)
        (out / (k + ".json")).write_text(json.dumps(meta, indent=2), encoding="utf8")
        print(k, meta, flush=True)


if __name__ == "__main__":
    fetch(Path(sys.argv[1]))
