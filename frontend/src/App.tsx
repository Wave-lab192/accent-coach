import { useEffect, useRef, useState } from 'react'
import { playSegment, startRecording, type Level } from './recorder'
import PitchCanvas, { type Curves } from './PitchCanvas'
import Stats, { type GroupStat, type StatsData } from './Stats'
import './App.css'

type Sentence = { level: number; focus: string; text: string }
type Phone = { p: string; heard: string | null; status: Status; gop: number; leaning: string | null; tip?: string; stress: number }
type Status = 'green' | 'yellow' | 'red'
type Word = {
  text: string; status: Status; ipa_target: string; ipa_heard: string; notes: string[]
  syllables: { ipa: string; stressed: boolean; status: Status }[]; phones: Phone[]
  start: number; end: number; ref_start: number; ref_end: number; stress_ok: boolean | null
}
type Result = {
  scores: { overall: number; phonemes: number; stress: number | null; intonation: number | null }
  summary: string; words: Word[]; connected: { kind: string; words: string; note: string }[]
  pitch: Curves; intonation_note: string; user_audio: string; ref_audio: string
  audio_quality: { clipped: boolean; too_quiet: boolean; level_db: number }
}

const post = async (url: string, body: BodyInit, json = false) => {
  const r = await fetch(url, { method: 'POST', body, headers: json ? { 'Content-Type': 'application/json' } : {} })
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? r.statusText)
  return r.json()
}

