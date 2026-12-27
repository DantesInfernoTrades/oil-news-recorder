"""Save a read-only snapshot of Kalshi's WTI markets (benchmark only, no trading).

Series: KXWTI = daily "Oil Price (WTI) tomorrow?", KXWTIW = weekly "Oil Price (WTI) on Friday?".
Each run saves every open market (all price strikes) plus markets settled in the last
3 days (so we also capture the outcomes). Uses Kalshi's public market data: no account,
no key.

Output: data/kalshi/YYYY-MM.jsonl, one line per market per snapshot:
  {"snapshot_utc": ..., "series": ..., "status_query": ..., "market": {...full Kalshi record...}}
The full record is kept so nothing is lost if Kalshi renames fields.
"""
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = "https://api.elections.kalshi.com/trade-api/v2"
SERIES = ["KXWTI", "KXWTIW"]
OUT_DIR = Path("data/kalshi")


def get_markets(params):
    """All pages of GET /markets for these filters."""
    out, cursor = [], None
    for _ in range(20):  # safety cap on pages
        p = dict(params, limit=1000)
        if cursor:
            p["cursor"] = cursor
        url = BASE + "/markets?" + urllib.parse.urlencode(p)
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
        out += data.get("markets", [])
        cursor = data.get("cursor")
        if not cursor:
            break
        time.sleep(0.5)
    return out


def main():
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%d %H:%M")
    since = int((now - timedelta(days=3)).timestamp())
    rows, problems = [], []
    for s in SERIES:
        for status, extra in [("open", {}), ("settled", {"min_close_ts": since})]:
            try:
                ms = get_markets({"series_ticker": s, "status": status, **extra})
            except Exception as e:
                problems.append(f"{s}/{status} ({type(e).__name__})")
                continue
            for m in ms:
                rows.append({"snapshot_utc": stamp, "series": s, "status_query": status, "market": m})
            print(f"{s} {status}: {len(ms)} markets")
            time.sleep(0.5)

    if rows:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        with (OUT_DIR / f"{now:%Y-%m}.jsonl").open("a") as fh:
            for r in rows:
                fh.write(json.dumps(r, separators=(",", ":")) + "\n")
    print(f"{stamp}: saved {len(rows)} market records")
    if problems:
        print("Failed:", ", ".join(problems))
    if len(problems) == 2 * len(SERIES):
        sys.exit(1)  # nothing worked at all: make the run go red


if __name__ == "__main__":
    main()
