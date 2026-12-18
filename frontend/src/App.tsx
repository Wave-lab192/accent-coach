import { useEffect, useRef, useState } from 'react'
import { playSegment, startRecording } from './recorder'
import PitchCanvas, { type Curves } from './PitchCanvas'
import './App.css'

type Sentence = { level: number; focus: string; text: string }
type Phone = { p: string; heard: string | null; status: Status; gop: number; tip?: string; stress: number }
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
}
type HistoryRow = Record<string, string>

const post = async (url: string, body: BodyInit, json = false) => {
  const r = await fetch(url, { method: 'POST', body, headers: json ? { 'Content-Type': 'application/json' } : {} })
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? r.statusText)
  return r.json()
}

export default function App() {
  const [sentences, setSentences] = useState<Sentence[]>([])
  const [text, setText] = useState('I think three things are free.')
  const [recording, setRecording] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [result, setResult] = useState<Result | null>(null)
  const [selected, setSelected] = useState<Word | null>(null)
  const [history, setHistory] = useState<HistoryRow[]>([])
  const stopRef = useRef<null | (() => Promise<Blob>)>(null)

  const loadHistory = () => fetch('/api/history').then((r) => r.json()).then(setHistory)
  useEffect(() => {
    fetch('/api/sentences').then((r) => r.json()).then(setSentences)
    loadHistory()
  }, [])

  const run = async (label: string, fn: () => Promise<void>) => {
    setBusy(label); setError('')
    try { await fn() } catch (e) { setError(String((e as Error).message)) } finally { setBusy('') }
  }

  const playReference = () => run('Generating reference…', async () => {
    const { audio } = await post('/api/reference', JSON.stringify({ text }), true)
    new Audio(audio).play()
  })

  const toggleRecord = async () => {
    if (!recording) {
      setError('')
      try { stopRef.current = await startRecording(); setRecording(true) } catch (e) { setError('Microphone: ' + (e as Error).message) }
      return
    }
    setRecording(false)
    const wav = await stopRef.current!()
    run('Analyzing…', async () => {
      const fd = new FormData()
      fd.append('text', text)
      fd.append('audio', wav, 'rec.wav')
      setResult(await post('/api/assess', fd)); setSelected(null)
      loadHistory()
    })
  }

  return (
    <div className="app">
      <h1>Accent Coach <small>General American · strict mode</small></h1>

      <section className="pick">
        <select value="" onChange={(e) => { setText(e.target.value); setResult(null) }}>
          <option value="">Choose a practice sentence…</option>
          {[1, 2, 3].map((lv) => (
            <optgroup key={lv} label={`Level ${lv}`}>
              {sentences.filter((s) => s.level === lv).map((s) => <option key={s.text} value={s.text}>{s.focus}: {s.text}</option>)}
            </optgroup>
          ))}
        </select>
        <textarea value={text} onChange={(e) => { setText(e.target.value); setResult(null) }} rows={2} placeholder="…or type/paste your own sentence" />
        <div className="buttons">
          <button onClick={playReference} disabled={!!busy || recording}>▶ Hear native reference</button>
          <button className={recording ? 'rec on' : 'rec'} onClick={toggleRecord} disabled={!!busy}>{recording ? '■ Stop & grade' : '● Record'}</button>
          {busy && <span className="busy">{busy}</span>}
        </div>
        {error && <p className="error">{error}</p>}
      </section>

      {result && (
        <>
          <section className="scores">
            {(['overall', 'phonemes', 'stress', 'intonation'] as const).map((k) => (
              <div key={k} className={'score ' + band(result.scores[k])}>
                <b>{result.scores[k] ?? '–'}</b><span>{k}{k === 'stress' ? ' (approx.)' : ''}</span>
              </div>
            ))}
          </section>
          <p className="summary">{result.summary}</p>

          <section className="diff">
            {result.words.map((w, i) => (
              <button key={i} className={'word ' + w.status + (selected === w ? ' sel' : '')} onClick={() => setSelected(w)}>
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
      )}

      <section>
        <h2>Progress</h2>
        {history.length === 0 ? <p>No attempts yet.</p> : (
          <table>
            <thead><tr><th>Time</th><th>Sentence</th><th>Overall</th><th>Phonemes</th><th>Stress</th><th>Intonation</th><th>Issues</th></tr></thead>
            <tbody>{history.slice(-15).reverse().map((h, i) => (
              <tr key={i}><td>{h.time}</td><td>{h.text}</td><td>{h.overall}</td><td>{h.phonemes}</td><td>{h.stress}</td><td>{h.intonation}</td><td>{h.issues}</td></tr>
            ))}</tbody>
          </table>
        )}
      </section>
    </div>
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
          <b>/{p.p}/</b> → you said {p.heard === null ? <b>nothing (dropped)</b> : p.heard === p.p ? <b>an unclear /{p.p}/</b> : <b>/{p.heard}/</b>}
          <p>{p.tip}</p>
        </div>
      ))}
      {w.notes.map((n, i) => <p key={i} className="tip yellow">{n}</p>)}
    </section>
  )
}

const band = (v: number | null) => (v == null ? '' : v >= 85 ? 'green' : v >= 60 ? 'yellow' : 'red')
