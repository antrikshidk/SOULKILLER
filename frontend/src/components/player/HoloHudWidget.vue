<template>
  <div class="holo-hud-shell" @mousedown="onHudMouseDown" @keydown="onKeydown">
    <div class="holo-hud-card">
      <div class="holo-hud-scanlines" aria-hidden="true" />
      <span class="holo-bracket holo-bracket--tl" aria-hidden="true" />
      <span class="holo-bracket holo-bracket--tr" aria-hidden="true" />
      <span class="holo-bracket holo-bracket--bl" aria-hidden="true" />
      <span class="holo-bracket holo-bracket--br" aria-hidden="true" />

      <!-- Left: square album art + crimson Kiroshi reticle + live waveform -->
      <div class="holo-art-frame">
        <img
          v-if="coverSrc"
          :src="coverSrc"
          :alt="trackTitle"
        />
        <div v-else class="holo-art-fallback">{{ fallbackLetter }}</div>
        <span class="holo-reticle-cross" aria-hidden="true" />
        <canvas
          ref="waveCanvas"
          width="180"
          height="56"
          class="holo-wave-canvas"
          aria-hidden="true"
        />
      </div>

      <!-- Center / Right: status header, track readout, controls, scrub bar -->
      <div class="holo-main">
        <div class="holo-status-row">
          <span class="holo-stream-tag">
            <span
              class="holo-pulse-dot"
              :class="{ 'holo-pulse-dot--paused': !isPlaying }"
            />
            // INCOMING STREAM
          </span>
          <span
            v-if="qualityBadge"
            class="holo-quality-badge"
            :class="{ 'holo-quality-badge--lossless': isLossless }"
          >
            {{ qualityBadge }}
          </span>
          <span class="holo-timers">
            <span class="holo-sys-clock">{{ localClock }}</span>
            <span>{{ elapsedText }} / {{ totalText }}</span>
          </span>
        </div>

        <div class="holo-track-meta">
          <p class="holo-track-title" :title="trackTitle">{{ trackTitle }}</p>
          <p class="holo-track-artist" :title="trackSubtitle">
            {{ trackSubtitle }}
          </p>
        </div>

        <div
          class="holo-scrub-wrap holo-progress"
          :title="`${elapsedText} / ${totalText}`"
          @mousedown.stop
          @pointerdown.stop
        >
          <div class="holo-scrub-track">
            <div
              class="holo-scrub-fill"
              :style="{ transform: `scaleX(${progressRatio})` }"
            />
          </div>
          <input
            type="range"
            class="holo-scrub-input"
            min="0"
            :max="durationSec"
            step="0.25"
            :value="scrubValue"
            aria-label="Seek"
            @mousedown.stop
            @pointerdown.stop
            @input="onScrubInput"
            @change="onScrubCommit"
          />
        </div>

        <div class="holo-controls-row" @mousedown.stop @pointerdown.stop>
          <button
            type="button"
            class="holo-btn"
            title="Previous"
            aria-label="Previous"
            @mousedown.stop
            @click="sendAction('prev')"
          >
            <svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor">
              <path d="M6 6h2v12H6zm3.5 6 9.5 6V6z" />
            </svg>
          </button>

          <button
            type="button"
            class="holo-btn holo-btn--play"
            :title="isPlaying ? 'Pause' : 'Play'"
            :aria-label="isPlaying ? 'Pause' : 'Play'"
            @mousedown.stop
            @click="sendAction('toggle')"
          >
            <svg
              v-if="isPlaying"
              width="13"
              height="13"
              viewBox="0 0 24 24"
              fill="currentColor"
            >
              <path d="M6 5h4v14H6zm8 0h4v14h-4z" />
            </svg>
            <svg
              v-else
              width="13"
              height="13"
              viewBox="0 0 24 24"
              fill="currentColor"
            >
              <path d="M8 5v14l11-7z" />
            </svg>
          </button>

          <button
            type="button"
            class="holo-btn"
            title="Next"
            aria-label="Next"
            @mousedown.stop
            @click="sendAction('next')"
          >
            <svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor">
              <path d="M16 6h2v12h-2zM5 18l9.5-6L5 6z" />
            </svg>
          </button>

          <button
            type="button"
            class="holo-btn"
            :class="{
              'holo-btn--liked': isLiked,
              'holo-btn--disabled': !canLike,
            }"
            :disabled="!canLike"
            :aria-pressed="isLiked"
            :title="isLiked ? 'Unlike' : 'Like'"
            aria-label="Like"
            @mousedown.stop
            @click="toggleLike"
          >
            <svg
              width="13"
              height="13"
              viewBox="0 0 24 24"
              :fill="isLiked ? 'currentColor' : 'none'"
              stroke="currentColor"
              stroke-width="2"
            >
              <path
                d="M12 21s-7-4.35-9.33-8.36C.8 9.45 2.4 5.5 6.1 5.1c2.04-.22 3.85.82 4.9 2.34 1.05-1.52 2.86-2.56 4.9-2.34 3.7.4 5.3 4.35 3.43 7.54C19 16.65 12 21 12 21z"
              />
            </svg>
          </button>

          <button
            type="button"
            data-testid="holo-hud-repeat"
            class="holo-btn relative"
            :class="{
              'holo-btn--cyan': repeatMode === 'all',
              'holo-btn--crimson': repeatMode === 'one',
            }"
            :aria-pressed="repeatMode !== 'off'"
            :title="`Loop: ${repeatMode.toUpperCase()}`"
            aria-label="Loop / Repeat"
            @mousedown.stop
            @click="sendAction('cycleRepeat')"
          >
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M17 2l4 4-4 4" />
              <path d="M3 11v-1a4 4 0 0 1 4-4h14" />
              <path d="M7 22l-4-4 4-4" />
              <path d="M21 13v1a4 4 0 0 1-4 4H3" />
            </svg>
            <span v-if="repeatMode === 'one'" class="holo-repeat-one">1</span>
          </button>

          <div class="holo-vol-wrap holo-volume" @mousedown.stop @pointerdown.stop>
            <button
              v-if="isRemote"
              type="button"
              data-testid="holo-hud-opacity"
              class="holo-btn holo-btn--utility"
              :title="`Glass Opacity: ${Math.round(hudOpacity * 100)}% (click to cycle)`"
              :aria-label="`Glass Opacity ${Math.round(hudOpacity * 100)}%`"
              @mousedown.stop
              @click="cycleOpacity"
            >
              <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <circle cx="12" cy="12" r="8" />
                <path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor" stroke="none" />
              </svg>
            </button>
            <button
              type="button"
              class="holo-btn"
              :title="isMuted ? 'Unmute' : 'Mute'"
              aria-label="Mute"
              @mousedown.stop
              @click="sendAction('toggleMute')"
            >
              <svg
                v-if="isMuted || effectiveVol === 0"
                width="13"
                height="13"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="2"
              >
                <path d="M11 5 6 9H3v6h3l5 4zM22 9l-6 6M16 9l6 6" />
              </svg>
              <svg
                v-else
                width="13"
                height="13"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="2"
              >
                <path d="M11 5 6 9H3v6h3l5 4zM15.5 8.5a5 5 0 0 1 0 7" />
              </svg>
            </button>
            <input
              type="range"
              class="holo-vol-slider"
              min="0"
              max="1"
              step="0.02"
              :value="effectiveVol"
              aria-label="Volume"
              @mousedown.stop
              @pointerdown.stop
              @input="onVolumeInput"
            />
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { usePlayer } from '/src/model/player'
import { useLikes } from '/src/model/likes'
import { getWaveformLevels } from '/src/model/equalizer'
import {
  formatHudTimer,
  formatLocalClock,
  sampleWaveformBars,
} from '/src/lib/holoCanvasRenderer'

