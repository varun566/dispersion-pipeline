import { useState } from 'react'
import type { RunDetail, Touchdowns } from './api.ts'
import { fixed, int, METRICS, metres, viewRange, type Zoom } from './format.ts'
import { TouchdownPlot } from './TouchdownPlot.tsx'
import { Segmented } from './ui.tsx'

export function OverviewView({ run, points, onPick }: {
  run: RunDetail
  points: Touchdowns
  onPick: (caseId: number) => void
}) {
  const [zoom, setZoom] = useState<Zoom>('points')
  const { summary } = run
  const e = summary.ellipse
  const outside = Math.round(summary.n_cases * (1 - e.containment))
  return (
    <section className="split" aria-labelledby="touchdowns-title">
      <div className="panel">
        <header className="panel-head">
          <h2 id="touchdowns-title">Where they touched down</h2>
          <Segmented legend="Zoom" name="zoom" value={zoom} onChange={setZoom} options={[
            { value: 'points', label: 'Touchdowns' },
            { value: 'limit', label: 'Miss limit' },
            { value: 'all', label: 'Everything' },
          ]} />
        </header>
        <TouchdownPlot points={points} ellipse={e} limits={summary.limits} onPick={onPick}
          range={viewRange(zoom, e, summary.limits.miss_m, points)}
          title={`Touchdown points of ${int(summary.n_cases)} cases around the pad centre`} />
      </div>
      <div className="aside">
        <h2>What the plot says</h2>
        <p>
          Half of the cases land within {metres(summary.miss_m.p50)} of the pad centre, and 95% land
          within {metres(summary.miss_m.p95)}. The worst case misses by {metres(summary.miss_m.max)}.
        </p>
        <p>
          The 3-sigma ellipse is {metres(2 * e.semi_major_m)} long and {metres(2 * e.semi_minor_m)} wide.
          It holds {fixed(100 * e.containment, 1)}% of the touchdowns and leaves {int(outside)} outside.
          A perfect Gaussian would put {fixed(100 * e.containment_gaussian, 1)}% inside, so the real spread
          has {e.containment < e.containment_gaussian ? 'heavier' : 'lighter'} tails.
        </p>
        <div className="table-wrap">
          <table>
            <caption>Spread over {int(summary.n_cases)} cases</caption>
            <thead>
              <tr><th scope="col">Output</th><th scope="col">Median</th><th scope="col">95%</th>
                <th scope="col">99%</th><th scope="col">Worst</th></tr>
            </thead>
            <tbody>
              {METRICS.map((m) => (
                <tr key={m.key}>
                  <th scope="row">{m.label}</th>
                  {(['p50', 'p95', 'p99', 'max'] as const).map((q) => <td key={q}>{m.show(summary[m.key][q])}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  )
}
