import { useEffect, useState } from 'react'
import { TITLES } from './Coach'

type Group = { name: string; n: number }
type Data = { days: number; best?: string; next?: string; first?: number; last?: number }

export default function Stats() {
  const [data, setData] = useState<Data | null>(null)
  useEffect(() => {
    const get = (url: string) => fetch(url).then((r) => r.json())
    Promise.all([get('/api/plan'), get('/api/stats')]).then(([{ plan }, s]) => {
      const next: string | undefined = s.weakest[0]?.name
      // groups come worst first; under 8 tries is too few to call it your best
      const best = (s.groups as Group[]).filter((g) => g.n >= 8 && g.name !== next).pop()?.name
      setData({ days: plan?.days.filter((d: { score: number | null }) => d.score !== null).length ?? 0, best, next,
        first: plan?.days[0].score ?? undefined, last: plan?.days[6].score ?? undefined })
    })
  }, [])
  if (!data) return <p className="hint">Loading…</p>
  return (
    <div className="card center">
      {data.first !== undefined && <>
        <p className="eyebrow">Clear sounds, out of 100</p>
        <p className="say">Day 1: {data.first} → {data.last === undefined ? 'Day 7: ?' : `Day 7: ${data.last}`}</p>
      </>}
      <p className="eyebrow">Your week</p><p className="say">{data.days} of 7 days done</p>
      <p className="eyebrow">Your best sound</p><p className="say">{data.best ? TITLES[data.best] ?? data.best : 'Not enough practice yet'}</p>
      <p className="eyebrow">Work on next</p><p className="say">{data.next ? TITLES[data.next] ?? data.next : 'Not enough practice yet'}</p>
    </div>
  )
}
