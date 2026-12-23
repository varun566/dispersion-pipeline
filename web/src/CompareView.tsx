import { useState } from 'react'
import { useApi, type Comparison, type InputLabel, type InputSpec, type RunRow, type Touchdowns } from './api.ts'
import { casesText, change, fixed, GUIDANCE_LABELS, int, METRICS, viewRange, type Zoom } from './format.ts'
import { TouchdownPlot } from './TouchdownPlot.tsx'
import { Segmented, Status } from './ui.tsx'

const SETTINGS: Record<string, string> = {
  seed: 'Seed', cases: 'Cases', guidance: 'Guidance', latin_hypercube: 'Latin hypercube sampling',
}

function describe(value: unknown, unit: string): string {
  if (value !== null && typeof value === 'object') {
    const s = value as InputSpec
    const u = unit ? ` ${unit}` : ''
    if (s.dist === 'uniform') return `uniform from ${s.low} to ${s.high}${u}`
    const base = `mean ${s.mean?.toLocaleString('en-US')}, sigma ${s.sigma?.toLocaleString('en-US')}${u}`
    return s.dist === 'truncated_normal' ? `${base}, cut at ${s.low} and ${s.high}` : base
  }
  if (typeof value === 'boolean') return value ? 'on' : 'off'
  if (typeof value === 'number') return int(value)
  return GUIDANCE_LABELS[String(value)] ?? String(value)
}

export function CompareView({ runId, other, runs, labels, onOther, onPick }: {
  runId: string
  other: string | null
  runs: RunRow[]
  labels: InputLabel[]
  onOther: (id: string) => void
  onPick: (runId: string, caseId: number) => void
}) {
  const [zoom, setZoom] = useState<Zoom>('limit')
  const choices = runs.filter((r) => r.run_id !== runId)
  const b = choices.some((r) => r.run_id === other) ? other : choices[0]?.run_id ?? null
  const cmp = useApi<Comparison>(b && `/compare?a=${runId}&b=${b}`)
  const pa = useApi<Touchdowns>(`/runs/${runId}/touchdowns`)
  const pb = useApi<Touchdowns>(b && `/runs/${b}/touchdowns`)
  if (!b) return <section className="panel"><h2>Compare two runs</h2><p>Load a second run to compare it with {runId}.</p></section>

  // Ignore an answer that still belongs to the previous choice.
  const c = cmp.data?.a.run_id === runId && cmp.data.b.run_id === b ? cmp.data : null
  const range = c && pa.data && pb.data ? Math.max(
    viewRange(zoom, c.a.summary.ellipse, c.a.summary.limits.miss_m, pa.data),
    viewRange(zoom, c.b.summary.ellipse, c.b.summary.limits.miss_m, pb.data)) : 1
  const labelOf = (key: string) => {
    const input = labels.find((l) => l.name === key)
    return { text: SETTINGS[key] ?? input?.label ?? key, unit: input?.unit ?? '' }
  }

  return (
    <section aria-labelledby="compare-title">
      <div className="panel">
        <header className="panel-head">
          <h2 id="compare-title">Compare two runs</h2>
          <div className="filters">
            <label>
              <span>Compare {runId} with</span>
              <select value={b} onChange={(e) => onOther(e.target.value)}>
                {choices.map((r) => <option key={r.run_id} value={r.run_id}>{r.run_id}</option>)}
              </select>
            </label>
            <Segmented legend="Zoom" name="compare-zoom" value={zoom} onChange={setZoom} options={[
              { value: 'points', label: 'Touchdowns' },
              { value: 'limit', label: 'Miss limit' },
              { value: 'all', label: 'Everything' },
            ]} />
          </div>
        </header>
        <Status error={cmp.error ?? pa.error ?? pb.error} loading={!c || !pa.data || !pb.data} what="both runs" />
        {c && pa.data && pb.data && (
          <div className="pair">
            {[{ side: c.a, points: pa.data, color: 'var(--series-1)' },
              { side: c.b, points: pb.data, color: 'var(--series-2)' }].map(({ side, points, color }) => (
              <div key={side.run_id}>
                <h3><i className="key dot" style={{ background: color }} />{side.run_id}</h3>
                <p className="hint">
                  {int(side.summary.violating_cases)} of {int(side.summary.n_cases)} cases broke a limit
                </p>
                <TouchdownPlot points={points} ellipse={side.summary.ellipse} limits={side.summary.limits} range={range}
                  color={color} onPick={(id) => onPick(side.run_id, id)}
                  title={`Touchdown points of the run ${side.run_id}, drawn at the same scale as the other run`} />
              </div>
            ))}
          </div>
        )}
      </div>
      {c && (
        <div className="split even">
          <div className="aside">
            <h2>Results</h2>
            <div className="table-wrap">
              <table>
                <caption>95th percentile and worst case</caption>
                <thead>
                  <tr><th scope="col">Output</th><th scope="col">{c.a.run_id}</th><th scope="col">{c.b.run_id}</th>
                    <th scope="col">Change</th></tr>
                </thead>
                <tbody>
                  {METRICS.flatMap((m) => (['p95', 'max'] as const).map((q) => {
                    const d = c.delta[m.key][q]
                    return (
                      <tr key={m.key + q}>
                        <th scope="row">{m.label}, {q === 'p95' ? '95%' : 'worst'}</th>
                        <td>{m.show(c.a.summary[m.key][q])}</td>
                        <td>{m.show(c.b.summary[m.key][q])}</td>
                        <td>{change(d, m.show)}</td>
                      </tr>
                    )
                  }))}
                  <tr>
                    <th scope="row">Cases that broke a limit</th>
                    {[c.a, c.b].map((s) => (
                      <td key={s.run_id}>{fixed((100 * s.summary.violating_cases) / s.summary.n_cases, 2)}%</td>
                    ))}
                    <td>{change(c.b.summary.violating_cases - c.a.summary.violating_cases, casesText)}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
          <div className="aside">
            <h2>What changed between them</h2>
            {c.changed.length === 0 ? <p>Both runs use the same settings.</p> : (
              <div className="table-wrap">
                <table className="words">
                  <caption>{c.changed.length} settings differ</caption>
                  <thead><tr><th scope="col">Setting</th><th scope="col">{c.a.run_id}</th><th scope="col">{c.b.run_id}</th></tr></thead>
                  <tbody>
                    {c.changed.map((row) => {
                      const { text, unit } = labelOf(row.setting)
                      return (
                        <tr key={row.setting}>
                          <th scope="row">{text}</th><td>{describe(row.a, unit)}</td><td>{describe(row.b, unit)}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  )
}
