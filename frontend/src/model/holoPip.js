// Persistent Cyberpunk 2077 Holo-Call / Kiroshi HUD controller:
// - Desktop host (pywebview Edge WebView2): opens a frameless, transparent,
//   always-on-top WebView2 HUD window (`/?hud=1`) synced via BroadcastChannel.
// - Browser fallback: prefers Document Picture-in-Picture (420x132), then
//   <canvas> + <video> PiP, then draggable in-app Holo dock.
import { createApp, ref, watch } from 'vue'
import HoloHudWidget from '/src/components/player/HoloHudWidget.vue'
import { HOLO_HUD_CSS } from '/src/lib/holoHudStyles'
import { drawHoloHudFrame, formatLocalClock } from '/src/lib/holoCanvasRenderer'
import { getWaveformLevels } from '/src/model/equalizer'
import { useLikes } from '/src/model/likes'
import { usePlayer } from '/src/model/player'
import { usePlayerPrefs } from '/src/model/playerPrefs'

const PIP_WIDTH = 420
const PIP_HEIGHT = 132
const HUD_HEARTBEAT_MS = 5000
const HUD_CHANNEL_NAME = 'soulkiller-hud-sync'

const pipOpen = ref(false)
const pipMode = ref('none') // 'none' | 'desktop' | 'document' | 'video' | 'dock'
export const isDesktopApp = ref(
  typeof window !== 'undefined' && Boolean(window.pywebview)
)

let docPipWin = null
let docPipApp = null
let docHeartbeatTimer = null
let videoEl = null
let canvasEl = null
let videoDrawTimer = null
let videoHeartbeatTimer = null
let dockHeartbeatTimer = null
let desktopSyncTimer = null
let hudChannel = null
let coverCacheUrl = ''
let coverCacheImg = null
let initialized = false
let opening = false
let hasUserInteracted = false
let manualCloseAt = 0
let blurTimer = null

function hasDesktopHudApi() {
  return (
    typeof window !== 'undefined' &&
    Boolean(window.pywebview?.api?.toggle_hud)
  )
}

export function isHoloPipSupported() {
  return typeof window !== 'undefined'
}

function postHudState(open, beacon = false) {
  const body = JSON.stringify({ open: Boolean(open) })
  if (beacon && typeof navigator !== 'undefined' && navigator.sendBeacon) {
    try {
      navigator.sendBeacon(
        '/api/hud/state',
        new Blob([body], { type: 'application/json' })
      )
      return
    } catch {
      // Fall back to fetch below.
    }
  }
  if (typeof fetch === 'function') {
    fetch('/api/hud/state', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
      keepalive: true,
    }).catch(() => {})
  }
}

function postHudHeartbeat() {
  if (typeof fetch !== 'function') return
  fetch('/api/heartbeat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ source: 'hud' }),
    keepalive: true,
  }).catch(() => {})
}

function ensureCoverImage(url) {
  if (!url) return null
  if (url !== coverCacheUrl) {
    coverCacheUrl = url
    const img = new Image()
    img.crossOrigin = 'anonymous'
    img.src = url
    coverCacheImg = img
  }
  return coverCacheImg
}

function buildPlayerStateSnapshot(player, likes) {
  const tr = player.currentTrack.value
  const safeTrack = tr
    ? {
        file: tr.file || '',
        title: tr.title || '',
        name: tr.name || '',
        artist: tr.artist || '',
        album: tr.album || '',
        cover: tr.cover || '',
        hasCover: Boolean(tr.hasCover),
        telemetryFormat: tr.telemetryFormat || '',
        format: tr.format || '',
        isLossless: Boolean(tr.isLossless),
        isPodcast: Boolean(tr.isPodcast),
        stream: Boolean(tr.stream),
      }
    : null
  const liked = Boolean(tr?.file && likes.isLiked(tr.file))
  return {
    track: safeTrack,
    isPlaying: Boolean(player.isPlaying.value),
    playing: Boolean(player.isPlaying.value),
    currentTime: Number(player.currentTime.value || 0),
    duration: Number(player.duration.value || 0),
    volume: Number(player.volume.value ?? 0.85),
    isMuted: Boolean(player.isMuted.value),
    muted: Boolean(player.isMuted.value),
    isLiked: liked,
    liked,
    repeatMode: player.repeatMode?.value || 'off',
    quality: tr?.telemetryFormat || tr?.format || '',
    waveformLevels: getWaveformLevels(14),
  }
}

