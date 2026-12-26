"""Oil news recorder: saves new headlines from free news feeds, with the time we saw them.

GitHub runs this every 15 minutes (see .github/workflows/record.yml).
Output:
  data/headlines/YYYY-MM.csv  one row per new headline
  data/runs.csv               one row per run: how many new headlines, which feeds failed
Uses only Python's built-in tools, so nothing needs installing.
"""
import csv
import email.utils
import hashlib
import html
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

GN = "https://news.google.com/rss/search?hl=en-US&gl=US&ceid=US:en&q="
FEEDS = {
    "bbc_world": "https://feeds.bbci.co.uk/news/world/rss.xml",
    "bbc_business": "https://feeds.bbci.co.uk/news/business/rss.xml",
    "bbc_middle_east": "https://feeds.bbci.co.uk/news/world/middle_east/rss.xml",
    "aljazeera": "https://www.aljazeera.com/xml/rss/all.xml",
    "guardian_oil": "https://www.theguardian.com/business/oil/rss",
    "cnbc_energy": "https://www.cnbc.com/id/19836768/device/rss/rss.html",
    "oilprice": "https://oilprice.com/rss/main",
    "gcaptain_shipping": "https://gcaptain.com/feed/",
    "eia_today": "https://www.eia.gov/rss/todayinenergy.xml",
    "eia_press": "https://www.eia.gov/rss/press_rss.xml",
      "eia_week_in_petroleum": "https://www.eia.gov/petroleum/weekly/includes/week_in_petroleum_rss.xml",
    "gnews_oil": GN + "oil%20OR%20crude%20OR%20OPEC",
    "gnews_conflict": GN + "Iran%20OR%20Israel%20OR%20Hormuz%20OR%20Houthi%20OR%20tanker",
    "gnews_talks_sanctions": GN + "ceasefire%20OR%20%22peace%20talks%22%20OR%20sanctions",
    "gnews_russia_energy": GN + "Russia%20refinery%20OR%20Russia%20pipeline%20OR%20Russian%20oil",
}

DATA = Path(__file__).resolve().parent / "data"
SEEN = DATA / "seen.txt"
FIELDS = ["seen_utc", "source", "published_utc", "title", "link", "summary"]


def clean(text, limit=300):
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return re.sub(r"\s+", " ", text).strip()[:limit]


def to_utc(raw):
    """Turn a feed's date text into 'YYYY-MM-DD HH:MM' UTC, or '' if unreadable."""
    raw = (raw or "").strip()
    if not raw:
        return ""
    try:
        d = email.utils.parsedate_to_datetime(raw)          # RSS style
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(raw.replace("Z", "+00:00"))  # Atom style
        except ValueError:
            return ""
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M")


def parse(xml_bytes):
    """Return (title, link, published, summary) for every item in an RSS or Atom feed."""
    root = ET.fromstring(xml_bytes)
    out = []
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        f = {c.tag.split("}")[-1]: c for c in el}
        link = f.get("link")
        href = (link.get("href") or link.text) if link is not None else ""
        date = next((f[k].text for k in ("pubDate", "published", "updated", "date") if k in f), "")
        summ = next((f[k].text for k in ("description", "summary", "content") if k in f), "")
        title = f["title"].text if "title" in f else ""
        out.append((clean(title, 400), (href or "").strip(), to_utc(date), clean(summ)))
    return out


def fetch(url):
    ua = {} if "eia.gov" in url else {"User-Agent": "Mozilla/5.0 (oil-news-recorder)"}  # EIA blocks browser-style names
    req = urllib.request.Request(url, headers=ua)    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def main():
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%d %H:%M")
    (DATA / "headlines").mkdir(parents=True, exist_ok=True)
    seen = set(SEEN.read_text().split()) if SEEN.exists() else set()

    new_rows, failed = [], []
    for source, url in FEEDS.items():
        try:
            items = parse(fetch(url))
        except Exception as e:
            failed.append(f"{source}({type(e).__name__})")
            continue
        for title, link, published, summary in items:
            if not title:
                continue
            key = hashlib.sha1((link or title).encode()).hexdigest()[:16]
            if key in seen:
                continue
            seen.add(key)
            new_rows.append({"seen_utc": stamp, "source": source, "published_utc": published,
                             "title": title, "link": link, "summary": summary})

    out = DATA / "headlines" / f"{now:%Y-%m}.csv"
    first = not out.exists()
    with out.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if first:
            w.writeheader()
        w.writerows(new_rows)
    SEEN.write_text("\n".join(sorted(seen)) + "\n")

    runs = DATA / "runs.csv"
    with runs.open("a", newline="") as f:
        w = csv.writer(f)
        if runs.stat().st_size == 0:
            w.writerow(["run_utc", "new_headlines", "feeds_ok", "failed_feeds"])
        w.writerow([stamp, len(new_rows), len(FEEDS) - len(failed), " ".join(failed)])

    print(f"{stamp}: {len(new_rows)} new headlines; {len(FEEDS) - len(failed)}/{len(FEEDS)} feeds OK")
    if failed:
        print("Failed:", ", ".join(failed))
    if len(failed) == len(FEEDS):
        sys.exit(1)  # every feed failed: make the run show as an error on GitHub


if __name__ == "__main__":
    main()
