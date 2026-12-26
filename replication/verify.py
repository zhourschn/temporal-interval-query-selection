from pathlib import Path
from itertools import combinations
import json, sys, hashlib, csv
from workload import Request, BASE, DAY
from selector import features, FEATURES, predict, ACTIONS


def verify_geometry():
    count = 0
    for k in range(1, 7):
        for ds in combinations(range(10), k):
            q = Request(
                tuple(BASE + DAY * d for d in ds), (1,), ("09:00", "10:00", "morning"), "unused"
            )
            for length in range(1, 10):
                cat = {
                    "active": 730,
                    "hits": {"1": 730},
                    "horizon": 730,
                    "mean": length,
                    "trunc": [min(g, length) for g in range(10)],
                }
                x = dict(zip(FEATURES, features(q, 1024, 0, cat)))
                allowed = set().union(*(set(range(d - length + 1, d + 1)) for d in ds))
                assert len(allowed) == x["union"] and x["envelope"] == (ds[-1] - ds[0] + length)
                assert x["excess"] == sum(max(b - a - length, 0) for a, b in zip(ds, ds[1:]))
                assert x["excess_bytes"] == x["excess"] * 1024
                count += 1
    return count


def verify(root, report):
    assert __debug__
    held = []
    result = {"geometry_tests": verify_geometry()}
    model = json.loads((root / "locked.json").read_text())
    dig = hashlib.sha256((root / "locked.json").read_bytes()).hexdigest()
    print("identity checks", result)
    for split in ("train", "matched", "scale", "shift", "transfer"):
        path = root / split
        with (path / "blocks.csv").open() as f:
            blocks = list(csv.DictReader(f))
        with (path / "raw.csv").open() as f:
            data = list(csv.DictReader(f))
        info = json.loads((path / "summary.json").read_text())
        catalog = json.loads((path / "catalog.json").read_text())
        groups = {}
        assert len(blocks) == info["blocks"] == (512 if split == "train" else 384)
        assert len(data) == info["timed"] == (10752 if split == "train" else 9216)
        for r in data:
            groups.setdefault(int(r["id"]), []).append(r)
        for j, r in enumerate(blocks, 1):
            g = groups[j]
            assert len(g) == (21 if split == "train" else 24) and int(r["id"]) == j
            assert {y["digest"] for y in g} == {r["digest"]} and {y["pairs"] for y in g} == {
                r["pairs"]
            }
            assert len({(y["round"], y["position"]) for y in g}) == len(g)
            q = Request(
                tuple(BASE + DAY * int(k) for k in r["dates"].split()),
                tuple(map(int, r["roomset"].split())),
                (None, None, r["window"]),
                "",
            )
            x = features(q, int(r["extra"]), int(r["gist"]), catalog[r["seed"]])
            assert x == tuple(float(r[k]) for k in FEATURES)
            for a in ACTIONS + (("Adaptive",) if split != "train" else ()):
                sub = [v for v in g if v["method"] == a]
                assert len(sub) == 3 and {e["round"] for e in sub} == {"0", "1", "2"}
                assert sorted(int(e["ns"]) for e in sub)[1] == int(r[a])
                if a == "Adaptive":
                    assert predict(model["Full"], x) == r["chosen"] and {
                        e["action"] for e in sub
                    } == {r["chosen"]}
        seeds = set(info["seeds"])
        assert len(seeds) == (16 if split == "train" else 12)
        if split != "train":
            assert info["model_sha256"] == dig
        if split != "transfer":
            assert all(not seeds & s for s in held)
            held.append(seeds)
        else:
            assert seeds == held[1]
        if split == "matched":
            paired = [
                tuple(
                    r[x]
                    for x in (
                        "seed",
                        "dates",
                        "roomset",
                        "window",
                        "extra",
                        "gist",
                        "digest",
                        "chosen",
                    )
                )
                for r in blocks
            ]
        if split == "transfer":
            assert paired == [
                tuple(
                    r[x]
                    for x in (
                        "seed",
                        "dates",
                        "roomset",
                        "window",
                        "extra",
                        "gist",
                        "digest",
                        "chosen",
                    )
                )
                for r in blocks
            ]
        print(split, len(blocks), len(data))
        result[split] = {"blocks": len(blocks), "timings": len(data)}
    result["lock"] = dig
    result["transfer_matched_pairs"] = len(paired)
    report.write_text(json.dumps(result, indent=2), encoding="utf8")


if __name__ == "__main__":
    verify(Path(sys.argv[1]), Path(sys.argv[2]))
