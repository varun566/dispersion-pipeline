import type { Ellipse, Flight, SpreadMetric, Touchdowns, Trajectory, ViolationKind } from './api.ts'

export const int = (v: number) => Math.round(v).toLocaleString('en-US')
export const fixed = (v: number, digits: number) =>
  v.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })

/** Metres, switching to centimetres when that reads better. */
export const metres = (v: number) => (Math.abs(v) < 1 ? `${fixed(v * 100, 1)} cm` : `${fixed(v, 2)} m`)

export const METRICS: { key: SpreadMetric; label: string; show: (v: number) => string }[] = [
  { key: 'miss_m', label: 'Miss distance', show: metres },
  { key: 'touchdown_mps', label: 'Touchdown speed', show: (v) => `${fixed(v, 2)} m/s` },
  { key: 'fuel_kg', label: 'Propellant used', show: (v) => `${int(v)} kg` },
  { key: 'flight_time_s', label: 'Flight time', show: (v) => `${fixed(v, 1)} s` },
  { key: 'max_tilt_deg', label: 'Largest tilt', show: (v) => `${fixed(v, 1)}°` },
]

export const VIOLATION_LABELS: Record<ViolationKind, string> = {
  miss: 'Missed the pad',
  touchdown_speed: 'Landed too fast',
  out_of_propellant: 'Ran out of propellant',
  not_landed: 'Did not land',
}
export const VIOLATION_KINDS = Object.keys(VIOLATION_LABELS) as ViolationKind[]

export const GUIDANCE_LABELS: Record<string, string> = { zemzev: 'ZEM/ZEV', pdg: 'Convex PDG' }

/** A signed change, with no sign when it rounds to zero. */
export function change(v: number, show: (v: number) => string): string {
  const text = show(Math.abs(v))
  if (!/[1-9]/.test(text)) return text
  return (v > 0 ? '+' : '−') + text
}

/** Round tick positions covering [low, high]. */
export function ticks(low: number, high: number, count = 5): number[] {
  const raw = (high - low) / count
  const power = 10 ** Math.floor(Math.log10(raw))
  const step = ([1, 2, 2.5, 5, 10].find((m) => m * power >= raw) ?? 10) * power
  const out: number[] = []
  for (let i = Math.ceil(low / step - 1e-9); i * step <= high + step * 1e-9; i++) out.push(i * step)
  return out
}
/** Tick text with just enough decimals for the step. */
export function tickText(value: number, all: number[]): string {
  const step = Math.abs((all[1] ?? 1) - (all[0] ?? 0)) || 1
  let digits = 0
  while (digits < 6 && Math.abs(step * 10 ** digits - Math.round(step * 10 ** digits)) > 1e-6) digits++
  return fixed(Object.is(value, -0) || Math.abs(value) < step * 1e-6 ? 0 : value, digits)
}

export const seconds = (v: number) => `${fixed(v, 1)} s after burn start`
export const casesText = (v: number) => `${int(v)} cases`

/** Turn a detailed single-case history into the light format used for the fan of flights. */
export function toFlight(t: Trajectory, flagged: boolean): Flight {
  return { case_id: t.case_id, flagged, t_end: t.t[t.t.length - 1]!, x: t.x, y: t.y, z: t.z }
}

export type Zoom = 'points' | 'limit' | 'all'

/** Half-width of the view in metres. */
export function viewRange(zoom: Zoom, ellipse: Ellipse, limit: number, points: Touchdowns): number {
  const spread = Math.hypot(ellipse.center_x_m, ellipse.center_y_m) + ellipse.semi_major_m
  if (zoom === 'points') {
    // The middle 99.5% of the points. A covariance ellipse can be far wider when a few cases crash.
    const sorted = Float64Array.from(points.miss_m).sort()
    return Math.max(sorted[Math.floor((sorted.length - 1) * 0.995)] ?? 0, 0.02) * 1.25
  }
  if (zoom === 'limit') return Math.max(limit, spread) * 1.15
  return Math.max(limit, spread, ...points.miss_m) * 1.08
}