let lastDesktopPushAt = 0
let desktopPushTimer = null

function pushDesktopStateToPython(player, likes, force = false) {
  const pushFn =
    typeof window !== 'undefined' ? window.pywebview?.api?.push_player_state : null
  if (!pushFn) return
  const now = Date.now()
  if (!force && now - lastDesktopPushAt < 110) return
  lastDesktopPushAt = now
  try {
    const snap = buildPlayerStateSnapshot(player, likes)
    pushFn(JSON.stringify(snap))?.catch?.(() => {})
  } catch {
    // Ignore transient WebView2 bridge teardown errors.
  }
}

function broadcastHudSnapshot() {
  const player = usePlayer()
  const likes = useLikes()
  const payload = buildPlayerStateSnapshot(player, likes)
  pushDesktopStateToPython(player, likes, true)
  if (hudChannel) {
    hudChannel.postMessage({ type: 'state', payload })
  }
}

function cleanupDocumentPip({ notifyBackend = true } = {}) {
  if (docHeartbeatTimer !== null) {
    try {
      ;(docPipWin || window).clearInterval(docHeartbeatTimer)
    } catch {}
    docHeartbeatTimer = null
  }
  if (docPipApp) {
    try {
      docPipApp.unmount()
    } catch {}
    docPipApp = null
  }
  docPipWin = null
  if (pipMode.value === 'document') {
    pipOpen.value = false
    pipMode.value = 'none'
    if (notifyBackend) postHudState(false, true)
  }
}

function cleanupVideoPip({ notifyBackend = true } = {}) {
  if (videoDrawTimer !== null) {
    clearInterval(videoDrawTimer)
    videoDrawTimer = null
  }
  if (videoHeartbeatTimer !== null) {
    clearInterval(videoHeartbeatTimer)
    videoHeartbeatTimer = null
  }
  if (videoEl) {
    try {
      const stream = videoEl.srcObject
      stream?.getTracks?.().forEach((tr) => tr.stop())
      videoEl.srcObject = null
      videoEl.remove()
    } catch {}
    videoEl = null
  }
  canvasEl = null
  if (pipMode.value === 'video') {
    pipOpen.value = false
    pipMode.value = 'none'
    if (notifyBackend) postHudState(false, true)
  }
}

async function openDocumentPip() {
  const api = window.documentPictureInPicture
  if (!api?.requestWindow) return false

  const win = await api.requestWindow({
    width: PIP_WIDTH,
    height: PIP_HEIGHT,
    disallowReturnToOpener: false,
  })

  docPipWin = win
  const openedAt = Date.now()
  win.document.title = 'SOULKILLER // HOLO-CALL'
  const style = win.document.createElement('style')
  style.textContent = HOLO_HUD_CSS
  win.document.head.appendChild(style)

  const mountNode = win.document.createElement('div')
  mountNode.id = 'holo-hud-root'
  win.document.body.appendChild(mountNode)

  docPipApp = createApp(HoloHudWidget, {
    ownerWindow: win,
    onRequestClose: () => closePip({ byUser: true }),
  })
  docPipApp.mount(mountNode)

  if (win.closed) {
    cleanupDocumentPip({ notifyBackend: false })
    return false
  }

  pipOpen.value = true
  pipMode.value = 'document'
  postHudState(true)
  postHudHeartbeat()

  // Dedicated timer inside the visible PiP window survives main-tab throttling.
  docHeartbeatTimer = win.setInterval(postHudHeartbeat, HUD_HEARTBEAT_MS)

  win.addEventListener('pagehide', () => {
    const livedMs = Date.now() - openedAt
    const expectedClose = Date.now() - manualCloseAt < 300
    cleanupDocumentPip({ notifyBackend: true })
    if (!expectedClose && livedMs < 600) {
      openDockFallback()
      return
    }
    manualCloseAt = Date.now()
  })
  win.addEventListener('keydown', (event) => {
    if (event.altKey && event.key.toLowerCase() === 'p') {
      event.preventDefault()
      closePip({ byUser: true })
    }
  })
  return true
}

