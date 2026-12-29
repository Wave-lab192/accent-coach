import { useEffect, useRef, useState } from 'react'
import { playSegment, startRecording, type Level } from './recorder'
import PitchCanvas, { type Curves } from './PitchCanvas'
import Stats, { type GroupStat, type StatsData } from './Stats'
import { EarQuiz, Review, SwapSay, type ReviewItem } from './Training'
import './App.css'

type Sentence = { level: number; focus: string; text: string }
type Phone = { p: string; heard: string | null; status: Status; gop: number; leaning: string | null; tip?: string; stress: number; target?: boolean }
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
  focus: string; passed: boolean | null; next_review_days: number | null; targets_off?: string[]; checkup?: Checkup
}
// covers every trouble group: TH, L/R, V/W, S/SH/CH, long/short and open vowels, final consonants, clusters; ends with a question
const PARAGRAPH = "Last Thursday, my brother and I took the early train to a little village by the river. The weather was warm, but a strong wind blew across the fields. We visited three small shops, bought fresh bread and cheese, and sat beside the water to eat. She asked whether we would like a cup of hot coffee. I really enjoyed the whole trip. Would you like to go there with us next week?"
type Checkup = {
  groups: { name: string; accuracy: number; words: string[] }[]
  voice: null | { notes: { name: string; tip: string }[]; you: Record<string, number>; native: Record<string, number> | null }
}
const STEPS = ['Ear warm-up', 'Listen', 'Slow shadow', 'Shadow', 'Record & compare', 'Swap & Say']

const post = async (url: string, body: BodyInit, json = false) => {
  const r = await fetch(url, { method: 'POST', body, headers: json ? { 'Content-Type': 'application/json' } : {} })
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? r.statusText)
  return r.json()
}