const props = defineProps({
  onRequestClose: { type: Function, default: null },
  ownerWindow: { type: Object, default: null },
  remoteState: { type: Object, default: null },
  onCommand: { type: Function, default: null },
})

const OPACITY_STEPS = [0, 0.25, 0.5, 0.75, 0.9]

const player = props.remoteState ? null : usePlayer()
const likes = props.remoteState ? null : useLikes()
const waveCanvas = ref(null)
const scrub = ref(null)
const localClock = ref(formatLocalClock())
const smoothNow = ref(0)
const hudOpacity = ref(0.75)

let clockTimer = null
let rafId = null

const isRemote = computed(() => props.remoteState !== null)
const track = computed(() =>
  isRemote.value ? props.remoteState.track : player.currentTrack.value
)
const isPlaying = computed(() =>
  isRemote.value ? Boolean(props.remoteState.isPlaying) : player.isPlaying.value
)
const totalDuration = computed(() =>
  isRemote.value ? Number(props.remoteState.duration || 0) : player.duration.value
)
const isMuted = computed(() =>
  isRemote.value ? Boolean(props.remoteState.isMuted) : player.isMuted.value
)
const effectiveVol = computed(() => {
  if (isRemote.value) {
    return props.remoteState.isMuted ? 0 : Number(props.remoteState.volume ?? 0.85)
  }
  return player.isMuted.value ? 0 : Number(player.volume.value ?? 0.85)
})

