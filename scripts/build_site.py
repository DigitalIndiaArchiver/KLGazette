#!/usr/bin/env python3
"""Build the GitHub Pages site for one state's gazette archive.

Reads the SQLite entries DB (gazette_db), git history, and an optional
Actions-runs JSON snapshot; writes a static bilingual-ready landing page
(EN + local-language name), a maintainer dashboard, search index, and
AEO files (llms.txt, robots.txt, sitemap.xml, humans.txt, security.txt).

Usage: python scripts/build_site.py [--out _site] [--repo owner/name]
       [--runs-json runs.json] [--artifacts all|none] [--no-probe]
"""

import argparse
import hashlib
import html
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import embeddings as _emb  # noqa: E402
import gazette_db  # noqa: E402
from gazette_db import DATA_DIR  # noqa: E402
from state_config import STATE  # noqa: E402

REPO = STATE.get("repo", "")
SITE_URL = f"https://{REPO.split('/')[0]}.github.io/{REPO.split('/')[1]}/" if "/" in REPO else ""


def esc(s):
    return html.escape(str(s if s is not None else ""), quote=True)


def fmt(n):
    return f"{n:,}"


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024


def db_stats(db_path):
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    by_year = [dict(r) for r in conn.execute("""
        SELECT year, COUNT(*) AS total,
          COALESCE(SUM(http_status=200),0) AS live,
          COALESCE(SUM(http_status IS NULL),0) AS unchecked,
          COALESCE(SUM(http_status=404),0) AS dead404
        FROM entries WHERE year IS NOT NULL GROUP BY year ORDER BY year""")]
    by_series = [dict(r) for r in conn.execute("""
        SELECT series, COUNT(*) AS n FROM entries GROUP BY series ORDER BY n DESC""")]
    tot = conn.execute("""
        SELECT COUNT(*), COALESCE(SUM(http_status=200),0), COALESCE(SUM(http_status=404),0),
               COALESCE(SUM(http_status IS NULL),0), MAX(last_checked), MIN(date), MAX(date)
        FROM entries""").fetchone()
    stats = {"total": tot[0], "live": tot[1], "dead404": tot[2], "unchecked": tot[3],
             "last_checked": tot[4], "date_min": tot[5], "date_max": tot[6],
             "by_year": by_year, "by_series": by_series,
             "years": [r["year"] for r in by_year]}
    conn.close()
    return stats


def landing_data(db_path):
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    samples = [dict(r) for r in conn.execute("""
        SELECT identifier, date, title, part, department, series, ia_url FROM entries
        WHERE title IS NOT NULL AND title != '' ORDER BY date DESC, identifier DESC LIMIT 5""")]
    _html_base = STATE.get("html_base_url", "")
    _html_prefixes = STATE.get("html_prefixes", [])
    def _html_url(ident):
        if _html_base and any(ident.startswith(pfx) for pfx in _html_prefixes):
            return _html_base + ident + "/"
        return ""
    search = [{
        "i": (r["identifier"].split(".")[-1] if r["identifier"] else ""),
        "d": r["date"] or "", "t": r["title"] or "",
        "u": r["ia_url"] or "", "w": "", "h": _html_url(r["identifier"]),
        "k": " · ".join(x for x in [r["series"], r["part"], r["department"]] if x),
    } for r in conn.execute(
        "SELECT identifier, date, title, part, department, series, ia_url FROM entries ORDER BY date, identifier")]
    conn.close()
    return {"samples": samples, "search_index": search}


def git_activity(months=12):
    def run(*args):
        try:
            out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True,
                                 text=True, timeout=30, check=False)
            return out.stdout if out.returncode == 0 else ""
        except Exception:
            return ""
    now = datetime.now(timezone.utc)
    cutoff = now.replace(day=1) - timedelta(days=32 * (months - 1))
    buckets = []
    y, m = cutoff.year, cutoff.month
    for _ in range(months):
        buckets.append(f"{y:04d}-{m:02d}")
        m += 1
        if m > 12:
            m, y = 1, y + 1
    counts, authors, recent = Counter(), Counter(), []
    for line in run("log", "--pretty=format:%aI|%an|%s|%h").splitlines():
        parts = line.split("|", 3)
        if len(parts) < 4:
            continue
        date_s, author, subject, short = parts
        authors[author] += 1
        if date_s[:7] in buckets:
            counts[date_s[:7]] += 1
        if len(recent) < 12:
            recent.append({"date": date_s[:10], "author": author,
                           "subject": subject, "sha": short})
    return {"commits_by_month": [{"month": b, "commits": counts.get(b, 0)} for b in buckets],
            "recent_commits": recent, "contributors": dict(authors.most_common())}


