#!/usr/bin/env python3
"""Scaffold a new state repo from this template.

Usage:
  python scripts/new_state.py <target-dir> --slug kerala --name "Kerala Gazette" \
      --local-name "കേരള ഗസറ്റ്" --prefixes in.gazette.kerala_new.,in.gazette.keralacompose. \
      --portal https://compose.kerala.gov.in/ --repo DigitalIndiaArchiver/KLGazette
"""
import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXCLUDE = {".git", "_site", "data", "__pycache__", "videos"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target")
    ap.add_argument("--slug", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--local-name", default="")
    ap.add_argument("--prefixes", required=True, help="Comma-separated IA identifier prefixes")
    ap.add_argument("--portal", default="")
    ap.add_argument("--repo", default="")
    args = ap.parse_args()
    target = Path(args.target)
    if target.exists():
        print(f"target exists: {target}", file=sys.stderr)
        return 2
    shutil.copytree(ROOT, target, ignore=shutil.ignore_patterns(*EXCLUDE, "*.db", "*.pyc"))
    (target / "data").mkdir(exist_ok=True)
    cfg = f'''"""Per-state configuration. Edit only this file (and README title)."""

STATE = {{
    "slug": {args.slug!r},
    "name": {args.name!r},
    "local_name": {args.local_name!r},
    "repo": {args.repo!r},
    "portal_url": {args.portal!r},
    "languages": "",
    "prefixes": {[p.strip() for p in args.prefixes.split(",") if p.strip()]},
}}
'''
    (target / "state_config.py").write_text(cfg, encoding="utf-8")
    print(f"Scaffolded {target} for {args.name}. Next: seed data, tests, push, enable Pages (gh-pages branch).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
