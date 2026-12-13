#!/usr/bin/env python3
"""State gazette scraper backed by the Internet Archive gazette collections.

The Archive's daily archival (Public Resource, collection `gazetteofindia`)
mirrors state gazette PDFs with OCR text. This scraper enumerates items by
identifier prefix via the advancedsearch API (metadata only — no file
downloads), upserts them into SQLite, and link-checks the item pages.

Usage:
    python scraper.py init
    python scraper.py scrape [--since-days 14] [--limit N]
    python scraper.py check [--limit N] [--concurrency 10]
    python scraper.py stats | export-csv | import-csv
"""

import argparse
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from gazette_db import get_db, init_db, upsert_entries, get_stats, export_csvs, import_csvs, now_iso  # noqa: E402
try:
    from state_config import STATE
except ImportError:
    STATE = {"prefixes": []}

IA_SEARCH = "https://archive.org/advancedsearch.php"
DATE_IN_ID = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
PART_IN_TITLE = re.compile(r"Part\s+([^,]+)", re.I)
DEPT_IN_DESC = re.compile(r"Department:\s*(.+?)(?:\s+Part Number:|\s+Title:|\s+Gazette Source:|$)", re.I)
TITLE_IN_DESC = re.compile(r"\bTitle:\s*([^<]+)", re.I)


def ia_session():
    s = requests.Session()
    s.headers.update({"User-Agent": "GazetteArchiver (state gazette preservation; metadata enumeration)"})
    return s


def _fetch_window(session, q, rows=1000):
    """Yield docs for one query, paginating. Caller guarantees numFound <= ~10000
    (archive.org rejects deeper offsets with HTTP 507)."""
    # NOTE: archive.org's current search backend ignores `start=` (returns
    # page 1 repeatedly) but honours `page=` (1-based). Use page.
    page, total = 1, None
    while True:
        r = session.get(IA_SEARCH, params={
            "q": q, "fl[]": ["identifier", "title", "date", "description"], "rows": rows,
            "page": page, "sort[]": "date asc", "output": "json"}, timeout=60)
        r.raise_for_status()
        resp = r.json()["response"]
        if total is None:
            total = resp["numFound"]
        docs = resp["docs"]
        if not docs:
            return total
        yield docs
        if page * rows >= total:
            return total
        page += 1
        time.sleep(0.3)


def _count(session, q):
    r = session.get(IA_SEARCH, params={"q": q, "fl[]": ["identifier"], "rows": 0, "output": "json"}, timeout=60)
    r.raise_for_status()
    return r.json()["response"]["numFound"]


def fetch_series(session, prefix, since_date=None, rows=1000):
    """Yield docs for one IA identifier prefix, windowed by year (month-split
    when a year exceeds IA's ~10k pagination cap), then paginated."""
    base_q = f"identifier:{prefix}*"
    if since_date:
        base_q += f" AND date:[{since_date} TO *]"
    total = _count(session, base_q)
    print(f"  {prefix}: {total} items")
    if total == 0:
        return
    # discover year range cheaply
    lo = session.get(IA_SEARCH, params={"q": base_q, "fl[]": ["date"], "rows": 1,
                                        "sort[]": "date asc", "output": "json"}, timeout=60).json()
    hi = session.get(IA_SEARCH, params={"q": base_q, "fl[]": ["date"], "rows": 1,
                                        "sort[]": "date desc", "output": "json"}, timeout=60).json()
    def _yr(resp):
        try:
            return int(resp["response"]["docs"][0]["date"][:4])
        except Exception:
            return None
    y0, y1 = _yr(lo), _yr(hi)
    if y0 is None or y1 is None:
        yield from _fetch_window(session, base_q, rows)
        return
    for year in range(y0, y1 + 1):
        yq = f"{base_q} AND date:[{year}-01-01 TO {year}-12-31]"
        ytotal = _count(session, yq)
        if ytotal == 0:
            continue
        print(f"    {year}: {ytotal} items")
        if ytotal <= 9000:
            yield from _fetch_window(session, yq, rows)
        else:
            for month in range(1, 13):
                mq = f"{base_q} AND date:[{year}-{month:02d}-01 TO {year}-{month:02d}-28]"
                if _count(session, mq):
                    yield from _fetch_window(session, mq, rows)


