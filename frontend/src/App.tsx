import { useEffect, useState } from 'react'
import Stats from './Stats'
import { Review, type ReviewItem } from './Training'
import Coach, { Marks, Mic, useVoice, verdict } from './Coach'
import { type Result } from './api'
import './App.css'

type Line = { text: string; focus: string }

export default function App() {
  const [tab, setTab] = useState<'home' | 'practice' | 'review' | 'stats'>('home')
  const [due, setDue] = useState<ReviewItem[]>([])
  const [line, setLine] = useState<Line>({ text: '', focus: '' })

  const loadReview = () => { fetch('/api/review').then((r) => r.json()).then((r) => setDue(r.due)) }
  useEffect(loadReview, [])
  const open = (t: typeof tab) => { setTab(t); loadReview() }

  return (
    <div className="app">
      <div className="brand">Accent<span>Coach</span></div>
      <nav className="tabs">
        <button className={tab === 'home' ? 'on' : ''} onClick={() => open('home')}>My week</button>
        <button className={tab === 'practice' ? 'on' : ''} onClick={() => open('practice')}>Free practice</button>
        <button className={tab === 'review' ? 'on' : ''} onClick={() => open('review')}>Review{due.length > 0 && ` (${due.length})`}</button>
        <button className={tab === 'stats' ? 'on' : ''} onClick={() => open('stats')}>Progress</button>
      </nav>

      {tab === 'home' && <Coach />}
      {tab === 'practice' && <Practice line={line} onLine={setLine} onGraded={loadReview} />}
      {tab === 'review' && <Review due={due} onPractice={(r) => { setLine({ text: r.text, focus: r.focus }); setTab('practice') }} />}
      {tab === 'stats' && <Stats />}
    </div>
  )
}

// one tip, from the worst red (then yellow) sound; a review line only looks at its drilled sounds
function oneTip(r: Result) {
  if (r.azure?.passed !== undefined) return verdict(r, 'lesson', r.focus)
  const drilled = r.passed !== null
  const bad = r.words.flatMap((w) => w.phones.filter((p) => p.status !== 'green' && (!drilled || p.target)).map((p) => ({ w, p })))
    .sort((a, b) => Number(b.p.status === 'red') - Number(a.p.status === 'red') || a.p.gop - b.p.gop)[0]
  if (!bad && !r.audio_quality.too_quiet) return { good: true, head: 'Nailed it', tip: drilled ? `Every ${r.focus} sound was clear.` : 'Every sound was clear.' }
  const words = bad ? [{ ...bad.w, phones: [{ ...bad.p, target: true }] }] : []
  return verdict({ ...r, words, passed: r.passed ?? (bad?.p.status !== 'red') }, 'lesson', r.focus)
}

function Practice({ line, onLine, onGraded }: { line: Line; onLine: (l: Line) => void; onGraded: () => void }) {
  const { text, focus } = line
  const [settled, setSettled] = useState(text)
  const [res, setRes] = useState<{ text: string; r: Result } | null>(null)
  // wait for a pause in typing, so we don't generate a voice clip per keystroke
  useEffect(() => {
    const t = setTimeout(() => setSettled(text), 1000)
    return () => clearTimeout(t)
  }, [text])
  const r = res?.text === text ? res.r : null  // a result for an older line is not shown
  const v = r && oneTip(r)
  return (
    <div className="card center">
      {/* an edited line is a new line: it must not be scheduled under the review line's sound */}
      <textarea value={text} rows={3} placeholder="Type anything you want to say" aria-label="Type anything you want to say"
        onChange={(e) => { onLine({ text: e.target.value, focus: '' }); setRes(null) }} />
      {!text && <div className="row">
        {['I really love it.', 'Can I get a coffee, please?', 'What are you doing this weekend?'].map((s) => (
          <button key={s} className="ghost" onClick={() => onLine({ text: s, focus: '' })}>{s}</button>
        ))}
      </div>}
      {settled.trim() && <HearIt text={settled.trim()} stale={settled !== text} />}
      {text.trim() && <Mic key={text} text={text} mode="lesson" focus={focus} onStart={() => setRes(null)}
        onResult={(result) => { setRes({ text, r: result }); onGraded() }} />}
      {r && v && <div className={'verdict ' + (v.good ? 'good' : 'bad')}>
        <b>{v.head}</b><Marks r={r} /><p>{v.tip}</p>
        <div className="row">
          <button className="ghost" onClick={() => new Audio(r.user_audio).play()}>▶ Hear me</button>
          <button className="ghost" onClick={() => new Audio(r.ref_audio).play()}>🔊 Hear it again</button>
        </div>
      </div>}
    </div>
  )
}

function HearIt({ text, stale }: { text: string; stale: boolean }) {
  const coach = useVoice(text)
  return <button className="ghost" onClick={() => new Audio(coach).play()} disabled={stale || !coach}>🔊 Hear it</button>
}