const trackTitle = computed(
  () => track.value?.name || track.value?.title || 'NO ACTIVE STREAM'
)
const trackSubtitle = computed(() => {
  if (!track.value) return 'SOULKILLER // STANDBY'
  return (
    [track.value.artist, track.value.album].filter(Boolean).join(' · ') ||
    'UNKNOWN ARTIST'
  )
})
const qualityBadge = computed(
  () => track.value?.telemetryFormat || track.value?.format || ''
)
const isLossless = computed(() => Boolean(track.value?.isLossless))
const coverSrc = computed(() =>
  track.value?.hasCover && track.value?.cover ? track.value.cover : ''
)
const fallbackLetter = computed(
  () => String(trackTitle.value).trim().charAt(0).toUpperCase() || 'S'
)
const durationSec = computed(() => Math.max(1, totalDuration.value || 0))
const scrubValue = computed(() =>
  scrub.value !== null ? scrub.value : smoothNow.value
)
const progressRatio = computed(() =>
  totalDuration.value > 0
    ? Math.max(0, Math.min(1, scrubValue.value / totalDuration.value))
    : 0
)
const elapsedText = computed(() => formatHudTimer(scrubValue.value))
const totalText = computed(() => formatHudTimer(totalDuration.value))
const canLike = computed(
  () => !!track.value?.file && !track.value?.isPodcast && !track.value?.stream
)
const isLiked = computed(() => {
  if (!canLike.value) return false
  if (isRemote.value) return Boolean(props.remoteState.isLiked)
  return likes.isLiked(track.value.file)
})
const repeatMode = computed(() =>
  isRemote.value
    ? props.remoteState.repeatMode || 'off'
    : player?.repeatMode?.value || 'off'
)

const HUD_IPC_ACTION_MAP = {
  toggle: 'togglePlay',
  togglePlay: 'togglePlay',
  prev: 'prev',
  next: 'next',
  toggleLike: 'toggleLike',
  cycleRepeat: 'cycleRepeat',
  toggleMute: 'toggleMute',
  setVolume: 'setVolume',
  seek: 'seek',
}

function cycleOpacity() {
  const idx = OPACITY_STEPS.findIndex((s) => s > hudOpacity.value + 0.02)
  const next = OPACITY_STEPS[idx >= 0 ? idx : 0]
  hudOpacity.value = next
  window.pywebview?.api?.set_hud_opacity?.(next)?.catch?.(() => {})
}