def doc_to_row(doc, prefix):
    ident = doc["identifier"]
    date = (doc.get("date") or "")[:10] or None
    if not date:
        m = DATE_IN_ID.search(ident)
        date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None
    title = doc.get("title") or ident
    _dm = TITLE_IN_DESC.search(doc.get("description") or "")
    if _dm and _dm.group(1).strip() not in title:
        title = f"{title} — {_dm.group(1).strip()}"
    pm = PART_IN_TITLE.search(title)
    return {
        "identifier": ident, "date": date,
        "year": int(date[:4]) if date else None,
        "title": title,
        "part": pm.group(1).strip() if pm else "",
        "department": (DEPT_IN_DESC.search(doc.get("description") or "").group(1).strip().rstrip(":")
                       if DEPT_IN_DESC.search(doc.get("description") or "") else ""),
        "series": prefix.rstrip(".").split(".")[-1] if prefix else "",
        "ia_url": f"https://archive.org/details/{ident}",
    }


def scrape(since_date=None, limit=None):
    init_db()
    conn = get_db()
    session = ia_session()
    total = 0
    for prefix in STATE["prefixes"]:
        for docs in fetch_series(session, prefix, since_date=since_date):
            rows = [doc_to_row(d, prefix) for d in docs]
            if limit:
                rows = rows[:max(0, limit - total)]
            upsert_entries(conn, rows)
            conn.commit()
            total += len(rows)
            print(f"    upserted {total} entries so far")
            if limit and total >= limit:
                break
        if limit and total >= limit:
            break
    conn.close()
    print(f"Scrape done: {total} entries upserted")
    return total


def check_urls(limit=None, only_unchecked=True, concurrency=10):
    conn = get_db()
    where = "ia_url IS NOT NULL"
    if only_unchecked:
        where += " AND http_status IS NULL"
    rows = conn.execute(f"SELECT id, ia_url FROM entries WHERE {where} ORDER BY id"
                        + (f" LIMIT {int(limit)}" if limit else "")).fetchall()
    print(f"Checking {len(rows)} URLs (concurrency={concurrency})...")
    session = ia_session()
    now = now_iso()

    def head(row):
        try:
            r = session.head(row["ia_url"], timeout=20, allow_redirects=True)
            return row["id"], r.status_code
        except Exception:
            return row["id"], None

    ok = dead = err = 0
    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        for fut in as_completed({ex.submit(head, r) for r in rows}):
            rid, code = fut.result()
            status = code if code is not None else -1
            conn.execute("UPDATE entries SET http_status=?, last_checked=? WHERE id=?",
                         (status, now, rid))
            ok += status == 200
            dead += status == 404
            err += status not in (200, 404)
            if (ok + dead + err) % 200 == 0:
                conn.commit()
    conn.commit()
    conn.close()
    print(f"Checked: live={ok} dead404={dead} other/error={err}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("init")
    p = sub.add_parser("scrape")
    p.add_argument("--since-days", type=int, default=None, help="Only items from last N days (IA date filter)")
    p.add_argument("--limit", type=int, default=None)
    p = sub.add_parser("check")
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--concurrency", type=int, default=10)
    p.add_argument("--all", action="store_true", help="Recheck all, not just unchecked")
    sub.add_parser("stats")
    sub.add_parser("export-csv")
    sub.add_parser("import-csv")
    args = ap.parse_args()
    if not args.cmd:
        ap.print_help()
        return
    if args.cmd == "init":
        init_db(); print("Database initialized")
    elif args.cmd == "scrape":
        since = None
        if args.since_days:
            from datetime import datetime, timedelta, timezone
            since = (datetime.now(timezone.utc) - timedelta(days=args.since_days)).strftime("%Y-%m-%d")
        scrape(since_date=since, limit=args.limit)
    elif args.cmd == "check":
        init_db(); check_urls(limit=args.limit, only_unchecked=not args.all, concurrency=args.concurrency)
    elif args.cmd == "stats":
        init_db()
        for k, v in get_stats().items():
            print(f"  {k}: {v}")
    elif args.cmd == "export-csv":
        export_csvs()
    elif args.cmd == "import-csv":
        init_db(); import_csvs()


if __name__ == "__main__":
    main()
