import { useEffect, useState } from 'react'
import { band } from './App'

export type GroupStat = {
  name: string; n: number; accuracy: number; top_mistakes: string[]; problem_words: string[]
  trend: { day: string; accuracy: number; n: number }[]
}
export type StatsData = {
  groups: GroupStat[]; phones: GroupStat[]; weakest: GroupStat[]; daily: { day: string; overall: number; n: number }[]
  ear: { name: string; n: number; accuracy: number; confusions: string[] }[]
}
type Attempt = { time: string; mode: string; text: string; overall: number; phonemes: number; stress: number | null; intonation: number | null; missed: string }

export default function Stats({ data, onDrill }: { data: StatsData; onDrill: (group: string) => void }) {
  const [history, setHistory] = useState<Attempt[]>([])
  useEffect(() => { fetch('/api/history').then((r) => r.json()).then(setHistory) }, [data])
  if (!data.groups.length) return <p>No attempts yet. Record a few sentences and your weak spots will show up here.</p>
  return (
    <>
      <section>
        <h2>Sound groups <small>(accuracy over your last 60 tries of each)</small></h2>
        <div className="groups">
          {data.groups.map((g) => (
            <div key={g.name} className="group">
              <div className="ghead"><b>{g.name}</b><span className={'pct ' + band(g.accuracy)}>{g.accuracy}%</span></div>
              <Spark points={g.trend.map((t) => t.accuracy)} labels={g.trend.map((t) => `${t.day}: ${t.accuracy}% (${t.n} sounds)`)} />
              <small>{g.n} sounds practiced</small>
              {g.top_mistakes.length > 0 && <small>Mistakes: {g.top_mistakes.join(', ')}</small>}
              {g.problem_words.length > 0 && <small>Words: {g.problem_words.join(', ')}</small>}
              <button onClick={() => onDrill(g.name)}>Drill this</button>
            </div>
          ))}
        </div>
      </section>

      {data.ear.length > 0 && <section>
        <h2>Listening (ear warm-up) <small>(last 30 answers per group; separate from speaking)</small></h2>
        <table>
          <thead><tr><th>Group</th><th>Heard right</th><th>Answers</th><th>Confusions</th></tr></thead>
          <tbody>{data.ear.map((e) => (
            <tr key={e.name}><td>{e.name}</td><td className={band(e.accuracy)}>{e.accuracy}%</td><td>{e.n}</td><td>{e.confusions.join(', ')}</td></tr>
          ))}</tbody>
        </table>
      </section>}

      <section>
        <h2>Lowest-scoring single sounds</h2>
        <table>
          <thead><tr><th>Sound</th><th>Accuracy</th><th>Tries</th><th>Most common mistakes</th><th>Trend</th><th></th></tr></thead>
          <tbody>{data.phones.map((p) => (
            <tr key={p.name}>
              <td><code>/{p.name}/</code></td><td className={band(p.accuracy)}>{p.accuracy}%</td><td>{p.n}</td>
              <td>{p.top_mistakes.join(', ')}</td><td><Spark points={p.trend.map((t) => t.accuracy)} labels={p.trend.map((t) => `${t.day}: ${t.accuracy}%`)} small /></td>
              <td><button onClick={() => onDrill(p.name)}>Drill</button></td>
            </tr>
          ))}</tbody>
        </table>
      </section>

      <section>
        <h2>Overall score over time <small>(averaged over groups of takes, oldest → newest; hover a dot)</small></h2>
        <Spark points={data.daily.map((d) => d.overall)} labels={data.daily.map((d) => `${d.day}: ${d.overall} (${d.n} takes)`)} />
      </section>

      <section>
        <h2>Recent attempts</h2>
        <table>
          <thead><tr><th>Time</th><th>Type</th><th>Sentence</th><th>Overall</th><th>Phon.</th><th>Stress</th><th>Inton.</th><th>Missed</th></tr></thead>
          <tbody>{history.map((h, i) => (
            <tr key={i}><td>{h.time}</td><td>{h.mode}</td><td>{h.text}</td><td className={band(h.overall)}>{h.overall}</td><td>{h.phonemes}</td>
              <td>{h.stress ?? '–'}</td><td>{h.intonation ?? '–'}</td><td className="missed">{h.missed}</td></tr>
          ))}</tbody>
        </table>
      </section>
    </>
  )
}

// Tiny SVG line chart (0-100 scale), oldest -> newest.
function Spark({ points, small, labels }: { points: number[]; small?: boolean; labels?: string[] }) {
  const W = small ? 90 : 260, H = small ? 24 : 60
  if (points.length < 2) return <small className="muted">{points.length ? `${points[0]}% (trend appears after more tries)` : ''}</small>
  const x = (i: number) => (i / (points.length - 1)) * (W - 6) + 3
  const y = (v: number) => H - 3 - (v / 100) * (H - 6)
  return (
    <svg width={W} height={H} className="spark">
      <polyline fill="none" stroke="#36f" strokeWidth={2} points={points.map((v, i) => `${x(i)},${y(v)}`).join(' ')} />
      {points.map((v, i) => <circle key={i} cx={x(i)} cy={y(v)} r={2.5} fill="#36f"><title>{labels?.[i] ?? v + '%'}</title></circle>)}
    </svg>
  )
}