def normalise_runs(raw):
    if isinstance(raw, dict):
        raw = raw.get("workflow_runs", [])
    out = []
    for r in raw or []:
        minutes = None
        try:
            c = datetime.fromisoformat(r["created_at"].replace("Z", "+00:00"))
            u = datetime.fromisoformat(r["updated_at"].replace("Z", "+00:00"))
            minutes = round((u - c).total_seconds() / 60, 1)
        except Exception:
            pass
        out.append({"name": r.get("name"), "status": r.get("status"),
                    "conclusion": r.get("conclusion"), "event": r.get("event"),
                    "branch": r.get("head_branch"), "created_at": r.get("created_at"),
                    "duration_min": minutes, "html_url": r.get("html_url"),
                    "run_number": r.get("run_number")})
    return out


def pill(status, conclusion):
    if status != "completed":
        return f'<span class="pill run">{esc(status or "queued")}</span>'
    if conclusion == "success":
        return '<span class="pill ok">success</span>'
    if conclusion in (None, "", "skipped", "neutral"):
        return f'<span class="pill idle">{esc(conclusion or status)}</span>'
    return f'<span class="pill fail">{esc(conclusion)}</span>'


def config_tokens():
    return {
        "__STATE_NAME__": STATE["name"],
        "__STATE_NAME_ONLY__": STATE["name"].replace(" Gazette", ""),
        "__LOCAL_NAME__": STATE.get("local_name", STATE["name"]),
        "__PORTAL_URL__": STATE.get("portal_url", ""),
        "__SITE_URL__": SITE_URL,
        "__REPO_URL__": f"https://github.com/{REPO}",
    }


def render_landing(stats, landing, artifacts, branch, now):
    years = stats["years"]
    ymap = {r["year"]: r for r in stats["by_year"]}
    mx = max([r["total"] for r in stats["by_year"]] + [1])
    hero = (f'<div class="herostats">'
            f'<div><strong>{fmt(stats["total"])}</strong> archive entries</div>'
            f'<div><strong>{years[0]}–{years[-1]}</strong> · {len(years)} years</div>'
            f'<div><strong>{fmt(stats["live"])}</strong> live on the Internet Archive</div>'
            f'<div><strong>{len(stats["by_series"])}</strong> series</div></div>')
    banner = ""
    if branch and branch != "main":
        banner = f'<p class="banner">Preview build from branch <code>{esc(branch)}</code> of the archive site.</p>'
    ycards = []
    for y in years:
        r = ymap.get(y, {})
        ia_link = (f"https://archive.org/advancedsearch.php?q=identifier%3A{STATE['prefixes'][0]}*"
                   f"+AND+date%3A%5B{y}-01-01+TO+{y}-12-31%5D") if STATE.get("prefixes") else "#browse"
        ycards.append(
            f'<div class="yearcard"><div class="y">{y}</div>'
            f'<div class="small">{fmt(r.get("total") or 0)} entries</div>'
            f'<a href="{esc(ia_link)}" target="_blank" rel="noopener">Archive.org ↗</a></div>')
    type_cards = '<div class="grid3">' + "".join(
        f'<div class="card"><h3>{esc(s["series"])}</h3><p><strong>{fmt(s["n"])}</strong> preserved entries.</p></div>'
        for s in stats["by_series"][:3]) + "</div>"
    sample_items = "".join(
        f'<li><a href="{esc(r["ia_url"])}" target="_blank" rel="noopener">{esc(r["title"])}</a> '
        f'<span class="small">· {esc(r["date"] or "")}</span></li>' for r in landing["samples"]) or "<li>No examples available.</li>"
    dl_desc = {
        gazette_db.DB_PATH.name: "The complete archive in one file. Open with a free SQLite browser, or query it with Python/SQL.",
        "entries.csv": "All entries as a spreadsheet: identifier, date, title, series and archive.org links.",
    }
    dl_cards = "".join(
        f'<div class="dlcard"><div class="fn"><a href="{esc(a["url"])}">{esc(a["file"])}</a></div>'
        f'<p class="small">{esc(a["size"])} · {esc(dl_desc.get(a["file"], a["kind"]))}</p></div>'
        for a in artifacts if a["file"] in dl_desc)
    data_as_of = (stats["last_checked"] or "")[:10] or "recently"
    return {
        **config_tokens(),
        "__GENERATED_DATE__": now.strftime("%Y-%m-%d"),
        "__BRANCH_BANNER__": banner,
        "__HERO_STATS__": hero,
        "__YEAR_CARDS__": f'<div class="years">{"".join(ycards)}</div>',
        "__TYPE_CARDS__": type_cards,
        "__SAMPLES__": f'<ul class="search-results">{sample_items}</ul>',
        "__DOWNLOADS__": f'<div class="dlgrid">{dl_cards}</div>',
        "__DATA_AS_OF__": f"last checked {esc(data_as_of)}",
        "__YEAR_OPTIONS__": "".join(f'<option value="{y}">{y}</option>' for y in sorted(years, reverse=True)),
        "__TOTAL_ENTRIES__": fmt(stats["total"]),
        "__DISTINCT_PDFS__": fmt(stats["total"]),
        "__YEARS_RANGE__": f"{years[0]}–{years[-1]}" if years else "",
        "__YEARS_RANGE_CSV__": f"{years[0]}/{years[-1]}" if years else "",
    }


