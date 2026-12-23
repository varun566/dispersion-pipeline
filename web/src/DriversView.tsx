/** Sobol indices: which dispersed input moves the result. */
import { useState } from 'react'
import { useApi, type InputLabel, type Sensitivity, type SobolTarget } from './api.ts'
import { fixed, int, ticks } from './format.ts'
import { Segmented, Status, Tooltip, WarnIcon } from './ui.tsx'
import { useWidth } from './useWidth.ts'

const TARGETS: { value: SobolTarget; label: string }[] = [
  { value: 'log10_miss', label: 'Typical miss' },
  { value: 'fuel_kg', label: 'Propellant' },
  { value: 'miss_m', label: 'Raw miss' },
]
const ROW = 34

export function DriversView({ runId, labels }: { runId: string; labels: InputLabel[] }) {
  const [target, setTarget] = useState<SobolTarget>('log10_miss')
  const { data, error, loading } = useApi<Sensitivity>(`/runs/${runId}/sensitivity`)
  const study = data?.targets[target]
  const nameOf = (key: string) => labels.find((l) => l.name === key)?.label ?? key
  const [first, second] = study?.indices ?? []
  const what = target === 'fuel_kg' ? 'propellant use' : 'miss distance'

  return (
    <section className="split" aria-labelledby="drivers-title">
      <div className="panel">
        <header className="panel-head">
          <h2 id="drivers-title">What drives the spread</h2>
          <Segmented legend="Output" name="target" value={target} options={TARGETS} onChange={setTarget} />
        </header>
        <Status error={error} loading={loading && !data} what="the sensitivity study" />
        {study && <SobolChart rows={study.indices.map((r) => ({ ...r, label: nameOf(r.input) }))} what={what} />}
      </div>
      {study && first && second && (
        <div className="aside">
          <h2>How to read it</h2>
          {!study.settled && (
            <p className="notice">
              <WarnIcon /> These values have not settled. A few crashes hold most of the variance, so the ranking can
              change from sample to sample. Use “Typical miss” instead.
            </p>
          )}
          <p>
            {nameOf(first.input)} matters most for {what}. With its interactions it accounts for{' '}
            {fixed(100 * first.st, 0)}% of the variance. {nameOf(second.input)} comes second
            with {fixed(100 * second.st, 0)}%.
          </p>
          <p>
            The first part of each bar is what an input does alone. The second part is what it adds in combination with
            other inputs. Shared interactions are counted once for each input, so the bars can add up to more than 100%.
          </p>
          {target === 'log10_miss' && (
            <p>“Typical miss” is the logarithm of the miss. It stops a handful of crashes from hiding everything else.</p>
          )}
          <details>
            <summary>Show the numbers</summary>
            <div className="table-wrap">
              <table>
                <caption>{int(data.simulations)} simulations, with 95% half-widths</caption>
                <thead><tr><th scope="col">Input</th><th scope="col">Alone</th><th scope="col">Total</th></tr></thead>
                <tbody>
                  {study.indices.map((r) => (
                    <tr key={r.input}>
                      <th scope="row">{nameOf(r.input)}</th>
                      <td>{fixed(r.s1, 3)} ± {fixed(r.s1_conf, 3)}</td>
                      <td>{fixed(r.st, 3)} ± {fixed(r.st_conf, 3)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </div>
      )}
    </section>
  )
}

interface BarRow { input: string; label: string; s1: number; s1_conf: number; st: number; st_conf: number }

function SobolChart({ rows, what }: { rows: BarRow[]; what: string }) {
  const [frame, width] = useWidth<HTMLDivElement>()
  const [hover, setHover] = useState<number | null>(null)
  const left = width < 520 ? 128 : 178
  const top = Math.max(...rows.map((r) => r.st + r.st_conf), 0.1)
  const max = Math.min(Math.ceil(top * 10) / 10, 1.5)
  const x = (v: number) => left + (Math.min(Math.max(v, 0), max) / max) * Math.max(width - left - 52, 10)
  const height = rows.length * ROW + 40
  const marks = ticks(0, 100 * max, width < 520 ? 3 : 5).map((t) => t / 100)
  const active = hover === null ? null : rows[hover]!
  return (
    <div ref={frame} className="plot-frame">
      <div className="plot" style={{ width, height }}>
        <svg width={width} height={height} role="img"
          aria-label={`Share of the variance in ${what} for each input. The numbers are in the table under “Show the numbers”.`}
          onPointerLeave={() => setHover(null)}>
          {marks.map((m) => (
            <g key={m}>
              <line className="grid" x1={x(m)} x2={x(m)} y1={0} y2={height - 34} />
              <text className="tick" x={x(m)} y={height - 18} textAnchor="middle">{fixed(100 * m, 0)}%</text>
            </g>
          ))}
          {rows.map((r, i) => {
            const alone = Math.min(Math.max(r.s1, 0), r.st)
            const y = i * ROW + 8
            const aloneEnd = x(alone), end = x(r.st)
            return (
              <g key={r.input} onPointerEnter={() => setHover(i)}>
                <rect className={hover === i ? 'row-hit on' : 'row-hit'} x={0} y={i * ROW} width={width} height={ROW} />
                <text className="row-label" x={left - 10} y={y + 13} textAnchor="end">{r.label}</text>
                <rect x={left} y={y} width={Math.max(aloneEnd - left, 0)} height={18} fill="var(--series-1)" />
                {end - aloneEnd > 3 && (
                  <path fill="var(--series-2)" d={`M${aloneEnd + 2} ${y}H${end - 3}q3 0 3 3v12q0 3-3 3H${aloneEnd + 2}Z`} />
                )}
                <path className="whisker" d={`M${x(r.st - r.st_conf)} ${y + 9}H${x(r.st + r.st_conf)}`} />
                <text className="value" x={x(r.st + r.st_conf) + 7} y={y + 13}>{fixed(100 * r.st, 0)}%</text>
              </g>
            )
          })}
          <line className="base" x1={left} x2={left} y1={0} y2={height - 34} />
        </svg>
        {active && hover !== null && (
          <Tooltip x={x(active.st)} y={hover * ROW + 4} frame={width}>
            <strong>{fixed(100 * active.st, 1)}% in total</strong>
            <span>{fixed(100 * active.s1, 1)}% alone</span>
            <span>95% interval ±{fixed(100 * active.st_conf, 1)} points</span>
          </Tooltip>
        )}
      </div>
      <ul className="legend">
        <li><i className="key bar" style={{ background: 'var(--series-1)' }} />Alone</li>
        <li><i className="key bar" style={{ background: 'var(--series-2)' }} />In combination</li>
        <li><i className="key line" />95% interval of the total</li>
      </ul>
    </div>
  )
}
