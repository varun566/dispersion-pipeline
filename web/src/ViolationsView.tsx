import { useState } from 'react'
import { useApi, type CaseRow, type FailureRules, type RunDetail, type ViolationKind } from './api.ts'
import { fixed, int, metres, VIOLATION_KINDS, VIOLATION_LABELS } from './format.ts'
import { CrossIcon, Status } from './ui.tsx'

const PAGE = 12

export function ViolationTags({ row }: { row: CaseRow }) {
  const broken = VIOLATION_KINDS.filter((k) => row[`v_${k}`])
  if (!broken.length) return <span className="ok-text">Inside all limits</span>
  return <ul className="tags">{broken.map((k) => <li key={k}><CrossIcon />{VIOLATION_LABELS[k]}</li>)}</ul>
}

export function ViolationsView({ runId, run, onPick }: {
  runId: string
  run: RunDetail
  onPick: (caseId: number) => void
}) {
  const [kind, setKind] = useState<ViolationKind | ''>('')
  const [minMiss, setMinMiss] = useState('0')
  const [page, setPage] = useState(0)
  const min = Number(minMiss)
  const minOk = minMiss.trim() !== '' && Number.isFinite(min) && min >= 0
  const { data, error, loading } = useApi<{ total: number; rows: CaseRow[] }>(minOk
    ? `/runs/${runId}/violations?limit=${PAGE}&offset=${page * PAGE}&min_miss=${min}${kind ? `&kind=${kind}` : ''}`
    : null)
  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / PAGE))
  const { summary } = run

  return (
    <section className="split" aria-labelledby="violations-title">
      <div className="panel">
        <header className="panel-head"><h2 id="violations-title">Cases that broke a limit</h2></header>
        <div className="filters">
          <label>
            <span>Broken limit</span>
            <select value={kind} onChange={(e) => { setKind(e.target.value as ViolationKind | ''); setPage(0) }}>
              <option value="">Any ({int(summary.violating_cases)} cases)</option>
              {VIOLATION_KINDS.map((k) => (
                <option key={k} value={k}>{VIOLATION_LABELS[k]} ({int(summary.violations[k])})</option>
              ))}
            </select>
          </label>
          <label>
            <span>Miss of at least (m)</span>
            <input type="number" min={0} step={0.1} value={minMiss} aria-invalid={!minOk}
              onChange={(e) => { setMinMiss(e.target.value); setPage(0) }} />
          </label>
        </div>
        {!minOk && <p className="notice" role="alert">Enter a miss distance of zero or more.</p>}
        <Status error={error} loading={loading && !data} what="flagged cases" />
        {data && data.total === 0 && (
          <p className="empty">
            {summary.violating_cases === 0
              ? `All ${int(summary.n_cases)} cases stayed inside every limit.`
              : 'No case matches these filters.'}
          </p>
        )}
        {data && data.total > 0 && (
          <>
            <div className="table-wrap" aria-busy={loading}>
              <table className="flagged">
                <caption>{int(data.total)} matching {data.total === 1 ? 'case' : 'cases'}, worst miss first</caption>
                <thead>
                  <tr><th scope="col">Case</th><th scope="col">Broken limits</th><th scope="col">Miss</th>
                    <th scope="col">Speed</th><th scope="col">Start mass</th><th scope="col">Wind</th></tr>
                </thead>
                <tbody>
                  {data.rows.map((r) => (
                    <tr key={r.case_id}>
                      <th scope="row">
                        <button type="button" className="link" onClick={() => onPick(r.case_id)}
                          aria-label={`Open case ${r.case_id}`}>{r.case_id}</button>
                      </th>
                      <td className="left"><ViolationTags row={r} /></td>
                      <td>{metres(r.miss_m as number)}</td>
                      <td>{fixed(r.touchdown_mps as number, 2)} m/s</td>
                      <td>{int(r.mass_kg as number)} kg</td>
                      <td>{fixed(Math.hypot(r.wind_e_mps as number, r.wind_n_mps as number), 1)} m/s</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <nav className="pager" aria-label="Pages of flagged cases">
              <button type="button" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
              <span aria-live="polite">Page {page + 1} of {pages}</span>
              <button type="button" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>Next</button>
            </nav>
          </>
        )}
      </div>
      <Rules runId={runId} none={summary.violating_cases === 0} />
    </section>
  )
}

function Rules({ runId, none }: { runId: string; none: boolean }) {
  const { data, error, loading } = useApi<FailureRules>('/studies/failure_rules')
  if (none) {
    return (
      <div className="aside">
        <h2>What makes a landing fail</h2>
        <p>Nothing failed in this run, so there is nothing to explain. Open the stress run to see failure rules.</p>
      </div>
    )
  }
  return (
    <div className="aside">
      <h2>What makes a landing fail</h2>
      <Status error={error} loading={loading} what="failure rules" />
      {data && data.config !== runId && <p>The failure rules were fitted to the run {data.config}, not to this one.</p>}
      {data && data.config === runId && (
        <>
          <p>
            A small decision tree found {data.fit.rules.length} patterns.
            Together they match {fixed(data.fit.failures_matched_pct, 0)}% of the failures here, and{' '}
            {fixed(data.unseen.failures_matched_pct, 0)}% in a second run the tree never saw.
          </p>
          <ol className="rules">
            {data.fit.rules.map((r) => (
              <li key={r.text}>
                <p>{r.text.charAt(0).toUpperCase() + r.text.slice(1)}</p>
                <div className="meter" aria-hidden="true"><i style={{ width: `${(100 * r.failures) / r.cases}%` }} /></div>
                <small>{int(r.failures)} of {int(r.cases)} matching cases failed ({fixed((100 * r.failures) / r.cases, 0)}%)</small>
              </li>
            ))}
          </ol>
          <p className="hint">
            A match means higher risk, not certain failure. The failure rate over the whole run
            is {fixed(data.fit.failure_rate_overall_pct, 1)}%.
          </p>
        </>
      )}
    </div>
  )
}
