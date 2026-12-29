// The 7-day coach: one clear task per screen.
import { useEffect, useRef, useState } from 'react'
import { PARAGRAPH, post, type Checkup, type Result } from './api'
import { startRecording } from './recorder'
import { EarQuiz } from './Training'

type Day = { day: number; focus: string; score: number | null; move: number | null }
type Plan = { days: Day[] }
type Lesson = { focus: string; title: string; why: string; how: string; words: string[]; sentences: string[] }

export const TITLES: Record<string, string> = {
  Check: 'Let’s hear you', Melody: 'Use your whole voice', 'Final consonants': 'Finish your words',
  'Consonant clusters': 'Keep consonants together', TH: 'The TH sound', 'L / R': 'L and R', 'V / W': 'V and W',
  'S / Z / SH / CH': 'S, Z, SH and CH', 'Long vs short vowels': 'Long and short vowels', 'Open vowels (a / e / u)': 'A, E and U',
}
const title = (focus: string, day: number) => (focus === 'Check' && day > 1 ? 'Hear the difference' : TITLES[focus] ?? focus)

const play = (url: string) => { if (url) new Audio(url).play() }

// fetched before the tap, because iPad Safari only plays sound directly from a tap
export function useVoice(text: string) {
  const [url, setUrl] = useState('')
  useEffect(() => {
    setUrl('')
    let live = true
    post('/api/reference', JSON.stringify({ text }), true).then((r) => live && setUrl(r.audio)).catch(() => {})
    return () => { live = false }
  }, [text])
  return url
}

export function Mic({ text, mode, focus, onResult, onStart }: { text: string; mode: string; focus: string; onResult: (r: Result) => void; onStart?: () => void }) {
  const [state, setState] = useState<'idle' | 'rec' | 'busy'>('idle')
  const [level, setLevel] = useState(0)
  const [error, setError] = useState('')
  const stop = useRef<null | (() => Promise<Blob>)>(null)
  useEffect(() => () => { stop.current?.() }, [])  // leaving the screen releases the mic

  const tap = async () => {
    setError('')
    try {
      if (state === 'idle') {
        onStart?.()
        stop.current = await startRecording((l) => setLevel((old) => Math.max(Math.min(1, l.rms * 8), old * 0.9)))
        setState('rec')
        return
      }
      setState('busy')
      const wav = await stop.current!()
      stop.current = null
      const fd = new FormData()
      fd.append('text', text); fd.append('audio', wav, 'rec.wav'); fd.append('mode', mode); fd.append('focus', focus)
      onResult(await post('/api/assess', fd))
    } catch (e) { setError((e as Error).message) }
    setState('idle')
  }
  return (
    <div className="micwrap">
      <button className={'mic ' + state} onClick={tap} disabled={state === 'busy'} aria-label={state === 'rec' ? 'Stop' : 'Record'}
        style={state === 'rec' ? { boxShadow: `0 0 0 ${6 + level * 22}px rgba(232,93,74,.22)` } : undefined}>
        {state === 'rec' ? '■' : state === 'busy' ? '…' : '🎤'}
      </button>
      <p className="hint">{state === 'rec' ? 'Listening. Tap when you’re done.' : state === 'busy' ? 'Checking…' : 'Tap and speak'}</p>
      {error && <p className="error">{error}</p>}
    </div>
  )
}

// which words were wrong, at a glance
export function Marks({ r }: { r: Result }) {
  if (r.azure?.error) return <p className="hint">{r.azure.error}</p>
  if (!r.azure?.words?.length) return null
  return <p className="marks">{r.azure.words.map((w, i) => <span key={i} className={w.status}>{w.text} </span>)}</p>
}

