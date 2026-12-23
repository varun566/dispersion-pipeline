import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  useApi, type CaseRow, type Fan, type InputLabel, type RunDetail, type RunRow, type Touchdowns, type Trajectory,
} from './api.ts'
import { CaseView } from './CaseView.tsx'
import { CompareView } from './CompareView.tsx'
import { ConfidenceView } from './ConfidenceView.tsx'
import { DriversView } from './DriversView.tsx'
import { FlightScene } from './FlightScene.tsx'
import { fixed, GUIDANCE_LABELS, int, metres, toFlight, VIOLATION_KINDS } from './format.ts'
import { OverviewView } from './OverviewView.tsx'
import { Status } from './ui.tsx'
import { ViolationsView } from './ViolationsView.tsx'

const VIEWS = {
  touchdowns: 'Touchdowns', violations: 'Violations', drivers: 'Drivers', compare: 'Compare', case: 'Single case',
  confidence: 'Confidence',
}
type View = keyof typeof VIEWS
interface Place { run: string | null; view: View; case: number; other: string | null }

/** The address bar holds the whole state, so a view can be bookmarked or shared. */
function readPlace(): Place {
  const q = new URLSearchParams(location.search)
  const view = q.get('view') ?? ''
  return {
    run: q.get('run'), other: q.get('with'), view: view in VIEWS ? (view as View) : 'touchdowns',
    case: /^\d+$/.test(q.get('case') ?? '') ? Number(q.get('case')) : 0,
  }
}

function usePlace(): [Place, (change: Partial<Place>) => void] {
  const [place, setPlace] = useState(readPlace)
  useEffect(() => {
    const back = () => setPlace(readPlace())
    addEventListener('popstate', back)
    return () => removeEventListener('popstate', back)
  }, [])
  const go = useCallback((change: Partial<Place>) => {
    const next = { ...readPlace(), ...change }
    const q = new URLSearchParams()
    if (next.run) q.set('run', next.run)
    q.set('view', next.view)
    if (next.view === 'case') q.set('case', String(next.case))
    if (next.view === 'compare' && next.other) q.set('with', next.other)
    history.pushState(null, '', `?${q}`)
    setPlace(next)
  }, [])
  return [place, go]
}

function useTheme(): ['light' | 'dark', () => void] {
  const [theme, setTheme] = useState<'light' | 'dark'>(() => {
    const saved = localStorage.getItem('theme')
    if (saved === 'light' || saved === 'dark') return saved
    return matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
  })
  useEffect(() => { document.documentElement.dataset.theme = theme }, [theme])
  return [theme, () => {
    const next = theme === 'light' ? 'dark' : 'light'
    localStorage.setItem('theme', next)
    setTheme(next)
  }]
}

function headline(run: RunDetail): string {
  const { n_cases: n, violating_cases: bad } = run.summary
  return bad === 0 ? `${int(n)} landings, none outside limits` : `${int(n)} landings, ${int(bad)} outside limits`
}

