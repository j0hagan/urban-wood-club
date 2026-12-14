import { useEffect, useState } from 'react'

// Public research-export archive - every dated snapshot
// api/scripts/export_research_data.py has ever uploaded (see
// GET /api/archive in api/src/index.ts), newest first, each with a
// download link for that date's full .xlsx. This is the same data the
// map's Timeline picker (Sidebar.tsx) reads for its date-picker and diff
// view - this page is just the plain list + download version of it.
// Routed at /archive via a bare pathname check in main.tsx, same pattern
// as /admin - deliberately not gated behind the admin token, since these
// are just the research snapshots exports/README.txt has always produced,
// now hosted centrally instead of only sitting on one person's laptop.
type ArchiveEntry = {
  snapshot_date: string
  tree_count: number
  permit_count: number
  created_at: string
}

export default function Archive() {
  const [entries, setEntries] = useState<ArchiveEntry[] | null>(null)
  const [error, setError] = useState(false)

  useEffect(() => {
    fetch('/api/archive')
      .then((r) => {
        if (!r.ok) throw new Error(`fetch failed (${r.status})`)
        return r.json()
      })
      .then((data: ArchiveEntry[]) => setEntries([...data].reverse()))
      .catch(() => setError(true))
  }, [])

  return (
    <div className="archive-page">
      <header className="archive-header">
        <a className="archive-back-link" href="/">
          &larr; Back to the map
        </a>
        <h1>Research export archive</h1>
        <p className="hint">
          Every dated snapshot of Delft's tree and felling-permit data this project has taken, each exported from the
          live production database at the time. Download any one as an Excel workbook, or use the map's own Timeline
          picker (in the sidebar) to see a date visually against today.
        </p>
      </header>

      {error && <p className="hint">Couldn&apos;t load the archive right now - try refreshing.</p>}
      {!error && entries == null && <p className="hint">Loading&hellip;</p>}
      {entries != null && entries.length === 0 && (
        <p className="hint">No exports have been archived yet - the next quarterly export will show up here.</p>
      )}

      {entries != null && entries.length > 0 && (
        <table className="archive-table">
          <thead>
            <tr>
              <th>Date</th>
              <th>Trees</th>
              <th>Felling permits</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {entries.map((e) => (
              <tr key={e.snapshot_date}>
                <td>{e.snapshot_date}</td>
                <td>{e.tree_count.toLocaleString()}</td>
                <td>{e.permit_count.toLocaleString()}</td>
                <td>
                  <a className="archive-download-btn" href={`/api/archive/${e.snapshot_date}/xlsx`}>
                    Download .xlsx
                  </a>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
