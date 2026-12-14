-- Adds the research-export archive (api/scripts/export_research_data.py) -
-- one row per dated snapshot, metadata only. The actual .xlsx and the
-- trees/permits JSON used by the map's timeline feature (TreeMap.tsx) live
-- in the PHOTOS R2 bucket under exports/<date>/... and snapshots/<date>/...
-- respectively - see POST /api/admin/snapshots in api/src/index.ts. Run
-- once against the remote DB:
--
--   npx wrangler d1 execute urban-wood-club --remote --file=src/db/migrate_2026_12_14_export_snapshots.sql
--
-- (run from the api/ folder, same as the other migrations).

CREATE TABLE IF NOT EXISTS export_snapshots (
  id TEXT PRIMARY KEY,
  snapshot_date TEXT NOT NULL UNIQUE,
  tree_count INTEGER NOT NULL,
  permit_count INTEGER NOT NULL,
  xlsx_key TEXT NOT NULL,
  trees_key TEXT NOT NULL,
  permits_key TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_export_snapshots_date ON export_snapshots(snapshot_date);