export default function App() {
  const [tab, setTab] = useState<'practice' | 'review' | 'stats'>('practice')
  const [step, setStep] = useState(0)
  const [review, setReview] = useState<{ due: ReviewItem[]; all: ReviewItem[] }>({ due: [], all: [] })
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

  const loadStats = () => {
    fetch('/api/stats').then((r) => r.json()).then(setStats)
    fetch('/api/review').then((r) => r.json()).then(setReview)
  }
  useEffect(() => {
    fetch('/api/sentences').then((r) => r.json()).then(setSentences)
    fetch('/api/groups').then((r) => r.json()).then(setGroups)
    loadStats()
  }, [])

  const run = async (label: string, fn: () => Promise<void>) => {
    setBusy(label); setError('')
    try { await fn() } catch (e) { setError(String((e as Error).message)) } finally { setBusy('') }
  }

  // focus (target sound) carries over unless given; a new line starts at Listen (the ear warm-up stays if you're on it)
  const setLine = (t: string, m = 'preset', focus?: string, toStep?: number) => {
    setText(t); setMode((old) => ({ mode: m, focus: focus ?? old.focus })); setResult(null)
    setStep((s) => toStep ?? (s === 0 ? 0 : 1))
  }

  const generate = (group: string) => run('Writing a new line…', async () => {
    const g = await post('/api/generate', JSON.stringify({ group }), true)
    setLine(g.text, 'custom', g.group)
  })

  const playReference = (speed = 1) => run(speed < 1 ? 'Generating slow voice…' : 'Generating reference…', async () => {
    const { audio } = await post('/api/reference', JSON.stringify({ text, speed }), true)
    new Audio(audio).play()
  })

  // one button: load the paragraph and start recording right away
  const startCheck = () => { setLine(PARAGRAPH, 'check', '', 4); toggleRecord() }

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
        <button className={tab === 'review' ? 'on' : ''} onClick={() => setTab('review')}>Review ({review.due.length} due)</button>
        <button className={tab === 'stats' ? 'on' : ''} onClick={() => setTab('stats')}>Stats / Weak spots</button>
      </nav>

      {tab === 'stats' && stats && <Stats data={stats} onDrill={(g) => { setTab('practice'); generate(g) }} />}
      {tab === 'review' && <Review due={review.due} all={review.all} onPractice={(r) => { setTab('practice'); setLine(r.text, 'review', r.focus, 1) }} />}

      {tab === 'practice' && <>
        {stats && stats.weakest.length > 0 && <WeakSpots weakest={stats.weakest} onDrill={generate} disabled={!!busy || recording} />}

        <div className="buttons">
          <button className="big" onClick={startCheck} disabled={!!busy || recording}>🎤 Check my weak spots (read a paragraph)</button>
        </div>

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
          <textarea value={text} onChange={(e) => setLine(e.target.value, 'own', undefined, step)} rows={mode.mode === 'check' ? 7 : 2} placeholder="…or type/paste your own sentence" />
          <label className="target">Target sound:{' '}
            <select value={mode.focus} onChange={(e) => setMode({ ...mode, focus: e.target.value })}>
              <option value="">none (no pass / review)</option>
              {groups.map((g) => <option key={g} value={g}>{g}</option>)}
              {mode.focus && !groups.includes(mode.focus) && <option value={mode.focus}>/{mode.focus}/</option>}
            </select>
            <small> Pass = every target sound green and overall ≥ 85. Lines with a target go into your review queue.</small>
          </label>
        </section>

        <nav className="steps">
          {STEPS.map((s, i) => <button key={s} className={i === step ? 'on' : i < step ? 'done' : ''} onClick={() => setStep(i)} disabled={recording}>{i + 1}. {s}</button>)}
        </nav>
        <section className="stepbody">
          {step === 0 && <EarQuiz focus={mode.focus} onDone={() => setStep(1)} />}
          {step >= 1 && step <= 3 && <>
            <p>{['', 'Listen once to the native speaker. Eyes on the text, notice the target sounds.',
              'Speak along with this slower voice, quietly, matching every sound and the rhythm.',
              'Now speak along at full speed. Copy the melody too.'][step]}</p>
            <div className="buttons">
              <button onClick={() => playReference(step === 2 ? 0.75 : 1)} disabled={!!busy}>▶ Play {step === 2 ? '0.75×' : '1×'}</button>
              <button onClick={() => setStep(step + 1)}>Next →</button>
            </div>
          </>}
          {step === 4 && <div className="buttons">
            <button onClick={() => playReference()} disabled={!!busy || recording}>▶ Hear native</button>
            <button className={recording ? 'rec on' : 'rec'} onClick={toggleRecord} disabled={!!busy}>{recording ? '■ Stop & grade' : '● Record'}</button>
            {recording && <Meter level={level} clipped={clipSeen} />}
            {result && !recording && <button onClick={() => setStep(5)}>Next: Swap & Say →</button>}
          </div>}
          {step === 5 && <SwapSay text={text} focus={mode.focus} onPick={(t) => setLine(t, 'swap', undefined, 4)} />}
          {busy && <p className="busy">{busy}</p>}
          {error && <p className="error">{error}</p>}
        </section>

        {result && step >= 4 && <Results result={result} selected={selected} onSelect={setSelected} />}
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

const WORST = { green: 0, yellow: 1, red: 2 } as const

function Results({ result, selected, onSelect }: { result: Result; selected: Word | null; onSelect: (w: Word) => void }) {
  const q = result.audio_quality
  const [focusOn, setFocusOn] = useState(false)
  const focusable = result.passed !== null
  const focusMode = focusOn && focusable
  const wordClass = (w: Word) => {
    if (!focusMode) return w.status
    const t = w.phones.filter((p) => p.target)
    return t.length ? t.reduce((a, p) => (WORST[p.status] > WORST[a] ? p.status : a), 'green' as Status) : 'dim'
  }
  return (
    <>
      {result.passed !== null && (
        <p className={'pass ' + (result.passed ? 'green' : 'red')}>
          {result.passed ? '✅ Passed' : '❌ Not yet'}: {result.passed ? `every ${result.focus} sound was green and overall ≥ 85.` : `needs every ${result.focus} sound green and overall ≥ 85.${result.targets_off?.length ? ' Not green yet: ' + result.targets_off.join(', ') + '.' : ''}`}
          {result.next_review_days != null && ` This line comes back for review in ${result.next_review_days} day${result.next_review_days > 1 ? 's' : ''}.`}
        </p>
      )}
      {(q.clipped || q.too_quiet) && (
        <p className="error">⚠ {q.clipped ? 'Your recording clipped (too loud), so some sounds may be graded wrong.' : 'Your recording was very quiet, so scores may be unreliable.'} Fix the mic level and try again.</p>
      )}
      {result.checkup && <CheckupCard c={result.checkup} />}
      <section className="scores">
        {(['overall', 'phonemes', 'stress', 'intonation'] as const).map((k) => (
          <div key={k} className={'score ' + band(result.scores[k])}>
            <b>{result.scores[k] ?? '–'}</b><span>{k}{k === 'stress' || k === 'intonation' ? ' (approx.)' : ''}</span>
          </div>
        ))}
      </section>
      <p className="summary">{result.summary}</p>

      {focusable && <label className="focus"><input type="checkbox" checked={focusOn} onChange={(e) => setFocusOn(e.target.checked)} /> Focus mode: grade only the {result.focus} sounds, gray out the rest</label>}
      <section className="diff">
        {result.words.map((w, i) => (
          <button key={i} className={'word ' + wordClass(w) + (selected === w ? ' sel' : '')} onClick={() => onSelect(w)}>
            <span className="spell">{w.text}</span>
            <span className="syls">
              {focusMode
                ? w.phones.map((p, j) => <span key={j} className={'syl ' + (p.target ? p.status : 'dim')}>{p.p}</span>)
                : w.syllables.map((s, j) => <span key={j} className={'syl ' + s.status + (s.stressed ? ' stressed' : '')}>{s.ipa}</span>)}
            </span>
          </button>
        ))}
      </section>
      <p className="legend"><span className="green">native-like</span> <span className="yellow">slightly off</span> <span className="red">inaccurate</span> · underlined syllable = should be stressed · click a word for details</p>

      {selected && <WordDetail w={selected} r={result} onlyTargets={focusMode} />}

      {!focusMode && <><section>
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
      )}</>}
    </>
  )
}