export default function App() {
  const [place, go] = usePlace()
  const [theme, flipTheme] = useTheme()
  const runs = useApi<RunRow[]>('/runs')
  const labels = useApi<InputLabel[]>('/inputs')
  const known = runs.data?.some((r) => r.run_id === place.run)
  const runId = (known ? place.run : (runs.data?.find((r) => r.run_id === 'nominal') ?? runs.data?.[0])?.run_id) ?? null
  const base = runId && `/runs/${runId}`
  const detail = useApi<RunDetail>(base && `${base}/summary`)
  const points = useApi<Touchdowns>(base && `${base}/touchdowns`)
  const fan = useApi<Fan>(base && `${base}/fan`)
  const onCase = place.view === 'case' && base
  const row = useApi<CaseRow>(onCase ? `${base}/cases/${place.case}` : null)
  const path = useApi<Trajectory>(onCase ? `${base}/cases/${place.case}/trajectory` : null)

  const focus = useMemo(() => {
    if (!onCase || !path.data || !row.data || path.data.case_id !== row.data.case_id) return null
    return toFlight(path.data, VIOLATION_KINDS.some((k) => row.data![`v_${k}`]))
  }, [onCase, path.data, row.data])
  const openCase = (id: number) => go({ view: 'case', case: id })
  const run = detail.data
  const s = run?.summary

  return (
    <>
      <a className="skip" href="#main">Skip to results</a>
      <header className="hero">
        <div className="topbar">
          <p className="brand">Landing dispersions</p>
          <label>
            <span>Run</span>
            <select value={runId ?? ''} disabled={!runs.data?.length}
              onChange={(e) => go({ run: e.target.value, case: 0 })}>
              {runs.data?.map((r) => <option key={r.run_id} value={r.run_id}>{r.run_id}</option>)}
            </select>
          </label>
          <button type="button" onClick={flipTheme}>{theme === 'light' ? 'Dark theme' : 'Light theme'}</button>
        </div>
        <div className="hero-text">
          <h1>{run ? headline(run) : 'Booster landings under dispersion'}</h1>
          {run && s && (
            <>
              <p>{run.config.description}. {GUIDANCE_LABELS[run.config.guidance]} guidance, seed {run.config.seed}.</p>
              <dl>
                <div><dt>95% land within</dt><dd>{metres(s.miss_m.p95)}</dd></div>
                <div><dt>Fastest touchdown</dt><dd>{fixed(s.touchdown_mps.max, 2)} m/s</dd></div>
                <div><dt>Median propellant</dt><dd>{int(s.fuel_kg.p50)} kg</dd></div>
              </dl>
            </>
          )}
        </div>
        <FlightScene fan={fan.data} focus={focus} />
        {fan.data && (
          <p className="scene-note">
            {focus ? `Case ${int(focus.case_id)}, with the sample flights dimmed behind it.`
              : `The first ${fan.data.first_n} cases`
                + (fan.data.flights.length > fan.data.first_n ? ' and the worst failures, in red' : '')
                + '. Shown four times faster than real time. Drag to turn the view.'}
          </p>
        )}
        {fan.error && <p className="scene-note">{fan.error}</p>}
      </header>
      <nav className="tabs" aria-label="Views">
        {(Object.keys(VIEWS) as View[]).map((v) => (
          <button key={v} type="button" aria-current={place.view === v ? 'page' : undefined} onClick={() => go({ view: v })}>
            {VIEWS[v]}
            {v === 'violations' && s && s.violating_cases > 0 && <span className="count">{int(s.violating_cases)}</span>}
          </button>
        ))}
      </nav>
      <main id="main" tabIndex={-1}>
        <Status error={runs.error ?? detail.error ?? labels.error} loading={runs.loading || (detail.loading && !run)} what="the run" />
        {runs.data?.length === 0 && (
          <p className="empty">No runs yet. Create one with: python -m dispersion.orchestrate local --config configs/nominal.yaml</p>
        )}
        {run && runId && labels.data && (
          <>
            {place.view === 'touchdowns' && (points.data
              ? <OverviewView run={run} points={points.data} onPick={openCase} />
              : <Status error={points.error} loading={points.loading} what="touchdown points" />)}
            {place.view === 'violations' && <ViolationsView key={runId} runId={runId} run={run} onPick={openCase} />}
            {place.view === 'drivers' && <DriversView key={runId} runId={runId} labels={labels.data} />}
            {place.view === 'compare' && (
              <CompareView runId={runId} other={place.other} runs={runs.data ?? []} labels={labels.data}
                onOther={(other) => go({ other })} onPick={(id, c) => go({ run: id, view: 'case', case: c })} />
            )}
            {place.view === 'case' && (
              <CaseView run={run} labels={labels.data} caseId={place.case} row={row} path={path} onCase={openCase} />
            )}
            {place.view === 'confidence' && <ConfidenceView />}
          </>
        )}
      </main>
      <footer>Simulated flights of an illustrative vehicle. No real vehicle data is used.</footer>
    </>
  )
}
