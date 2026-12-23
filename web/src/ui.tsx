/** Small shared pieces: tooltip, loading and error states, icons, segmented control. */
import type { ReactNode } from 'react'

/** Tooltip inside a positioned chart frame. It flips to the left near the right edge. */
export function Tooltip({ x, y, frame, children }: { x: number; y: number; frame: number; children: ReactNode }) {
  const left = x > frame / 2
  return (
    <div className="tooltip" aria-hidden="true"
      style={{ top: y, left: left ? undefined : x + 14, right: left ? frame - x + 14 : undefined }}>
      {children}
    </div>
  )
}

export function Status({ error, loading, what }: { error: string | null; loading: boolean; what: string }) {
  if (error) return <p className="notice" role="alert"><WarnIcon /> {error}</p>
  if (loading) return <p className="loading" role="status">Loading {what}…</p>
  return null
}

export const WarnIcon = () => (
  <svg className="icon warn" viewBox="0 0 16 16" aria-hidden="true">
    <path d="M8 1.5 15 14H1Z" /><path className="mark" d="M8 6v4M8 11.6v.6" />
  </svg>
)
export const CrossIcon = () => (
  <svg className="icon cross" viewBox="0 0 16 16" aria-hidden="true"><path d="m3.5 3.5 9 9m0-9-9 9" /></svg>
)

/** Radio buttons drawn as one segmented control. */
export function Segmented<T extends string>({ legend, name, value, options, onChange }: {
  legend: string
  name: string
  value: T
  options: { value: T; label: string }[]
  onChange: (value: T) => void
}) {
  return (
    <fieldset className="segmented">
      <legend>{legend}</legend>
      <div>
        {options.map((o) => (
          <label key={o.value}>
            <input type="radio" name={name} checked={value === o.value} onChange={() => onChange(o.value)} />
            <span>{o.label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}
