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
      <div className="buttons"><button onClick={onDone}>Continue →</button>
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

export type ReviewItem = { text: string; focus: string; step: number; due: string; last: string }
export function Review({ due, onPractice }: { due: ReviewItem[]; onPractice: (r: ReviewItem) => void }) {
  return (
    <div className="card">
      <h2>Today's review</h2>
      {due.length === 0 && <p className="hint">Nothing to review today.</p>}
      {due.map((r) => (
        <div key={r.text} className="rev">
          <span>{r.text}</span>
          <button onClick={() => onPractice(r)}>Practice</button>
        </div>
      ))}
    </div>
  )
}
