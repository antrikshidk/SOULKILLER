"""Standalone Windows desktop host for SOULKILLER via pywebview + PySide6 HUD.

Runs FastAPI/Uvicorn in a background daemon thread bound to 127.0.0.1, opens a
frameless Edge WebView2 main window with Windows system tray support, and hosts
the PySide6 per-pixel translucent Holo-Call HUD process (`hud_overlay.py`).
"""

from __future__ import annotations

import asyncio
import ctypes
import ctypes.wintypes as wintypes
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault('SOULKILLER_DESKTOP_MODE', '1')
os.environ.setdefault('HOST', '127.0.0.1')

# Import main first so its Windows CREATE_NO_WINDOW monkey-patch takes effect
# before any subprocess (ffmpeg, yt-dlp, slskd, hud_overlay.py) starts.
import main as soulkiller_main  # noqa: E402
from downtify import api, soulseek_routes  # noqa: E402
from downtify.db import runtime as db_runtime  # noqa: E402
from downtify.server_port import port_available  # noqa: E402
from launch_wait import start_slskd_if_needed  # noqa: E402

import pystray  # noqa: E402
import webview  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from loguru import logger  # noqa: E402

ICON_PNG = ROOT / 'frontend' / 'public' / '64.png'
ICON_ICO = ROOT / 'frontend' / 'public' / 'favicon.ico'
WEBVIEW_PROFILE = ROOT / 'data' / 'webview_profile'
HUD_OVERLAY_SCRIPT = ROOT / 'hud_overlay.py'

GA_ROOT = 2
WM_NCLBUTTONDOWN = 0x00A1
HTCAPTION = 2
VK_LBUTTON = 0x01

_user32 = ctypes.windll.user32
_user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
_user32.GetAncestor.restype = wintypes.HWND
_user32.ReleaseCapture.argtypes = []
_user32.ReleaseCapture.restype = wintypes.BOOL
_user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_user32.SendMessageW.restype = wintypes.LPARAM
_user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
_user32.GetCursorPos.restype = wintypes.BOOL
_user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
_user32.GetAsyncKeyState.restype = ctypes.c_short
_user32.SetForegroundWindow.argtypes = [wintypes.HWND]
_user32.SetForegroundWindow.restype = wintypes.BOOL


def _choose_local_port() -> int:
    if port_available('127.0.0.1', 80):
        return 80
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        return int(sock.getsockname()[1])


def _wait_for_health(port: int, timeout_seconds: float = 20.0) -> bool:
    url = f'http://127.0.0.1:{port}/api/health'
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(0.15)
    return False


