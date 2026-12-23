/** Types and fetch helpers for the FastAPI backend. */
import { useEffect, useState } from 'react'

export type ViolationKind = 'miss' | 'touchdown_speed' | 'out_of_propellant' | 'not_landed'

export interface RunRow {
  run_id: string
  guidance: string
  seed: number
  n_cases: number
  violating_cases: number
  description: string
}
export interface Spread { p50: number; p95: number; p99: number; max: number }
export interface Ellipse {
  center_x_m: number
  center_y_m: number
  semi_major_m: number
  semi_minor_m: number
  angle_deg: number
  containment: number
  containment_gaussian: number
}
export type SpreadMetric = 'miss_m' | 'touchdown_mps' | 'fuel_kg' | 'flight_time_s' | 'max_tilt_deg'
export interface Summary extends Record<SpreadMetric, Spread> {
  n_cases: number
  landed_pct: number
  limits: { miss_m: number; touchdown_mps: number }
  ellipse: Ellipse
  violating_cases: number
  violations: Record<ViolationKind, number>
}
export interface InputSpec { dist: string; mean?: number; sigma?: number; low?: number; high?: number }
export interface RunConfig {
  seed: number
  cases: number
  guidance: string
  latin_hypercube: boolean
  description: string
  inputs: Record<string, InputSpec>
}
export interface RunDetail { config: RunConfig; summary: Summary }
export interface Touchdowns {
  case_id: number[]
  touch_x_m: number[]
  touch_y_m: number[]
  miss_m: number[]
  touchdown_mps: number[]
  fuel_kg: number[]
}
/** One row of the case table: twelve inputs, the outputs, and one v_* flag per limit. */
export type CaseRow = Record<string, number | boolean> & { case_id: number }
export interface Flight { case_id: number; flagged: boolean; t_end: number; x: number[]; y: number[]; z: number[] }
export interface Fan { every_s: number; first_n: number; flights: Flight[] }
export interface Trajectory {
  case_id: number
  thrust_limits_n: [number, number]
  t: number[]; x: number[]; y: number[]; z: number[]
  vx: number[]; vy: number[]; vz: number[]; mass: number[]
  tx: number[]; ty: number[]; tz: number[]
}
export interface SobolRow { input: string; s1: number; s1_conf: number; st: number; st_conf: number }
export type SobolTarget = 'log10_miss' | 'fuel_kg' | 'miss_m'
export interface Sensitivity {
  simulations: number
  targets: Record<SobolTarget, { indices: SobolRow[]; s1_sum: number; settled: boolean }>
}
export interface Comparison {
  a: RunDetail & { run_id: string }
  b: RunDetail & { run_id: string }
  changed: { setting: string; a: unknown; b: unknown }[]
  delta: Record<SpreadMetric, Spread>
}
export interface Interval { estimate: number; ci_low: number; ci_high: number; half_width_pct: number }
export interface Convergence {
  config: string
  target_half_width_pct: number
  enough_cases: number | null
  rows: ({ n: number } & Record<'semi_major_m' | 'semi_minor_m' | 'miss_p95_m', Interval>)[]
}
export interface RuleScore {
  failures: number
  failures_matched: number
  failures_matched_pct: number
  failure_rate_when_matched_pct: number
  failure_rate_overall_pct: number
  rules: { text: string; cases: number; failures: number }[]
}
export interface FailureRules { config: string; fit: RuleScore; unseen: RuleScore }
export interface GuidanceStudy {
  cases: number
  pdg_cost_ratio: number
  laws: Record<'zemzev' | 'pdg', Record<SpreadMetric, Spread> & {
    violating_cases: number
    wall_ms_per_case_one_core: number
  }>
}
export interface InputLabel { name: string; label: string; unit: string }

async function get<T>(path: string, signal: AbortSignal): Promise<T> {
  let res: Response
  try {
    res = await fetch(`/api${path}`, { signal })
  } catch (err) {
    if (signal.aborted) throw err
    throw new Error('The API is not answering. Start it with: uvicorn api.main:app')
  }
  if (!res.ok) {
    const body: { detail?: unknown } | null = await res.json().catch(() => null)
    throw new Error(typeof body?.detail === 'string' ? body.detail : `The API answered with status ${res.status}.`)
  }
  return res.json()
}

export interface Loaded<T> { data: T | null; error: string | null; loading: boolean }

/** Fetch `path`, or nothing when it is null. Old data stays on screen until the new data arrives. */
export function useApi<T>(path: string | null): Loaded<T> {
  const [state, setState] = useState<{ path: string | null; data: T | null; error: string | null }>(
    { path: null, data: null, error: null })
  useEffect(() => {
    if (path === null) return
    const abort = new AbortController()
    get<T>(path, abort.signal).then(
      (data) => setState({ path, data, error: null }),
      (err: Error) => { if (!abort.signal.aborted) setState({ path, data: null, error: err.message }) },
    )
    return () => abort.abort()
  }, [path])
  if (path === null) return { data: null, error: null, loading: false }
  const loading = state.path !== path
  return { data: state.data, error: loading ? null : state.error, loading }
}