// plain spellings instead of phonetic symbols
const SOUNDS: Record<string, string> = {
  θ: 'th', ð: 'th', ʃ: 'sh', ʒ: 'zh', tʃ: 'ch', dʒ: 'j', ŋ: 'ng', ɹ: 'r', j: 'y', ɾ: 't', ɡ: 'g', iː: 'ee', i: 'ee', ɪ: 'i (as in sit)',
  ɛ: 'e (as in bed)', æ: 'a (as in cat)', ʌ: 'u (as in cup)', ɑː: 'o (as in hot)', ɔː: 'aw', ɔ: 'aw', ʊ: 'oo (as in book)',
  uː: 'oo (as in food)', eɪ: 'ay', oʊ: 'oh', aɪ: 'eye', aʊ: 'ow', ɔɪ: 'oy', ə: 'uh', ɐ: 'uh', ᵻ: 'i (as in sit)', ɚ: 'er', ɜː: 'er',
}
const say = (p: string) => `“${SOUNDS[p] ?? p}”`
// the first sentence of the tip is enough; drop the ones that only point at another symbol
const plain = (tip?: string) => (tip ?? '').replace(/^Close, but it drifted toward \/.+?\/\. /, '').replace(/\/([^/ ]+)\//g, (_, p) => say(p)).split(/(?<=\.) /).slice(0, 2).join(' ')

// one verdict, one thing to fix
export function verdict(r: Result, mode: string, focus: string) {
  if (r.audio_quality.too_quiet) return { good: false, head: 'I could barely hear you', tip: 'Move closer to the mic and speak up.' }
  const a = r.azure
  if (a && a.passed === false) return { good: false, head: 'Not yet', tip: plain(a.tip) }
  if (a?.passed && mode !== 'melody') return { good: true, head: 'Nailed it', tip: a.tip! }
  if (mode === 'melody') {
    if (!a?.passed && (r.scores.phonemes ?? 0) < 50) return { good: false, head: 'I didn’t catch those words', tip: 'Say the sentence on screen, clearly.' }
    const m = r.range
    const good = !!m && m.you >= 0.7 * m.native  // pitch movement only: shouting doesn't change it
    return {
      good, head: good ? 'That had life in it' : 'Still too flat',
      tip: !m ? 'Say the whole sentence again.' : good ? 'Your voice went up and down like the coach’s.'
        : 'Make it bigger: go higher on the red word and drop low at the end.',
    }
  }
  for (const w of r.words) {
    const p = w.phones.find((x) => x.target && x.status === 'red') ?? w.phones.find((x) => x.target && x.status === 'yellow')
    if (p) return {
      good: p.status !== 'red' && !!r.passed, head: p.status === 'red' ? 'Not yet' : 'Close, make it cleaner',
      tip: `In “${w.text}”, ${p.heard === null ? `the ${say(p.p)} sound went missing` : p.heard === p.p || say(p.heard) === say(p.p) ? `the ${say(p.p)} sound was unclear` : `the ${say(p.p)} sound came out like ${say(p.heard)}`}. ${plain(p.tip)}`,
    }
  }
  return r.passed ? { good: true, head: 'Nailed it', tip: `Every ${focus} sound was clear.` }
    : { good: false, head: 'I couldn’t check that one', tip: 'Say it once more, clearly.' }
}

// the coach's sentence with help: a voice line over each word, important words in red
function Guide({ text }: { text: string }) {
  const [words, setWords] = useState<{ text: string; stress: boolean; line: number[] }[]>([])
  useEffect(() => {
    setWords([])
    let live = true
    fetch('/api/guide?text=' + encodeURIComponent(text)).then((r) => r.json()).then((r) => live && setWords(r.words ?? [])).catch(() => {})
    return () => { live = false }
  }, [text])
  if (!words.length) return <p className="say">{text}</p>
  return (
    <p className="guide" aria-label={text}>
      {words.map((w, i) => (
        <span key={i} className={w.stress ? 'stress' : ''}>
          <svg viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden="true">
            <polyline points={w.line.map((v, j) => `${(100 * j) / Math.max(1, w.line.length - 1)},${36 - 32 * v}`).join(' ')} />
          </svg>
          {w.text}
        </span>
      ))}
    </p>
  )
}

function Drill({ items, mode, focus, label, onDone }: { items: string[]; mode: string; focus: string; label: string; onDone: (passed: number) => void }) {
  const [i, setI] = useState(0)
  const [res, setRes] = useState<Result | null>(null)
  const [passed, setPassed] = useState<boolean[]>([])
  const [alone, setAlone] = useState(false)  // the try without help
  const text = items[i]
  const sentence = mode !== 'word'
  const testing = sentence && alone
  const coach = useVoice(text)
  const v = res && verdict(res, mode, focus)
  const [tries, setTries] = useState(0)
  const stuck = tries >= 3
  const next = () => {
    setTries(0)
    if (i + 1 === items.length) return onDone(passed.filter(Boolean).length)
    setI(i + 1); setRes(null); setAlone(false)
  }
  return (
    <div className="card center">
      <p className="eyebrow">{label} {i + 1} of {items.length}</p>
      {testing ? <><p className="eyebrow">Now without help</p><p className="say">{text}</p></>
        : <>
          {sentence ? <Guide text={text} /> : <p className="say word1">{text}</p>}
          <button className="ghost" onClick={() => play(coach)} disabled={!coach}>🔊 Hear the coach</button>
        </>}
      <Mic key={text + alone} onStart={() => { setRes(null); setTries((n) => n + 1) }} text={text} mode={mode} focus={mode === 'melody' ? '' : focus} onResult={(r) => {
        setRes(r)
        if ((!sentence || alone) && verdict(r, mode, focus).good) setPassed((p) => { const q = [...p]; q[i] = true; return q })
      }} />
      {v && <div className={'verdict ' + (v.good ? 'good' : 'bad')}>
        <b>{v.head}</b><Marks r={res!} /><p>{v.tip}</p>
        <div className="row">
          <button className="ghost" onClick={() => play(res!.user_audio)}>▶ Hear me</button>
          {!testing && <button className="ghost" onClick={() => play(coach)}>🔊 Coach again</button>}
        </div>
      </div>}
      {!res && stuck && <button className="link" onClick={next}>Skip</button>}
      {res && (v?.good || stuck) && (sentence && !alone
        ? <button className={v?.good ? 'primary' : 'link'} onClick={() => { setAlone(true); setRes(null); setTries(0) }}>Now without help →</button>
        : <button className={v?.good ? 'primary' : 'link'} onClick={next}>{v?.good ? 'Next →' : 'Move on for now'}</button>)}
    </div>
  )
}

function CheckDay({ day, first, onExit, onPlan }: { day: number; first: Day | undefined; onExit: () => void; onPlan: (p: Plan) => void }) {
  const [res, setRes] = useState<Result | null>(null)
  const coach = useVoice(PARAGRAPH)
  const c: Checkup | undefined = res?.checkup
  const move = c?.voice?.you.range_st ?? null
  const save = async () => {
    const r = await post('/api/plan/done', JSON.stringify({
      day, score: res!.scores.phonemes, move, weak: c?.groups.map((g) => g.name) ?? [],
      flat: !!c?.voice?.notes.some((n) => n.name === 'Flat'),
    }), true)
    onPlan(r.plan); onExit()
  }
  if (!res) return (
    <div className="card center">
      <p className="eyebrow">Read this out loud, in your normal voice</p>
      <p className="para">{PARAGRAPH}</p>
      <button className="ghost" onClick={() => play(coach)} disabled={!coach}>🔊 Hear the coach first</button>
      <Mic text={PARAGRAPH} mode="check" focus="" onResult={setRes} />
    </div>
  )
  return (
    <div className="card">
      {day > 1 && first?.score != null && <>
        <h2>Day 1 → today</h2>
        <div className="compare">
          <div><span>Clear sounds</span><b>{first.score} → {res.scores.phonemes}</b></div>
          <div><span>Pitch movement</span><b>{first.move ?? '–'} → {move ?? '–'}</b></div>
        </div>
      </>}
      <h2>{day === 1 ? 'What we’ll work on' : 'Still worth practicing'}</h2>
      <ol className="weaklist">
        {c?.voice?.notes.map((n) => <li key={n.name}><b>{n.name === 'Flat' ? 'Your voice is flat' : n.name + ' voice'}</b><span>{n.tip}</span></li>)}
        {c?.groups.map((g) => <li key={g.name}><b>{TITLES[g.name] ?? g.name}</b><span>Missed in: {g.words.join(', ')}</span></li>)}
      </ol>
      <button className="primary" onClick={save}>{day === 1 ? 'Build my week →' : 'Save and finish →'}</button>
      <button className="link" onClick={() => setRes(null)}>Record again</button>
    </div>
  )
}

function LessonDay({ day, onExit, onPlan }: { day: Day; onExit: () => void; onPlan: (p: Plan) => void }) {
  const [lesson, setLesson] = useState<Lesson | null>(null)
  const [stage, setStage] = useState<'learn' | 'ear' | 'words' | 'sentences' | 'done'>('learn')
  const [words, setWords] = useState(0)
  const [score, setScore] = useState(0)
  useEffect(() => { fetch('/api/lesson?focus=' + encodeURIComponent(day.focus)).then((r) => r.json()).then(setLesson) }, [day.focus])
  if (!lesson) return <p className="hint">Loading…</p>
  const melody = day.focus === 'Melody'
  const total = lesson.words.length + lesson.sentences.length

  const finish = async (sentences: number) => {
    const pct = Math.round((100 * (words + sentences)) / total)
    setScore(pct); setStage('done')
    onPlan((await post('/api/plan/done', JSON.stringify({ day: day.day, score: pct }), true)).plan)
  }
  if (stage === 'learn') return (
    <div className="card">
      <p className="eyebrow">Why it matters</p><p>{lesson.why}</p>
      <p className="eyebrow">How to do it</p><p className="how">{lesson.how}</p>
      <button className="primary" onClick={() => setStage(melody ? 'sentences' : 'ear')}>I’m ready →</button>
    </div>
  )
  if (stage === 'ear') return <div className="card"><p className="eyebrow">First, train your ear</p><EarQuiz focus={day.focus} onDone={() => setStage('words')} /></div>
  if (stage === 'words') return <Drill key="words" items={lesson.words} mode="word" focus={day.focus} label="Word" onDone={(n) => { setWords(n); setStage('sentences') }} />
  if (stage === 'sentences') return <Drill key="sentences" items={lesson.sentences} mode={melody ? 'melody' : 'lesson'} focus={day.focus} label="Sentence" onDone={finish} />
  return (
    <div className="card center">
      <p className="big">{score >= 70 ? '🎉' : '💪'}</p>
      <h2>Day {day.day} done: {score}% nailed</h2>
      <p>{score >= 70 ? 'Great work. Use it today: read something out loud with this in mind.' : 'This one is hard for you, which is why it’s worth it. Do this day once more tonight.'}</p>
      <button className="primary" onClick={onExit}>Back to my week</button>
    </div>
  )
}

// one color per day
const COLORS = ['#e8453c', '#f07c1e', '#0f9d58', '#0b8fce', '#6247d9', '#d13c8c', '#c99400']
const tint = (day: number) => ({ '--day': COLORS[day - 1] }) as React.CSSProperties

export default function Coach() {
  const [plan, setPlan] = useState<Plan | null | undefined>(undefined)
  const [open, setOpen] = useState<number | null>(null)
  useEffect(() => { fetch('/api/plan').then((r) => r.json()).then((r) => setPlan(r.plan)) }, [])
  if (plan === undefined) return <p className="hint">Loading…</p>

  const days: Day[] = plan?.days ?? [{ day: 1, focus: 'Check', score: null, move: null }]
  const today = days.find((d) => d.score === null)
  const current = days.find((d) => d.day === open)

  if (current) return (
    <div style={tint(current.day)}>
      <div className="lessonhead">
        <button className="link" onClick={() => setOpen(null)}>← My week</button>
        <h1>{title(current.focus, current.day)}</h1>
        <p className="eyebrow">Day {current.day} of 7</p>
      </div>
      {current.focus === 'Check'
        ? <CheckDay day={current.day} first={days[0]} onExit={() => setOpen(null)} onPlan={setPlan} />
        : <LessonDay key={current.day} day={current} onExit={() => setOpen(null)} onPlan={setPlan} />}
    </div>
  )
  return (
    <>
      <div className="hero" style={tint(today?.day ?? 7)}>
        <p className="eyebrow">{today ? `Day ${today.day} of 7 · about ${today.focus === 'Check' ? 3 : 10} minutes` : 'Week complete'}</p>
        <h1>{today ? title(today.focus, today.day) : 'You finished your week'}</h1>
        <p>{!plan ? 'Read one short paragraph. I’ll find your biggest habits and build your week around them.'
          : today ? 'One habit today. Listen, copy, fix.' : 'Redo any day below to keep improving.'}</p>
        {today && <button className="primary light" onClick={() => setOpen(today.day)}>{plan ? 'Start today’s lesson →' : 'Start →'}</button>}
      </div>
      {plan && <ol className="week">
        {days.map((d) => (
          <li key={d.day} style={tint(d.day)}>
            <button className={d === today ? 'now' : d.score !== null ? 'did' : ''} onClick={() => setOpen(d.day)}>
              <span className="num">{d.score !== null ? '✓' : d.day}</span>
              <span className="name">{title(d.focus, d.day)}</span>
              {d.score !== null && <span className="pts">{d.score}{d.focus === 'Check' ? '' : '%'}</span>}
            </button>
          </li>
        ))}
      </ol>}
      <p className="hint">Honest goal: a week won’t make you sound born in America, but it can fix habits people notice. Keep going after day 7.</p>
    </>
  )
}
