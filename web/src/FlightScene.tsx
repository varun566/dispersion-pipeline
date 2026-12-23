/**
 * Dusk view of real flights coming down to the pad, drawn on a 2-D canvas with a small
 * perspective camera. Every path is a case of the run, flown again from its stored inputs.
 */
import { useEffect, useRef, useState } from 'react'
import type { Fan, Flight } from './api.ts'
import { fixed, int } from './format.ts'
import { useWidth } from './useWidth.ts'

const SPEED = 4                    // flight seconds per real second
const EYE_DISTANCE = 2600          // m from the point the camera looks at
const LOOK_HEIGHT = 800            // m
const PITCH = 0.1                  // rad, looking slightly down

interface Camera { yaw: number; width: number; height: number }

/** World (east, north, up) in metres to screen pixels. Also returns the scale at that depth. */
function project(cam: Camera, x: number, y: number, z: number): [number, number, number] {
  const c = Math.cos(cam.yaw), s = Math.sin(cam.yaw)
  const right = x * c + y * s
  const away = -x * s + y * c
  const up = z - LOOK_HEIGHT
  const depth = EYE_DISTANCE + away * Math.cos(PITCH) - up * Math.sin(PITCH)
  const rise = up * Math.cos(PITCH) + away * Math.sin(PITCH)
  const scale = (cam.height * 1.13) / depth
  // On wide screens the pad sits right of centre, which leaves room for the headline.
  const middle = cam.width * (cam.width > 900 ? 0.6 : 0.5)
  return [middle + right * scale, cam.height * 0.49 - rise * scale, scale]
}

/** A flight sampled at a fixed step, with the last sample at t_end. */
function positionAt(f: Flight, step: number, t: number): [number, number, number] {
  const last = f.x.length - 1
  if (t >= f.t_end) return [f.x[last]!, f.y[last]!, f.z[last]!]
  const i = Math.min(Math.floor(t / step), last - 1)
  const span = i === last - 1 ? f.t_end - i * step : step
  const u = Math.min((t - i * step) / span, 1)
  const mix = (v: number[]) => v[i]! + (v[i + 1]! - v[i]!) * u
  return [mix(f.x), mix(f.y), mix(f.z)]
}

function drawSkyAndGround(ctx: CanvasRenderingContext2D, cam: Camera) {
  // The far edge of the plain, 1.4 km behind the pad. The camera only turns, so it never moves.
  const [padX, horizon] = project({ ...cam, yaw: 0 }, 0, 1400, 0)
  const sky = ctx.createLinearGradient(0, 0, 0, horizon)
  for (const [at, color] of [[0, '#161e4b'], [0.4, '#3a427f'], [0.68, '#7d6a9d'], [0.87, '#cc8480'], [1, '#f4b684']] as const) {
    sky.addColorStop(at, color)
  }
  ctx.fillStyle = sky
  ctx.fillRect(0, 0, cam.width, horizon + 1)
  const glow = ctx.createRadialGradient(padX * 1.25, horizon, 0, padX * 1.25, horizon, cam.height * 0.62)
  glow.addColorStop(0, 'rgba(255, 225, 170, 0.75)')
  glow.addColorStop(1, 'rgba(255, 200, 150, 0)')
  ctx.fillStyle = glow
  ctx.fillRect(0, 0, cam.width, horizon + 1)
  const ground = ctx.createLinearGradient(0, horizon, 0, cam.height)
  ground.addColorStop(0, '#5b4664')
  ground.addColorStop(1, '#262a49')
  ctx.fillStyle = ground
  ctx.fillRect(0, horizon, cam.width, cam.height - horizon)
  ctx.lineWidth = 1
  for (const radius of [100, 250, 500]) {
    ctx.strokeStyle = `rgba(255, 226, 200, ${radius === 100 ? 0.55 : 0.28})`
    ctx.beginPath()
    for (let i = 0; i <= 72; i++) {
      const a = (i / 72) * 2 * Math.PI
      const [px, py] = project(cam, radius * Math.cos(a), radius * Math.sin(a), 0)
      if (i) ctx.lineTo(px, py)
      else ctx.moveTo(px, py)
    }
    ctx.stroke()
  }
  const [px, py, s] = project(cam, 0, 0, 0)
  ctx.fillStyle = 'rgba(255, 236, 214, 0.9)'
  ctx.beginPath()
  ctx.ellipse(px, py, 26 * s, 26 * s * Math.sin(PITCH), 0, 0, 2 * Math.PI)
  ctx.fill()
}

function drawFlight(ctx: CanvasRenderingContext2D, cam: Camera, f: Flight, step: number, t: number,
  focus: boolean, dim: boolean) {
  const tEnd = Math.min(t, f.t_end)
  ctx.beginPath()
  for (let i = 0; i * step < tEnd; i++) {
    const [px, py] = project(cam, f.x[i]!, f.y[i]!, f.z[i]!)
    if (i) ctx.lineTo(px, py)
    else ctx.moveTo(px, py)
  }
  const [x, y, z] = positionAt(f, step, tEnd)
  const [hx, hy] = project(cam, x, y, z)
  ctx.lineTo(hx, hy)
  const color = f.flagged ? '255, 92, 84' : '255, 244, 230'
  ctx.strokeStyle = `rgba(${color}, ${focus ? 1 : dim ? 0.1 : f.flagged ? 0.55 : 0.3})`
  ctx.lineWidth = focus ? 3 : f.flagged ? 1.4 : 1
  ctx.stroke()
  if (dim) return
  if (t < f.t_end) {                                       // booster with a short flame below it
    ctx.fillStyle = `rgb(${color})`
    ctx.beginPath()
    ctx.arc(hx, hy, focus ? 4.5 : 2, 0, 2 * Math.PI)
    ctx.fill()
    ctx.strokeStyle = 'rgba(255, 176, 92, 0.9)'
    ctx.lineWidth = focus ? 3 : 1.5
    ctx.beginPath()
    ctx.moveTo(hx, hy + 2)
    ctx.lineTo(hx, hy + (focus ? 18 : 8))
    ctx.stroke()
  } else if (f.flagged) {                                  // failed landings end in a cross
    ctx.strokeStyle = `rgb(${color})`
    ctx.lineWidth = 2
    ctx.beginPath()
    ctx.moveTo(hx - 4, hy - 4); ctx.lineTo(hx + 4, hy + 4)
    ctx.moveTo(hx + 4, hy - 4); ctx.lineTo(hx - 4, hy + 4)
    ctx.stroke()
  }
}