async function openVideoPipFallback() {
  if (
    typeof document === 'undefined' ||
    !document.pictureInPictureEnabled ||
    typeof HTMLCanvasElement === 'undefined'
  ) {
    return false
  }
  cleanupVideoPip({ notifyBackend: false })

  const player = usePlayer()
  canvasEl = document.createElement('canvas')
  canvasEl.width = 840
  canvasEl.height = 264
  const ctx = canvasEl.getContext('2d')
  if (!ctx || typeof canvasEl.captureStream !== 'function') return false

  const renderOnce = () => {
    const tr = player.currentTrack.value
    drawHoloHudFrame(ctx, {
      title: tr?.name || tr?.title || 'NO ACTIVE STREAM',
      subtitle: tr
        ? [tr.artist, tr.album].filter(Boolean).join(' · ')
        : 'SOULKILLER // STANDBY',
      quality: tr?.telemetryFormat || tr?.format || '',
      isLossless: Boolean(tr?.isLossless),
      playing: player.isPlaying.value,
      currentTime: player.currentTime.value,
      duration: player.duration.value,
      clock: formatLocalClock(),
      nowSec: performance.now() / 1000,
      liveLevels: getWaveformLevels(14),
      coverImage: tr?.hasCover && tr?.cover ? ensureCoverImage(tr.cover) : null,
    })
  }
  renderOnce()

  videoEl = document.createElement('video')
  videoEl.muted = true
  videoEl.playsInline = true
  videoEl.autoplay = true
  Object.assign(videoEl.style, {
    position: 'fixed',
    width: '1px',
    height: '1px',
    bottom: '0',
    right: '0',
    opacity: '0.001',
    pointerEvents: 'none',
  })
  document.body.appendChild(videoEl)

  const stream = canvasEl.captureStream(15)
  videoEl.srcObject = stream
  videoDrawTimer = setInterval(renderOnce, 66)

  await videoEl.play()
  if (videoEl.readyState < 1) {
    await new Promise((resolve) => {
      const done = () => resolve()
      videoEl?.addEventListener('loadedmetadata', done, { once: true })
      setTimeout(done, 400)
    })
  }
  if (typeof videoEl.requestPictureInPicture !== 'function') {
    cleanupVideoPip({ notifyBackend: false })
    return false
  }

  videoEl.addEventListener(
    'leavepictureinpicture',
    () => {
      manualCloseAt = Date.now()
      cleanupVideoPip({ notifyBackend: true })
    },
    { once: true }
  )

  try {
    await videoEl.requestPictureInPicture()
  } catch (err) {
    cleanupVideoPip({ notifyBackend: false })
    throw err
  }
  pipOpen.value = true
  pipMode.value = 'video'
  postHudState(true)
  postHudHeartbeat()
  videoHeartbeatTimer = setInterval(postHudHeartbeat, HUD_HEARTBEAT_MS)
  return true
}

function cleanupDockPip({ notifyBackend = true } = {}) {
  if (dockHeartbeatTimer !== null) {
    clearInterval(dockHeartbeatTimer)
    dockHeartbeatTimer = null
  }
  if (pipMode.value === 'dock') {
    pipOpen.value = false
    pipMode.value = 'none'
    if (notifyBackend) postHudState(false, true)
  }
}

function openDockFallback() {
  if (isDesktopApp.value || hasDesktopHudApi()) return false
  cleanupDockPip({ notifyBackend: false })
  pipOpen.value = true
  pipMode.value = 'dock'
  postHudState(true)
  postHudHeartbeat()
  dockHeartbeatTimer = setInterval(postHudHeartbeat, HUD_HEARTBEAT_MS)
  return true
}

export async function openPip({ auto = false } = {}) {
  if (typeof window === 'undefined' || opening) return false
  if (hasDesktopHudApi()) {
    const ok = await window.pywebview.api.open_hud()
    pipOpen.value = Boolean(ok)
    pipMode.value = ok ? 'desktop' : 'none'
    if (ok) broadcastHudSnapshot()
    return Boolean(ok)
  }
  if (isDesktopApp.value || window.pywebview) return false
  if (pipOpen.value) {
    if (!auto && docPipWin && !docPipWin.closed) {
      docPipWin.focus()
    }
    return true
  }
  opening = true
  try {
    try {
      if (await openDocumentPip()) return true
    } catch {
      // Document PiP blocked or unsupported; try canvas + video fallback cleanly.
    }
    try {
      if (await openVideoPipFallback()) return true
    } catch {
      cleanupVideoPip({ notifyBackend: false })
    }
    return openDockFallback()
  } finally {
    opening = false
  }
}

