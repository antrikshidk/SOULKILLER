<template>
  <Teleport to="body">
    <div
      v-if="
        !holoPip.isDesktopApp.value &&
        holoPip.pipOpen.value &&
        holoPip.pipMode.value === 'dock'
      "
      ref="dockEl"
      data-testid="holo-hud-dock"
      class="fixed z-[90] w-[420px] max-w-[calc(100vw-24px)] h-[132px] select-none shadow-[0_14px_40px_rgba(0,0,0,0.8)]"
      :style="dockStyle"
      @pointerdown="startDrag"
      @pointermove="onDrag"
      @pointerup="endDrag"
      @pointercancel="endDrag"
    >
      <button
        type="button"
        data-testid="holo-hud-dock-close"
        aria-label="Close Holo HUD"
        title="Close Holo HUD (Alt+P)"
        class="holo-close-btn absolute -top-2 -right-2 z-20 flex size-5 items-center justify-center rounded-sm border border-[#ff2a4b]/70 bg-[#0c0e12] text-[10px] font-bold text-[#ff2a4b] shadow-[0_0_8px_rgba(255,42,75,0.4)] hover:bg-[#ff2a4b] hover:text-white"
        @click.stop="holoPip.close({ byUser: true })"
      >
        ✕
      </button>
      <HoloHudWidget :on-request-close="() => holoPip.close({ byUser: true })" />
    </div>
  </Teleport>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import HoloHudWidget from './HoloHudWidget.vue'
import { HOLO_HUD_CARD_CSS } from '/src/lib/holoHudStyles'
import { useHoloPip } from '/src/model/holoPip'

const VIEWPORT_MARGIN = 8
const BASE_RIGHT = 20
const BASE_BOTTOM = 100

const holoPip = useHoloPip()
const dockEl = ref(null)
const offset = ref({ x: 0, y: 0 })
let dragOrigin = null
let styleNode = null

const dockStyle = computed(() => ({
  right: `${BASE_RIGHT}px`,
  bottom: `${BASE_BOTTOM}px`,
  transform: `translate(${offset.value.x}px, ${offset.value.y}px)`,
}))

function clampOffsetValues(x, y) {
  if (typeof window === 'undefined') return { x, y }
  const docEl = typeof document !== 'undefined' ? document.documentElement : null
  const vw = docEl?.clientWidth || window.innerWidth || 1280
  const vh = docEl?.clientHeight || window.innerHeight || 720
  const w = dockEl.value?.offsetWidth || Math.min(420, Math.max(0, vw - 24))
  const h = dockEl.value?.offsetHeight || 132
  const baseLeft = vw - BASE_RIGHT - w
  const baseTop = vh - BASE_BOTTOM - h
  const minX = VIEWPORT_MARGIN - baseLeft
  const maxX = Math.max(minX, vw - VIEWPORT_MARGIN - w - baseLeft)
  const minY = VIEWPORT_MARGIN - baseTop
  const maxY = Math.max(minY, vh - VIEWPORT_MARGIN - h - baseTop)
  return {
    x: Math.max(minX, Math.min(x, maxX)),
    y: Math.max(minY, Math.min(y, maxY)),
  }
}

function clampCurrentOffset() {
  offset.value = clampOffsetValues(offset.value.x, offset.value.y)
}

function startDrag(event) {
  if (event.target?.closest?.('button, input')) return
  dragOrigin = {
    id: event.pointerId,
    sx: event.clientX,
    sy: event.clientY,
    ox: offset.value.x,
    oy: offset.value.y,
  }
  event.currentTarget?.setPointerCapture?.(event.pointerId)
}

function onDrag(event) {
  if (!dragOrigin || dragOrigin.id !== event.pointerId) return
  offset.value = clampOffsetValues(
    dragOrigin.ox + (event.clientX - dragOrigin.sx),
    dragOrigin.oy + (event.clientY - dragOrigin.sy)
  )
}

function endDrag(event) {
  if (!dragOrigin || dragOrigin.id !== event.pointerId) return
  dragOrigin = null
}

watch(
  () => holoPip.pipOpen.value,
  (open) => {
    if (open) clampCurrentOffset()
  }
)

onMounted(() => {
  if (typeof window !== 'undefined') {
    window.addEventListener('resize', clampCurrentOffset)
  }
  if (typeof document === 'undefined') return
  if (!document.getElementById('holo-hud-card-styles')) {
    styleNode = document.createElement('style')
    styleNode.id = 'holo-hud-card-styles'
    styleNode.textContent = HOLO_HUD_CARD_CSS
    document.head.appendChild(styleNode)
  }
})

onUnmounted(() => {
  if (typeof window !== 'undefined') {
    window.removeEventListener('resize', clampCurrentOffset)
  }
  styleNode?.remove()
  styleNode = null
})
</script>