export function FlightScene({ fan, focus }: { fan: Fan | null; focus: Flight | null }) {
  const [frame, width] = useWidth<HTMLDivElement>()
  const canvas = useRef<HTMLCanvasElement>(null)
  const [reduced] = useState(() => matchMedia('(prefers-reduced-motion: reduce)').matches)
  const [playing, setPlaying] = useState(false)
  const [time, setTime] = useState(0)
  const [yaw, setYaw] = useState(-0.55)
  const drag = useRef<{ x: number; yaw: number } | null>(null)
  const height = width < 700 ? 380 : 560
  const flights = fan?.flights ?? []
  const duration = focus ? focus.t_end : Math.max(1, ...flights.map((f) => f.t_end))

  // New flights play once from the top. With reduced motion they simply appear complete.
  const [shown, setShown] = useState<{ fan: Fan | null; focus: Flight | null }>({ fan: null, focus: null })
  if (shown.fan !== fan || shown.focus !== focus) {
    setShown({ fan, focus })
    setTime(reduced ? Infinity : 0)
    setPlaying(!reduced)
  }
  const running = playing && time < duration && (flights.length > 0 || focus !== null)

  useEffect(() => {
    if (!running) return
    let last: number | null = null
    let id = requestAnimationFrame(function tick(now) {
      const dt = last === null ? 0 : Math.min((now - last) / 1000, 0.1)
      last = now
      setTime((t) => t + dt * SPEED)
      id = requestAnimationFrame(tick)
    })
    return () => cancelAnimationFrame(id)
  }, [running])

  const now = Math.min(time, duration)
  useEffect(() => {
    const el = canvas.current
    const ctx = el?.getContext('2d')
    if (!el || !ctx || !width) return
    const ratio = window.devicePixelRatio || 1
    el.width = width * ratio
    el.height = height * ratio
    ctx.scale(ratio, ratio)
    ctx.lineJoin = 'round'
    const cam = { yaw, width, height }
    drawSkyAndGround(ctx, cam)
    ctx.font = '12px system-ui, sans-serif'
    for (const h of [500, 1000, 1500]) {                   // altitude marks at the left edge
      const [, py] = project(cam, 0, 0, h)
      ctx.fillStyle = 'rgba(255, 255, 255, 0.78)'
      ctx.fillText(`${int(h)} m`, 14, py + 4)
      ctx.fillRect(62, py, 16, 1)
    }
    const step = fan?.every_s ?? 0.4
    for (const f of flights) if (!f.flagged) drawFlight(ctx, cam, f, step, now, false, focus !== null)
    for (const f of flights) if (f.flagged) drawFlight(ctx, cam, f, step, now, false, focus !== null)
    if (focus) drawFlight(ctx, cam, focus, 0.1, now, true, false)
  })

  const failures = flights.filter((f) => f.flagged).length
  const text = focus
    ? `Flight path of case ${focus.case_id}, ${fixed(focus.t_end, 1)} seconds from burn start to touchdown.`
    : `${flights.length} flight paths descending from about 1,500 metres to the landing pad.`
      + (failures ? ` ${failures} of them break a limit and are drawn in red.` : ' None of them breaks a limit.')

  const togglePlay = () => {
    if (!running && time >= duration) setTime(0)
    setPlaying(!running)
  }

  return (
    <div className="scene" ref={frame}>
      <canvas ref={canvas} style={{ height }} role="img" aria-label={text}
        onPointerDown={(e) => {
          drag.current = { x: e.clientX, yaw }
          e.currentTarget.setPointerCapture(e.pointerId)
        }}
        onPointerMove={(e) => {
          if (drag.current) setYaw(drag.current.yaw + (e.clientX - drag.current.x) * 0.006)
        }}
        onPointerUp={() => { drag.current = null }}
        onPointerCancel={() => { drag.current = null }} />
      <div className="scene-controls">
        <button type="button" onClick={togglePlay} disabled={!flights.length && !focus}>
          {running ? 'Pause' : now >= duration ? 'Replay' : 'Play'}
        </button>
        <label>
          <span>Time</span>
          <input type="range" min={0} max={duration} step={0.1} value={now}
            aria-valuetext={`${fixed(now, 1)} seconds`}
            onChange={(e) => { setPlaying(false); setTime(Number(e.target.value)) }} />
          <output>{fixed(now, 1)} s</output>
        </label>
        <label>
          <span>View angle</span>
          <input type="range" min={-180} max={180} step={1}
            value={Math.round(((((yaw * 180) / Math.PI + 180) % 360) + 360) % 360 - 180)}
            aria-valuetext={`${Math.round((yaw * 180) / Math.PI)} degrees`}
            onChange={(e) => setYaw((Number(e.target.value) * Math.PI) / 180)} />
        </label>
      </div>
    </div>
  )
}
