#!/usr/bin/env python3
"""
One-off backfill: registers the already-existing 2026-09-06 export (the
very first one, back when export_research_data.py still only ever read a
local wrangler-dev sqlite copy rather than production - see that script's
own header for the history) with the site's research-export archive, so
the map's Timeline picker has a second, real data point to compare today's
data against from day one rather than starting with only one snapshot.

Reads the trees/permits straight out of the already-existing
exports/2026-09-06/urban-wood-club-2026-09-06.xlsx workbook (via openpyxl),
since that workbook is the only surviving record of what that day's export
actually contained - re-querying the database now would just get today's
data a second time, not September's.

USAGE (run once, from the api/ folder):

    python3 scripts/backfill_archive_snapshot.py

Needs the real ADMIN_TOKEN (read from api/.dev.vars, same as
export_research_data.py) and network access to urbanwood.club - no
wrangler/D1 access needed, since everything comes from the local xlsx.
"""

import json
import subprocess
import sys
from pathlib import Path

from openpyxl import load_workbook

SCRIPT_DIR = Path(__file__).resolve().parent
API_DIR = SCRIPT_DIR.parent
PROJECT_ROOT = API_DIR.parent
EXPORTS_DIR = PROJECT_ROOT / "exports"

RUN_DATE = "2026-09-06"
XLSX_PATH = EXPORTS_DIR / RUN_DATE / f"urban-wood-club-{RUN_DATE}.xlsx"

SITE_BASE_URL = "https://urbanwood.club"


def read_admin_token():
    dev_vars = API_DIR / ".dev.vars"
    if not dev_vars.exists():
        return None
    for line in dev_vars.read_text().splitlines():
        line = line.strip()
        if line.startswith("ADMIN_TOKEN="):
            return line.split("=", 1)[1].strip()
    return None


def sheet_rows_as_dicts(ws):
    headers = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    return [dict(zip(headers, row)) for row in ws.iter_rows(min_row=2, values_only=True)]


def build_trees_snapshot(wb):
    ws = wb["All Trees (Tier 1)"]
    out = []
    for r in sheet_rows_as_dicts(ws):
        out.append({
            "id": r.get("ID"),
            "lat": r.get("Latitude"),
            "lon": r.get("Longitude"),
            "species_nl": r.get("Species (NL)"),
            "species_lat": r.get("Species (Latin)"),
            "is_monumental": 1 if r.get("Monumental") == "Yes" else 0,
            "planted_year": r.get("Planted Year"),
            "height_class": r.get("Height Class"),
            "diameter_cm": r.get("Diameter (cm)"),
            "neighborhood": r.get("Neighborhood"),
            "site_type": r.get("Site Type"),
            "management_group": r.get("Management Group"),
            "notes": r.get("Notes"),
        })
    return out


def build_permits_snapshot(wb):
    ws = wb["Felling Permits (Tier 2)"]
    out = []
    for r in sheet_rows_as_dicts(ws):
        # Match the same filter export_research_data.py's own
        # build_permits_snapshot() applies to a live run - approved and
        # geocoded only, i.e. what the public map actually rendered that
        # day - so this backfilled point compares like-for-like with every
        # later one.
        if r.get("Review Status") != "approved":
            continue
        if r.get("Latitude") is None or r.get("Longitude") is None:
            continue
        pub_id = r.get("Publication ID")
        # September's export predates the DB's own internal uuid ("id")
        # ever being recorded in the xlsx - publication_id is the only
        # stable key available here, so it doubles as both fields.
        # TreeMap.tsx's diffing already prefers publication_id over id for
        # permits for exactly this reason (see its own comment on
        # Permit.publication_id).
        out.append({
            "id": pub_id,
            "publication_id": pub_id,
            "lat": r.get("Latitude"),
            "lon": r.get("Longitude"),
            "title": r.get("Title (NL)"),
            "title_en": r.get("Title (EN)"),
            "status": r.get("Status (NL)"),
            "tier": "tier2",
            "address": r.get("Address"),
            "tree_count": r.get("Tree Count"),
            "species": r.get("Species (reported)"),
            "reason": r.get("Reason for Felling"),
            "published_at": r.get("Published At"),
            "source_url": r.get("Source URL"),
        })
    return out


def main():
    if not XLSX_PATH.exists():
        sys.exit(f"Can't find {XLSX_PATH} - is this being run from the api/ folder?")
    token = read_admin_token()
    if not token:
        sys.exit(f"No ADMIN_TOKEN found in {API_DIR / '.dev.vars'} - can't authenticate the upload.")

    wb = load_workbook(XLSX_PATH, read_only=True, data_only=True)
    trees = build_trees_snapshot(wb)
    permits = build_permits_snapshot(wb)
    print(f"Backfilling {RUN_DATE}: {len(trees)} trees, {len(permits)} approved/geocoded permits.")

    out_dir = EXPORTS_DIR / RUN_DATE
    trees_json_path = out_dir / "trees_snapshot.json"
    permits_json_path = out_dir / "permits_snapshot.json"
    trees_json_path.write_text(json.dumps(trees))
    permits_json_path.write_text(json.dumps(permits))

    result = subprocess.run(
        [
            "curl", "-s", "-X", "POST", f"{SITE_BASE_URL}/api/admin/snapshots",
            "-H", f"Authorization: Bearer {token}",
            "-F", f"date={RUN_DATE}",
            "-F", f"xlsx=@{XLSX_PATH}",
            "-F", f"trees=@{trees_json_path};type=application/json",
            "-F", f"permits=@{permits_json_path};type=application/json",
        ],
        capture_output=True,
        text=True,
    )
    print(result.stdout.strip() or result.stderr.strip())


if __name__ == "__main__":
    main()