export function closePip({ byUser = false } = {}) {
  if (byUser) manualCloseAt = Date.now()
  if (hasDesktopHudApi()) {
    window.pywebview.api.close_hud().catch(() => {})
    pipOpen.value = false
    pipMode.value = 'none'
    return
  }
  if (docPipWin) {
    const w = docPipWin
    cleanupDocumentPip({ notifyBackend: true })
    try {
      w.close()
    } catch {}
  }
  if (
    typeof document !== 'undefined' &&
    document.pictureInPictureElement &&
    typeof document.exitPictureInPicture === 'function'
  ) {
    document.exitPictureInPicture().catch(() => {})
  }
  cleanupVideoPip({ notifyBackend: true })
  cleanupDockPip({ notifyBackend: true })
}

export async function togglePip() {
  if (pipOpen.value) {
    closePip({ byUser: true })
    return false
  }
  return openPip({ auto: false })
}

function registerMediaSessionAction() {
  if (typeof navigator === 'undefined' || !('mediaSession' in navigator)) return
  try {
    navigator.mediaSession.setActionHandler('enterpictureinpicture', () => {
      void openPip({ auto: true })
    })
  } catch {
    // Browser does not support enterpictureinpicture action handler.
  }
}

function executePlayerCommand(player, likes, action, payload) {
  if (action === 'togglePlay' || action === 'toggle') player.toggle()
  else if (action === 'pause') player.pause?.()
  else if (action === 'play') player.play?.()
  else if (action === 'prev') player.prev()
  else if (action === 'next') player.next()
  else if (action === 'toggleMute') player.toggleMute()
  else if (action === 'seek') {
    if (payload && typeof payload === 'object' && payload.fraction != null) {
      const dur = Number(player.duration.value || 0)
      player.seek(Math.max(0, Math.min(1, Number(payload.fraction) || 0)) * dur)
    } else {
      player.seek(Number(payload) || 0)
    }
  } else if (action === 'setVolume') {
    const v = Math.max(0, Math.min(1, Number(payload)))
    if (!Number.isNaN(v)) {
      if (player.isMuted.value && v > 0) player.toggleMute()
      player.setVolume(v)
    }
  } else if (action === 'toggleLike') {
    const file = player.currentTrack.value?.file
    if (file) likes.toggle(file)
  } else if (action === 'cycleRepeat') {
    player.cycleRepeat?.()
  } else if (action === 'stopPlayback') {
    player.pause?.()
    player.stop?.()
  } else if (action === 'closeHud') {
    closePip({ byUser: true })
  }
}

function initBroadcastSync(player, likes) {
  if (typeof BroadcastChannel === 'undefined' || hudChannel) return
  let hudPeerLastSeen = 0
  hudChannel = new BroadcastChannel(HUD_CHANNEL_NAME)

  const ensureSyncTimer = () => {
    const active = pipOpen.value || Date.now() - hudPeerLastSeen < 5000
    if (active && desktopSyncTimer === null) {
      broadcastHudSnapshot()
      desktopSyncTimer = setInterval(() => {
        if (!pipOpen.value && Date.now() - hudPeerLastSeen >= 5000) {
          clearInterval(desktopSyncTimer)
          desktopSyncTimer = null
          return
        }
        broadcastHudSnapshot()
      }, 66)
    }
  }

  hudChannel.onmessage = ({ data }) => {
    if (!data) return
    if (data.type === 'requestState' || data.type === 'hudPing') {
      hudPeerLastSeen = Date.now()
      broadcastHudSnapshot()
      ensureSyncTimer()
      return
    }
    if (data.type !== 'command') return
    hudPeerLastSeen = Date.now()
    executePlayerCommand(player, likes, data.cmd, data.value)
    broadcastHudSnapshot()
    ensureSyncTimer()
  }

  watch(
    [
      player.currentTrack,
      player.isPlaying,
      player.currentTime,
      player.duration,
      player.volume,
      player.isMuted,
      player.repeatMode,
      likes.liked,
    ],
    () => broadcastHudSnapshot()
  )
  watch(pipOpen, (open) => {
    if (open) ensureSyncTimer()
    else if (Date.now() - hudPeerLastSeen >= 5000 && desktopSyncTimer !== null) {
      clearInterval(desktopSyncTimer)
      desktopSyncTimer = null
    }
  })
}

