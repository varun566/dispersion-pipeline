/** Top-down scatter of touchdown points with the 3-sigma ellipse and the miss limit. */
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import type { Ellipse, Touchdowns } from './api.ts'
import { fixed, int, metres, tickText, ticks } from './format.ts'
import { Tooltip } from './ui.tsx'
import { useWidth } from './useWidth.ts'

const PAD = { left: 52, right: 14, top: 14, bottom: 42 }

export function TouchdownPlot({ points, ellipse, limits, range, onPick, title, color = 'var(--series-1)' }: {
  points: Touchdowns
  ellipse: Ellipse
  limits: { miss_m: number; touchdown_mps: number }
  range: number
  onPick: (caseId: number) => void
  title: string
  color?: string
}) {
  const [frame, width] = useWidth<HTMLDivElement>()
  const canvas = useRef<HTMLCanvasElement>(null)
  const clip = useId()
  const [hover, setHover] = useState<number | null>(null)
  const size = Math.min(Math.max(width, 200), 620)
  const plot = size - PAD.left - PAD.right
  const height = plot + PAD.top + PAD.bottom
  const sx = (x: number) => PAD.left + ((x + range) / (2 * range)) * plot
  const sy = (y: number) => PAD.top + ((range - y) / (2 * range)) * plot
  const bad = useMemo(
    () => points.miss_m.map((m, i) => m > limits.miss_m || points.touchdown_mps[i]! > limits.touchdown_mps),
    [points, limits])
  const hidden = points.miss_m.filter((_, i) =>
    Math.abs(points.touch_x_m[i]!) > range || Math.abs(points.touch_y_m[i]!) > range).length

  // Ten thousand points are drawn on a canvas. Axes and shapes stay in the SVG above it.
  useEffect(() => {
    const el = canvas.current
    const ctx = el?.getContext('2d')
    if (!el || !ctx || !width) return
    const draw = () => {
      const ratio = window.devicePixelRatio || 1
      el.width = size * ratio
      el.height = height * ratio
      ctx.scale(ratio, ratio)
      ctx.beginPath()
      ctx.rect(PAD.left, PAD.top, plot, plot)
      ctx.clip()
      const style = getComputedStyle(el)
      const good = style.getPropertyValue('--dot').trim()
      const fail = style.getPropertyValue('--critical').trim()
      ctx.globalAlpha = points.case_id.length > 2000 ? 0.32 : 0.6
      ctx.fillStyle = good
      points.case_id.forEach((_, i) => {
        if (bad[i]) return
        ctx.beginPath()
        ctx.arc(sx(points.touch_x_m[i]!), sy(points.touch_y_m[i]!), 2, 0, 2 * Math.PI)
        ctx.fill()
      })
      ctx.globalAlpha = 1
      ctx.strokeStyle = fail
      ctx.lineWidth = 2
      points.case_id.forEach((_, i) => {
        if (!bad[i]) return
        const x = sx(points.touch_x_m[i]!), y = sy(points.touch_y_m[i]!)
        ctx.beginPath()
        ctx.moveTo(x - 4, y - 4); ctx.lineTo(x + 4, y + 4)
        ctx.moveTo(x + 4, y - 4); ctx.lineTo(x - 4, y + 4)
        ctx.stroke()
      })
    }
    draw()
    // Canvas colours do not follow CSS on their own, so draw again when the theme changes.
    const watch = new MutationObserver(draw)
    watch.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    return () => watch.disconnect()
  })

  const nearest = (clientX: number, clientY: number, box: DOMRect): number | null => {
    const px = clientX - box.left, py = clientY - box.top
    let best: number | null = null
    let bestD = 18 ** 2
    for (let i = 0; i < points.case_id.length; i++) {
      if (Math.abs(points.touch_x_m[i]!) > range || Math.abs(points.touch_y_m[i]!) > range) continue
      const d = (sx(points.touch_x_m[i]!) - px) ** 2 + (sy(points.touch_y_m[i]!) - py) ** 2
      if (d < bestD) { bestD = d; best = i }
    }
    return best
  }
  const marks = ticks(-range, range, size < 380 ? 4 : 6)
  const scale = plot / (2 * range)

  return (
    <div ref={frame} className="plot-frame">
      <div className="plot" style={{ width: size, height, '--dot': color } as React.CSSProperties}>
        <canvas ref={canvas} style={{ width: size, height }} aria-hidden="true" />
        <svg width={size} height={height} role="img" aria-label={title}
          onPointerMove={(e) => setHover(nearest(e.clientX, e.clientY, e.currentTarget.getBoundingClientRect()))}
          onPointerLeave={() => setHover(null)}
          onClick={(e) => {
            const i = nearest(e.clientX, e.clientY, e.currentTarget.getBoundingClientRect())
            if (i !== null) onPick(points.case_id[i]!)
          }}>
          <clipPath id={clip}><rect x={PAD.left} y={PAD.top} width={plot} height={plot} /></clipPath>
          {marks.map((t) => (
            <g key={t}>
              <line className="grid" x1={sx(t)} x2={sx(t)} y1={PAD.top} y2={PAD.top + plot} />
              <line className="grid" x1={PAD.left} x2={PAD.left + plot} y1={sy(t)} y2={sy(t)} />
              <text className="tick" x={sx(t)} y={PAD.top + plot + 16} textAnchor="middle">{tickText(t, marks)}</text>
              <text className="tick" x={PAD.left - 7} y={sy(t) + 4} textAnchor="end">{tickText(t, marks)}</text>
            </g>
          ))}
          <text className="axis" x={PAD.left + plot / 2} y={height - 6} textAnchor="middle">East of pad centre (m)</text>
          <text className="axis" transform={`translate(12 ${PAD.top + plot / 2}) rotate(-90)`} textAnchor="middle">
            North of pad centre (m)
          </text>
          <g clipPath={`url(#${clip})`}>
            <circle className="limit" cx={sx(0)} cy={sy(0)} r={limits.miss_m * scale} />
            {/* SVG y points down, so the angle changes sign. */}
            <ellipse className="ellipse" rx={ellipse.semi_major_m * scale} ry={ellipse.semi_minor_m * scale}
              transform={`translate(${sx(ellipse.center_x_m)} ${sy(ellipse.center_y_m)}) rotate(${-ellipse.angle_deg})`} />
            <path className="centre" d={`M${sx(0) - 6} ${sy(0)}h12M${sx(0)} ${sy(0) - 6}v12`} />
          </g>
          {hover !== null && (
            <circle className="hover-ring" cx={sx(points.touch_x_m[hover]!)} cy={sy(points.touch_y_m[hover]!)} r={7} />
          )}
        </svg>
        {hover !== null && (
          <Tooltip x={sx(points.touch_x_m[hover]!)} y={sy(points.touch_y_m[hover]!)} frame={size}>
            <strong>{metres(points.miss_m[hover]!)} miss</strong>
            <span>{fixed(points.touchdown_mps[hover]!, 2)} m/s at touchdown</span>
            <span>Case {int(points.case_id[hover]!)}. Click to open.</span>
          </Tooltip>
        )}
      </div>
      <ul className="legend">
        <li><i className="key dot" style={{ background: color }} />Miss and speed within limits</li>
        <li><i className="key x" />Missed or too fast</li>
        <li><i className="key oval" />3-sigma ellipse</li>
        <li><i className="key dash" />{limits.miss_m} m miss limit</li>
      </ul>
      {hidden > 0 && <p className="hint">{int(hidden)} touchdowns lie outside this view.</p>}
      {limits.miss_m > range * 1.42 && <p className="hint">The {limits.miss_m} m limit circle is larger than this view.</p>}
    </div>
  )
}