def render_dashboard(stats, activity, runs, artifacts, art_bytes, branch, now, issuer_rows=None):
    years = stats["years"]
    ymap = {r["year"]: r for r in stats["by_year"]}
    mx = max([r["total"] for r in stats["by_year"]] + [1])
    ybars, yrows = [], []
    for y in years:
        r = ymap.get(y, {})
        tot, live, unc = r.get("total") or 0, r.get("live") or 0, r.get("unchecked") or 0
        other = max(tot - live - unc, 0)
        if tot:
            pct = lambda v: f"{100.0 * v / tot:.1f}%"
            ybars.append(
                f'<div class="barwrap" title="{y}: {fmt(tot)} entries, {fmt(live)} live">'
                f'<div class="bar" style="height:{max(4, 100*tot/mx):.0f}%">'
                f'<div class="seg-live" style="height:{pct(live)}"></div>'
                f'<div class="seg-dead" style="height:{pct(other)}"></div>'
                f'<div class="seg-unchecked" style="height:{pct(unc)}"></div></div>'
                f'<span class="ylab">{y}</span></div>')
        yrows.append(f"<tr><td>{y}</td><td>{fmt(tot)}</td><td>{fmt(live)}</td><td>{fmt(other)}</td><td>{fmt(unc)}</td></tr>")
    tot_all = stats["total"] or 1
    live_p = 100.0 * stats["live"] / tot_all
    unc_p = 100.0 * stats["unchecked"] / tot_all
    other_p = max(100.0 - live_p - unc_p, 0)
    donut = (f'background:conic-gradient(#1c2b3a 0 {live_p:.1f}%,#9b2226 {live_p:.1f}% {live_p+other_p:.1f}%,#b9c2cc {live_p+other_p:.1f}% 100%)')
    availability = (
        f'<div class="donut-wrap"><div class="donut" style="{donut}"></div><ul>'
        f'<li><strong>{fmt(stats["live"])}</strong> live ({live_p:.1f}%)</li>'
        f'<li><strong>{fmt(stats["total"]-stats["live"]-stats["unchecked"])}</strong> unreachable/dead ({other_p:.1f}%)</li>'
        f'<li><strong>{fmt(stats["unchecked"])}</strong> unchecked ({unc_p:.1f}%)</li></ul></div>')
    months = activity["commits_by_month"]
    mx_c = max([m["commits"] for m in months] + [1])
    act_bars = "".join(
        f'<div class="barwrap" title="{m["month"]}: {m["commits"]} commits">'
        f'<div class="actbar" style="height:{max(2, 100*m["commits"]/mx_c):.0f}%"></div>'
        f'<span class="ylab">{m["month"]}</span></div>' for m in months)
    contrib = ", ".join(f"{esc(k)} ({v})" for k, v in list(activity["contributors"].items())[:6]) or "—"
    recent_rows = "".join(
        f'<tr><td><a href="https://github.com/{esc(REPO)}/commit/{esc(c["sha"])}"><code>{esc(c["sha"])}</code></a></td>'
        f'<td>{esc(c["date"])}</td><td style="text-align:left">{esc(c["author"])}</td>'
        f'<td style="text-align:left">{esc(c["subject"])}</td></tr>' for c in activity["recent_commits"])
    recent = (f'<table><thead><tr><th>Commit</th><th>Date</th><th>Author</th><th>Message</th></tr></thead><tbody>{recent_rows}</tbody></table>'
              if recent_rows else "<p>No git history available in this build.</p>")
    if runs:
        run_rows = "".join(
            f'<tr><td>#{esc(r["run_number"])}</td><td style="text-align:left"><a href="{esc(r["html_url"])}">{esc(r["name"])}</a></td>'
            f'<td>{pill(r["status"], r["conclusion"])}</td><td>{esc(r["branch"])}</td><td>{esc(r["event"])}</td>'
            f'<td>{esc((r["created_at"] or "")[:16].replace("T", " "))} UTC</td>'
            f'<td>{esc(r["duration_min"]) if r["duration_min"] is not None else "—"}</td></tr>' for r in runs[:15])
        runs_html = (f'<table id="runs-table"><thead><tr><th>Run</th><th>Workflow</th><th>Result</th><th>Branch</th>'
                     f'<th>Event</th><th>Started</th><th>Mins</th></tr></thead><tbody>{run_rows}</tbody></table>')
        runs_note = f"Showing {min(len(runs), 15)} of {len(runs)} recent runs from the build-time API snapshot."
    else:
        runs_html = ('<p><span class="pill idle">no runs recorded</span></p>'
                     '<p class="small">No GitHub Actions runs were found when this page was built.</p>')
        runs_note = ""
    art_rows = "".join(
        f'<tr><td style="text-align:left"><a href="{esc(a["url"])}">{esc(a["file"])}</a> '
        f'<span class="small">({esc(a["kind"])})</span></td><td>{esc(a["size"])}</td>'
        f'<td>{esc(a["modified_in_git"]) or "—"}</td><td class="mono" title="{esc(a["sha256"])}">{esc(a["sha256"][:12])}…</td></tr>'
        for a in artifacts)
    artifacts_html = (f'<table><thead><tr><th>Artifact</th><th>Size</th><th>Last changed (git)</th><th>SHA-256</th></tr></thead>'
                      f'<tbody>{art_rows}</tbody></table><p class="small">Total published data: {esc(human_size(art_bytes))}.</p>')
    kpis = [("Archive entries", fmt(stats["total"]), ""),
            ("Live", fmt(stats["live"]), f"{live_p:.1f}%"),
            ("Dead / unreachable", fmt(stats["total"]-stats["live"]-stats["unchecked"]), ""),
            ("Unchecked", fmt(stats["unchecked"]), ""),
            ("Years covered", f"{years[0]}–{years[-1]}" if years else "—", f"{len(years)} years"),
            ("Series", fmt(len(stats["by_series"])), "")]
    kpi_cards = "".join(
        f'<div class="kpi"><div class="n">{esc(n)}</div><div class="l">{esc(label)}</div>'
        + (f'<div class="small">{esc(sub)}</div>' if sub else "") + "</div>" for label, n, sub in kpis)
    banner = ""
    if branch and branch != "main":
        banner = f'<p class="banner">Preview build from branch <code>{esc(branch)}</code>. Production deployment runs from <code>main</code>.</p>'
    # Top issuer-similarity pairs from department centroid embeddings.
    issuer_html = "<p class=\"small\">No issuer embeddings yet.</p>"
    if issuer_rows and len(issuer_rows) > 1:
        import itertools as _it
        _pairs = []
        for a, b in _it.combinations(issuer_rows[:60], 2):
            _sim = sum(x * y for x, y in zip(a["vector"], b["vector"]))
            _pairs.append((_sim, a, b))
        _pairs.sort(key=lambda t: -t[0])
        _rows = "".join(
            f'<tr><td style="text-align:left">{esc(a["issuer"])}</td><td>{fmt(a["count"])}</td>'
            f'<td style="text-align:left">{esc(b["issuer"])}</td><td>{fmt(b["count"])}</td><td>{sim:.3f}</td></tr>'
            for sim, a, b in _pairs[:8])
        issuer_html = ("<p class=\"small\">Most similar issuing departments by embedding centroid "
                       f"(of {fmt(len(issuer_rows))} issuers; full vectors in <a href=\"issuers.json\">issuers.json</a>).</p>"
                       f'<table><thead><tr><th>Issuer</th><th>Entries</th><th>Issuer</th><th>Entries</th><th>Cosine</th></tr></thead><tbody>{_rows}</tbody></table>')
    checked = [v for v in (stats["last_checked"],) if v]
    return {
        **config_tokens(),
        "__GENERATED_AT__": now.strftime("%Y-%m-%d %H:%M UTC"),
        "__DATA_AS_OF__": esc(checked[0] if checked else "—"),
        "__BRANCH__": esc(branch or "—"),
        "__BRANCH_BANNER__": banner,
        "__KPI_CARDS__": kpi_cards,
        "__AVAILABILITY__": availability,
        "__YEAR_BARS__": f'<div class="bars">{"".join(ybars)}</div>',
        "__YEAR_TABLE__": (f'<table><thead><tr><th>Year</th><th>Entries</th><th>Live</th><th>Other</th><th>Unchecked</th></tr></thead>'
                           f'<tbody>{"".join(yrows)}</tbody></table>'),
        "__ACTIVITY__": (f'<div class="bars">{act_bars}</div><p class="small">Commits per month, last 12 months. Contributors: {contrib}</p>'),
        "__RECENT_COMMITS__": recent,
        "__RUNS_TABLE__": runs_html,
        "__RUNS_NOTE__": esc(runs_note),
        "__ARTIFACTS_TABLE__": artifacts_html,
        "__ISSUER_SIMILARITY__": issuer_html,
    }


