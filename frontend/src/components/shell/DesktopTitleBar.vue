<template>
  <div
    v-if="visible"
    data-testid="desktop-titlebar"
    class="soulkiller-drag-region flex h-8 shrink-0 items-center justify-between border-b border-accent/30 bg-[#08090d] px-3 font-mono text-[11px] tracking-[0.12em] text-fg-2 select-none"
    @mousedown="onTitlebarMouseDown"
    @dblclick="maximize"
  >
    <div class="flex items-center gap-2 uppercase">
      <span
        class="size-1.5 rounded-full bg-accent shadow-[0_0_8px_#ff2a4b]"
        aria-hidden="true"
      />
      <span class="font-bold text-fg">SOULKILLER</span>
      <span class="hidden text-[10px] text-muted sm:inline"
        >// ARASAKA NETRUNNER DECK</span
      >
    </div>
    <div
      class="flex items-center gap-1"
      @mousedown.stop
      @dblclick.stop
    >
      <button
        type="button"
        class="flex h-6 w-7 items-center justify-center rounded-xs text-muted transition hover:bg-white/10 hover:text-fg"
        title="Minimize to Tray"
        aria-label="Minimize to Tray"
        @click="minimize"
      >
        ─
      </button>
      <button
        type="button"
        class="flex h-6 w-7 items-center justify-center rounded-xs text-muted transition hover:bg-white/10 hover:text-fg"
        title="Maximize / Restore"
        aria-label="Maximize"
        @click="maximize"
      >
        □
      </button>
      <button
        type="button"
        class="flex h-6 w-7 items-center justify-center rounded-xs text-muted transition hover:bg-accent/80 hover:text-white"
        title="Hide to Tray"
        aria-label="Hide to Tray"
        @click="hideToTray"
      >
        ✕
      </button>
    </div>
  </div>
</template>

<script setup>
import { isDesktopApp } from '/src/model/holoPip'

const visible = isDesktopApp

function onTitlebarMouseDown(event) {
  if (event.button !== 0 || event.detail > 1) return
  if (
    event.target?.closest?.('button, input, a, [role="slider"], select, textarea')
  ) {
    return
  }
  const fn =
    window.pywebview?.api?.start_main_drag || window.pywebview?.api?.start_drag
  fn?.('main')?.catch?.(() => {})
}

function minimize() {
  window.pywebview?.api?.minimize_main?.()
}

function maximize() {
  window.pywebview?.api?.toggle_maximize_main?.()
}

function hideToTray() {
  window.pywebview?.api?.hide_main?.()
}
</script>