export default function App() {
  const [tab, setTab] = useState<'practice' | 'stats'>('practice')
  const [sentences, setSentences] = useState<Sentence[]>([])
  const [groups, setGroups] = useState<string[]>([])
  const [stats, setStats] = useState<StatsData | null>(null)
  const [text, setText] = useState('I think three things are free.')
  const [mode, setMode] = useState<{ mode: string; focus: string }>({ mode: 'preset', focus: '' })
  const [genGroup, setGenGroup] = useState('weakest')
  const [recording, setRecording] = useState(false)
  const [level, setLevel] = useState<Level>({ rms: 0, peak: 0 })
  const [clipSeen, setClipSeen] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [result, setResult] = useState<Result | null>(null)
  const [selected, setSelected] = useState<Word | null>(null)
  const stopRef = useRef<null | (() => Promise<Blob>)>(null)

  const loadStats = () => fetch('/api/stats').then((r) => r.json()).then(setStats)
  useEffect(() => {
    fetch('/api/sentences').then((r) => r.json()).then(setSentences)
    fetch('/api/groups').then((r) => r.json()).then(setGroups)
    loadStats()
  }, [])

  const run = async (label: string, fn: () => Promise<void>) => {
    setBusy(label); setError('')
    try { await fn() } catch (e) { setError(String((e as Error).message)) } finally { setBusy('') }
  }

  const setLine = (t: string, m = 'preset', focus = '') => { setText(t); setMode({ mode: m, focus }); setResult(null) }

  const generate = (group: string) => run('Writing a new line…', async () => {
    const g = await post('/api/generate', JSON.stringify({ group }), true)
    setLine(g.text, 'custom', g.group)
  })

  const playReference = () => run('Generating reference…', async () => {
    const { audio } = await post('/api/reference', JSON.stringify({ text }), true)
    new Audio(audio).play()
  })

  const toggleRecord = async () => {
    if (!recording) {
      setError(''); setClipSeen(false)
      try {
        let hot = 0  // consecutive frames at full scale; one stray sample isn't clipping
        let held = 0  // slow-decay hold so the meter doesn't flash "too quiet" in the gaps between words
        stopRef.current = await startRecording((l) => {
          held = Math.max(l.rms, held * 0.985)
          setLevel({ rms: held, peak: l.peak })
          hot = l.peak >= 0.99 ? hot + 1 : 0
          if (hot >= 3) setClipSeen(true)
        })
        setRecording(true)
      } catch (e) { setError('Microphone: ' + (e as Error).message) }
      return
    }
    setRecording(false)
    const wav = await stopRef.current!()
    run('Analyzing…', async () => {
      const fd = new FormData()
      fd.append('text', text)
      fd.append('audio', wav, 'rec.wav')
      fd.append('mode', mode.mode)
      fd.append('focus', mode.focus)
      setResult(await post('/api/assess', fd)); setSelected(null)
      loadStats()
    })
  }

  return (
    <div className="app">
      <h1>Accent Coach <small>General American · strict mode</small></h1>
      <nav className="tabs">
        <button className={tab === 'practice' ? 'on' : ''} onClick={() => setTab('practice')}>Practice</button>
        <button className={tab === 'stats' ? 'on' : ''} onClick={() => setTab('stats')}>Stats / Weak spots</button>
      </nav>

      {tab === 'stats' && stats && <Stats data={stats} onDrill={(g) => { setTab('practice'); generate(g) }} />}

      {tab === 'practice' && <>
        {stats && stats.weakest.length > 0 && <WeakSpots weakest={stats.weakest} onDrill={generate} disabled={!!busy || recording} />}

        <section className="pick">
          <select value="" onChange={(e) => setLine(e.target.value)}>
            <option value="">Choose a practice sentence…</option>
            {[1, 2, 3].map((lv) => (
              <optgroup key={lv} label={`Level ${lv}`}>
                {sentences.filter((s) => s.level === lv).map((s) => <option key={s.text} value={s.text}>{s.focus}: {s.text}</option>)}
              </optgroup>
            ))}
          </select>
          <div className="buttons gen">
            <button onClick={() => generate(genGroup)} disabled={!!busy || recording}>✨ Generate custom line</button>
            <select value={genGroup} onChange={(e) => setGenGroup(e.target.value)}>
              <option value="weakest">for my weakest sound</option>
              {groups.map((g) => <option key={g} value={g}>for {g}</option>)}
            </select>
            {mode.mode === 'custom' && <span className="tag">custom line · {mode.focus}</span>}
          </div>
          <textarea value={text} onChange={(e) => setLine(e.target.value, 'own')} rows={2} placeholder="…or type/paste your own sentence" />
          <div className="buttons">
            <button onClick={playReference} disabled={!!busy || recording}>▶ Hear native reference</button>
            <button className={recording ? 'rec on' : 'rec'} onClick={toggleRecord} disabled={!!busy}>{recording ? '■ Stop & grade' : '● Record'}</button>
            {recording && <Meter level={level} clipped={clipSeen} />}
            {busy && <span className="busy">{busy}</span>}
          </div>
          {error && <p className="error">{error}</p>}
        </section>

        {result && <Results result={result} selected={selected} onSelect={setSelected} />}
      </>}
    </div>
  )
}

function WeakSpots({ weakest, onDrill, disabled }: { weakest: GroupStat[]; onDrill: (g: string) => void; disabled: boolean }) {
  return (
    <section className="weak">
      <b>Practice next:</b>
      {weakest.map((g) => (
        <button key={g.name} onClick={() => onDrill(g.name)} disabled={disabled} title={g.top_mistakes.join(', ')}>
          {g.name} <span className={'pct ' + band(g.accuracy)}>{g.accuracy}%</span>
        </button>
      ))}
      <small>Click one for a fresh line packed with that sound.</small>
    </section>
  )
}

function Meter({ level, clipped }: { level: Level; clipped: boolean }) {
  const db = 20 * Math.log10(level.rms + 1e-9)
  const pct = Math.max(0, Math.min(100, ((db + 60) / 60) * 100))
  const msg = clipped ? 'Clipping! Move back a little or lower mic gain.' : db < -45 ? 'Too quiet: speak up or move closer.' : 'Level OK'
  return (
    <span className="meter">
      <span className="bar"><span style={{ width: pct + '%', background: clipped ? '#d22' : pct > 25 ? '#2a2' : '#db0' }} /></span>
      <small className={clipped ? 'error' : ''}>{msg}</small>
    </span>
  )
}

