import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  drawHoloHudFrame,
  formatHudTimer,
  formatLocalClock,
  sampleWaveformBars,
} from '../lib/holoCanvasRenderer'

describe('holoCanvasRenderer', () => {
  it('formats zero-padded HUD elapsed/total timers and local clock', () => {
    expect(formatHudTimer(0)).toBe('00:00')
    expect(formatHudTimer(84)).toBe('01:24')
    expect(formatHudTimer(3725)).toBe('1:02:05')
    expect(formatLocalClock(new Date(2026, 10, 30, 9, 5))).toBe('09:05')
  })

  it('samples steady low bars when paused and dynamic bars while playing', () => {
    const paused = sampleWaveformBars(14, { playing: false, time: 1.2 })
    expect(paused).toHaveLength(14)
    expect(paused.every((v) => v === 0.14)).toBe(true)

    const live = sampleWaveformBars(14, { playing: true, time: 1.5 })
    expect(live).toHaveLength(14)
    expect(new Set(live).size).toBeGreaterThan(3)
  })

  it('renders Holo-Call HUD frame onto 2D canvas context', () => {
    const calls = []
    const ctx = {
      save: vi.fn(),
      restore: vi.fn(),
      clearRect: vi.fn(),
      fillRect: vi.fn(),
      strokeRect: vi.fn(),
      beginPath: vi.fn(),
      moveTo: vi.fn(),
      lineTo: vi.fn(),
      closePath: vi.fn(),
      arc: vi.fn(),
      fill: vi.fn(),
      stroke: vi.fn(),
      clip: vi.fn(),
      drawImage: vi.fn(),
      measureText: vi.fn((t) => ({ width: String(t).length * 9 })),
      fillText: vi.fn((txt) => calls.push(String(txt))),
      fillStyle: '',
      strokeStyle: '',
      lineWidth: 1,
      font: '',
      textAlign: 'left',
      textBaseline: 'alphabetic',
    }
    drawHoloHudFrame(ctx, {
      title: 'Night City Anthem',
      subtitle: 'Samurai · Refused',
      quality: 'FLAC // LOSSLESS',
      isLossless: true,
      playing: true,
      currentTime: 84,
      duration: 225,
      clock: '03:25',
      nowSec: 2.0,
    })
    expect(calls).toContain('// INCOMING STREAM')
    expect(calls).toContain('FLAC // LOSSLESS')
    expect(calls).toContain('NIGHT CITY ANTHEM')
    expect(calls).toContain('03:25  01:24 / 03:45')
  })
})

