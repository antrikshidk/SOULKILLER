"""PySide6 standalone Holo-Call HUD overlay with Relic glitch FX and Ghost badge.

Runs as a lightweight frameless Qt6 overlay process (`420x132`) communicating
with `desktop_app.py` over stdin/stdout JSON lines:
  - Per-pixel translucent glass (`0% / 25% / 50% / 75% / 90%`) via
    `Qt.WA_TranslucentBackground`; `0%` paints `alpha = 1/255` so the card is
    invisible over desktop wallpaper while staying interactive and draggable.
  - Ghost Mode sets `Qt.WindowTransparentForInput` on the HUD while keeping a
    dedicated `24x24px` Kiroshi Ghost unlock badge window interactive at the exact
    button coordinates—no global hotkeys and no input lockout.
  - Johnny Silverhand Relic glitch entrance (~420ms) and reverse exit (~220ms)
    animations rendered at 60 FPS via `QTimer`.
"""

from __future__ import annotations

import json
import math
import random
import sys
import threading
import time
import urllib.request
from typing import Any, Optional

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

HUD_WIDTH = 420
HUD_HEIGHT = 132
GLASS_STEPS = (0.0, 0.25, 0.50, 0.75, 0.90)
ENTER_DURATION_MS = 420.0
EXIT_DURATION_MS = 220.0
SLICE_BOUNDS = (0, 22, 44, 68, 92, 112, 132)

CRIMSON = QColor(255, 42, 75, 255)
CYAN = QColor(0, 240, 255, 255)
TEXT_WHITE = QColor(255, 255, 255, 255)
TEXT_MUTED = QColor(154, 166, 190, 255)
BTN_BORDER = QColor(255, 255, 255, 44)
BTN_BG = QColor(18, 22, 30, 170)

GHOST_BTN_X = 285
GHOST_BTN_Y = 97
GHOST_BTN_SIZE = 24