def _load_tray_icon_image() -> Image.Image:
    if ICON_PNG.is_file():
        try:
            return Image.open(ICON_PNG).convert('RGBA')
        except Exception:
            pass
    img = Image.new('RGBA', (64, 64), (10, 11, 14, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([4, 4, 59, 59], outline=(255, 42, 75, 255), width=4)
    draw.polygon([(18, 16), (48, 32), (18, 48)], fill=(0, 240, 255, 255))
    return img


def _resolve_winforms_form(win: Any) -> Any:
    if win is None:
        return None
    form = getattr(win, 'native', None)
    if form is not None:
        return form
    try:
        from webview.platforms import winforms as wf

        uid = getattr(win, 'uid', None)
        if uid:
            return wf.BrowserView.instances.get(uid)
    except Exception:
        pass
    return None


def _top_hwnd_from_form(form: Any) -> Optional[wintypes.HWND]:
    if form is None:
        return None
    try:
        handle_obj = getattr(form, 'Handle', None)
        if handle_obj is None:
            return None
        hwnd_int = int(handle_obj.ToInt64()) if hasattr(handle_obj, 'ToInt64') else int(handle_obj)
    except Exception:
        return None
    if not hwnd_int:
        return None
    raw = wintypes.HWND(hwnd_int)
    top = _user32.GetAncestor(raw, GA_ROOT)
    return top if top else raw


def _run_on_ui_thread(form: Any, fn: Any, sync: bool = False) -> bool:
    if form is None:
        return False
    try:
        if getattr(form, 'InvokeRequired', False):
            if sync and hasattr(form, 'Invoke'):
                from System import Func, Type

                form.Invoke(Func[Type](fn))
                return True
            if hasattr(form, 'BeginInvoke'):
                from System import Action

                form.BeginInvoke(Action(fn))
                return True
        fn()
        return True
    except Exception:
        try:
            fn()
            return True
        except Exception:
            return False


def _begin_native_drag(win: Any) -> bool:
    """Trigger native Win32 drag on the main window WinForms UI thread."""
    form = _resolve_winforms_form(win)
    if form is None:
        return False

    def _do_drag() -> None:
        try:
            if not (_user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000):
                return
            top_hwnd = _top_hwnd_from_form(form)
            if not top_hwnd:
                return
            pt = wintypes.POINT()
            _user32.GetCursorPos(ctypes.byref(pt))
            lparam = ((int(pt.y) & 0xFFFF) << 16) | (int(pt.x) & 0xFFFF)
            _user32.ReleaseCapture()
            _user32.SendMessageW(top_hwnd, WM_NCLBUTTONDOWN, HTCAPTION, lparam)
        except Exception:
            pass

    return _run_on_ui_thread(form, _do_drag, sync=False)


class DesktopJsApi:
    """Minimal JS bridge exposed to WebView2 (avoids introspecting WinForms internals)."""

    def __init__(self, ctrl: 'DesktopController') -> None:
        self._ctrl = ctrl

    def is_hud_open(self) -> bool:
        return self._ctrl.is_hud_open()

    def open_hud(self) -> bool:
        return self._ctrl.open_hud()

    def close_hud(self) -> bool:
        return self._ctrl.close_hud()

    def hide_hud(self) -> bool:
        return self._ctrl.hide_hud()

    def toggle_hud(self) -> bool:
        return self._ctrl.toggle_hud()

    def set_hud_opacity(self, alpha_float: float) -> float:
        return self._ctrl.set_hud_opacity(alpha_float)

    def start_main_drag(self) -> bool:
        return self._ctrl.start_main_drag()

    def start_drag(self, target: str = 'main') -> bool:
        return self._ctrl.start_drag(target)

    def push_player_state(self, state_json: Any) -> bool:
        return self._ctrl.push_player_state(state_json)

    def hud_command(self, action: str, payload: Any = None) -> bool:
        return self._ctrl.hud_command(action, payload)

    def show_main_window(self) -> None:
        self._ctrl.show_main_window()

    def show_main(self) -> None:
        self._ctrl.show_main_window()

    def hide_main(self) -> None:
        self._ctrl.hide_main()

    def minimize_main(self) -> None:
        self._ctrl.minimize_main()

    def toggle_maximize_main(self) -> bool:
        return self._ctrl.toggle_maximize_main()

    def toggle_playback(self) -> None:
        self._ctrl.toggle_playback()

    def quit_app(self) -> None:
        self._ctrl.quit_app()


class DesktopController:
    """Thread-safe controller bridging the WebView2 main window, PySide6 HUD, and tray."""

    def __init__(self, port: int, server: Any, loop: asyncio.AbstractEventLoop) -> None:
        self.port = port
        self.base_url = f'http://127.0.0.1:{port}'
        self.server = server
        self.loop = loop
        self.js_api = DesktopJsApi(self)
        self.main_window: Optional[webview.Window] = None
        self.tray_icon: Optional[pystray.Icon] = None

        self._hud_proc: Optional[subprocess.Popen[str]] = None
        self._hud_visible = False
        self._hud_alpha = 0.75
        self._hud_ghost_mode = False
        self.main_is_hidden = False
        self._main_maximized = False
        self.app_exiting = False
        self._lock = threading.RLock()
        self._hud_io_lock = threading.Lock()
        self._last_state_data: Optional[dict[str, Any]] = None

    def _emit_hud_state_to_main(self) -> None:
        win = self.main_window
        if win is None or self.app_exiting:
            return
        payload = json.dumps({'open': self._hud_visible})
        try:
            win.evaluate_js(
                f"window.dispatchEvent(new CustomEvent('soulkiller:hud-state', {{ detail: {payload} }}));"
            )
        except Exception:
            pass

    def _on_main_hidden(self) -> None:
        win = self.main_window
        if win is None or self.app_exiting:
            return
        try:
            win.evaluate_js('window.__SOULKILLER_ON_TRAY_HIDE?.()')
        except Exception:
            pass

    def _ensure_qt_hud_process(self) -> Optional[subprocess.Popen[str]]:
        if self.app_exiting:
            return None
        proc = self._hud_proc
        if proc is not None and proc.poll() is None:
            return proc
        if not HUD_OVERLAY_SCRIPT.is_file():
            logger.error('Missing PySide6 HUD script at {}', HUD_OVERLAY_SCRIPT)
            return None
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000) if sys.platform == 'win32' else 0
        proc = subprocess.Popen(
            [sys.executable, str(HUD_OVERLAY_SCRIPT), self.base_url, '--hidden'],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
            cwd=str(ROOT),
            creationflags=flags,
        )
        self._hud_proc = proc
        logger.info('SOULKILLER // Started PySide6 HUD overlay process (PID {})', proc.pid)
        threading.Thread(
            target=self._hud_stdout_reader,
            args=(proc,),
            name='soulkiller-qt-hud-ipc',
            daemon=True,
        ).start()
        if self._last_state_data is not None:
            self._send_hud_msg({'type': 'state', 'data': self._last_state_data})
        self._send_hud_msg({'type': 'set_opacity', 'alpha': self._hud_alpha})
        return proc

    def _send_hud_msg(self, msg: dict[str, Any]) -> bool:
        with self._hud_io_lock:
            proc = self._hud_proc
            if proc is None or proc.poll() is not None or proc.stdin is None:
                return False
            try:
                proc.stdin.write(json.dumps(msg, separators=(',', ':')) + '\n')
                proc.stdin.flush()
                return True
            except Exception:
                return False

    def _hud_stdout_reader(self, proc: subprocess.Popen[str]) -> None:
        if proc.stdout is None:
            return
        try:
            for line in proc.stdout:
                line = line.strip()
                if not line or self.app_exiting:
                    continue
                try:
                    msg = json.loads(line)
                except Exception:
                    continue
                if not isinstance(msg, dict):
                    continue
                mtype = msg.get('type')
                if mtype == 'command':
                    self.hud_command(str(msg.get('action') or ''), msg.get('payload'))
                elif mtype == 'show_main':
                    self.show_main_window()
                elif mtype == 'hud_close_requested':
                    if self.main_is_hidden:
                        self.pause_audio_before_exit()
                elif mtype == 'hide_hud':
                    self.hide_hud()
                elif mtype == 'ghost_mode':
                    self._hud_ghost_mode = bool(msg.get('enabled', False))
                    logger.info('SOULKILLER // Qt HUD ghost mode={}', self._hud_ghost_mode)
                elif mtype == 'opacity':
                    try:
                        self._hud_alpha = float(msg.get('alpha', 0.75))
                        logger.info('SOULKILLER // Qt HUD glass opacity={}%', int(round(self._hud_alpha * 100)))
                    except Exception:
                        pass
        except Exception:
            pass

    # ── JS API exposed on window.pywebview.api ─────────────────────────
    def is_hud_open(self) -> bool:
        return bool(self._hud_visible)

    def open_hud(self) -> bool:
        with self._lock:
            if self.app_exiting:
                return False
            proc = self._ensure_qt_hud_process()
            if proc is None:
                return False
            self._hud_visible = True
            self._send_hud_msg({'type': 'show'})
            if self._last_state_data is not None:
                self._send_hud_msg({'type': 'state', 'data': self._last_state_data})
            self._emit_hud_state_to_main()
            return True

    def close_hud(self) -> bool:
        with self._lock:
            self._hud_visible = False
            self._send_hud_msg({'type': 'hide'})
            self._emit_hud_state_to_main()
            return False

    def hide_hud(self) -> bool:
        if self.main_is_hidden:
            logger.info('SOULKILLER // HUD closed while main window is hidden; shutting down app and audio.')
            self.quit_app()
            return False
        return self.close_hud()

    def toggle_hud(self) -> bool:
        with self._lock:
            if self._hud_visible:
                return self.close_hud()
            return self.open_hud()

    def set_hud_opacity(self, alpha_float: float) -> float:
        try:
            alpha = max(0.0, min(1.0, float(alpha_float)))
        except Exception:
            alpha = 0.75
        self._hud_alpha = alpha
        self._send_hud_msg({'type': 'set_opacity', 'alpha': alpha})
        return round(alpha, 2)

    def start_main_drag(self) -> bool:
        return self.start_drag('main')

    def start_drag(self, target: str = 'main') -> bool:
        if str(target).lower() == 'hud':
            return False
        win = self.main_window
        if win is None or self.app_exiting or self._main_maximized:
            return False
        return _begin_native_drag(win)

    def push_player_state(self, state_json: Any) -> bool:
        if self.app_exiting:
            return False
        try:
            data = json.loads(state_json) if isinstance(state_json, str) else state_json
            if not isinstance(data, dict):
                return False
        except Exception:
            return False
        self._last_state_data = data
        if self._hud_visible:
            self._send_hud_msg({'type': 'state', 'data': data})
        return True

    def hud_command(self, action: str, payload: Any = None) -> bool:
        win = self.main_window
        if win is None or self.app_exiting:
            return False
        action_str = str(action or '')
        logger.info('SOULKILLER // Qt HUD command -> main: action={} payload={}', action_str, payload)
        try:
            win.evaluate_js(
                f'window.__SOULKILLER_EXEC__?.({json.dumps(action_str)}, {json.dumps(payload)})'
            )
            return True
        except Exception:
            return False

    def show_main_window(self) -> None:
        self.main_is_hidden = False
        win = self.main_window
        if win is None:
            return
        try:
            win.show()
            win.restore()
            form = _resolve_winforms_form(win)
            if form is not None:
                def _activate() -> None:
                    try:
                        top = _top_hwnd_from_form(form)
                        if top:
                            _user32.SetForegroundWindow(top)
                        form.Activate()
                    except Exception:
                        pass

                _run_on_ui_thread(form, _activate, sync=False)
        except Exception:
            pass

    def show_main(self) -> None:
        self.show_main_window()

    def hide_main(self) -> None:
        self.main_is_hidden = True
        win = self.main_window
        if win is None:
            return
        try:
            win.hide()
            self._on_main_hidden()
        except Exception:
            pass

    def minimize_main(self) -> None:
        self.hide_main()

    def toggle_maximize_main(self) -> bool:
        win = self.main_window
        if win is None:
            return False
        try:
            if self._main_maximized:
                win.restore()
                self._main_maximized = False
            else:
                win.maximize()
                self._main_maximized = True
        except Exception:
            pass
        return self._main_maximized

    def toggle_playback(self) -> None:
        win = self.main_window
        if win is None or self.app_exiting:
            return
        try:
            win.evaluate_js('window.__SOULKILLER_TOGGLE_PLAY?.()')
        except Exception:
            pass

    def pause_audio_before_exit(self) -> None:
        win = self.main_window
        if win is None:
            return
        try:
            win.evaluate_js("window.__SOULKILLER_EXEC__?.('pause')")
        except Exception:
            pass

    def quit_app(self, force_exit: bool = True) -> None:
        with self._lock:
            if self.app_exiting:
                return
            self.app_exiting = True
            self._hud_visible = False
        logger.info('SOULKILLER // Desktop shutdown requested; pausing audio and exiting cleanly.')

        # Guarantee zero zombie audio before closing or hiding any window on exit.
        self.pause_audio_before_exit()

        self._send_hud_msg({'type': 'quit'})
        if self._hud_proc is not None and self._hud_proc.poll() is None:
            try:
                self._hud_proc.terminate()
            except Exception:
                pass

        if self.tray_icon is not None:
            try:
                self.tray_icon.stop()
            except Exception:
                pass

        if self.main_window is not None:
            try:
                self.main_window.destroy()
            except Exception:
                pass

        try:
            self.server.should_exit = True
        except Exception:
            pass
        soulseek_routes._stop_local_slskd()
        try:
            api.release_thread_pools()
            db_runtime.shutdown()
        except Exception:
            pass

        if force_exit:
            os._exit(0)


def _start_tray(ctrl: DesktopController) -> pystray.Icon:
    menu = pystray.Menu(
        pystray.MenuItem('Show SOULKILLER', lambda _icon, _item: ctrl.show_main_window(), default=True),
        pystray.MenuItem('Toggle Holo-Call HUD', lambda _icon, _item: ctrl.toggle_hud()),
        pystray.MenuItem('Play/Pause', lambda _icon, _item: ctrl.toggle_playback()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem('Quit', lambda _icon, _item: ctrl.quit_app()),
    )
    icon = pystray.Icon('SOULKILLER', _load_tray_icon_image(), 'SOULKILLER', menu)
    ctrl.tray_icon = icon
    icon.run_detached()
    return icon


def main() -> int:
    os.chdir(ROOT)
    spotdl_bin = Path.home() / '.spotdl'
    if spotdl_bin.is_dir():
        os.environ['PATH'] = f'{spotdl_bin}{os.pathsep}{os.environ.get("PATH", "")}'

    soulkiller_main._setup_logging('info')
    port = _choose_local_port()
    os.environ['DOWNTIFY_PORT'] = str(port)
    os.environ['SOULKILLER_DESKTOP_MODE'] = '1'

    start_slskd_if_needed()
    server, loop = soulkiller_main.build_configured_server('127.0.0.1', port, 'desktop')

    def _run_server() -> None:
        try:
            loop.run_until_complete(server.serve())
        except Exception:
            logger.opt(exception=True).error('Desktop server exited unexpectedly')

    server_thread = threading.Thread(target=_run_server, name='soulkiller-uvicorn', daemon=True)
    server_thread.start()

    if not _wait_for_health(port, timeout_seconds=20.0):
        logger.error('SOULKILLER backend failed health check on port {}', port)
        soulseek_routes._stop_local_slskd()
        return 1

    ctrl = DesktopController(port, server, loop)
    soulseek_routes.set_shutdown_handler(ctrl.quit_app)

    main_win = webview.create_window(
        'SOULKILLER',
        f'http://127.0.0.1:{port}/',
        js_api=ctrl.js_api,
        width=1280,
        height=800,
        min_size=(1024, 680),
        frameless=True,
        easy_drag=False,
        shadow=True,
        background_color='#0a0b0e',
        text_select=True,
    )
    ctrl.main_window = main_win

    def _on_main_closing() -> bool:
        if ctrl.app_exiting:
            return True
        ctrl.hide_main()
        return False

    def _on_main_minimized() -> None:
        if not ctrl.app_exiting:
            ctrl.hide_main()

    main_win.events.closing += _on_main_closing
    main_win.events.minimized += _on_main_minimized

    def _on_gui_ready() -> None:
        _start_tray(ctrl)
        ctrl._ensure_qt_hud_process()

    WEBVIEW_PROFILE.mkdir(parents=True, exist_ok=True)
    logger.info('SOULKILLER // Launching Edge WebView2 desktop host + PySide6 HUD on http://127.0.0.1:{}', port)

    try:
        webview.start(
            func=_on_gui_ready,
            gui='edgechromium',
            private_mode=False,
            storage_path=str(WEBVIEW_PROFILE),
            icon=str(ICON_ICO) if ICON_ICO.is_file() else None,
        )
    finally:
        ctrl.quit_app()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
