// Self-contained Cyberpunk 2077 Holo-Call / Kiroshi HUD stylesheet shared by
// the WebView2 transparent window, Document PiP, and floating HUD dock.
export const HOLO_HUD_WINDOW_CSS = `
html,
body,
#holo-hud-root {
  margin: 0;
  padding: 0;
  width: 100%;
  height: 100%;
  overflow: hidden;
  background: radial-gradient(circle at 14% 20%, rgba(255, 42, 75, 0.14), transparent 55%),
    radial-gradient(circle at 88% 85%, rgba(0, 240, 255, 0.12), transparent 55%),
    #07080c;
  color: #eef2f7;
  user-select: none;
}
`

export const HOLO_HUD_TRANSPARENT_HOST_CSS = `
html.holo-hud-standalone,
html.holo-hud-standalone body,
html.holo-hud-standalone #app,
html.holo-hud-standalone #holo-hud-root {
  margin: 0 !important;
  padding: 0 !important;
  width: 100% !important;
  height: 100% !important;
  overflow: hidden !important;
  background: #0c0e12 !important;
  background-color: #0c0e12 !important;
  background-image: none !important;
  color: #eef2f7;
  user-select: none;
}

html.holo-hud-standalone body::after {
  display: none !important;
}

html.holo-hud-standalone .holo-hud-shell {
  padding: 0 !important;
}

html.holo-hud-standalone .holo-hud-card {
  background: #0c0e12 !important;
  backdrop-filter: none !important;
  -webkit-backdrop-filter: none !important;
  box-shadow:
    inset 0 0 0 1px rgba(255, 42, 75, 0.45),
    inset 0 0 22px rgba(255, 42, 75, 0.1) !important;
}

html.holo-hud-standalone .holo-status-row {
  padding-right: 40px;
}
`