describe('useHoloPip & Media Session', () => {
  beforeEach(() => {
    vi.resetModules()
    vi.stubGlobal('localStorage', {
      getItem: () => null,
      setItem: vi.fn(),
      removeItem: vi.fn(),
    })
    vi.stubGlobal('window', {
      innerWidth: 1280,
      location: { protocol: 'http:', hostname: '127.0.0.1', port: '' },
      addEventListener: vi.fn(),
      hasFocus: () => true,
      documentPictureInPicture: { requestWindow: vi.fn() },
    })
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve({ ok: true, json: async () => ({}) }))
    )
    vi.stubGlobal('document', {
      visibilityState: 'visible',
      pictureInPictureEnabled: true,
      documentElement: { setAttribute: vi.fn(), dataset: {} },
      addEventListener: vi.fn(),
      hasFocus: () => true,
      createElement: () => ({ style: {} }),
    })
  })

  afterEach(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0))
    vi.unstubAllGlobals()
  })

  it('registers enterpictureinpicture Media Session handler and falls back cleanly when OS PiP is unavailable', async () => {
    const setActionHandler = vi.fn()
    const fetchMock = vi.fn(() => Promise.resolve({ ok: true }))
    vi.stubGlobal('fetch', fetchMock)
    vi.stubGlobal('navigator', { mediaSession: { setActionHandler } })
    const { initHoloPip, isHoloPipSupported, useHoloPip } = await import(
      '../model/holoPip'
    )
    expect(isHoloPipSupported()).toBe(true)
    initHoloPip()
    expect(setActionHandler).toHaveBeenCalledWith(
      'enterpictureinpicture',
      expect.any(Function)
    )
    const pip = useHoloPip()
    window.documentPictureInPicture.requestWindow.mockRejectedValueOnce(
      new Error('blocked')
    )
    const ok = await pip.open()
    expect(ok).toBe(true)
    expect(pip.pipOpen.value).toBe(true)
    expect(pip.pipMode.value).toBe('dock')
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/hud/state',
      expect.objectContaining({ method: 'POST' })
    )
    pip.close({ byUser: true })
    expect(pip.pipOpen.value).toBe(false)
    expect(pip.pipMode.value).toBe('none')
  })

  it('uses pywebview desktop HUD API when running inside desktop_app', async () => {
    const openHud = vi.fn(async () => true)
    const closeHud = vi.fn(async () => false)
    const toggleHud = vi.fn(async () => true)
    window.pywebview = {
      api: { open_hud: openHud, close_hud: closeHud, toggle_hud: toggleHud },
    }
    vi.stubGlobal('navigator', { mediaSession: { setActionHandler: vi.fn() } })
    const { useHoloPip } = await import('../model/holoPip')
    const pip = useHoloPip()
    const ok = await pip.open()
    expect(ok).toBe(true)
    expect(openHud).toHaveBeenCalledOnce()
    expect(pip.pipMode.value).toBe('desktop')
    pip.close({ byUser: true })
    expect(closeHud).toHaveBeenCalledOnce()
    expect(pip.pipOpen.value).toBe(false)
  })

  it('never falls back to in-app dock when pywebview host is present without toggle_hud', async () => {
    window.pywebview = {}
    window.documentPictureInPicture.requestWindow.mockRejectedValueOnce(
      new Error('blocked')
    )
    vi.stubGlobal('navigator', { mediaSession: { setActionHandler: vi.fn() } })
    const { useHoloPip } = await import('../model/holoPip')
    const pip = useHoloPip()
    const ok = await pip.open()
    expect(ok).toBe(false)
    expect(pip.pipMode.value).toBe('none')
    expect(pip.pipOpen.value).toBe(false)
  })

  it('configures DesktopTitleBar, HoloHudWidget, HoloHudApp, and HoloFloatingDock for Win32 drag and Python IPC bridge', async () => {
    const fs = await import('node:fs/promises')
    const path = await import('node:path')
    const base = path.resolve(import.meta.dirname, '..')
    const titlebarSfc = await fs.readFile(
      path.join(base, 'components/shell/DesktopTitleBar.vue'),
      'utf8'
    )
    expect(titlebarSfc).not.toContain('pywebview-drag-region')
    expect(titlebarSfc).toContain('start_main_drag')

    const hudWidgetSfc = await fs.readFile(
      path.join(base, 'components/player/HoloHudWidget.vue'),
      'utf8'
    )
    expect(hudWidgetSfc).toContain('hud_command')
    expect(hudWidgetSfc).toContain('cycleRepeat')
    expect(hudWidgetSfc).toContain('set_hud_opacity')
    expect(hudWidgetSfc).not.toContain('holo-hud-ghost')
    expect(hudWidgetSfc).toContain('.holo-progress')
    expect(hudWidgetSfc).toContain('.holo-volume')
    expect(hudWidgetSfc).toContain('.holo-close-btn')

    const hudAppSfc = await fs.readFile(
      path.join(base, 'components/player/HoloHudApp.vue'),
      'utf8'
    )
    expect(hudAppSfc).toContain('__SOULKILLER_HUD_STATE__')
    expect(hudAppSfc).toContain('show_main_window')
    expect(hudAppSfc).toContain('hide_hud')
    expect(hudAppSfc).toContain('holo-close-btn')

    const dockSfc = await fs.readFile(
      path.join(base, 'components/player/HoloFloatingDock.vue'),
      'utf8'
    )
    expect(dockSfc).toContain('!holoPip.isDesktopApp.value')
    expect(dockSfc).toContain('docEl?.clientWidth')
    expect(dockSfc).toContain('docEl?.clientHeight')
  })

  it('registers __SOULKILLER_EXEC__ and pushes snapshots via pywebview.api.push_player_state', async () => {
    const pushState = vi.fn(async () => true)
    window.pywebview = { api: { push_player_state: pushState } }
    vi.stubGlobal('navigator', { mediaSession: { setActionHandler: vi.fn() } })
    const { initHoloPip } = await import('../model/holoPip')
    initHoloPip()
    expect(typeof window.__SOULKILLER_EXEC__).toBe('function')
    window.__SOULKILLER_EXEC__('setVolume', 0.42)
    expect(pushState).toHaveBeenCalled()
    let payload = JSON.parse(pushState.mock.calls.at(-1)[0])
    expect(payload.volume).toBeCloseTo(0.42, 2)
    window.__SOULKILLER_EXEC__('cycleRepeat', null)
    payload = JSON.parse(pushState.mock.calls.at(-1)[0])
    expect(['off', 'all', 'one']).toContain(payload.repeatMode)
    window.__SOULKILLER_EXEC__('pause', null)
    payload = JSON.parse(pushState.mock.calls.at(-1)[0])
    expect(payload.isPlaying).toBe(false)
  })
})
