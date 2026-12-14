#!/usr/bin/env python3
"""
Urban Wood Club - Quarterly (or whenever) Research Data Export
================================================================

Exports a snapshot of the tree database to a dated Excel workbook, for
tracking how many trees Delft has and how many are being felled over time.

USAGE (run from the api/ folder, roughly every 3 months or whenever you want
a fresh snapshot - re-run the Tier 1/Tier 2 syncs first so this reflects the
latest data, see exports/README.txt):

    cd api
    python3 scripts/export_research_data.py

Each run creates a new folder at the project root:

    exports/<YYYY-MM-DD>/
        urban-wood-club-<YYYY-MM-DD>.xlsx   3 tabs: All Trees, Felling
                                             Permits, Findings
        summary.json                        machine-readable snapshot, used
                                             to compute changes-since-last-
                                             export the next time you run
                                             this script
        trees_snapshot.json,                compact data behind the two
        permits_snapshot.json               above - also uploaded to the
                                             site's own archive (see
                                             upload_to_archive() below), not
                                             just kept locally

Requires openpyxl:  pip3 install openpyxl --break-system-packages

DATA SOURCE: reads the real production data straight out of the remote D1
database via `wrangler d1 execute --remote --json`, run as a subprocess from
this script (so it needs to run somewhere with `npx`/wrangler available and
you logged in - `npx wrangler login` once if you haven't - plus network
access to Cloudflare's API). This used to read the local `wrangler dev`
sqlite file instead (fine for local testing, but never actually reflected
the live site); swapped over once the site had a real remote database to
read from, so this now shows what's actually live on urbanwood.club.

ARCHIVE UPLOAD (added 2026-12-14): after building the workbook, this also
uploads it - plus a compact JSON snapshot of the same trees/permits - to
urbanwood.club's own research-export archive (POST /api/admin/snapshots in
api/src/index.ts), so every quarter's export shows up at urbanwood.club/archive
and the map's own Timeline picker can diff against it, not just whatever's
sitting in this local exports/ folder. Needs the real ADMIN_TOKEN, read
straight out of api/.dev.vars at runtime (never typed or hardcoded here) -
if that file's missing, or the upload fails for any reason (offline, token
not set yet, site unreachable), the script just prints a warning and carries
on: the local .xlsx/summary.json are already saved by that point regardless.
"""

import subprocess
import json
from pathlib import Path
from datetime import datetime, timezone

from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill
from openpyxl.utils import get_column_letter

SCRIPT_DIR = Path(__file__).resolve().parent
API_DIR = SCRIPT_DIR.parent
PROJECT_ROOT = API_DIR.parent
EXPORTS_DIR = PROJECT_ROOT / "exports"

# Matches the d1_databases.database_name in api/wrangler.jsonc - not the
# binding name ("DB"), the actual D1 database name `wrangler` identifies it
# by on the command line.
DB_NAME = "urban-wood-club"

# Where the archive upload (see upload_to_archive() below) actually goes -
# always production, since the whole point is a snapshot of what's live.
SITE_BASE_URL = "https://urbanwood.club"

# Mirrors api/src/index.ts's Tree/Permit JSON shapes closely enough for
# app/src/components/TreeMap.tsx to reuse its existing types for a
# historical snapshot the same way it already does for the live
# /api/trees + /api/permits fetches.
SNAPSHOT_TREES_COLUMNS = [
    "id", "lat", "lon", "species_nl", "species_lat", "is_monumental",
    "planted_year", "height_class", "diameter_cm", "neighborhood",
    "site_type", "management_group", "notes",
]
SNAPSHOT_PERMITS_COLUMNS = [
    "id", "publication_id", "lat", "lon", "title", "title_en", "status",
    "tier", "address", "tree_count", "species", "reason", "published_at",
    "source_url",
]

HEADER_FILL = PatternFill(start_color="2F5233", end_color="2F5233", fill_type="solid")
HEADER_FONT = Font(bold=True, color="FFFFFF")

STATUS_EN = {
    "aangevraagd": "Requested",
    "verleend": "Granted",
    "geweigerd": "Refused",
}
STATUS_ORDER = [
    ("aangevraagd", "Requested"),
    ("verleend", "Granted"),
    ("geweigerd", "Refused"),
]

TREES_COLUMNS = [
    "id", "lat", "lon", "species_nl", "species_lat", "is_monumental", "planted_year",
    "height_class", "diameter_cm", "neighborhood", "site_type", "management_group",
    "notes", "source", "source_ref", "updated_at",
]
PERMITS_COLUMNS = [
    "publication_id", "title", "title_en", "status", "review_status", "address",
    "lat", "lon", "tree_count", "species", "reason", "published_at", "source_url", "created_at",
]