export const HOLO_HUD_CARD_CSS = `
:root {
  --hud-bg: rgba(12, 14, 18, 0.78);
  --hud-crimson: #ff2a4b;
  --hud-crimson-dim: rgba(255, 42, 75, 0.28);
  --hud-cyan: #00f0ff;
  --hud-cyan-dim: rgba(0, 240, 255, 0.25);
  --hud-text: #eef2f7;
  --hud-muted: #9aa6be;
  --hud-mono: 'JetBrains Mono', 'Cascadia Code', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

.holo-hud-shell,
.holo-hud-shell * {
  box-sizing: border-box;
}

.holo-hud-shell {
  position: relative;
  width: 100%;
  height: 100%;
  padding: 6px;
  color: var(--hud-text);
  font-family: var(--hud-mono);
  user-select: none;
}

.holo-hud-card {
  position: relative;
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  height: 100%;
  padding: 8px 10px 10px 9px;
  background: var(--hud-bg);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  clip-path: polygon(
    11px 0,
    100% 0,
    100% calc(100% - 11px),
    calc(100% - 11px) 100%,
    0 100%,
    0 11px
  );
  box-shadow:
    inset 0 0 0 1px rgba(255, 42, 75, 0.38),
    inset 0 0 22px rgba(255, 42, 75, 0.08),
    0 0 18px rgba(255, 42, 75, 0.22);
  overflow: hidden;
}

.holo-hud-scanlines {
  position: absolute;
  inset: 0;
  pointer-events: none;
  z-index: 4;
  background-image: repeating-linear-gradient(
    to bottom,
    transparent 0px,
    transparent 2px,
    rgba(0, 0, 0, 0.24) 3px,
    transparent 4px
  );
  opacity: 0.48;
}

.holo-bracket {
  position: absolute;
  width: 11px;
  height: 11px;
  pointer-events: none;
  z-index: 5;
}

.holo-bracket--tl {
  top: 2px;
  left: 2px;
  border-top: 2px solid var(--hud-cyan);
  border-left: 2px solid var(--hud-cyan);
  box-shadow: 0 0 8px var(--hud-cyan-dim);
}

.holo-bracket--tr {
  top: 2px;
  right: 2px;
  border-top: 2px solid var(--hud-crimson);
  border-right: 2px solid var(--hud-crimson);
  box-shadow: 0 0 8px var(--hud-crimson-dim);
}

.holo-bracket--bl {
  bottom: 2px;
  left: 2px;
  border-bottom: 2px solid var(--hud-crimson);
  border-left: 2px solid var(--hud-crimson);
  box-shadow: 0 0 8px var(--hud-crimson-dim);
}

.holo-bracket--br {
  bottom: 2px;
  right: 2px;
  border-bottom: 2px solid var(--hud-cyan);
  border-right: 2px solid var(--hud-cyan);
  box-shadow: 0 0 8px var(--hud-cyan-dim);
}

.holo-art-frame {
  position: relative;
  flex-shrink: 0;
  width: 84px;
  height: 84px;
  border: 1px solid rgba(255, 42, 75, 0.72);
  background: rgba(16, 18, 26, 0.9);
  clip-path: polygon(7px 0, 100% 0, 100% calc(100% - 7px), calc(100% - 7px) 100%, 0 100%, 0 7px);
  box-shadow: 0 0 12px rgba(255, 42, 75, 0.3);
  overflow: hidden;
  z-index: 2;
}

.holo-art-frame img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
  filter: contrast(1.06) saturate(1.08);
}

.holo-art-fallback {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
  font-size: 26px;
  font-weight: 700;
  color: var(--hud-crimson);
  letter-spacing: 0.08em;
}

.holo-reticle-cross {
  position: absolute;
  inset: 4px;
  pointer-events: none;
  border: 1px dashed rgba(0, 240, 255, 0.25);
}

.holo-wave-canvas {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  width: 100%;
  height: 28px;
  pointer-events: none;
  background: linear-gradient(to top, rgba(7, 8, 12, 0.85), transparent);
}

.holo-main {
  position: relative;
  display: flex;
  flex: 1;
  min-width: 0;
  height: 100%;
  flex-direction: column;
  justify-content: space-between;
  z-index: 2;
}

.holo-status-row {
  display: flex;
  align-items: center;
  gap: 3px;
  font-size: 7.5px;
  line-height: 1;
  letter-spacing: 0.01em;
  text-transform: uppercase;
  white-space: nowrap;
}

.holo-stream-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--hud-cyan);
  font-weight: 700;
  text-shadow: 0 0 8px rgba(0, 240, 255, 0.45);
}

.holo-pulse-dot {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--hud-crimson);
  box-shadow: 0 0 6px var(--hud-crimson);
  animation: holoPulse 1.3s ease-in-out infinite;
}

.holo-pulse-dot--paused {
  animation: none;
  opacity: 0.45;
}

@keyframes holoPulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.35; transform: scale(0.75); }
}

.holo-quality-badge {
  padding: 1px 4px;
  border: 1px solid rgba(255, 42, 75, 0.42);
  background: rgba(255, 42, 75, 0.12);
  color: #ffd3db;
  font-size: 7.5px;
  font-weight: 700;
}

.holo-quality-badge--lossless {
  border-color: rgba(0, 240, 255, 0.55);
  background: rgba(0, 240, 255, 0.12);
  color: var(--hud-cyan);
}

.holo-timers {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--hud-muted);
  font-variant-numeric: tabular-nums;
}

.holo-sys-clock {
  color: rgba(238, 242, 247, 0.7);
}

.holo-track-meta {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.holo-track-title {
  margin: 0;
  font-size: 13px;
  font-weight: 800;
  line-height: 1.15;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: #ffffff;
  text-shadow: 0 0 10px rgba(255, 42, 75, 0.32);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.holo-track-artist {
  margin: 0;
  font-size: 10.5px;
  line-height: 1.2;
  color: var(--hud-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.holo-controls-row {
  display: flex;
  align-items: center;
  gap: 3px;
}

.holo-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  padding: 0;
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 2px;
  background: rgba(255, 255, 255, 0.03);
  color: var(--hud-text);
  cursor: pointer;
  transition: border-color 120ms ease, background 120ms ease, color 120ms ease, transform 80ms ease;
}

.holo-btn:hover {
  border-color: rgba(0, 240, 255, 0.55);
  color: var(--hud-cyan);
  background: rgba(0, 240, 255, 0.08);
}

.holo-btn:active {
  transform: scale(0.93);
}

.holo-btn--play {
  width: 24px;
  height: 24px;
  border-color: rgba(255, 42, 75, 0.72);
  background: rgba(255, 42, 75, 0.22);
  color: #ffffff;
  box-shadow: 0 0 10px rgba(255, 42, 75, 0.32);
}

.holo-btn--play:hover {
  border-color: #ff4766;
  background: rgba(255, 42, 75, 0.36);
  color: #ffffff;
}

.holo-btn--liked {
  border-color: rgba(255, 42, 75, 0.6);
  color: var(--hud-crimson);
  background: rgba(255, 42, 75, 0.14);
}

.holo-btn--cyan {
  border-color: rgba(0, 240, 255, 0.72);
  color: var(--hud-cyan);
  background: rgba(0, 240, 255, 0.16);
  box-shadow: 0 0 8px rgba(0, 240, 255, 0.22);
}

.holo-btn--crimson {
  border-color: rgba(255, 42, 75, 0.72);
  color: var(--hud-crimson);
  background: rgba(255, 42, 75, 0.18);
  box-shadow: 0 0 8px rgba(255, 42, 75, 0.24);
}

.holo-repeat-one {
  position: absolute;
  right: 1px;
  bottom: 0;
  font-size: 7px;
  font-weight: 800;
  line-height: 1;
}

.holo-btn--disabled {
  opacity: 0.35;
  cursor: default;
  pointer-events: none;
}

.holo-vol-wrap {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 3px;
}

.holo-vol-slider {
  -webkit-appearance: none;
  appearance: none;
  width: 44px;
  height: 4px;
  background: rgba(255, 255, 255, 0.14);
  border-radius: 1px;
  outline: none;
  cursor: pointer;
}

.holo-vol-slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  appearance: none;
  width: 9px;
  height: 9px;
  background: var(--hud-cyan);
  border: 1px solid #07080c;
  box-shadow: 0 0 6px var(--hud-cyan);
  cursor: pointer;
}

.holo-scrub-wrap {
  position: relative;
  width: 100%;
  height: 8px;
  display: flex;
  align-items: center;
  cursor: pointer;
}

.holo-scrub-track {
  position: relative;
  width: 100%;
  height: 3px;
  background: rgba(255, 255, 255, 0.12);
  overflow: hidden;
}

.holo-scrub-fill {
  height: 100%;
  background: linear-gradient(90deg, var(--hud-crimson), #ff5c77);
  box-shadow: 0 0 8px rgba(255, 42, 75, 0.7);
  transform-origin: left center;
}

.holo-scrub-input {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  margin: 0;
  opacity: 0;
  cursor: pointer;
}
`

export const HOLO_HUD_CSS = `${HOLO_HUD_WINDOW_CSS}\n${HOLO_HUD_CARD_CSS}`
