"""Download weekly Guardian article COUNTS by topic, back to 2000.

Only counts are saved (no headlines or article text), in data/guardian/weekly_counts.csv.
The free key allows about 500 calls a day, so each run makes at most MAX_CALLS calls
and the next run carries on where this one stopped.

Week rule (same as our GDELT news gauges, no peeking): for the prediction made on
Friday F, count articles published from the Friday before (F-7) to Thursday (F-1),
UTC dates. Nothing published on Friday F itself is used.
"""
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

KEY = os.environ.get("GUARDIAN_API_KEY", "").strip()
MAX_CALLS = int(os.environ.get("MAX_CALLS") or 480)
OUT = Path("data/guardian/weekly_counts.csv")
FIELDS = ["friday", "topic", "count", "from_date", "to_date", "fetched_utc"]
START_FRIDAY = date(2000, 1, 7)

# Order matters: topics are filled one at a time, so the first two finish first.
TOPICS = {
    "total": None,
    "mideast_conflict": '(Iran OR Iraq OR Israel OR Syria OR Yemen OR Houthis OR Gaza OR Lebanon '
                        'OR "Saudi Arabia" OR "Persian Gulf") AND (attack OR airstrike OR missile '
                        'OR war OR military OR troops OR bombing)',
    "oil": '"crude oil" OR "oil price" OR "oil prices" OR OPEC OR Brent',
    "shipping": 'tanker OR tankers OR "Strait of Hormuz" OR "Red Sea" OR "Suez Canal" OR "shipping lanes"',
    "sanctions": '(sanction OR sanctions OR embargo) AND (Iran OR Russia OR Venezuela OR oil)',
    "peace_talks": 'ceasefire OR "peace talks" OR truce OR "nuclear deal"',
}


def fridays():
    """Every Friday from 2000 whose Thursday is already over (UTC)."""
    f = START_FRIDAY
    while f <= date.today():
        yield f
        f += timedelta(days=7)


def count(query, d_from, d_to):
    params = {"from-date": d_from.isoformat(), "to-date": d_to.isoformat(),
              "page-size": 1, "api-key": KEY}
    if query:
        params["q"] = query
    url = "https://content.guardianapis.com/search?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=30) as r:
        data = json.load(r)["response"]
    if data.get("status") != "ok":
        raise RuntimeError(f"API said: {data}")
    return int(data["total"])


def main():
    if not KEY:
        sys.exit("No GUARDIAN_API_KEY secret found.")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if OUT.exists():
        with OUT.open() as fh:
            done = {(r["friday"], r["topic"]) for r in csv.DictReader(fh)}
    todo = [(t, f) for t in TOPICS for f in fridays() if (f.isoformat(), t) not in done]
    print(f"{len(done)} weekly counts already saved; {len(todo)} still to fetch.")
    if not todo:
        print("History complete.")
        return

    new_file = not OUT.exists()
    calls = 0
    with OUT.open("a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        if new_file:
            w.writeheader()
        for topic, f in todo:
            if calls >= MAX_CALLS:
                break
            d_from, d_to = f - timedelta(days=7), f - timedelta(days=1)
            try:
                n = count(TOPICS[topic], d_from, d_to)
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    print("Daily limit reached; stopping until the next run.")
                    break
                raise
            calls += 1
            w.writerow({"friday": f.isoformat(), "topic": topic, "count": n,
                        "from_date": d_from.isoformat(), "to_date": d_to.isoformat(),
                        "fetched_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")})
            if calls <= 3:
                print(f"  example: {topic} week to {f}: {n} articles")
            time.sleep(1.1)   # free key: about 1 call per second
    print(f"Fetched {calls} weekly counts this run; {len(todo) - calls} left.")


if __name__ == "__main__":
    main()
