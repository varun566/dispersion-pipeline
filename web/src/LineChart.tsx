/** Small line chart with an optional band, limit lines and a crosshair that sibling charts can share. */
import { tickText, ticks } from './format.ts'
import { Tooltip } from './ui.tsx'
import { useWidth } from './useWidth.ts'

export interface LineChartProps {
  title: string
  x: number[]
  y: number[]
  band?: { low: number[]; high: number[] }
  limits?: { value: number; label: string; below?: boolean }[]
  xLabel: string
  yFormat: (v: number) => string
  xFormat: (v: number) => string
  logX?: boolean
  zeroY?: boolean
  dots?: boolean
  height?: number
  hover: number | null
  onHover: (index: number | null) => void
}

export function LineChart(p: LineChartProps) {
  const [frame, width] = useWidth<HTMLDivElement>()
  const height = p.height ?? 170
  const box = { left: 54, right: 14, top: 12, bottom: 36 }
  const w = Math.max(width - box.left - box.right, 10), h = height - box.top - box.bottom
  const pos = (v: number) => (p.logX ? Math.log10(v) : v)
  const x0 = pos(p.x[0]!), x1 = pos(p.x.at(-1)!)
  const all = [...p.y, ...(p.band?.low ?? []), ...(p.band?.high ?? []), ...(p.limits ?? []).map((l) => l.value)]
  let lo = p.zeroY ? Math.min(0, ...all) : Math.min(...all)
  let hi = Math.max(...all)
  const room = (hi - lo || 1) * 0.08
  hi += room
  if (!p.zeroY) lo -= room
  const sx = (v: number) => box.left + ((pos(v) - x0) / (x1 - x0)) * w
  const sy = (v: number) => box.top + ((hi - v) / (hi - lo)) * h
  const path = (xs: number[], ys: number[]) => xs.map((v, i) => `${i ? 'L' : 'M'}${sx(v).toFixed(1)} ${sy(ys[i]!).toFixed(1)}`).join('')
  const yt = ticks(lo, hi, 4)
  const xt = p.logX ? p.x : ticks(p.x[0]!, p.x.at(-1)!, width < 420 ? 4 : 6)
  const i = p.hover

  const move = (clientX: number, rect: DOMRect) => {
    const px = clientX - rect.left
    let best = 0
    p.x.forEach((v, k) => { if (Math.abs(sx(v) - px) < Math.abs(sx(p.x[best]!) - px)) best = k })
    p.onHover(best)
  }
  return (
    <figure className="line-chart">
      <figcaption>{p.title}</figcaption>
      <div ref={frame} className="plot" style={{ height }}>
        <svg width={width} height={height} role="img" aria-label={p.title}
          onPointerMove={(e) => move(e.clientX, e.currentTarget.getBoundingClientRect())}
          onPointerLeave={() => p.onHover(null)}>
          {yt.map((t) => (
            <g key={t}>
              <line className="grid" x1={box.left} x2={box.left + w} y1={sy(t)} y2={sy(t)} />
              <text className="tick" x={box.left - 7} y={sy(t) + 4} textAnchor="end">{tickText(t, yt)}</text>
            </g>
          ))}
          {xt.map((t) => (
            <text key={t} className="tick" x={sx(t)} y={height - 20} textAnchor="middle">
              {p.logX ? (t >= 1000 ? `${t / 1000}K` : t) : tickText(t, xt)}
            </text>
          ))}
          <text className="axis" x={box.left + w / 2} y={height - 4} textAnchor="middle">{p.xLabel}</text>
          {(p.limits ?? []).map((l) => (
            <g key={l.label}>
              <line className="limit" x1={box.left} x2={box.left + w} y1={sy(l.value)} y2={sy(l.value)} />
              <text className="tick" x={box.left + w} y={sy(l.value) + (l.below ? 15 : -5)} textAnchor="end">{l.label}</text>
            </g>
          ))}
          {p.band && (
            <path className="band" d={`${path(p.x, p.band.high)}${path([...p.x].reverse(), [...p.band.low].reverse()).replace('M', 'L')}Z`} />
          )}
          <path className="series" d={path(p.x, p.y)} />
          {p.dots && p.x.map((v, k) => <circle key={v} className="point" cx={sx(v)} cy={sy(p.y[k]!)} r={4.5} />)}
          {i !== null && p.x[i] !== undefined && (
            <>
              <line className="crosshair" x1={sx(p.x[i])} x2={sx(p.x[i])} y1={box.top} y2={box.top + h} />
              <circle className="point" cx={sx(p.x[i])} cy={sy(p.y[i]!)} r={4.5} />
            </>
          )}
        </svg>
        {i !== null && p.x[i] !== undefined && (
          <Tooltip x={sx(p.x[i])} y={box.top} frame={width}>
            <strong>{p.yFormat(p.y[i]!)}</strong>
            {p.band && <span>{p.yFormat(p.band.low[i]!)} to {p.yFormat(p.band.high[i]!)}</span>}
            <span>{p.xFormat(p.x[i])}</span>
          </Tooltip>
        )}
      </div>
    </figure>
  )
}