def d1_query(sql: str) -> list[dict]:
    """Runs one SELECT against the real remote D1 database and returns its
    rows as a list of {column_name: value} dicts - `wrangler d1 execute`'s
    own --json output shape, one level unwrapped (it wraps one such list per
    statement; this script only ever sends one statement per call)."""
    result = subprocess.run(
        ["npx", "wrangler", "d1", "execute", DB_NAME, "--remote", "--json", "--command", sql],
        cwd=str(API_DIR),
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise SystemExit(
            "wrangler d1 execute failed running:\n"
            f"  {sql}\n\n"
            "Make sure you're logged in (`npx wrangler login`) and running this "
            "script from inside the api/ folder (or that cwd resolves there).\n\n"
            f"{result.stderr}"
        )
    stdout = result.stdout
    # wrangler can print an update-notice or other banner line before the
    # actual JSON even with --json set - find where the real JSON array
    # starts rather than assuming stdout is pure JSON.
    start = stdout.find("[")
    if start == -1:
        raise SystemExit(
            f"Could not find JSON in wrangler's output for query:\n  {sql}\n\n{stdout}"
        )
    data = json.loads(stdout[start:])
    return data[0]["results"]


def style_header_row(ws, ncols):
    for col in range(1, ncols + 1):
        cell = ws.cell(row=1, column=col)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(vertical="center")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def autosize_columns(ws, max_width=60):
    for col_cells in ws.columns:
        length = max((len(str(c.value)) if c.value is not None else 0) for c in col_cells)
        col_letter = get_column_letter(col_cells[0].column)
        ws.column_dimensions[col_letter].width = min(max(length + 2, 10), max_width)


def export_trees(ws):
    headers = ["ID", "Latitude", "Longitude", "Species (NL)", "Species (Latin)",
               "Monumental", "Planted Year", "Height Class", "Diameter (cm)",
               "Neighborhood", "Site Type", "Management Group", "Notes",
               "Source", "Source Ref", "Updated At"]
    ws.append(headers)
    rows = d1_query(
        f"SELECT {', '.join(TREES_COLUMNS)} FROM trees ORDER BY neighborhood, species_nl"
    )
    n = 0
    for row in rows:
        values = [row.get(c) for c in TREES_COLUMNS]
        values[5] = "Yes" if values[5] else "No"
        ws.append(values)
        n += 1
    style_header_row(ws, len(headers))
    autosize_columns(ws)
    return n


def export_permits(ws):
    headers = ["Publication ID", "Title (NL)", "Title (EN)", "Status (NL)", "Status (EN)",
               "Review Status", "Address", "Latitude", "Longitude", "Tree Count",
               "Species (reported)", "Reason for Felling", "Published At",
               "Source URL", "Created At"]
    ws.append(headers)
    rows = d1_query(
        f"SELECT {', '.join(PERMITS_COLUMNS)} FROM felling_permits ORDER BY published_at DESC"
    )
    n = 0
    stats = {"aangevraagd": 0, "verleend": 0, "geweigerd": 0, "other": 0}
    trees_by_status = {"aangevraagd": 0, "verleend": 0, "geweigerd": 0, "other": 0}
    for row in rows:
        (pub_id, title, title_en, status, review_status, address, lat, lon,
         tree_count, species, reason, published_at, source_url, created_at) = (
            row.get(c) for c in PERMITS_COLUMNS
        )
        status_en = STATUS_EN.get(status, status)
        ws.append([pub_id, title, title_en, status, status_en, review_status, address,
                   lat, lon, tree_count, species, reason, published_at, source_url, created_at])
        n += 1
        key = status if status in stats else "other"
        stats[key] += 1
        trees_by_status[key] += tree_count or 0
    style_header_row(ws, len(headers))
    autosize_columns(ws)
    return n, stats, trees_by_status


def gather_tree_stats():
    total = d1_query("SELECT count(*) as c FROM trees")[0]["c"]
    monumental = d1_query("SELECT count(*) as c FROM trees WHERE is_monumental = 1")[0]["c"]
    by_neighborhood_rows = d1_query("""
        SELECT COALESCE(neighborhood, '(unknown)') as name, count(*) as c
        FROM trees GROUP BY neighborhood ORDER BY count(*) DESC
    """)
    by_neighborhood = [(r["name"], r["c"]) for r in by_neighborhood_rows]
    by_species_rows = d1_query("""
        SELECT COALESCE(species_nl, '(unknown)') as name, count(*) as c
        FROM trees GROUP BY species_nl ORDER BY count(*) DESC LIMIT 15
    """)
    by_species = [(r["name"], r["c"]) for r in by_species_rows]
    return {
        "total": total,
        "monumental": monumental,
        "by_neighborhood": by_neighborhood,
        "by_species_top15": by_species,
    }


def build_trees_snapshot():
    """Compact trees data for the archive/timeline (not the full-width
    xlsx row shape) - just what TreeMap.tsx's diff rendering and popups
    actually need."""
    rows = d1_query(f"SELECT {', '.join(SNAPSHOT_TREES_COLUMNS)} FROM trees")
    return rows  # already a list of {column: value} dicts, same shape /api/trees returns


def build_permits_snapshot():
    """Compact felling-permits data, approved + geocoded only - matches
    what the public /api/permits endpoint actually renders on the map, so
    a historical comparison is apples-to-apples with what the live map
    showed at the time."""
    rows = d1_query(
        f"SELECT {', '.join(SNAPSHOT_PERMITS_COLUMNS)} FROM felling_permits "
        "WHERE review_status = 'approved' AND lat IS NOT NULL AND lon IS NOT NULL"
    )
    return rows


def read_admin_token():
    """Reads ADMIN_TOKEN straight out of api/.dev.vars at runtime - never
    hardcoded here, never printed. Returns None (not an error) if the file
    or the line isn't there, so a missing token just skips the upload."""
    dev_vars = API_DIR / ".dev.vars"
    if not dev_vars.exists():
        return None
    for line in dev_vars.read_text().splitlines():
        line = line.strip()
        if line.startswith("ADMIN_TOKEN="):
            return line.split("=", 1)[1].strip()
    return None


def upload_to_archive(run_date, xlsx_path, trees_snapshot, permits_snapshot, out_dir):
    """Uploads this run's workbook + a compact trees/permits snapshot to
    urbanwood.club's own archive (POST /api/admin/snapshots), so it shows
    up at urbanwood.club/archive and the map's Timeline picker can diff
    against it. Best-effort: prints a warning and returns on any failure
    rather than raising - the local .xlsx/summary.json this script already
    wrote are not affected either way."""
    token = read_admin_token()
    if not token:
        print(f"Skipping archive upload: no ADMIN_TOKEN found in {API_DIR / '.dev.vars'}.")
        return

    trees_json_path = out_dir / "trees_snapshot.json"
    permits_json_path = out_dir / "permits_snapshot.json"
    trees_json_path.write_text(json.dumps(trees_snapshot))
    permits_json_path.write_text(json.dumps(permits_snapshot))

    result = subprocess.run(
        [
            "curl", "-s", "-X", "POST", f"{SITE_BASE_URL}/api/admin/snapshots",
            "-H", f"Authorization: Bearer {token}",
            "-F", f"date={run_date}",
            "-F", f"xlsx=@{xlsx_path}",
            "-F", f"trees=@{trees_json_path};type=application/json",
            "-F", f"permits=@{permits_json_path};type=application/json",
        ],
        capture_output=True,
        text=True,
    )
    try:
        response = json.loads(result.stdout)
    except (json.JSONDecodeError, ValueError):
        response = None

    if response and response.get("ok"):
        print(f"Uploaded to the site's archive: {SITE_BASE_URL}/archive ({run_date}).")
    else:
        print(
            "Archive upload did not succeed (the local .xlsx above is still saved fine) - "
            f"response: {result.stdout.strip() or result.stderr.strip()}"
        )


def find_previous_summary(before_date_str):
    if not EXPORTS_DIR.exists():
        return None
    candidates = sorted(
        [p for p in EXPORTS_DIR.iterdir() if p.is_dir() and p.name < before_date_str],
        reverse=True,
    )
    for folder in candidates:
        summary_path = folder / "summary.json"
        if summary_path.exists():
            with open(summary_path) as f:
                return json.load(f)
    return None


def write_findings(ws, tree_stats, permit_count, permit_stats, trees_by_status, prev, run_date):
    bold = Font(bold=True)
    title_font = Font(bold=True, size=14)
    section_font = Font(bold=True, size=12)

    def delta_str(curr, prev_val):
        if prev_val is None:
            return ""
        d = curr - prev_val
        if d == 0:
            return "no change since last export"
        sign = "+" if d > 0 else ""
        return f"{sign}{d} since last export"

    prev_tree_total = prev["tree_stats"]["total"] if prev else None
    prev_monumental = prev["tree_stats"]["monumental"] if prev else None
    prev_permit_count = prev["permit_count"] if prev else None
    prev_trees_by_status = prev.get("trees_by_status") if prev else None
    prev_run_date = prev["run_date"] if prev else None

    r = 1
    ws.cell(row=r, column=1, value="Urban Wood Club — Research Findings").font = title_font
    r += 1
    ws.cell(row=r, column=1, value=f"Export date: {run_date}")
    r += 1
    if prev_run_date:
        ws.cell(row=r, column=1, value=f"Compared against previous export: {prev_run_date}").font = Font(italic=True)
    else:
        ws.cell(row=r, column=1, value="This is the first export — no prior snapshot to compare against yet.").font = Font(italic=True)
    r += 2

    ws.cell(row=r, column=1, value="Tier 1 — Existing Trees").font = section_font
    r += 1
    ws.cell(row=r, column=1, value="Total trees tracked:")
    ws.cell(row=r, column=2, value=tree_stats["total"])
    ws.cell(row=r, column=3, value=delta_str(tree_stats["total"], prev_tree_total))
    r += 1
    ws.cell(row=r, column=1, value="Monumental trees:")
    ws.cell(row=r, column=2, value=tree_stats["monumental"])
    ws.cell(row=r, column=3, value=delta_str(tree_stats["monumental"], prev_monumental))
    r += 2

    ws.cell(row=r, column=1, value="Tier 2 — Felling Permits").font = section_font
    r += 1
    ws.cell(row=r, column=1, value="Total permits on record:")
    ws.cell(row=r, column=2, value=permit_count)
    ws.cell(row=r, column=3, value=delta_str(permit_count, prev_permit_count))
    r += 1
    for status, label in STATUS_ORDER:
        ws.cell(row=r, column=1, value=f"  {label} ({status}):")
        ws.cell(row=r, column=2, value=permit_stats.get(status, 0))
        r += 1
    r += 1

    ws.cell(row=r, column=1, value="Trees affected by permits (reported tree_count sums)").font = section_font
    r += 1
    for status, label in [("aangevraagd", "Pending decision"), ("verleend", "Granted for felling"), ("geweigerd", "Refused (protected)")]:
        prev_val = prev_trees_by_status.get(status) if prev_trees_by_status else None
        ws.cell(row=r, column=1, value=f"  {label}:")
        ws.cell(row=r, column=2, value=trees_by_status.get(status, 0))
        ws.cell(row=r, column=3, value=delta_str(trees_by_status.get(status, 0), prev_val))
        r += 1
    r += 2

    net = tree_stats["total"] - trees_by_status.get("verleend", 0)
    ws.cell(row=r, column=1, value="Est. trees remaining if all granted permits are executed:").font = bold
    ws.cell(row=r, column=2, value=net)
    r += 2

    ws.cell(row=r, column=1, value="Trees by neighborhood").font = section_font
    r += 1
    ws.cell(row=r, column=1, value="Neighborhood").font = bold
    ws.cell(row=r, column=2, value="Count").font = bold
    r += 1
    for name, count in tree_stats["by_neighborhood"]:
        ws.cell(row=r, column=1, value=name)
        ws.cell(row=r, column=2, value=count)
        r += 1
    r += 1

    ws.cell(row=r, column=1, value="Top 15 species").font = section_font
    r += 1
    ws.cell(row=r, column=1, value="Species (NL)").font = bold
    ws.cell(row=r, column=2, value="Count").font = bold
    r += 1
    for name, count in tree_stats["by_species_top15"]:
        ws.cell(row=r, column=1, value=name)
        ws.cell(row=r, column=2, value=count)
        r += 1

    ws.column_dimensions["A"].width = 48
    ws.column_dimensions["B"].width = 14
    ws.column_dimensions["C"].width = 30


def main():
    run_date = datetime.now().strftime("%Y-%m-%d")
    out_dir = EXPORTS_DIR / run_date
    out_dir.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    ws_trees = wb.active
    ws_trees.title = "All Trees (Tier 1)"
    tree_count = export_trees(ws_trees)

    ws_permits = wb.create_sheet("Felling Permits (Tier 2)")
    permit_count, permit_stats, trees_by_status = export_permits(ws_permits)

    tree_stats = gather_tree_stats()
    prev = find_previous_summary(run_date)

    ws_findings = wb.create_sheet("Findings")
    write_findings(ws_findings, tree_stats, permit_count, permit_stats, trees_by_status, prev, run_date)

    xlsx_path = out_dir / f"urban-wood-club-{run_date}.xlsx"
    wb.save(xlsx_path)

    trees_snapshot = build_trees_snapshot()
    permits_snapshot = build_permits_snapshot()
    upload_to_archive(run_date, xlsx_path, trees_snapshot, permits_snapshot, out_dir)

    summary = {
        "run_date": run_date,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "tree_stats": {"total": tree_stats["total"], "monumental": tree_stats["monumental"]},
        "permit_count": permit_count,
        "permit_stats": permit_stats,
        "trees_by_status": trees_by_status,
    }
    with open(out_dir / "summary.json", "w") as f:
        json.dump(summary, f, indent=2)

    print(f"Exported {tree_count} trees and {permit_count} felling permits (live production data).")
    print(f"Workbook: {xlsx_path}")
    if prev:
        print(f"Compared against previous export from {prev['run_date']}.")
    else:
        print("No previous export found -- this is the first snapshot (no comparison numbers yet).")


if __name__ == "__main__":
    main()
