"""Generic SQLite store for one state's gazette entries (IA-sourced)."""

import csv
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"
try:
    from state_config import STATE as _STATE
    DB_PATH = DATA_DIR / f"{_STATE['slug']}.db"
except Exception:
    DB_PATH = DATA_DIR / "gazette.db"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def get_db(db_path=None):
    path = str(db_path or DB_PATH)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db(db_path=None):
    conn = get_db(db_path)
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            identifier TEXT UNIQUE NOT NULL,
            date TEXT,
            year INTEGER,
            title TEXT,
            part TEXT,
            department TEXT,
            series TEXT,
            ia_url TEXT,
            http_status INTEGER,
            last_checked TEXT,
            wayback_url TEXT,
            first_seen TEXT,
            last_seen TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_entries_year ON entries(year);
        CREATE INDEX IF NOT EXISTS idx_entries_date ON entries(date);
        CREATE INDEX IF NOT EXISTS idx_entries_series ON entries(series);
        CREATE INDEX IF NOT EXISTS idx_entries_status ON entries(http_status);
    """)
    conn.commit()
    conn.close()


def upsert_entries(conn, rows):
    """rows: iterable of dicts with identifier,date,title,part,department,series,ia_url."""
    now = now_iso()
    cur = conn.cursor()
    n = 0
    for r in rows:
        cur.execute("""
            INSERT INTO entries (identifier,date,year,title,part,department,series,ia_url,first_seen,last_seen)
            VALUES (:identifier,:date,:year,:title,:part,:department,:series,:ia_url,:now,:now)
            ON CONFLICT(identifier) DO UPDATE SET
                date=excluded.date, year=excluded.year, title=excluded.title,
                part=excluded.part, department=excluded.department,
                series=excluded.series, ia_url=excluded.ia_url, last_seen=excluded.last_seen
        """, {**r, "now": now})
        n += cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
    return n


def get_stats(db_path=None):
    conn = get_db(db_path)
    cur = conn.cursor()
    q = lambda sql: cur.execute(sql).fetchone()[0]
    stats = {
        "total": q("SELECT COUNT(*) FROM entries"),
        "live": q("SELECT COUNT(*) FROM entries WHERE http_status=200") or 0,
        "dead": q("SELECT COUNT(*) FROM entries WHERE http_status=404") or 0,
        "unchecked": q("SELECT COUNT(*) FROM entries WHERE http_status IS NULL") or 0,
        "distinct_series": [r[0] for r in cur.execute(
            "SELECT DISTINCT series FROM entries ORDER BY series")],
        "by_year": {int(r[0]): {"total": r[1], "live": r[2] or 0, "unchecked": r[3] or 0}
                    for r in cur.execute("""
                        SELECT year, COUNT(*), SUM(http_status=200), SUM(http_status IS NULL)
                        FROM entries WHERE year IS NOT NULL GROUP BY year ORDER BY year""")},
        "by_series": {r[0]: r[1] for r in cur.execute(
            "SELECT series, COUNT(*) FROM entries GROUP BY series ORDER BY 2 DESC")},
        "last_checked": q("SELECT MAX(last_checked) FROM entries"),
        "date_min": q("SELECT MIN(date) FROM entries"),
        "date_max": q("SELECT MAX(date) FROM entries"),
    }
    conn.close()
    return stats


def export_csvs(db_path=None):
    conn = get_db(db_path)
    rows = conn.execute("""
        SELECT identifier, date, year, title, part, department, series, ia_url AS url,
               http_status, COALESCE(wayback_url,'') AS archived_url, last_checked
        FROM entries ORDER BY date DESC, identifier""").fetchall()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / "entries.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys() if rows else
                           ["identifier", "date", "year", "title", "part", "department",
                            "series", "url", "http_status", "archived_url", "last_checked"])
        w.writeheader()
        w.writerows([dict(r) for r in rows])
    print(f"Exported {len(rows)} entries -> {path}")
    conn.close()


def import_csvs(db_path=None):
    """Import entries.csv (the export format) into the DB. Used by CI when no DB is committed."""
    path = DATA_DIR / "entries.csv"
    if not path.exists():
        print(f"No {path} to import")
        return 0
    conn = get_db(db_path)
    rows = []
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append({
                "identifier": r["identifier"], "date": r.get("date") or None,
                "year": int(r["year"]) if r.get("year") else None,
                "title": r.get("title") or "", "part": r.get("part") or "",
                "department": r.get("department") or "", "series": r.get("series") or "",
                "ia_url": r.get("url") or f"https://archive.org/details/{r['identifier']}",
            })
    upsert_entries(conn, rows)
    # restore check state
    conn.commit()
    conn.close()
    print(f"Imported {len(rows)} entries from {path}")
    return len(rows)
