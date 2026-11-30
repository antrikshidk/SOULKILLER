// Pure helpers and 2D Canvas HUD renderer shared by the Holo-Call PiP fallback
// (<canvas> + <video>.requestPictureInPicture()) and unit tests.

/** Zero-padded HUD timer: `84` -> `01:24`, `3725` -> `1:02:05`. */
export function formatHudTimer(seconds) {
  if (!Number.isFinite(seconds) || seconds <= 0) return '00:00'
  const total = Math.floor(seconds)
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  const mm = String(m).padStart(2, '0')
  const ss = String(s).padStart(2, '0')
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`
}

/** Local system wall-clock `HH:MM`. */
export function formatLocalClock(date = new Date()) {
  const hh = String(date.getHours()).padStart(2, '0')
  const mm = String(date.getMinutes()).padStart(2, '0')
  return `${hh}:${mm}`
}

/** Synthesize or smooth 14 equalizer bar heights in [0.12, 1.0]. */
export function sampleWaveformBars(bands = 14, { playing = false, time = 0, liveLevels = null } = {}) {
  const out = []
  if (!playing) {
    for (let i = 0; i < bands; i++) out.push(0.14)
    return out
  }
  if (Array.isArray(liveLevels) && liveLevels.length >= bands) {
    for (let i = 0; i < bands; i++) {
      out.push(Math.max(0.16, Math.min(1, liveLevels[i] * 1.15)))
    }
    return out
  }
  for (let i = 0; i < bands; i++) {
    const wave =
      0.5 +
      0.32 * Math.sin(time * 7.4 + i * 0.85) +
      0.18 * Math.cos(time * 12.1 - i * 1.3)
    out.push(Math.max(0.16, Math.min(1, wave)))
  }
  return out
}

function fitEllipsis(ctx, text, maxWidth) {
  const raw = String(text || '')
  if (!raw || ctx.measureText(raw).width <= maxWidth) return raw
  let trimmed = raw
  while (trimmed.length > 1 && ctx.measureText(`${trimmed}…`).width > maxWidth) {
    trimmed = trimmed.slice(0, -1)
  }
  return `${trimmed}…`
}

/**
 * Draw one crisp 840x264 (@2x of 420x132) Cyberpunk 2077 Holo-Call HUD frame.
 */
export function drawHoloHudFrame(ctx, state) {
  const W = 840
  const H = 264
  ctx.save()
  ctx.clearRect(0, 0, W, H)

  // Outer void
  ctx.fillStyle = '#07080c'
  ctx.fillRect(0, 0, W, H)

  // Chamfered main panel
  const pad = 12
  const cut = 22
  ctx.beginPath()
  ctx.moveTo(pad + cut, pad)
  ctx.lineTo(W - pad, pad)
  ctx.lineTo(W - pad, H - pad - cut)
  ctx.lineTo(W - pad - cut, H - pad)
  ctx.lineTo(pad, H - pad)
  ctx.lineTo(pad, pad + cut)
  ctx.closePath()

  ctx.fillStyle = 'rgba(12, 14, 18, 0.92)'
  ctx.fill()
  ctx.lineWidth = 2
  ctx.strokeStyle = 'rgba(255, 42, 75, 0.55)'
  ctx.stroke()

  // Clip interior for scanlines
  ctx.save()
  ctx.clip()

  // Corner reticle brackets (cyan / crimson)
  const bLen = 22
  ctx.lineWidth = 4
  ctx.strokeStyle = '#00f0ff'
  ctx.beginPath()
  ctx.moveTo(pad + 4, pad + bLen)
  ctx.lineTo(pad + 4, pad + 4)
  ctx.lineTo(pad + bLen, pad + 4)
  ctx.moveTo(W - pad - bLen, H - pad - 4)
  ctx.lineTo(W - pad - 4, H - pad - 4)
  ctx.lineTo(W - pad - 4, H - pad - bLen)
  ctx.stroke()

  ctx.strokeStyle = '#ff2a4b'
  ctx.beginPath()
  ctx.moveTo(W - pad - bLen, pad + 4)
  ctx.lineTo(W - pad - 4, pad + 4)
  ctx.lineTo(W - pad - 4, pad + bLen)
  ctx.moveTo(pad + 4, H - pad - bLen)
  ctx.lineTo(pad + 4, H - pad - 4)
  ctx.lineTo(pad + bLen, H - pad - 4)
  ctx.stroke()

  // Left block: square album art + Kiroshi crimson frame + waveform
  const artSize = 184
  const artX = 30
  const artY = 40
  ctx.fillStyle = '#12151f'
  ctx.fillRect(artX, artY, artSize, artSize)

  if (state.coverImage && state.coverImage.complete && state.coverImage.naturalWidth > 0) {
    ctx.drawImage(state.coverImage, artX, artY, artSize, artSize)
  } else {
    ctx.fillStyle = '#ff2a4b'
    ctx.font = 'bold 52px ui-monospace, Consolas, monospace'
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    const letter = String(state.title || 'S').trim().charAt(0).toUpperCase() || 'S'
    ctx.fillText(letter, artX + artSize / 2, artY + artSize / 2)
    ctx.textAlign = 'left'
    ctx.textBaseline = 'alphabetic'
  }

  // Waveform overlay along bottom of cover art
  ctx.fillStyle = 'rgba(7, 8, 12, 0.78)'
  ctx.fillRect(artX, artY + artSize - 52, artSize, 52)
  const bars = sampleWaveformBars(14, {
    playing: state.playing,
    time: state.nowSec || 0,
    liveLevels: state.liveLevels,
  })
  const barGap = 4
  const barW = (artSize - 20 - barGap * (bars.length - 1)) / bars.length
  bars.forEach((lvl, i) => {
    const bh = Math.max(4, Math.round(lvl * 40))
    const bx = artX + 10 + i * (barW + barGap)
    const by = artY + artSize - 8 - bh
    ctx.fillStyle = i % 3 === 0 ? '#00f0ff' : '#ff2a4b'
    ctx.fillRect(bx, by, barW, bh)
  })

  ctx.lineWidth = 2
  ctx.strokeStyle = 'rgba(255, 42, 75, 0.85)'
  ctx.strokeRect(artX, artY, artSize, artSize)

  // Right HUD telemetry column
  const rx = 236
  const rw = W - rx - 30

  // Top status line: // INCOMING STREAM + quality badge + clock + timer
  ctx.fillStyle = state.playing ? '#ff2a4b' : '#7f89a1'
  ctx.beginPath()
  ctx.arc(rx + 6, 52, 5, 0, Math.PI * 2)
  ctx.fill()

  ctx.fillStyle = '#00f0ff'
  ctx.font = 'bold 15px ui-monospace, Consolas, monospace'
  ctx.fillText('// INCOMING STREAM', rx + 16, 56)

  const badge = String(state.quality || '').toUpperCase()
  if (badge) {
    ctx.font = 'bold 14px ui-monospace, Consolas, monospace'
    const bw = ctx.measureText(badge).width + 12
    const bx = rx + 190
    ctx.fillStyle = state.isLossless ? 'rgba(0, 240, 255, 0.14)' : 'rgba(255, 42, 75, 0.16)'
    ctx.fillRect(bx, 39, bw, 23)
    ctx.strokeStyle = state.isLossless ? 'rgba(0, 240, 255, 0.65)' : 'rgba(255, 42, 75, 0.6)'
    ctx.lineWidth = 1.5
    ctx.strokeRect(bx, 39, bw, 23)
    ctx.fillStyle = state.isLossless ? '#00f0ff' : '#ffd3db'
    ctx.fillText(badge, bx + 6, 56)
  }

  const timerText = `${state.clock || '00:00'}  ${formatHudTimer(state.currentTime)} / ${formatHudTimer(state.duration)}`
  ctx.font = 'bold 15px ui-monospace, Consolas, monospace'
  ctx.fillStyle = '#9aa6be'
  ctx.textAlign = 'right'
  ctx.fillText(timerText, rx + rw, 56)
  ctx.textAlign = 'left'

  // Uppercase title & artist subtitle
  ctx.fillStyle = '#ffffff'
  ctx.font = 'bold 29px ui-monospace, Consolas, monospace'
  ctx.fillText(fitEllipsis(ctx, String(state.title || 'NO SIGNAL').toUpperCase(), rw), rx, 126)

  ctx.fillStyle = '#9aa6be'
  ctx.font = '21px ui-monospace, Consolas, monospace'
  ctx.fillText(fitEllipsis(ctx, state.subtitle || '', rw), rx, 162)

  // State indicator pill
  ctx.font = 'bold 16px ui-monospace, Consolas, monospace'
  ctx.fillStyle = state.playing ? '#00f0ff' : '#ff2a4b'
  const statusWord = state.playing ? '▶ LINK ACTIVE // LIVE AUDIO' : '⏸ STREAM HOLD // PAUSED'
  ctx.fillText(statusWord, rx, 200)

  // Bottom crimson progress bar
  const barY = 218
  const barH = 6
  const ratio = state.duration > 0 ? Math.max(0, Math.min(1, state.currentTime / state.duration)) : 0
  ctx.fillStyle = 'rgba(255, 255, 255, 0.14)'
  ctx.fillRect(rx, barY, rw, barH)
  ctx.fillStyle = '#ff2a4b'
  ctx.fillRect(rx, barY, Math.round(rw * ratio), barH)

  // Subtle CRT scanlines across whole frame
  ctx.fillStyle = 'rgba(0, 0, 0, 0.18)'
  for (let y = pad; y < H - pad; y += 6) {
    ctx.fillRect(pad, y, W - pad * 2, 2)
  }

  ctx.restore()
  ctx.restore()
}