def artifacts_info(out, mode):
    dest = Path(out) / "artifacts"
    rows, total = [], 0
    for name in [gazette_db.DB_PATH.name, "entries.csv", "REPORT.txt"]:
        src = DATA_DIR / name
        if not src.exists():
            continue
        size = src.stat().st_size
        total += size
        copy = mode == "all"
        if copy:
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest / name)
        rows.append({"file": name, "size_bytes": size, "size": human_size(size),
                     "sha256": sha256_of(src),
                     "modified_in_git": None,
                     "url": f"artifacts/{name}" if copy else f"https://raw.githubusercontent.com/{REPO}/main/data/{name}",
                     "kind": "SQLite DB" if name.endswith(".db") else ("Report" if name.endswith(".txt") else "CSV export")})
    return rows, total


def write_seo_files(out, stats, now):
    owner = REPO.split("/")[0] if "/" in REPO else "DigitalIndiaArchiver"
    site = SITE_URL
    years = stats["years"]
    (out / "llms.txt").write_text(f"""# {STATE['name']}

> {STATE['name']} ({STATE.get('local_name','')}) — {fmt(stats['total'])} entries, {years[0] if years else ''}–{years[-1] if years else ''}, preserved via the Internet Archive (collection gazetteofindia). {fmt(stats['live'])} live.

## Pages
- [Homepage]({site})
- [Dashboard]({site}dashboard.html)
- [Repository](https://github.com/{REPO})

## Data downloads
- [SQLite database]({site}artifacts/{gazette_db.DB_PATH.name})
- [Entries CSV]({site}artifacts/entries.csv)
- [Machine-readable stats (JSON)]({site}data.json)
- [Search index JSON]({site}search-index.json)

## Citation
{STATE['name']} — {site} — Documents are published by the Government of {STATE['name'].replace(' Gazette','')}; code is MIT licensed. Independent archive, not an official website.
""", encoding="utf-8")
    (out / "llms-full.txt").write_text(
        f"# {STATE['name']} — full reference\n\nEntries: {fmt(stats['total'])} ({years[0] if years else ''}–{years[-1] if years else ''}). "
        f"Series: {', '.join(s['series'] for s in stats['by_series'])}. Source: Internet Archive identifiers "
        f"{', '.join(STATE.get('prefixes', []))}. See llms.txt.\n", encoding="utf-8")
    (out / "robots.txt").write_text(
        "User-agent: *\nAllow: /\nUser-agent: GPTBot\nAllow: /\nUser-agent: ClaudeBot\nAllow: /\n"
        f"Sitemap: {site}sitemap.xml\n", encoding="utf-8")
    lastmod = now.strftime("%Y-%m-%d")
    urls = "".join(f"  <url><loc>{site}{loc}</loc><lastmod>{lastmod}</lastmod></url>\n"
                   for loc in ("", "dashboard.html"))
    (out / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + urls + "</urlset>\n", encoding="utf-8")
    wk = out / ".well-known"
    wk.mkdir(parents=True, exist_ok=True)
    expires = (now + timedelta(days=365)).strftime("%Y-%m-%d")
    (wk / "security.txt").write_text(
        f"Contact: https://github.com/{REPO}/security/advisories/new\nExpires: {expires}T00:00:00Z\n"
        f"Canonical: {site}.well-known/security.txt\nPreferred-Languages: en\n", encoding="utf-8")
    (out / "humans.txt").write_text(f"{STATE['name']}\nRepository: https://github.com/{REPO}\nSource: {STATE.get('portal_url','')}\nPreservation: Internet Archive (gazetteofindia)\n", encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=str(ROOT / "_site"))
    ap.add_argument("--repo", default=None)
    ap.add_argument("--runs-json", default=None)
    ap.add_argument("--artifacts", choices=["all", "none"], default="all")
    ap.add_argument("--no-probe", action="store_true", help="Accepted for parity with TN builder; no probe in generic builder")
    args = ap.parse_args(argv)
    global REPO, SITE_URL
    if args.repo:
        REPO = args.repo
        SITE_URL = f"https://{REPO.split('/')[0]}.github.io/{REPO.split('/')[1]}/" if "/" in REPO else SITE_URL
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    db_path = gazette_db.DB_PATH
    if not Path(db_path).exists():
        print(f"ERROR: database not found at {db_path}", file=sys.stderr)
        return 2
    stats = db_stats(db_path)
    landing = landing_data(db_path)
    activity = git_activity()
    runs = []
    if args.runs_json:
        try:
            runs = normalise_runs(json.loads(Path(args.runs_json).read_text()))
        except Exception as e:
            print(f"WARNING: could not parse runs JSON ({e})", file=sys.stderr)
    artifacts, art_bytes = artifacts_info(out, args.artifacts)
    now = datetime.now(timezone.utc)
    branch = os.environ.get("GITHUB_REF_NAME") or ""
    if not branch:
        try:
            branch = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=ROOT,
                                    capture_output=True, text=True, timeout=10).stdout.strip()
        except Exception:
            branch = ""
    payload = {"generated_at": now.isoformat(), "repo": REPO, "branch": branch,
               "stats": stats, "activity": activity, "runs": runs, "artifacts": artifacts,
               "state": STATE}
    _v = now.strftime("%Y%m%d%H%M")

    _emb_info = {}
    try:
        import embeddings as _emb
        _emb_info = _emb.build_from_db(db_path, out)
        print(f"embeddings: {_emb_info.get('documents')} docs, {_emb_info.get('issuers')} issuers")
    except Exception as e:
        print(f"WARNING: embeddings build failed ({e})", file=sys.stderr)
    payload["embeddings"] = {k: v for k, v in _emb_info.items() if k != "issuer_rows"}
    dash_template = (ROOT / "site" / "template.html").read_text(encoding="utf-8")
    dash = dash_template.replace("__CHART_DATA_JSON__", json.dumps(payload).replace("</", "<\\/"))
    for k, v in render_dashboard(stats, activity, runs, artifacts, art_bytes, branch, now,
                                  issuer_rows=_emb_info.get("issuer_rows")).items():
        dash = dash.replace(k, v)
    dash = dash.replace('href="assets/style.css"', f'href="assets/style.css?v={_v}"') \
               .replace('src="assets/app.js"', f'src="assets/app.js?v={_v}"')
    (out / "dashboard.html").write_text(dash, encoding="utf-8")

    landing_template = (ROOT / "site" / "landing.html").read_text(encoding="utf-8")
    landing_page = landing_template
    for k, v in render_landing(stats, landing, artifacts, branch, now).items():
        landing_page = landing_page.replace(k, v)
    landing_page = landing_page.replace('href="assets/style.css"', f'href="assets/style.css?v={_v}"') \
                               .replace('src="assets/landing.js"', f'src="assets/landing.js?v={_v}"')
    (out / "index.html").write_text(landing_page, encoding="utf-8")
    (out / "search-index.json").write_text(
        json.dumps(landing["search_index"], separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    (out / "data.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    write_seo_files(out, stats, now)
    assets = out / "assets"
    assets.mkdir(exist_ok=True)
    for name in ("style.css", "app.js", "landing.js"):
        shutil.copy2(ROOT / "site" / "assets" / name, assets / name)
    print(f"Built {out}/index.html + dashboard.html (entries={stats['total']}, search={len(landing['search_index'])})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
