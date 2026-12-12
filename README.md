# GazetteArchiverTemplate

Benchmark template for per-state Indian gazette archives, generalized from
[TNGazette](https://github.com/srikanthlogic/TNGazette) (see its README for the
full original design: SQLite source of truth, weekly refresh, bilingual Pages
site with search, dashboard, AEO files, Wayback link checking).

**Key difference from the TN original:** state portals are often geo-blocked or
form-driven, so these repos source from the **Internet Archive's daily gazette
archival** (collection `gazetteofindia`, maintained by Public Resource — thank
you, planemad, for the pointer) via its public advancedsearch/metadata APIs.
Entries link to the preserved item (PDF + OCR text) on archive.org instead of
the often-unreachable state portal.

## Instantiate a state

```bash
python scripts/new_state.py ../KLGazette --slug kerala --name "Kerala Gazette" \
  --local-name "കേരள ഗസറ്റ്" \
  --prefixes in.gazette.kerala_new.,in.gazette.keralacompose. \
  --portal https://compose.kerala.gov.in/ --repo DigitalIndiaArchiver/KLGazette
cd ../KLGazette
python scraper.py init && python scraper.py scrape           # seed from IA (metadata only)
python scraper.py check --limit 3000                          # link-check items
python scraper.py export-csv
python -m unittest discover -s tests
python scripts/build_site.py --out _site --no-probe
```

Then: create the GitHub repo, push `main`, wait for the Pages workflow to publish
the `gh-pages` branch, enable Pages with source = `gh-pages` branch
(`PUT /repos/{owner}/{repo}/pages {"build_type":"legacy","source":{"branch":"gh-pages","path":"/"}}`),
and verify the live site.

## States

See [STATES.md](STATES.md) for the surveyed coverage matrix (IA series per
state, portal accessibility probes, priority tiers).

## Layout

- `state_config.py` — the only per-state file to edit (name, IA prefixes, portal)
- `gazette_db.py` — generic SQLite `entries` store; DB file is `data/<slug>.db`, committed
- `scraper.py` — IA advancedsearch client (init/scrape/check/stats/export-csv/import-csv)
- `scripts/build_site.py` — landing + dashboard + search index + AEO files (`site/` templates)
- `scripts/publish_pages.sh` — publishes `_site` to the `gh-pages` branch (root or `preview/<branch>/`)
- `.github/workflows/` — weekly refresh, Pages deploy, branch previews, Datasette check