export function initHoloPip() {
  if (initialized || typeof window === 'undefined') return
  initialized = true

  const player = usePlayer()
  const likes = useLikes()
  const { autoPip } = usePlayerPrefs()

  window.__SOULKILLER_EXEC__ = (action, payload) => {
    executePlayerCommand(player, likes, action, payload)
    pushDesktopStateToPython(player, likes, true)
  }

  watch(
    [
      player.currentTrack,
      player.isPlaying,
      player.duration,
      player.volume,
      player.isMuted,
      player.repeatMode,
      likes.liked,
    ],
    () => pushDesktopStateToPython(player, likes, true),
    { immediate: true }
  )
  watch(player.currentTime, () => pushDesktopStateToPython(player, likes, false))
  watch([pipOpen, player.isPlaying], ([open, playing]) => {
    if (open && playing) {
      if (desktopPushTimer === null) {
        desktopPushTimer = setInterval(
          () => pushDesktopStateToPython(player, likes, false),
          120
        )
      }
    } else if (desktopPushTimer !== null) {
      clearInterval(desktopPushTimer)
      desktopPushTimer = null
    }
  })

  initBroadcastSync(player, likes)

  const syncDesktopFlag = () => {
    isDesktopApp.value = Boolean(window.pywebview)
    if (isDesktopApp.value && pipMode.value === 'dock') {
      cleanupDockPip({ notifyBackend: false })
    }
    if (isDesktopApp.value) {
      pushDesktopStateToPython(player, likes, true)
    }
  }
  syncDesktopFlag()
  window.addEventListener('pywebviewready', syncDesktopFlag)
  window.addEventListener('soulkiller:hud-state', (event) => {
    const open = Boolean(event?.detail?.open)
    pipOpen.value = open
    pipMode.value = open ? 'desktop' : 'none'
    if (open) broadcastHudSnapshot()
  })
  window.__SOULKILLER_TOGGLE_PLAY = () => player.toggle()
  window.__SOULKILLER_ON_TRAY_HIDE = () => {
    if (autoPip.value && player.currentTrack.value && player.isPlaying.value && !pipOpen.value) {
      void openPip({ auto: true })
    }
  }

  const markInteracted = () => {
    hasUserInteracted = true
    registerMediaSessionAction()
  }
  window.addEventListener('pointerdown', markInteracted, {
    capture: true,
    once: true,
  })
  window.addEventListener('keydown', markInteracted, {
    capture: true,
    once: true,
  })

  watch(player.currentTrack, () => registerMediaSessionAction(), {
    immediate: true,
  })

  const maybeAutoPopout = () => {
    if (blurTimer !== null) clearTimeout(blurTimer)
    blurTimer = setTimeout(() => {
      blurTimer = null
      if (!autoPip.value || !hasUserInteracted) return
      if (pipOpen.value || opening) return
      if (Date.now() - manualCloseAt < 1500) return
      if (!player.currentTrack.value || !player.isPlaying.value) return
      const hiddenOrUnfocused =
        document.visibilityState === 'hidden' || !document.hasFocus()
      if (!hiddenOrUnfocused) return
      void openPip({ auto: true })
    }, 90)
  }

  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') maybeAutoPopout()
  })
  window.addEventListener('blur', maybeAutoPopout)
  window.addEventListener('pagehide', () => {
    if (pipMode.value === 'document') postHudState(false, true)
  })
}

export function useHoloPip() {
  return {
    pipOpen,
    pipMode,
    isDesktopApp,
    supported: isHoloPipSupported(),
    open: openPip,
    close: closePip,
    toggle: togglePip,
    init: initHoloPip,
  }
}
