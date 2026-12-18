// Records with MediaRecorder, then decodes and resamples to 16 kHz mono WAV in the browser (no ffmpeg needed).
export type Level = { rms: number; peak: number }

export async function startRecording(onLevel?: (l: Level) => void): Promise<() => Promise<Blob>> {
  const stream = await navigator.mediaDevices.getUserMedia({
    // auto gain off: it changes your level mid-take, which made scores less comparable between attempts
    audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
  })
  const meterCtx = new AudioContext()
  const an = meterCtx.createAnalyser()
  an.fftSize = 2048
  meterCtx.createMediaStreamSource(stream).connect(an)
  const buf = new Float32Array(an.fftSize)
  let raf = 0
  const tick = () => {
    an.getFloatTimeDomainData(buf)
    let sum = 0, peak = 0
    for (const v of buf) { sum += v * v; peak = Math.max(peak, Math.abs(v)) }
    onLevel?.({ rms: Math.sqrt(sum / buf.length), peak })
    raf = requestAnimationFrame(tick)
  }
  tick()
  const rec = new MediaRecorder(stream)
  const chunks: Blob[] = []
  rec.ondataavailable = (e) => chunks.push(e.data)
  rec.start()
  return () =>
    new Promise((resolve) => {
      rec.onstop = async () => {
        cancelAnimationFrame(raf)
        meterCtx.close()
        stream.getTracks().forEach((t) => t.stop())
        resolve(await toWav16k(new Blob(chunks, { type: rec.mimeType })))
      }
      rec.stop()
    })
}

async function toWav16k(blob: Blob): Promise<Blob> {
  const decoded = await new AudioContext().decodeAudioData(await blob.arrayBuffer())
  const off = new OfflineAudioContext(1, Math.ceil(decoded.duration * 16000), 16000)
  const src = off.createBufferSource()
  src.buffer = decoded
  src.connect(off.destination)
  src.start()
  const pcm = (await off.startRendering()).getChannelData(0)
  const buf = new DataView(new ArrayBuffer(44 + pcm.length * 2))
  const str = (o: number, s: string) => [...s].forEach((c, i) => buf.setUint8(o + i, c.charCodeAt(0)))
  str(0, 'RIFF'); buf.setUint32(4, 36 + pcm.length * 2, true); str(8, 'WAVE'); str(12, 'fmt ')
  buf.setUint32(16, 16, true); buf.setUint16(20, 1, true); buf.setUint16(22, 1, true)
  buf.setUint32(24, 16000, true); buf.setUint32(28, 32000, true); buf.setUint16(32, 2, true); buf.setUint16(34, 16, true)
  str(36, 'data'); buf.setUint32(40, pcm.length * 2, true)
  pcm.forEach((v, i) => buf.setInt16(44 + i * 2, Math.max(-1, Math.min(1, v)) * 0x7fff, true))
  return new Blob([buf], { type: 'audio/wav' })
}

export function playSegment(url: string, start: number, end: number) {
  const a = new Audio(url)
  a.onloadedmetadata = () => {
    a.currentTime = start
    a.play().then(() => setTimeout(() => a.pause(), (end - start) * 1000 + 80))
  }
}