function onHudMouseDown(event) {
  if (event.button !== 0) return
  if (
    event.target?.closest?.(
      'button, input, a, [role="slider"], .holo-progress, .holo-volume, .holo-close-btn'
    )
  ) {
    return
  }
  if (isRemote.value) {
    const dragFn =
      window.pywebview?.api?.start_hud_drag || window.pywebview?.api?.start_drag
    dragFn?.('hud')?.catch?.(() => {})
  }
}

function sendAction(cmd, value) {
  if (isRemote.value && window.pywebview?.api?.hud_command) {
    const ipcAction = HUD_IPC_ACTION_MAP[cmd] || cmd
    window.pywebview.api.hud_command(ipcAction, value ?? null)?.catch?.(() => {})
    props.onCommand?.(cmd, value)
    return
  }
  if (props.onCommand) {
    props.onCommand(cmd, value)
    return
  }
  if (!player) return
  if (cmd === 'prev') player.prev()
  else if (cmd === 'toggle' || cmd === 'togglePlay') player.toggle()
  else if (cmd === 'next') player.next()
  else if (cmd === 'cycleRepeat') player.cycleRepeat?.()
  else if (cmd === 'toggleMute') player.toggleMute()
  else if (cmd === 'seek') player.seek(value)
  else if (cmd === 'setVolume') {
    if (player.isMuted.value && value > 0) player.toggleMute()
    player.setVolume(value)
  }
}

function toggleLike() {
  if (!canLike.value) return
  if (isRemote.value && window.pywebview?.api?.hud_command) {
    window.pywebview.api.hud_command('toggleLike', null)?.catch?.(() => {})
    props.onCommand?.('toggleLike')
    return
  }
  if (props.onCommand) {
    props.onCommand('toggleLike')
    return
  }
  likes?.toggle(track.value.file)
}

function onScrubInput(event) {
  scrub.value = Number(event.target.value)
}

function onScrubCommit(event) {
  const target = Number(event.target.value)
  sendAction('seek', target)
  smoothNow.value = target
  scrub.value = null
}

function onVolumeInput(event) {
  const val = Number(event.target.value)
  sendAction('setVolume', val)
}

function onKeydown(event) {
  if (event.altKey && event.key.toLowerCase() === 'p') {
    event.preventDefault()
    props.onRequestClose?.()
  } else if (event.key === ' ') {
    event.preventDefault()
    sendAction('toggle')
  }
}

function drawWaveform() {
  const canvas = waveCanvas.value
  if (canvas) {
    const ctx = canvas.getContext('2d')
    if (ctx) {
      const w = canvas.width
      const h = canvas.height
      ctx.clearRect(0, 0, w, h)
      const liveLevels = isRemote.value
        ? props.remoteState.waveformLevels
        : getWaveformLevels(14)
      const bars = sampleWaveformBars(14, {
        playing: isPlaying.value,
        time: performance.now() / 1000,
        liveLevels,
      })
      const gap = 3
      const bw = (w - 12 - gap * (bars.length - 1)) / bars.length
      bars.forEach((lvl, idx) => {
        const bh = Math.max(3, Math.round(lvl * (h - 10)))
        const x = 6 + idx * (bw + gap)
        const y = h - 4 - bh
        ctx.fillStyle = idx % 3 === 0 ? '#00f0ff' : '#ff2a4b'
        ctx.fillRect(x, y, bw, bh)
      })
    }
  }
  smoothNow.value = isRemote.value
    ? Number(props.remoteState.currentTime || 0)
    : player.currentTime.value
  const win = props.ownerWindow || window
  rafId = win.requestAnimationFrame(drawWaveform)
}

onMounted(() => {
  const win = props.ownerWindow || window
  clockTimer = win.setInterval(() => {
    localClock.value = formatLocalClock()
  }, 1000)
  rafId = win.requestAnimationFrame(drawWaveform)
})

onBeforeUnmount(() => {
  const win = props.ownerWindow || window
  if (clockTimer !== null) win.clearInterval(clockTimer)
  if (rafId !== null) win.cancelAnimationFrame(rafId)
})
</script>
