import { useEffect, useRef } from 'react'

type Curve = { t: number[]; st: (number | null)[] }
export type Curves = { ref: Curve; user: Curve }

// Pitch in semitones relative to each speaker's median, on the reference time axis (user is time-warped by the backend).
export default function PitchCanvas({ curves }: { curves: Curves }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const c = ref.current!
    const g = c.getContext('2d')!
    const W = (c.width = c.clientWidth * devicePixelRatio)
    const H = (c.height = 220 * devicePixelRatio)
    g.clearRect(0, 0, W, H)
    const ts = [...curves.ref.t, ...curves.user.t].filter((v) => v != null && !isNaN(v))
    const t0 = Math.min(...ts), t1 = Math.max(...ts)
    const x = (t: number) => ((t - t0) / (t1 - t0 || 1)) * W
    const y = (s: number) => H / 2 - (s / 12) * (H / 2)
    g.strokeStyle = '#ccc'; g.lineWidth = 1
    g.beginPath(); g.moveTo(0, H / 2); g.lineTo(W, H / 2); g.stroke()
    const draw = (cv: Curve, color: string) => {
      g.strokeStyle = color; g.lineWidth = 3 * devicePixelRatio
      g.beginPath()
      let pen = false
      cv.t.forEach((t, i) => {
        const s = cv.st[i]
        if (s == null || t == null || isNaN(t)) { pen = false; return }
        pen ? g.lineTo(x(t), y(s)) : g.moveTo(x(t), y(s))
        pen = true
      })
      g.stroke()
    }
    draw(curves.ref, '#2b7cff')
    draw(curves.user, '#ff7a1a')
  }, [curves])
  return (
    <div>
      <canvas ref={ref} style={{ width: '100%', height: 220 }} />
      <p className="legend"><span style={{ color: '#2b7cff' }}>━ native</span> <span style={{ color: '#ff7a1a' }}>━ you</span> (pitch, semitones from your normal voice)</p>
    </div>
  )
}