def _format_timer(seconds: float) -> str:
    sec = max(0, int(seconds or 0))
    hrs, rem = divmod(sec, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f'{hrs}:{mins:02d}:{secs:02d}'
    return f'{mins:02d}:{secs:02d}'


def _emit_ipc(msg: dict[str, Any]) -> None:
    try:
        sys.stdout.write(json.dumps(msg, separators=(',', ':')) + '\n')
        sys.stdout.flush()
    except Exception:
        pass


def _tint_snapshot(src: QImage, color: QColor) -> QImage:
    out = QImage(src.size(), QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    cp = QPainter(out)
    cp.drawImage(0, 0, src)
    cp.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    cp.fillRect(out.rect(), color)
    cp.end()
    return out


class GhostBadgeWindow(QWidget):
    """Tiny 24x24px always-clickable Kiroshi Ghost unlock badge pinned over the HUD button."""

    def __init__(self, hud: 'HoloHudWindow') -> None:
        super().__init__()
        self._hud = hud
        self._hovered = False
        self.setFixedSize(GHOST_BTN_SIZE, GHOST_BTN_SIZE)
        self.setWindowTitle('SOULKILLER // GHOST UNLOCK')
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, _event) -> None:
        self._hovered = True
        QToolTip.showText(QCursor.pos(), 'Ghost Mode ON (click to restore HUD controls)', self)
        self.update()

    def leaveEvent(self, _event) -> None:
        self._hovered = False
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._hud.set_ghost_mode(False)
            event.accept()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(1.0, 1.0, GHOST_BTN_SIZE - 2.0, GHOST_BTN_SIZE - 2.0)
        p.setBrush(QColor(0, 240, 255, 76 if self._hovered else 48))
        p.setPen(QPen(CYAN, 1.5))
        p.drawRoundedRect(rect, 3.0, 3.0)

        cx, cy = rect.center().x(), rect.center().y()
        _draw_ghost_glyph(p, cx, cy, CYAN if not self._hovered else TEXT_WHITE)


def _draw_ghost_glyph(p: QPainter, cx: float, cy: float, color: QColor) -> None:
    p.save()
    p.setPen(QPen(color, 1.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    ghost = QPainterPath()
    ghost.moveTo(cx - 5.0, cy + 5.5)
    ghost.lineTo(cx - 5.0, cy - 1.0)
    ghost.quadTo(cx - 5.0, cy - 6.0, cx, cy - 6.0)
    ghost.quadTo(cx + 5.0, cy - 6.0, cx + 5.0, cy - 1.0)
    ghost.lineTo(cx + 5.0, cy + 5.5)
    ghost.lineTo(cx + 2.5, cy + 3.5)
    ghost.lineTo(cx, cy + 5.5)
    ghost.lineTo(cx - 2.5, cy + 3.5)
    ghost.closeSubpath()
    p.drawPath(ghost)
    p.setBrush(color)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(QPointF(cx - 1.8, cy - 1.2), 1.0, 1.0)
    p.drawEllipse(QPointF(cx + 1.8, cy - 1.2), 1.0, 1.0)
    p.restore()


class HoloHudWindow(QWidget):
    """Frameless per-pixel translucent Holo-Call HUD with Relic glitch & Ghost badge."""

    msg_received = Signal(dict)
    cover_ready = Signal(str, bytes)

    def __init__(self, base_url: str, start_hidden: bool = False) -> None:
        super().__init__()
        self.base_url = base_url.rstrip('/')
        self.glass_alpha = 0.75
        self.ghost_mode = False

        self.track: Optional[dict[str, Any]] = None
        self.is_playing = False
        self.current_time = 0.0
        self.duration = 0.0
        self.volume = 0.85
        self.is_muted = False
        self.is_liked = False
        self.repeat_mode = 'off'
        self.waveform_levels: list[float] = []
        self._last_state_at = time.monotonic()

        self._cover_url = ''
        self._cover_pixmap: Optional[QPixmap] = None
        self._cover_cache: dict[str, QPixmap] = {}
        self._cover_loading: set[str] = set()

        self._drag_offset: Optional[QPoint] = None
        self._scrubbing = False
        self._scrub_value = 0.0
        self._vol_dragging = False
        self._hover_id = ''

        # Animation state ('idle' | 'enter' | 'exit')
        self._anim_mode = 'idle'
        self._anim_start = 0.0
        self._anim_elapsed_override: Optional[float] = None
        self._anim_rng = random.Random(2077)
        self._pending_hide_ack = False

        self.setFixedSize(HUD_WIDTH, HUD_HEIGHT)
        self.setWindowTitle('SOULKILLER // HOLO-CALL')
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)

        self.ghost_badge = GhostBadgeWindow(self)

        self._build_hit_rects()
        self._position_default()

        self.msg_received.connect(self._on_ipc_message)
        self.cover_ready.connect(self._on_cover_bytes)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)  # ~60 FPS animation + smooth waveform/clock
        self._anim_timer.timeout.connect(self._on_tick)
        self._anim_timer.start()

        if not start_hidden:
            self.start_enter_animation()

    def _build_hit_rects(self) -> None:
        self._btn_rects: dict[str, QRectF] = {
            'back': QRectF(378, 7, 16, 16),
            'close': QRectF(397, 7, 16, 16),
            'prev': QRectF(104, 98, 20, 22),
            'play': QRectF(127, 97, 22, 24),
            'next': QRectF(152, 98, 20, 22),
            'like': QRectF(175, 98, 20, 22),
            'repeat': QRectF(198, 98, 20, 22),
            'opacity': QRectF(256, 98, 26, 22),
            'ghost': QRectF(GHOST_BTN_X, GHOST_BTN_Y, GHOST_BTN_SIZE, GHOST_BTN_SIZE),
            'mute': QRectF(312, 98, 20, 22),
        }
        self._seek_rect = QRectF(104, 80, 306, 12)
        self._vol_rect = QRectF(335, 102, 73, 14)

    def _position_default(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            self.move(60, 60)
            return
        geo = screen.availableGeometry()
        x = max(geo.left() + 12, geo.right() - HUD_WIDTH - 24)
        y = max(geo.top() + 12, geo.bottom() - HUD_HEIGHT - 56)
        self.move(x, y)

    def _clamp_to_screen(self, pos: QPoint) -> QPoint:
        screen = QApplication.primaryScreen()
        if screen is None:
            return pos
        geo = screen.availableGeometry()
        max_x = max(geo.left(), geo.right() - HUD_WIDTH + 1)
        max_y = max(geo.top(), geo.bottom() - HUD_HEIGHT + 1)
        return QPoint(
            max(geo.left(), min(pos.x(), max_x)),
            max(geo.top(), min(pos.y(), max_y)),
        )

    def _sync_ghost_badge_geometry(self) -> None:
        if self.ghost_mode and self.isVisible() and self._anim_mode == 'idle':
            target = self.pos() + QPoint(GHOST_BTN_X, GHOST_BTN_Y)
            if self.ghost_badge.pos() != target:
                self.ghost_badge.move(target)
            if not self.ghost_badge.isVisible():
                self.ghost_badge.show()
            self.ghost_badge.raise_()
        elif self.ghost_badge.isVisible():
            self.ghost_badge.hide()

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        self._sync_ghost_badge_geometry()

    def start_enter_animation(self) -> None:
        self._pending_hide_ack = False
        self._anim_mode = 'enter'
        self._anim_start = time.monotonic()
        self.move(self._clamp_to_screen(self.pos()))
        self.show()
        self.raise_()
        self._sync_ghost_badge_geometry()
        self.update()

    def start_exit_animation(self, notify_parent_on_finish: bool = False) -> None:
        if not self.isVisible():
            self.ghost_badge.hide()
            if notify_parent_on_finish:
                _emit_ipc({'type': 'hide_hud'})
            return
        self._pending_hide_ack = notify_parent_on_finish
        if self.ghost_badge.isVisible():
            self.ghost_badge.hide()
        self._anim_mode = 'exit'
        self._anim_start = time.monotonic()
        self.update()

    def set_ghost_mode(self, enabled: bool) -> None:
        next_state = bool(enabled)
        if next_state == self.ghost_mode:
            self._sync_ghost_badge_geometry()
            return
        was_visible = self.isVisible()
        pos = self.pos()
        self.ghost_mode = next_state
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, next_state)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        if was_visible:
            self.show()
            self.move(pos)
            self.raise_()
        self._sync_ghost_badge_geometry()
        _emit_ipc({'type': 'ghost_mode', 'enabled': next_state})
        self.update()

    def _on_tick(self) -> None:
        if not self.isVisible():
            return
        now = time.monotonic()
        if self._anim_mode == 'enter':
            if (now - self._anim_start) * 1000.0 >= ENTER_DURATION_MS:
                self._anim_mode = 'idle'
                self._sync_ghost_badge_geometry()
        elif self._anim_mode == 'exit':
            if (now - self._anim_start) * 1000.0 >= EXIT_DURATION_MS:
                self._anim_mode = 'idle'
                self.ghost_badge.hide()
                self.hide()
                ack = self._pending_hide_ack
                self._pending_hide_ack = False
                if ack:
                    _emit_ipc({'type': 'hide_hud'})
                return
        self.update()

    @Slot(dict)
    def _on_ipc_message(self, msg: dict[str, Any]) -> None:
        mtype = msg.get('type')
        if mtype == 'state':
            data = msg.get('data') or {}
            self.track = data.get('track')
            self.is_playing = bool(data.get('isPlaying', data.get('playing', False)))
            self.current_time = float(data.get('currentTime') or 0.0)
            self.duration = float(data.get('duration') or 0.0)
            if data.get('volume') is not None:
                self.volume = max(0.0, min(1.0, float(data['volume'])))
            self.is_muted = bool(data.get('isMuted', data.get('muted', False)))
            self.is_liked = bool(data.get('isLiked', data.get('liked', False)))
            self.repeat_mode = str(data.get('repeatMode') or 'off')
            wf = data.get('waveformLevels')
            self.waveform_levels = list(wf) if isinstance(wf, list) else []
            self._last_state_at = time.monotonic()
            self._sync_cover_art()
            self.update()
        elif mtype == 'show':
            self.start_enter_animation()
        elif mtype == 'hide':
            self.start_exit_animation(notify_parent_on_finish=False)
        elif mtype == 'set_opacity':
            try:
                self.glass_alpha = max(0.0, min(1.0, float(msg.get('alpha', 0.75))))
                self.update()
            except Exception:
                pass
        elif mtype == 'set_ghost':
            self.set_ghost_mode(bool(msg.get('enabled', False)))
        elif mtype == 'quit':
            self.ghost_badge.hide()
            self.hide()
            QApplication.quit()

    def _sync_cover_art(self) -> None:
        tr = self.track or {}
        url = tr.get('cover') if tr.get('hasCover') and tr.get('cover') else ''
        if url == self._cover_url:
            return
        self._cover_url = url
        if not url:
            self._cover_pixmap = None
            return
        if url in self._cover_cache:
            self._cover_pixmap = self._cover_cache[url]
            return
        self._cover_pixmap = None
        if url in self._cover_loading:
            return
        self._cover_loading.add(url)
        full_url = url if url.startswith('http') else f'{self.base_url}{url}'

        def _fetch() -> None:
            try:
                with urllib.request.urlopen(full_url, timeout=3.0) as resp:
                    raw = resp.read()
                self.cover_ready.emit(url, raw)
            except Exception:
                self.cover_ready.emit(url, b'')

        threading.Thread(target=_fetch, daemon=True).start()

    @Slot(str, bytes)
    def _on_cover_bytes(self, url: str, raw: bytes) -> None:
        self._cover_loading.discard(url)
        if not raw:
            return
        pix = QPixmap()
        if pix.loadFromData(raw):
            self._cover_cache[url] = pix
            if self._cover_url == url:
                self._cover_pixmap = pix
                self.update()

    def _effective_elapsed(self) -> float:
        if self._scrubbing:
            return self._scrub_value
        base = self.current_time
        if self.is_playing and self.duration > 0:
            base = min(self.duration, base + max(0.0, time.monotonic() - self._last_state_at))
        return base

    def _hit_control(self, pt: QPointF) -> str:
        for cid, rect in self._btn_rects.items():
            if rect.contains(pt):
                return cid
        if self._seek_rect.contains(pt):
            return 'seek'
        if self._vol_rect.contains(pt):
            return 'volume'
        return ''

    def _tooltip_for(self, cid: str) -> str:
        return {
            'back': 'Back to Player',
            'close': 'Hide Holo HUD (closes app if main window is hidden)',
            'prev': 'Previous',
            'play': 'Pause' if self.is_playing else 'Play',
            'next': 'Next',
            'like': 'Unlike' if self.is_liked else 'Like',
            'repeat': f'Loop: {self.repeat_mode.upper()}',
            'opacity': f'Glass Opacity: {int(round(self.glass_alpha * 100))}% (click to cycle)',
            'ghost': 'Ghost Mode (click-through with unlock badge)',
            'mute': 'Unmute' if self.is_muted else 'Mute',
            'seek': 'Seek Track',
            'volume': 'Volume',
        }.get(cid, '')

    def cycle_opacity(self) -> float:
        next_val = GLASS_STEPS[0]
        for step in GLASS_STEPS:
            if step > self.glass_alpha + 0.02:
                next_val = step
                break
        self.glass_alpha = next_val
        _emit_ipc({'type': 'opacity', 'alpha': next_val})
        self.update()
        return next_val

    def _seek_from_x(self, x: float) -> float:
        if self.duration <= 0:
            return 0.0
        ratio = max(0.0, min(1.0, (x - self._seek_rect.left()) / max(1.0, self._seek_rect.width())))
        return ratio * self.duration

    def _vol_from_x(self, x: float) -> float:
        return max(0.0, min(1.0, (x - self._vol_rect.left()) / max(1.0, self._vol_rect.width())))

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self.ghost_mode:
            return
        pt = event.position()
        hit = self._hit_control(pt)
        if not hit:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if hit == 'seek':
            self._scrubbing = True
            self._scrub_value = self._seek_from_x(pt.x())
            self.update()
        elif hit == 'volume':
            self._vol_dragging = True
            val = self._vol_from_x(pt.x())
            self.volume = val
            self.is_muted = False
            _emit_ipc({'type': 'command', 'action': 'setVolume', 'payload': round(val, 3)})
            self.update()
        elif hit == 'prev':
            _emit_ipc({'type': 'command', 'action': 'prev', 'payload': None})
        elif hit == 'play':
            self.is_playing = not self.is_playing
            _emit_ipc({'type': 'command', 'action': 'togglePlay', 'payload': None})
            self.update()
        elif hit == 'next':
            _emit_ipc({'type': 'command', 'action': 'next', 'payload': None})
        elif hit == 'like':
            if (self.track or {}).get('file'):
                self.is_liked = not self.is_liked
                _emit_ipc({'type': 'command', 'action': 'toggleLike', 'payload': None})
                self.update()
        elif hit == 'repeat':
            order = ('off', 'all', 'one')
            self.repeat_mode = order[(order.index(self.repeat_mode) + 1) % len(order)] if self.repeat_mode in order else 'all'
            _emit_ipc({'type': 'command', 'action': 'cycleRepeat', 'payload': None})
            self.update()
        elif hit == 'opacity':
            self.cycle_opacity()
        elif hit == 'ghost':
            self.set_ghost_mode(not self.ghost_mode)
        elif hit == 'mute':
            self.is_muted = not self.is_muted
            _emit_ipc({'type': 'command', 'action': 'toggleMute', 'payload': None})
            self.update()
        elif hit == 'back':
            _emit_ipc({'type': 'show_main'})
        elif hit == 'close':
            # Tell parent immediately so audio pauses at 0ms while reverse glitch-out runs.
            _emit_ipc({'type': 'hud_close_requested'})
            self.start_exit_animation(notify_parent_on_finish=True)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None:
            target = self._clamp_to_screen(event.globalPosition().toPoint() - self._drag_offset)
            self.move(target)
            event.accept()
            return
        pt = event.position()
        if self._scrubbing:
            self._scrub_value = self._seek_from_x(pt.x())
            self.update()
            event.accept()
            return
        if self._vol_dragging:
            val = self._vol_from_x(pt.x())
            self.volume = val
            self.is_muted = False
            _emit_ipc({'type': 'command', 'action': 'setVolume', 'payload': round(val, 3)})
            self.update()
            return
        hit = self._hit_control(pt)
        if hit != self._hover_id:
            self._hover_id = hit
            self.setCursor(Qt.CursorShape.PointingHandCursor if hit else Qt.CursorShape.ArrowCursor)
            tip = self._tooltip_for(hit)
            if tip:
                QToolTip.showText(QCursor.pos(), tip, self)
            else:
                QToolTip.hideText()
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_offset is not None:
            self._drag_offset = None
            self.setCursor(Qt.CursorShape.ArrowCursor)
        if self._scrubbing:
            target = self._seek_from_x(event.position().x())
            self._scrubbing = False
            self.current_time = target
            self._last_state_at = time.monotonic()
            _emit_ipc({'type': 'command', 'action': 'seek', 'payload': round(target, 2)})
            self.update()
        if self._vol_dragging:
            self._vol_dragging = False

    def leaveEvent(self, _event) -> None:
        if self._hover_id:
            self._hover_id = ''
            self.update()

    def render_at_elapsed(self, mode: str, elapsed_ms: float) -> QImage:
        """Render a standalone ARGB snapshot for a given animation mode/timestamp."""
        self._anim_mode = mode
        self._anim_elapsed_override = elapsed_ms
        try:
            img = QImage(HUD_WIDTH, HUD_HEIGHT, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.transparent)
            p = QPainter(img)
            self._paint_frame(p)
            p.end()
            return img
        finally:
            self._anim_elapsed_override = None

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        self._paint_frame(p)
        p.end()

    def _paint_frame(self, p: QPainter) -> None:
        if self._anim_mode == 'idle':
            self._paint_hud_surface(p)
            return

        elapsed_ms = (
            self._anim_elapsed_override
            if self._anim_elapsed_override is not None
            else (time.monotonic() - self._anim_start) * 1000.0
        )

        # Render crisp live HUD surface offscreen first so slices + RGB aberration work cleanly.
        snap = QImage(HUD_WIDTH, HUD_HEIGHT, QImage.Format.Format_ARGB32_Premultiplied)
        snap.fill(Qt.GlobalColor.transparent)
        sp = QPainter(snap)
        self._paint_hud_surface(sp)
        sp.end()

        if self._anim_mode == 'enter':
            self._paint_relic_enter(p, snap, elapsed_ms)
        else:
            self._paint_relic_exit(p, snap, elapsed_ms)

    def _paint_relic_enter(self, p: QPainter, snap: QImage, ms: float) -> None:
        seed = int(ms // 16)
        rng = random.Random(2077 + seed)
        w, h = HUD_WIDTH, HUD_HEIGHT

        if ms < 180.0:
            # Phase 1 (0-180ms): 6 horizontal sliced strips jittering +/-14px + strong RGB split + noise.
            chroma_px = rng.randint(4, 8)
            cyan_layer = _tint_snapshot(snap, CYAN)
            crimson_layer = _tint_snapshot(snap, CRIMSON)
            p.save()
            p.setOpacity(0.45)
            p.drawImage(-chroma_px, 0, cyan_layer)
            p.drawImage(chroma_px, 0, crimson_layer)
            p.restore()
            for idx in range(len(SLICE_BOUNDS) - 1):
                y0, y1 = SLICE_BOUNDS[idx], SLICE_BOUNDS[idx + 1]
                jitter = rng.randint(-14, 14)
                p.drawImage(QRect(jitter, y0, w, y1 - y0), snap, QRect(0, y0, w, y1 - y0))
            self._draw_static_noise(p, rng, count=5, w=w, h=h)
        elif ms < 340.0:
            # Phase 2 (180-340ms): Rapid snap-back + 2 micro-jitters + // RELIC SYNC flash.
            micro_1 = abs(ms - 215.0) < 18.0
            micro_2 = abs(ms - 285.0) < 16.0
            jitter_amp = 7 if micro_1 else (4 if micro_2 else 1)
            chroma_px = 4 if (micro_1 or micro_2) else 2
            cyan_layer = _tint_snapshot(snap, CYAN)
            crimson_layer = _tint_snapshot(snap, CRIMSON)
            p.save()
            p.setOpacity(0.32)
            p.drawImage(-chroma_px, 0, cyan_layer)
            p.drawImage(chroma_px, 0, crimson_layer)
            p.restore()
            for idx in range(len(SLICE_BOUNDS) - 1):
                y0, y1 = SLICE_BOUNDS[idx], SLICE_BOUNDS[idx + 1]
                jx = rng.randint(-jitter_amp, jitter_amp)
                p.drawImage(QRect(jx, y0, w, y1 - y0), snap, QRect(0, y0, w, y1 - y0))
            self._draw_static_noise(p, rng, count=2, w=w, h=h)
            self._draw_telemetry_flash(p, '// RELIC SYNC', CYAN)
        else:
            # Phase 3 (340-420ms): RGB channels converge to 0px and lock in.
            t = max(0.0, min(1.0, (ms - 340.0) / 80.0))
            chroma_px = int(round(3 * (1.0 - t)))
            if chroma_px > 0:
                p.save()
                p.setOpacity(0.22 * (1.0 - t))
                p.drawImage(-chroma_px, 0, _tint_snapshot(snap, CYAN))
                p.drawImage(chroma_px, 0, _tint_snapshot(snap, CRIMSON))
                p.restore()
            p.drawImage(0, 0, snap)

    def _paint_relic_exit(self, p: QPainter, snap: QImage, ms: float) -> None:
        seed = int(ms // 16)
        rng = random.Random(9977 + seed)
        w, h = HUD_WIDTH, HUD_HEIGHT
        progress = max(0.0, min(1.0, ms / EXIT_DURATION_MS))
        opacity = max(0.0, 1.0 - progress * 0.92)
        p.save()
        p.setOpacity(opacity)
        chroma_px = int(round(2 + 6 * progress))
        p.save()
        p.setOpacity(opacity * 0.45)
        p.drawImage(-chroma_px, 0, _tint_snapshot(snap, CYAN))
        p.drawImage(chroma_px, 0, _tint_snapshot(snap, CRIMSON))
        p.restore()
        amp = 4 if ms < 90.0 else 14
        for idx in range(len(SLICE_BOUNDS) - 1):
            y0, y1 = SLICE_BOUNDS[idx], SLICE_BOUNDS[idx + 1]
            jx = rng.randint(-amp, amp)
            p.drawImage(QRect(jx, y0, w, y1 - y0), snap, QRect(0, y0, w, y1 - y0))
        self._draw_static_noise(p, rng, count=4, w=w, h=h)
        if ms < 130.0:
            self._draw_telemetry_flash(p, '// LINK SEVERED', CRIMSON)
        p.restore()

    def _draw_static_noise(self, p: QPainter, rng: random.Random, count: int, w: int, h: int) -> None:
        for _ in range(count):
            ny = rng.randint(4, h - 6)
            nx = rng.randint(0, w // 3)
            nw = rng.randint(w // 3, w - nx)
            nh = rng.randint(1, 3)
            col = rng.choice((CYAN, CRIMSON, TEXT_WHITE))
            p.fillRect(QRectF(nx, ny, nw, nh), QColor(col.red(), col.green(), col.blue(), 175))

    def _draw_telemetry_flash(self, p: QPainter, label: str, accent: QColor) -> None:
        pill = QRectF(238, 5, 114, 14)
        p.fillRect(pill, QColor(10, 12, 16, 235))
        p.setPen(QPen(accent, 1.0))
        p.drawRect(pill)
        f = QFont('Consolas', 7)
        f.setBold(True)
        p.setFont(f)
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, label)

    def _paint_hud_surface(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        w, h = float(HUD_WIDTH), float(HUD_HEIGHT)
        chamfer = 11.0
        card_poly = QPolygonF([
            QPointF(chamfer, 0),
            QPointF(w, 0),
            QPointF(w, h - chamfer),
            QPointF(w - chamfer, h),
            QPointF(0, h),
            QPointF(0, chamfer),
        ])
        card_path = QPainterPath()
        card_path.addPolygon(card_poly)

        # 1. Per-pixel glass backing ONLY: 0% glass uses alpha=1/255 so it looks invisible
        # while Windows keeps mouse hit/drag active across the 420x132 card.
        if self.glass_alpha <= 0.005:
            glass_alpha_byte = 1
        else:
            glass_alpha_byte = max(20, min(255, int(round(self.glass_alpha * 255))))
        p.fillPath(card_path, QColor(12, 14, 18, glass_alpha_byte))

        # Proportional CRT scanlines (omitted at 0% glass so wallpaper stays pure).
        if self.glass_alpha > 0.05:
            p.save()
            p.setClipPath(card_path)
            scan_alpha = max(10, min(42, int(round(40 * self.glass_alpha))))
            p.setPen(QPen(QColor(0, 0, 0, scan_alpha), 1))
            for yy in range(2, int(h), 4):
                p.drawLine(0, yy, int(w), yy)
            p.restore()

        # Inner crimson glass frame + 100% opaque glowing Kiroshi corner brackets.
        frame_alpha = 185 if self.glass_alpha <= 0.05 else 165
        p.setPen(QPen(QColor(255, 42, 75, frame_alpha), 1.2))
        p.drawPolygon(card_poly)
        p.setPen(QPen(CYAN, 2.0))
        p.drawLine(QPointF(11, 1.5), QPointF(21, 1.5))
        p.drawLine(QPointF(1.5, 11), QPointF(1.5, 21))
        p.drawLine(QPointF(w - 20, h - 1.5), QPointF(w - 11, h - 1.5))
        p.drawLine(QPointF(w - 1.5, h - 20), QPointF(w - 1.5, h - 11))
        p.setPen(QPen(CRIMSON, 2.0))
        p.drawLine(QPointF(w - 13, 1.5), QPointF(w - 1.5, 1.5))
        p.drawLine(QPointF(w - 1.5, 1.5), QPointF(w - 1.5, 13))
        p.drawLine(QPointF(1.5, h - 13), QPointF(1.5, h - 1.5))
        p.drawLine(QPointF(1.5, h - 1.5), QPointF(13, h - 1.5))

        # 2. Left album art card (84x84, 100% opaque).
        art_x, art_y, art_s, ac = 10.0, 24.0, 84.0, 7.0
        art_poly = QPolygonF([
            QPointF(art_x + ac, art_y),
            QPointF(art_x + art_s, art_y),
            QPointF(art_x + art_s, art_y + art_s - ac),
            QPointF(art_x + art_s - ac, art_y + art_s),
            QPointF(art_x, art_y + art_s),
            QPointF(art_x, art_y + ac),
        ])
        art_path = QPainterPath()
        art_path.addPolygon(art_poly)

        tr = self.track or {}
        title_txt = str(tr.get('name') or tr.get('title') or 'NO ACTIVE STREAM')
        subtitle_txt = (
            ' · '.join(x for x in (tr.get('artist'), tr.get('album')) if x)
            or ('UNKNOWN ARTIST' if self.track else 'SOULKILLER // STANDBY')
        )

        p.save()
        p.setClipPath(art_path)
        p.fillRect(QRectF(art_x, art_y, art_s, art_s), QColor(16, 18, 26, 255))
        if self._cover_pixmap is not None and not self._cover_pixmap.isNull():
            p.drawPixmap(QRectF(art_x, art_y, art_s, art_s).toRect(), self._cover_pixmap)
        else:
            p.setPen(CRIMSON)
            p.setFont(QFont('Consolas', 22, QFont.Weight.Bold))
            p.drawText(QRectF(art_x, art_y, art_s, art_s), Qt.AlignmentFlag.AlignCenter, title_txt[:1].upper() or 'S')

        grad = QLinearGradient(art_x, art_y + art_s - 30, art_x, art_y + art_s)
        grad.setColorAt(0.0, QColor(7, 8, 12, 0))
        grad.setColorAt(1.0, QColor(7, 8, 12, 235))
        p.fillRect(QRectF(art_x, art_y + art_s - 30, art_s, 30), grad)

        now_s = time.monotonic()
        bar_count = 14
        gap = 2.0
        bw = (art_s - 10.0 - gap * (bar_count - 1)) / bar_count
        for i in range(bar_count):
            if self.waveform_levels and i < len(self.waveform_levels) and self.is_playing:
                lvl = max(0.14, min(1.0, float(self.waveform_levels[i])))
            elif self.is_playing:
                lvl = 0.25 + 0.65 * abs(math.sin(now_s * 5.2 + i * 0.72))
            else:
                lvl = 0.14
            bh = max(3.0, lvl * 22.0)
            bx = art_x + 5.0 + i * (bw + gap)
            by = art_y + art_s - 4.0 - bh
            p.fillRect(QRectF(bx, by, bw, bh), CYAN if i % 3 == 0 else CRIMSON)

        p.setPen(QPen(QColor(0, 240, 255, 82), 1.0, Qt.PenStyle.DashLine))
        p.drawRect(QRectF(art_x + 4, art_y + 4, art_s - 8, art_s - 8))
        p.restore()
        p.setPen(QPen(QColor(255, 42, 75, 220), 1.2))
        p.drawPolygon(art_poly)

        # 3. Top status row.
        mono_sm = QFont('Consolas', 6)
        mono_sm.setBold(True)
        fm_sm = QFontMetrics(mono_sm)
        p.setFont(mono_sm)

        dot_col = CRIMSON if self.is_playing else QColor(255, 42, 75, 115)
        p.setBrush(dot_col)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(107, 15), 2.5, 2.5)

        stream_txt = '// INCOMING STREAM'
        stream_w = fm_sm.horizontalAdvance(stream_txt) + 2
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(CYAN)
        p.drawText(QRectF(112, 8, stream_w, 14), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, stream_txt)

        elapsed = self._effective_elapsed()
        timer_str = f'{time.strftime("%H:%M")} {_format_timer(elapsed)} / {_format_timer(self.duration)}'
        mono_tm = QFont('Consolas', 6)
        fm_tm = QFontMetrics(mono_tm)
        timer_w = fm_tm.horizontalAdvance(timer_str) + 2
        timer_x = 374.0 - timer_w

        quality = str(tr.get('telemetryFormat') or tr.get('format') or '')
        if quality:
            lossless = bool(tr.get('isLossless'))
            badge_col = CYAN if lossless else QColor(255, 211, 219, 255)
            badge_bg = QColor(0, 240, 255, 42) if lossless else QColor(255, 42, 75, 42)
            badge_x = 112.0 + stream_w + 4.0
            max_badge_w = max(24.0, timer_x - badge_x - 4.0)
            badge_w = min(max_badge_w, float(fm_sm.horizontalAdvance(quality) + 8))
            badge_rect = QRectF(badge_x, 9, badge_w, 12)
            p.setBrush(badge_bg)
            p.setPen(QPen(badge_col, 0.9))
            p.drawRect(badge_rect)
            p.setBrush(Qt.BrushStyle.NoBrush)
            badge_label = fm_sm.elidedText(quality, Qt.TextElideMode.ElideRight, int(badge_w - 4))
            p.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, badge_label)

        p.setFont(mono_tm)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self.glass_alpha <= 0.30:
            p.setPen(QColor(5, 6, 10, 220))
            p.drawText(QRectF(timer_x + 1, 9, timer_w, 14), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, timer_str)
        p.setPen(TEXT_WHITE if self.glass_alpha <= 0.30 else TEXT_MUTED)
        p.drawText(QRectF(timer_x, 8, timer_w, 14), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, timer_str)

        self._draw_small_top_btn(p, self._btn_rects['back'], CYAN, 'back')
        self._draw_small_top_btn(p, self._btn_rects['close'], CRIMSON, 'close')

        # 4. Track metadata (with 1px dark contrast shadow on ultra-clear glass).
        title_font = QFont('Consolas', 10, QFont.Weight.Bold)
        p.setFont(title_font)
        elided_title = QFontMetrics(title_font).elidedText(title_txt.upper(), Qt.TextElideMode.ElideRight, 304)
        if self.glass_alpha <= 0.30:
            p.setPen(QColor(5, 6, 10, 235))
            p.drawText(QRectF(105, 31, 306, 18), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided_title)
        p.setPen(TEXT_WHITE)
        p.drawText(QRectF(104, 30, 306, 18), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided_title)

        sub_font = QFont('Consolas', 8)
        p.setFont(sub_font)
        elided_sub = QFontMetrics(sub_font).elidedText(subtitle_txt, Qt.TextElideMode.ElideRight, 304)
        if self.glass_alpha <= 0.30:
            p.setPen(QColor(5, 6, 10, 225))
            p.drawText(QRectF(105, 50, 306, 15), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided_sub)
        p.setPen(TEXT_WHITE if self.glass_alpha <= 0.30 else TEXT_MUTED)
        p.drawText(QRectF(104, 49, 306, 15), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided_sub)

        # 5. Scrub bar.
        track_rect = QRectF(self._seek_rect.left(), 84, self._seek_rect.width(), 3.0)
        p.fillRect(track_rect, QColor(255, 255, 255, 65))
        ratio = max(0.0, min(1.0, elapsed / self.duration)) if self.duration > 0 else 0.0
        if ratio > 0:
            fill_rect = QRectF(track_rect.left(), track_rect.top(), track_rect.width() * ratio, 3.0)
            p.fillRect(fill_rect, CRIMSON)
            if self._hover_id == 'seek' or self._scrubbing:
                p.setBrush(TEXT_WHITE)
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF(fill_rect.right(), 85.5), 4.0, 4.0)

        # 6. Transport, Glass Opacity & Ghost controls row.
        for cid in ('prev', 'play', 'next', 'like', 'repeat', 'opacity', 'ghost', 'mute'):
            self._draw_control_btn(p, cid)

        # Volume slider.
        v_rect = QRectF(self._vol_rect.left(), 107, self._vol_rect.width(), 4.0)
        p.fillRect(v_rect, QColor(255, 255, 255, 68))
        eff_vol = 0.0 if self.is_muted else self.volume
        p.fillRect(QRectF(v_rect.left(), v_rect.top(), v_rect.width() * eff_vol, 4.0), QColor(0, 240, 255, 210))
        knob_x = v_rect.left() + v_rect.width() * eff_vol
        p.fillRect(QRectF(knob_x - 3.5, 104.5, 7.0, 9.0), CYAN)

    def _draw_small_top_btn(self, p: QPainter, rect: QRectF, accent: QColor, kind: str) -> None:
        hovered = self._hover_id == kind
        p.fillRect(rect, accent if hovered else QColor(12, 14, 18, 225))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(accent, 1.0))
        p.drawRect(rect)
        fg = QColor(7, 8, 12, 255) if hovered else accent
        p.setPen(QPen(fg, 1.4))
        cx, cy = rect.center().x(), rect.center().y()
        if kind == 'close':
            p.drawLine(QPointF(cx - 3, cy - 3), QPointF(cx + 3, cy + 3))
            p.drawLine(QPointF(cx + 3, cy - 3), QPointF(cx - 3, cy + 3))
        else:
            p.drawLine(QPointF(cx - 3, cy + 3), QPointF(cx + 3, cy - 3))
            p.drawLine(QPointF(cx + 0.5, cy - 3), QPointF(cx + 3, cy - 3))
            p.drawLine(QPointF(cx + 3, cy - 3), QPointF(cx + 3, cy - 0.5))

    def _draw_control_btn(self, p: QPainter, cid: str) -> None:
        rect = self._btn_rects[cid]
        hovered = self._hover_id == cid
        bg = BTN_BG
        border = BTN_BORDER
        fg = TEXT_WHITE

        if cid == 'ghost' and self.ghost_mode:
            # When GhostBadgeWindow is floating above, keep subtle dimmed halo underneath.
            p.fillRect(rect, QColor(0, 240, 255, 24))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(0, 240, 255, 120), 1.0))
            p.drawRoundedRect(rect, 2.0, 2.0)
            return

        if cid == 'play':
            bg = QColor(255, 42, 75, 195 if hovered else 155)
            border = CRIMSON
        elif cid == 'like' and self.is_liked:
            bg = QColor(255, 42, 75, 70)
            border = CRIMSON
            fg = CRIMSON
        elif cid == 'repeat' and self.repeat_mode != 'off':
            col = CRIMSON if self.repeat_mode == 'one' else CYAN
            bg = QColor(col.red(), col.green(), col.blue(), 68)
            border = col
            fg = col
        elif hovered:
            bg = QColor(0, 240, 255, 58)
            border = CYAN
            fg = CYAN

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.fillRect(rect, bg)
        p.setPen(QPen(border, 1.0))
        p.drawRoundedRect(rect, 2.0, 2.0)

        cx, cy = rect.center().x(), rect.center().y()
        p.setPen(QPen(fg, 1.4))
        p.setBrush(Qt.BrushStyle.NoBrush)

        if cid == 'play':
            p.setBrush(fg)
            p.setPen(Qt.PenStyle.NoPen)
            if self.is_playing:
                p.drawRect(QRectF(cx - 3.8, cy - 4.8, 2.6, 9.6))
                p.drawRect(QRectF(cx + 1.2, cy - 4.8, 2.6, 9.6))
            else:
                tri = QPolygonF([QPointF(cx - 3.2, cy - 4.8), QPointF(cx + 4.8, cy), QPointF(cx - 3.2, cy + 4.8)])
                p.drawPolygon(tri)
        elif cid == 'prev':
            p.setBrush(fg)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRect(QRectF(cx - 4.8, cy - 4.2, 1.8, 8.4))
            p.drawPolygon(QPolygonF([QPointF(cx - 2.2, cy), QPointF(cx + 4.4, cy - 4.2), QPointF(cx + 4.4, cy + 4.2)]))
        elif cid == 'next':
            p.setBrush(fg)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPolygon(QPolygonF([QPointF(cx - 4.4, cy - 4.2), QPointF(cx + 2.2, cy), QPointF(cx - 4.4, cy + 4.2)]))
            p.drawRect(QRectF(cx + 3.0, cy - 4.2, 1.8, 8.4))
        elif cid == 'like':
            if self.is_liked:
                p.setBrush(fg)
            path = QPainterPath()
            path.moveTo(cx, cy + 4.2)
            path.cubicTo(cx - 6.6, cy, cx - 5.2, cy - 5.2, cx, cy - 1.8)
            path.cubicTo(cx + 5.2, cy - 5.2, cx + 6.6, cy, cx, cy + 4.2)
            p.drawPath(path)
        elif cid == 'repeat':
            p.drawRoundedRect(QRectF(cx - 4.8, cy - 3.4, 9.6, 6.8), 2.2, 2.2)
            if self.repeat_mode == 'one':
                f = QFont('Consolas', 6, QFont.Weight.Bold)
                p.setFont(f)
                p.drawText(QRectF(rect.left(), rect.top() + 1, rect.width() - 2, rect.height() - 1), Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight, '1')
        elif cid == 'opacity':
            f = QFont('Consolas', 6, QFont.Weight.Bold)
            p.setFont(f)
            p.setPen(CYAN if hovered else TEXT_WHITE)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, f'{int(round(self.glass_alpha * 100))}%')
        elif cid == 'ghost':
            _draw_ghost_glyph(p, cx, cy, CYAN if hovered else TEXT_WHITE)
        elif cid == 'mute':
            p.setBrush(fg)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPolygon(QPolygonF([
                QPointF(cx - 4.8, cy - 2),
                QPointF(cx - 2.3, cy - 2),
                QPointF(cx + 1.0, cy - 4.8),
                QPointF(cx + 1.0, cy + 4.8),
                QPointF(cx - 2.3, cy + 2),
                QPointF(cx - 4.8, cy + 2),
            ]))
            p.setPen(QPen(CRIMSON if self.is_muted else fg, 1.3))
            if self.is_muted or self.volume == 0:
                p.drawLine(QPointF(cx + 2.4, cy - 2.4), QPointF(cx + 5.2, cy + 2.4))
                p.drawLine(QPointF(cx + 5.2, cy - 2.4), QPointF(cx + 2.4, cy + 2.4))
            else:
                p.drawArc(QRectF(cx - 0.2, cy - 3.2, 4.8, 6.4), -60 * 16, 120 * 16)


def _stdin_reader(win: HoloHudWindow) -> None:
    try:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except Exception:
                continue
            if isinstance(msg, dict):
                win.msg_received.emit(msg)
    except Exception:
        pass
    win.msg_received.emit({'type': 'quit'})


def main() -> int:
    args = sys.argv[1:]
    base_url = args[0] if args else 'http://127.0.0.1:80'
    start_hidden = '--hidden' in args

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    win = HoloHudWindow(base_url, start_hidden=start_hidden)

    threading.Thread(target=_stdin_reader, args=(win,), name='soulkiller-hud-stdin', daemon=True).start()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
