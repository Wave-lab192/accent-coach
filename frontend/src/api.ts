import type { Curves } from './PitchCanvas'

export type Sentence = { level: number; focus: string; text: string }
export type Phone = { p: string; heard: string | null; status: Status; gop: number; leaning: string | null; tip?: string; stress: number; target?: boolean }
export type Status = 'green' | 'yellow' | 'red'
export type Word = {
  text: string; status: Status; ipa_target: string; ipa_heard: string; notes: string[]
  syllables: { ipa: string; stressed: boolean; status: Status }[]; phones: Phone[]
  start: number; end: number; ref_start: number; ref_end: number; stress_ok: boolean | null
}
export type Result = {
  scores: { overall: number; phonemes: number; stress: number | null; intonation: number | null }
  summary: string; words: Word[]; connected: { kind: string; words: string; note: string }[]
  pitch: Curves; intonation_note: string; user_audio: string; ref_audio: string
  audio_quality: { clipped: boolean; too_quiet: boolean; level_db: number }
  focus: string; passed: boolean | null; next_review_days: number | null; targets_off?: string[]; checkup?: Checkup; range?: { you: number; native: number } | null
}
// covers every trouble group: TH, L/R, V/W, S/SH/CH, long/short and open vowels, final consonants, clusters; ends with a question
export const PARAGRAPH = "Last Thursday, my brother and I took the early train to a little village by the river. The weather was warm, but a strong wind blew across the fields. We visited three small shops, bought fresh bread and cheese, and sat beside the water to eat. She asked whether we would like a cup of hot coffee. I really enjoyed the whole trip. Would you like to go there with us next week?"
export type Checkup = {
  groups: { name: string; accuracy: number; words: string[] }[]
  voice: null | { notes: { name: string; tip: string }[]; you: Record<string, number>; native: Record<string, number> | null }
}
export const STEPS = ['Ear warm-up', 'Listen', 'Slow shadow', 'Shadow', 'Record & compare', 'Swap & Say']

export const post = async (url: string, body: BodyInit, json = false) => {
  const r = await fetch(url, { method: 'POST', body, headers: json ? { 'Content-Type': 'application/json' } : {} })
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? r.statusText)
  return r.json()
}
