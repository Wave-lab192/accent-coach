import { useEffect, useState } from 'react'

type EarItem = { group: string; pair: string; options: string[]; played: string; audio: string }
const ROUNDS = 6

const postJson = (url: string, body: object) =>
  fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then((r) => r.json())

// Ear warm-up: hear one word of a minimal pair, pick which one it was.
export function EarQuiz({ focus, onDone }: { focus: string; onDone: () => void }) {
  const [item, setItem] = useState<EarItem | null>(null)
  const [picked, setPicked] = useState('')
  const [round, setRound] = useState(0)
  const [right, setRight] = useState(0)

  const next = () => {
    setPicked('')
    fetch('/api/ear?focus=' + encodeURIComponent(focus)).then((r) => r.json()).then((it: EarItem) => {
      setItem(it); new Audio(it.audio).play()
    })
  }
  useEffect(() => { setRound(0); setRight(0); next() }, [focus])  // eslint-disable-line react-hooks/exhaustive-deps

  const pick = (w: string) => {
    if (!item || picked) return
    setPicked(w)
    if (w === item.played) setRight((r) => r + 1)
    postJson('/api/ear', { group: item.group, pair: item.pair, played: item.played, picked: w })
  }

  if (round >= ROUNDS) return (
    <div>
      <p>Ear warm-up done: <b>{right} / {ROUNDS}</b> heard right.{right < ROUNDS && ' Listen again to the pairs you missed before you speak them.'}</p>
      <div className="buttons"><button onClick={onDone}>Next: Listen →</button>
        <button onClick={() => { setRound(0); setRight(0); next() }}>Another round</button></div>
    </div>
  )
  if (!item) return <p className="busy">Loading…</p>
  return (
    <div>
      <p>Round {round + 1} / {ROUNDS} · <small>{item.group}</small> · Which word did you hear?</p>
      <div className="buttons">
        <button onClick={() => new Audio(item.audio).play()}>▶ Play again</button>
        {item.options.map((w) => (
          <button key={w} className={'big ' + (picked ? (w === item.played ? 'okb' : w === picked ? 'badb' : '') : '')} onClick={() => pick(w)}>{w}</button>
        ))}
        {picked && <button onClick={() => { setRound(round + 1); if (round + 1 < ROUNDS) next() }}>Next →</button>}
        <button onClick={onDone} className="link">Skip warm-up</button>
      </div>
      {picked && <p className={picked === item.played ? 'ok' : 'error'}>{picked === item.played ? '✓ Right.' : `✗ It was “${item.played}”. Play it again and listen for the difference.`}</p>}
    </div>
  )
}

// Swap & Say: same pattern, new words. Pick a swapped line or type your own.
export function SwapSay({ text, focus, onPick }: { text: string; focus: string; onPick: (t: string) => void }) {
  const [swaps, setSwaps] = useState<{ text: string; old: string; new: string }[] | null>(null)
  const [own, setOwn] = useState('')
  useEffect(() => { postJson('/api/swaps', { text, focus }).then(setSwaps) }, [text, focus])
  return (
    <div>
      <p>Now say the same kind of sentence with different words, so the sound sticks outside this one line.</p>
      {swaps && swaps.length > 0 && <div className="buttons col">
        {swaps.map((s) => <button key={s.text} onClick={() => onPick(s.text)}>{s.old} → <b>{s.new}</b>: {s.text}</button>)}
      </div>}
      {swaps && swaps.length === 0 && <p><small>No swappable words in this line, so type your own sentence.</small></p>}
      <div className="buttons">
        <input value={own} onChange={(e) => setOwn(e.target.value)} placeholder="…or type your own sentence with the same sound" />
        <button disabled={!own.trim()} onClick={() => onPick(own.trim())}>Use mine →</button>
      </div>
    </div>
  )
}

export type ReviewItem = { text: string; focus: string; step: number; due: string; last: string }
const DAYS = [1, 3, 7, 14, 30]

export function Review({ due, all, onPractice }: { due: ReviewItem[]; all: ReviewItem[]; onPractice: (r: ReviewItem) => void }) {
  return (
    <>
      <section>
        <h2>Today's review <small>({due.length} due)</small></h2>
        {due.length === 0 && <p>Nothing due. Lines you practice with a target sound come back here after 1, 3, 7, 14 and 30 days; a miss sends a line back to 1 day.</p>}
        {due.map((r) => (
          <div key={r.text} className="rev">
            <span>{r.text} <span className="tag">{r.focus}</span></span>
            <button onClick={() => onPractice(r)}>Practice</button>
          </div>
        ))}
      </section>
      {all.length > due.length && <section>
        <h2>Coming up</h2>
        <table><thead><tr><th>Line</th><th>Target</th><th>Due</th><th>Interval</th></tr></thead>
          <tbody>{all.filter((r) => !due.some((d) => d.text === r.text)).map((r) => (
            <tr key={r.text}><td>{r.text}</td><td>{r.focus}</td><td>{r.due.slice(0, 16)}</td><td>{DAYS[r.step]} d</td></tr>
          ))}</tbody></table>
      </section>}
    </>
  )
}
