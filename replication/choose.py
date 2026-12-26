"""Minimal request-only integration example. No database or network access."""

from datetime import date
from pathlib import Path
import json
from selector import predict

POLICY = json.loads(Path(__file__).with_name("locked.json").read_text(encoding="utf8"))["Request"]


def choose(days, rooms, range_index=False, extra_bytes=0):
    """Return a measured template name. Validate calendar inputs upstream."""
    dates = sorted(set(days))
    resources = set(rooms)
    if not dates or not resources:
        return None
    k = len(dates)
    span = (dates[-1] - dates[0]).days + 1
    x = (k, span, k / span, len(resources), int(range_index), extra_bytes)
    return predict(POLICY, x)


if __name__ == "__main__":
    print("Continuous", choose([date(2026, 1, i) for i in range(1, 13)], [1], True))
    print("Monthly", choose([date(2026, i, 1) for i in range(1, 13)], [1], True))