function CheckupCard({ c }: { c: Checkup }) {
  const v = c.voice
  const rows = [['cpps', 'Clear vs airy (higher = clearer)'], ['hnr', 'Tone vs noise (higher = cleaner)'],
    ['jitter', 'Pitch wobble % (lower = steadier)'], ['shimmer', 'Volume wobble % (lower = steadier)'], ['range_st', 'Pitch movement, semitones (higher = livelier)']]
  return (
    <section className="detail">
      <h2>Your weak spots in this reading</h2>
      {c.groups.length === 0 && <p>No sound mistakes found.</p>}
      <ol>{c.groups.map((g) => <li key={g.name}><b>{g.name}</b> <span className={'pct ' + band(g.accuracy)}>{g.accuracy}%</span> in: {g.words.join(', ')}</li>)}</ol>
      <h2>Your voice <small>(rough reading; room noise and the mic affect it)</small></h2>
      {!v ? <p>Not enough voice in the recording to judge.</p> : <>
        {v.notes.length === 0 && <p>No clear sign of an airy, raspy or flat voice in this take.</p>}
        {v.notes.map((n) => <div key={n.name} className="tip yellow"><b>{n.name}</b><p>{n.tip}</p></div>)}
        <table><thead><tr><th></th><th>You</th><th>Native voice</th></tr></thead>
          <tbody>{rows.map(([k, label]) => <tr key={k}><td>{label}</td><td>{v.you[k]}</td><td>{v.native?.[k] ?? '–'}</td></tr>)}</tbody></table>
      </>}
    </section>
  )
}

function WordDetail({ w, r, onlyTargets }: { w: Word; r: Result; onlyTargets: boolean }) {
  const bad = w.phones.filter((p) => p.status !== 'green' && (!onlyTargets || p.target))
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
