/** Two studies from results/: how many cases are enough, and how the two guidance laws compare. */
import { useState } from 'react'
import { useApi, type Convergence, type GuidanceStudy } from './api.ts'
import { casesText, fixed, GUIDANCE_LABELS, int, METRICS } from './format.ts'
import { LineChart } from './LineChart.tsx'
import { Status } from './ui.tsx'

const CURVES = [
  { key: 'semi_major_m', title: 'Ellipse, long half-axis (cm)' },
  { key: 'semi_minor_m', title: 'Ellipse, short half-axis (cm)' },
  { key: 'miss_p95_m', title: '95th percentile miss (cm)' },
] as const

export function ConfidenceView() {
  const conv = useApi<Convergence>('/studies/convergence')
  const laws = useApi<GuidanceStudy>('/studies/guidance_comparison')
  const [hover, setHover] = useState<number | null>(null)
  const c = conv.data, g = laws.data
  const cm = (v: number) => `${fixed(v, 2)} cm`
  return (
    <>
      <section className="panel" aria-labelledby="enough-title">
        <header className="panel-head"><h2 id="enough-title">How many cases are enough?</h2></header>
        <Status error={conv.error} loading={conv.loading} what="the convergence study" />
        {c && (
          <>
            <p className="lede">
              {c.enough_cases
                ? `It takes ${int(c.enough_cases)} cases before all three estimates have a 95% interval within ${c.target_half_width_pct}%.`
                : `Even ${int(c.rows.at(-1)!.n)} cases do not bring all three estimates within ${c.target_half_width_pct}%.`}
              {' '}The long axis is the slow one, because it depends on a few far-out landings. The 95th percentile
              miss is already within {fixed(c.rows.find((r) => r.n === 10_000)?.miss_p95_m.half_width_pct ?? NaN, 1)}% at
              10,000 cases.
            </p>
            <div className="trio">
              {CURVES.map(({ key, title }) => (
                <LineChart key={key} title={title} logX dots height={220} hover={hover} onHover={setHover}
                  x={c.rows.map((r) => r.n)} y={c.rows.map((r) => r[key].estimate * 100)}
                  band={{ low: c.rows.map((r) => r[key].ci_low * 100), high: c.rows.map((r) => r[key].ci_high * 100) }}
                  xLabel="Cases in the run" yFormat={cm} xFormat={casesText} />
              ))}
            </div>
            <p className="hint">Line: estimate from the first N cases of the {c.config} run. Shaded: 95% bootstrap interval.</p>
            <details>
              <summary>Show the numbers</summary>
              <div className="table-wrap">
                <table>
                  <caption>Estimate and half-width of the 95% interval</caption>
                  <thead><tr><th scope="col">Cases</th>{CURVES.map((k) => <th key={k.key} scope="col">{k.title}</th>)}</tr></thead>
                  <tbody>
                    {c.rows.map((r) => (
                      <tr key={r.n}>
                        <th scope="row">{int(r.n)}</th>
                        {CURVES.map(({ key }) => (
                          <td key={key}>{fixed(r[key].estimate * 100, 2)} ± {fixed(r[key].half_width_pct, 1)}%</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          </>
        )}
      </section>
      <section className="panel" aria-labelledby="laws-title">
        <header className="panel-head"><h2 id="laws-title">Two guidance laws on the same cases</h2></header>
        <Status error={laws.error} loading={laws.loading} what="the guidance comparison" />
        {g && (
          <>
            <p className="lede">
              Both laws flew the same {int(g.cases)} dispersed cases. Convex guidance takes
              about {int(Number(g.pdg_cost_ratio.toPrecision(2)))} times longer to compute per case.
            </p>
            <div className="table-wrap">
              <table>
                <caption>Median and 95th percentile</caption>
                <thead>
                  <tr><th scope="col" rowSpan={2}>Output</th>
                    {(['zemzev', 'pdg'] as const).map((k) => <th key={k} scope="colgroup" colSpan={2}>{GUIDANCE_LABELS[k]}</th>)}</tr>
                  <tr>{['a', 'b'].flatMap((k) => [<th key={`${k}50`} scope="col">Median</th>, <th key={`${k}95`} scope="col">95%</th>])}</tr>
                </thead>
                <tbody>
                  {METRICS.map((m) => (
                    <tr key={m.key}>
                      <th scope="row">{m.label}</th>
                      {(['zemzev', 'pdg'] as const).flatMap((k) => (['p50', 'p95'] as const).map((q) => (
                        <td key={k + q}>{m.show(g.laws[k][m.key][q])}</td>
                      )))}
                    </tr>
                  ))}
                  <tr><th scope="row">Cases that broke a limit</th>
                    {(['zemzev', 'pdg'] as const).map((k) => <td key={k} colSpan={2}>{int(g.laws[k].violating_cases)}</td>)}</tr>
                  <tr><th scope="row">Compute time per case, one core</th>
                    {(['zemzev', 'pdg'] as const).map((k) => {
                      const ms = g.laws[k].wall_ms_per_case_one_core
                      return <td key={k} colSpan={2}>{ms > 100 ? `${fixed(ms / 1000, 2)} s` : `${fixed(ms, 3)} ms`}</td>
                    })}</tr>
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
    </>
  )
}