function Results({ result, selected, onSelect }: { result: Result; selected: Word | null; onSelect: (w: Word) => void }) {
  const q = result.audio_quality
  return (
    <>
      {(q.clipped || q.too_quiet) && (
        <p className="error">⚠ {q.clipped ? 'Your recording clipped (too loud), so some sounds may be graded wrong.' : 'Your recording was very quiet, so scores may be unreliable.'} Fix the mic level and try again.</p>
      )}
      <section className="scores">
        {(['overall', 'phonemes', 'stress', 'intonation'] as const).map((k) => (
          <div key={k} className={'score ' + band(result.scores[k])}>
            <b>{result.scores[k] ?? '–'}</b><span>{k}{k === 'stress' || k === 'intonation' ? ' (approx.)' : ''}</span>
          </div>
        ))}
      </section>
      <p className="summary">{result.summary}</p>

      <section className="diff">
        {result.words.map((w, i) => (
          <button key={i} className={'word ' + w.status + (selected === w ? ' sel' : '')} onClick={() => onSelect(w)}>
            <span className="spell">{w.text}</span>
            <span className="syls">
              {w.syllables.map((s, j) => <span key={j} className={'syl ' + s.status + (s.stressed ? ' stressed' : '')}>{s.ipa}</span>)}
            </span>
          </button>
        ))}
      </section>
      <p className="legend"><span className="green">native-like</span> <span className="yellow">slightly off</span> <span className="red">inaccurate</span> · underlined syllable = should be stressed · click a word for details</p>

      {selected && <WordDetail w={selected} r={result} />}

      <section>
        <h2>Intonation</h2>
        <PitchCanvas curves={result.pitch} />
        <p>{result.intonation_note}</p>
        <div className="buttons">
          <button onClick={() => new Audio(result.ref_audio).play()}>▶ Native</button>
          <button onClick={() => new Audio(result.user_audio).play()}>▶ You</button>
        </div>
      </section>

      {result.connected.length > 0 && (
        <section>
          <h2>Connected speech</h2>
          <ul>{result.connected.map((c, i) => <li key={i}><b>{c.kind}</b> ({c.words}): {c.note}</li>)}</ul>
        </section>
      )}
    </>
  )
}

function WordDetail({ w, r }: { w: Word; r: Result }) {
  const bad = w.phones.filter((p) => p.status !== 'green')
  return (
    <section className="detail">
      <h2>“{w.text}”</h2>
      <p>Target: <code>/{w.ipa_target}/</code> &nbsp; You: <code>/{w.ipa_heard}/</code> <small>(· = dropped)</small></p>
      <div className="buttons">
        <button onClick={() => playSegment(r.ref_audio, w.ref_start, w.ref_end)}>▶ Native “{w.text}”</button>
        <button onClick={() => playSegment(r.user_audio, w.start, w.end)}>▶ Your “{w.text}”</button>
      </div>
      {bad.length === 0 && w.notes.length === 0 && <p>All sounds in this word were native-like.</p>}
      {bad.map((p, i) => (
        <div key={i} className={'tip ' + p.status}>
          <b>/{p.p}/</b> → you said {p.heard === null ? <b>nothing (dropped)</b> : p.leaning ? <b>/{p.p}/, but drifting toward /{p.leaning}/</b> : p.heard === p.p ? <b>an unclear /{p.p}/</b> : <b>/{p.heard}/</b>}
          <p>{p.tip}</p>
        </div>
      ))}
      {w.notes.map((n, i) => <p key={i} className="tip yellow">{n}</p>)}
    </section>
  )
}

export const band = (v: number | null) => (v == null ? '' : v >= 85 ? 'green' : v >= 60 ? 'yellow' : 'red')
