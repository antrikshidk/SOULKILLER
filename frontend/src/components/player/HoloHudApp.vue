<template>
  <div class="relative h-full w-full bg-[#0c0e12]">
    <div
      class="absolute top-1.5 right-1.5 z-30 flex items-center gap-1"
      @mousedown.stop
    >
      <button
        type="button"
        data-testid="holo-hud-back-to-player"
        aria-label="Back to Player"
        title="Back to Player"
        class="holo-close-btn flex size-4 items-center justify-center rounded-xs border border-[#00f0ff]/60 bg-[#0c0e12]/90 text-[#00f0ff] hover:bg-[#00f0ff] hover:text-[#07080c]"
        @mousedown.stop
        @click.stop="backToPlayer"
      >
        <svg width="9" height="9" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4">
          <path d="M15 3h6v6M14 10l7-7M9 21H3v-6M10 14l-7 7" />
        </svg>
      </button>
      <button
        type="button"
        data-testid="holo-hud-native-close"
        aria-label="Hide Holo HUD"
        title="Hide Holo HUD (Alt+P)"
        class="holo-close-btn flex size-4 items-center justify-center rounded-xs border border-[#ff2a4b]/70 bg-[#0c0e12]/90 text-[9px] font-bold text-[#ff2a4b] hover:bg-[#ff2a4b] hover:text-white"
        @mousedown.stop
        @click.stop="closeNativeHud"
      >
        ✕
      </button>
    </div>
    <HoloHudWidget
      :remote-state="remoteState"
      :on-command="sendCommand"
      :on-request-close="closeNativeHud"
    />
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, reactive } from 'vue'
import HoloHudWidget from './HoloHudWidget.vue'
import {
  HOLO_HUD_CARD_CSS,
  HOLO_HUD_TRANSPARENT_HOST_CSS,
} from '/src/lib/holoHudStyles'

const HUD_CHANNEL_NAME = 'soulkiller-hud-sync'

const remoteState = reactive({
  track: null,
  isPlaying: false,
  currentTime: 0,
  duration: 0,
  volume: 0.85,
  isMuted: false,
  isLiked: false,
  repeatMode: 'off',
  waveformLevels: null,
})

let channel = null
let reqTimer = null
let styleNode = null

function applyRemotePayload(raw) {
  if (!raw) return
  let data = raw
  if (typeof raw === 'string') {
    try {
      data = JSON.parse(raw)
    } catch {
      return
    }
  }
  if (!data || typeof data !== 'object') return
  if ('track' in data) remoteState.track = data.track || null
  if ('isPlaying' in data || 'playing' in data) {
    remoteState.isPlaying = Boolean(data.isPlaying ?? data.playing)
  }
  if ('currentTime' in data) remoteState.currentTime = Number(data.currentTime || 0)
  if ('duration' in data) remoteState.duration = Number(data.duration || 0)
  if ('volume' in data) remoteState.volume = Number(data.volume ?? 0.85)
  if ('isMuted' in data || 'muted' in data) {
    remoteState.isMuted = Boolean(data.isMuted ?? data.muted)
  }
  if ('isLiked' in data || 'liked' in data) {
    remoteState.isLiked = Boolean(data.isLiked ?? data.liked)
  }
  if ('repeatMode' in data) {
    remoteState.repeatMode = data.repeatMode || 'off'
  }
  if ('waveformLevels' in data) remoteState.waveformLevels = data.waveformLevels || null
}

function backToPlayer() {
  const fn =
    window.pywebview?.api?.show_main_window || window.pywebview?.api?.show_main
  fn?.()?.catch?.(() => {})
}

function sendCommand(cmd, value) {
  if (cmd === 'toggle' || cmd === 'togglePlay') {
    remoteState.isPlaying = !remoteState.isPlaying
  } else if (cmd === 'toggleMute') {
    remoteState.isMuted = !remoteState.isMuted
  } else if (cmd === 'setVolume') {
    remoteState.volume = value
    if (value > 0) remoteState.isMuted = false
  } else if (cmd === 'seek') {
    remoteState.currentTime = value
  } else if (cmd === 'toggleLike') {
    remoteState.isLiked = !remoteState.isLiked
  } else if (cmd === 'cycleRepeat') {
    const order = ['off', 'all', 'one']
    remoteState.repeatMode =
      order[(order.indexOf(remoteState.repeatMode) + 1) % order.length]
  }
  // When running inside pywebview desktop host, HoloHudWidget dispatches directly via hud_command;
  // only fall back to BroadcastChannel in multi-tab browser mode.
  if (!window.pywebview?.api?.hud_command) {
    channel?.postMessage({ type: 'command', cmd, value })
  }
}

function closeNativeHud() {
  if (window.pywebview?.api?.hide_hud) {
    window.pywebview.api.hide_hud().catch(() => {})
  } else if (window.pywebview?.api?.close_hud) {
    window.pywebview.api.close_hud().catch(() => {})
  } else {
    channel?.postMessage({ type: 'command', cmd: 'closeHud' })
  }
}

function onKeydown(event) {
  if (
    (event.altKey && event.key.toLowerCase() === 'p') ||
    event.key === 'Escape'
  ) {
    event.preventDefault()
    closeNativeHud()
  } else if (event.key === ' ') {
    event.preventDefault()
    sendCommand('toggle')
  }
}

onMounted(() => {
  styleNode = document.createElement('style')
  styleNode.id = 'holo-hud-standalone-styles'
  styleNode.textContent = `${HOLO_HUD_TRANSPARENT_HOST_CSS}\n${HOLO_HUD_CARD_CSS}`
  document.head.appendChild(styleNode)

  window.__SOULKILLER_HUD_STATE__ = applyRemotePayload

  if (typeof BroadcastChannel !== 'undefined') {
    channel = new BroadcastChannel(HUD_CHANNEL_NAME)
    channel.onmessage = ({ data }) => {
      if (data?.type !== 'state' || !data.payload) return
      applyRemotePayload(data.payload)
    }
    channel.postMessage({ type: 'requestState' })
    reqTimer = setInterval(() => {
      channel?.postMessage({ type: 'hudPing' })
    }, 1500)
  }

  window.addEventListener('keydown', onKeydown)
})

onBeforeUnmount(() => {
  if (window.__SOULKILLER_HUD_STATE__ === applyRemotePayload) {
    delete window.__SOULKILLER_HUD_STATE__
  }
  window.removeEventListener('keydown', onKeydown)
  if (reqTimer !== null) clearInterval(reqTimer)
  channel?.close()
  styleNode?.remove()
})
</script>
