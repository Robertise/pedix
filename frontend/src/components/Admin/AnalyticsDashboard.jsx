import { useState, useEffect } from 'react'
import { analyticsApi } from '../../api/client'
import { CARD, FIELD_INPUT } from '../ui/classes'

const pct = (count, total) => (total > 0 ? Math.round((count / total) * 100) : 0)

/** One card listing a distribution as label, count and share. */
function Distribution({ title, data, total }) {
  const entries = Object.entries(data || {})
  return (
    <section className={CARD}>
      <h2 className="mb-3 text-body-md font-semibold text-on-surface">{title}</h2>
      {entries.length === 0 ? (
        <p className="text-body-sm text-on-surface-variant">No data</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {entries.map(([key, count]) => (
            <li key={key} className="flex flex-col gap-1">
              <div className="flex justify-between text-body-sm text-on-surface">
                <span className="capitalize">{key.replace('_', ' ')}</span>
                <span className="tabular font-semibold">{count} <span className="font-normal text-on-surface-variant">({pct(count, total)}%)</span></span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-surface-container"><div className="h-full rounded-full bg-primary" style={{ width: `${pct(count, total)}%` }} /></div>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export default function AnalyticsDashboard() {
  const [summary, setSummary] = useState(null)
  const [documents, setDocuments] = useState([])
  const [loading, setLoading] = useState(true)
  const [days, setDays] = useState(7)

  useEffect(() => {
    async function loadData() {
      setLoading(true)
      try {
        const [sumRes, docRes] = await Promise.all([
          analyticsApi.getSummary(days),
          analyticsApi.getDocuments()
        ])
        setSummary(sumRes.data)
        setDocuments(docRes.data)
      } catch (err) {
        console.error('Failed to load analytics', err)
      } finally {
        setLoading(false)
      }
    }
    loadData()
  }, [days])

  if (loading) {
    return <div className="flex justify-center my-10"><span className="material-symbols-outlined animate-spin text-[40px] text-primary" aria-hidden="true">progress_activity</span></div>
  }

  if (!summary) return null

  const totalQueries = summary.queries_total || 0

  return (
    <div className="flex flex-col gap-6">
      <div className="flex justify-end">
        <label className="flex items-center gap-2 text-label-md text-on-surface-variant">
          Period
          <select
            className={`${FIELD_INPUT} w-auto cursor-pointer rounded-xl border border-outline bg-surface-container-lowest px-3 py-2 dark:[color-scheme:dark] focus:border-primary`}
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
          >
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
          </select>
        </label>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <section className={`${CARD} flex flex-col items-start justify-center gap-1`}>
          <p className="text-label-md text-on-surface-variant">Total queries</p>
          <p className="tabular text-[44px] font-semibold leading-none text-primary">{totalQueries}</p>
        </section>
        <Distribution title="Urgency distribution" data={summary.urgency_distribution} total={totalQueries} />
        <Distribution title="Age demographics" data={summary.age_group_distribution} total={totalQueries} />
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Distribution title="Intent types" data={summary.intent_distribution} total={totalQueries} />
        <section className={CARD}>
          <h2 className="mb-3 text-body-md font-semibold text-on-surface">Top reported symptoms</h2>
          {Object.entries(summary.top_symptoms || {}).length === 0 ? (
            <p className="text-body-sm text-on-surface-variant">No data</p>
          ) : (
            <ul className="flex flex-wrap gap-2">
              {Object.entries(summary.top_symptoms).map(([symptom, count]) => (
                <li key={symptom} className="flex items-center gap-2 rounded-full bg-accent-wash px-3 py-1 text-label-md text-primary">
                  {symptom}
                  <span className="tabular rounded-full bg-primary px-1.5 py-0.5 text-label-sm text-on-primary">{count}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <section className="flex flex-col gap-3">
        <h2 className="text-headline-sm text-on-surface">Document registry (KB)</h2>
        <div className="overflow-x-auto rounded-2xl border border-outline-variant bg-surface-container-lowest">
          <table className="w-full border-collapse text-left">
            <thead>
              <tr className="border-b border-outline-variant bg-surface-container-low">
                {['Document name', 'Authority', 'Chunks', 'Date indexed', 'Status'].map((h) => (
                  <th key={h} scope="col" className="p-3 text-label-md text-on-surface-variant sm:px-4">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {documents.length === 0 ? (
                <tr>
                  <td colSpan="5" className="p-6 text-center text-body-sm text-on-surface-variant">No documents found in registry.</td>
                </tr>
              ) : (
                documents.map(doc => (
                  <tr key={doc.doc_id} className="border-b border-outline-variant last:border-0 transition-colors hover:bg-surface-container-low">
                    <td className="p-3 text-body-sm text-on-surface sm:px-4">{doc.filename}</td>
                    <td className="p-3 sm:px-4">
                      <span className="rounded-md bg-tertiary-container px-2 py-0.5 text-label-sm text-on-tertiary-container">{doc.source_authority}</span>
                    </td>
                    <td className="tabular p-3 text-body-sm text-on-surface sm:px-4">{doc.chunk_count}</td>
                    <td className="p-3 text-body-sm text-on-surface sm:px-4">{new Date(doc.upload_date).toLocaleDateString()}</td>
                    <td className="p-3 sm:px-4">
                      <span className={`rounded-md px-2 py-0.5 text-label-sm ${doc.status === 'complete' ? 'bg-self-care-container text-self-care' : 'bg-error-container text-on-error-container'}`}>
                        {doc.status.charAt(0).toUpperCase() + doc.status.slice(1)}
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
