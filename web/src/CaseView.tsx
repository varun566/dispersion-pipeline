import { useMemo, useState } from 'react'
import type { CaseRow, InputLabel, InputSpec, Loaded, RunDetail, Trajectory } from './api.ts'
import { fixed, int, METRICS, seconds } from './format.ts'
import { LineChart } from './LineChart.tsx'
import { Status } from './ui.tsx'
import { ViolationTags } from './ViolationsView.tsx'

const showInput = (v: number, unit: string) =>
  unit === 'kg' || unit === 'm' ? `${int(v)} ${unit}` : unit ? `${fixed(v, 1)} ${unit}` : fixed(v, 3)

/** Distance from the mean in sigmas. Uniform inputs have no sigma to speak of. */
function sigmas(v: number, spec: InputSpec | undefined): number | null {
  return spec?.sigma && spec.mean !== undefined ? (v - spec.mean) / spec.sigma : null
}

export function CaseView({ run, labels, caseId, row, path, onCase }: {
  run: RunDetail
  labels: InputLabel[]
  caseId: number
  row: Loaded<CaseRow>
  path: Loaded<Trajectory>
  onCase: (id: number) => void
}) {
  const [draft, setDraft] = useState(String(caseId))
  const [hover, setHover] = useState<number | null>(null)
  const [shown, setShown] = useState(caseId)
  if (shown !== caseId) {                                  // another case was opened: reset the form
    setShown(caseId)
    setDraft(String(caseId))
    setHover(null)
  }
  const last = run.config.cases - 1
  const wanted = Number(draft)
  const valid = /^\d+$/.test(draft.trim()) && wanted <= last

  const t = path.data
  const curves = useMemo(() => t && {
    speed: t.vx.map((v, i) => Math.hypot(v, t.vy[i]!, t.vz[i]!)),
    // The last sample is at touchdown, where the engine command is already gone.
    thrust: t.tx.map((v, i) => Math.hypot(v, t.ty[i]!, t.tz[i]!) / 1000).slice(0, -1),
    tilt: t.tx.map((v, i) => (Math.atan2(Math.hypot(v, t.ty[i]!), t.tz[i]!) * 180) / Math.PI).slice(0, -1),
  }, [t])
  const r = row.data
  const inputs = r ? labels.map((l) => {
    const value = r[l.name] as number
    return { ...l, value, z: sigmas(value, run.config.inputs[l.name]) }
  }) : []
  const extreme = inputs.filter((i) => i.z !== null).sort((a, b) => Math.abs(b.z!) - Math.abs(a.z!))[0]

  return (
    <section aria-labelledby="case-title">
      <div className="split">
        <div className="panel">
          <header className="panel-head">
            <h2 id="case-title">Case {int(caseId)}</h2>
            <form className="case-form" onSubmit={(e) => { e.preventDefault(); if (valid) onCase(wanted) }}>
              <button type="button" disabled={caseId <= 0} onClick={() => onCase(caseId - 1)}>Previous</button>
              <label>
                <span>Case number, 0 to {int(last)}</span>
                <input inputMode="numeric" value={draft} aria-invalid={!valid} onChange={(e) => setDraft(e.target.value)} />
              </label>
              <button type="submit" disabled={!valid}>Open</button>
              <button type="button" disabled={caseId >= last} onClick={() => onCase(caseId + 1)}>Next</button>
            </form>
          </header>
          <Status error={path.error} loading={path.loading && !t} what="the flight" />
          {t && curves && (
            <div className="strips">
              <LineChart title="Altitude (m)" x={t.t} y={t.z} xLabel="Seconds" zeroY hover={hover} onHover={setHover}
                yFormat={(v) => `${fixed(v, v < 20 ? 1 : 0)} m`} xFormat={seconds} />
              <LineChart title="Speed (m/s)" x={t.t} y={curves.speed} xLabel="Seconds" zeroY hover={hover} onHover={setHover}
                yFormat={(v) => `${fixed(v, 1)} m/s`} xFormat={seconds} />
              <LineChart title="Thrust (kN)" x={t.t.slice(0, -1)} y={curves.thrust} xLabel="Seconds" zeroY hover={hover}
                onHover={setHover} yFormat={(v) => `${int(v)} kN`} xFormat={seconds}
                limits={[{ value: t.thrust_limits_n[0] / 1000, label: 'Minimum', below: true },
                  { value: t.thrust_limits_n[1] / 1000, label: 'Maximum' }]} />
              <LineChart title="Thrust tilt (degrees)" x={t.t.slice(0, -1)} y={curves.tilt} xLabel="Seconds" zeroY hover={hover}
                onHover={setHover} yFormat={(v) => `${fixed(v, 1)}°`} xFormat={seconds}
                limits={[{ value: 25, label: 'Limit 25°' }]} />
            </div>
          )}
        </div>
        <div className="aside">
          <h2>Result</h2>
          <Status error={row.error} loading={row.loading && !r} what="the case" />
          {r && (
            <>
              <ViolationTags row={r} />
              <table>
                <caption>Outputs</caption>
                <tbody>
                  {METRICS.map((m) => (
                    <tr key={m.key}><th scope="row">{m.label}</th><td>{m.show(r[m.key] as number)}</td></tr>
                  ))}
                </tbody>
              </table>
              <h2>Inputs it was dealt</h2>
              {extreme && (
                <p>
                  The most unusual draw is {extreme.label.toLowerCase()} at {fixed(Math.abs(extreme.z!), 1)} sigma{' '}
                  {extreme.z! > 0 ? 'above' : 'below'} its mean.
                </p>
              )}
              <table className="inputs">
                <caption>Bars show the distance from the mean, up to 4 sigma</caption>
                <thead><tr><th scope="col">Input</th><th scope="col">Value</th><th scope="col">Sigma</th></tr></thead>
                <tbody>
                  {inputs.map((i) => (
                    <tr key={i.name}>
                      <th scope="row">{i.label}</th>
                      <td>{showInput(i.value, i.unit)}</td>
                      <td>
                        {i.z === null ? '–' : (
                          <span className="deviation">
                            <span className="track" aria-hidden="true">
                              <i style={{
                                left: `${50 + Math.min(i.z, 0) * 12.5}%`,
                                width: `${Math.min(Math.abs(i.z), 4) * 12.5}%`,
                              }} />
                            </span>
                            {i.z > 0 ? '+' : '−'}{fixed(Math.abs(i.z), 1)}
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </div>
      </div>
    </section>
  )
}
