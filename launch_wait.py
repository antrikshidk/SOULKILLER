"""Silent Windows launcher helper: starts pythonw server on 127.0.0.1:80 offline-safely."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
_venv_pythonw = os.path.join(ROOT, '.venv', 'Scripts', 'pythonw.exe')
_exe_pythonw = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe')
PYTHONW = _venv_pythonw if os.path.isfile(_venv_pythonw) else _exe_pythonw
SLSKD_EXE = os.getenv(
    'SLSKD_EXE',
    os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'slskd', 'slskd.exe'),
)
SLSKD_PID_FILE = os.path.join(ROOT, 'data', 'slskd.pid')
HEALTH_URL = 'http://127.0.0.1/api/health'
HEARTBEAT_URL = 'http://127.0.0.1/api/heartbeat'


def is_port_open(host: str = '127.0.0.1', port: int = 80) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.25)
        return sock.connect_ex((host, port)) == 0


def start_slskd_if_needed() -> None:
    """Spawn local slskd asynchronously without blocking offline startup."""
    if not os.path.isfile(SLSKD_EXE) or is_port_open('127.0.0.1', 5030):
        return
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)
    flags |= getattr(subprocess, 'DETACHED_PROCESS', 0x00000008)
    proc = subprocess.Popen(
        [SLSKD_EXE, '--no-logo'],
        cwd=os.path.dirname(SLSKD_EXE) or ROOT,
        creationflags=flags,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    try:
        os.makedirs(os.path.dirname(SLSKD_PID_FILE), exist_ok=True)
        with open(SLSKD_PID_FILE, 'w', encoding='utf-8') as fp:
            fp.write(str(proc.pid))
    except OSError:
        pass


def _touch_heartbeat() -> None:
    try:
        req = urllib.request.Request(HEARTBEAT_URL, data=b'', method='POST')
        with urllib.request.urlopen(req, timeout=1.0):
            pass
    except Exception:
        pass


def main() -> int:
    spotdl_bin = os.path.join(os.path.expanduser('~'), '.spotdl')
    env = os.environ.copy()
    if os.path.isdir(spotdl_bin):
        env['PATH'] = f"{spotdl_bin}{os.pathsep}{env.get('PATH', '')}"

    if not is_port_open('127.0.0.1', 80):
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)
        flags |= getattr(subprocess, 'DETACHED_PROCESS', 0x00000008)
        subprocess.Popen(
            [PYTHONW, 'main.py', 'web', '--host', '127.0.0.1', '--port', '80'],
            cwd=ROOT,
            env=env,
            creationflags=flags,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )

    # Spawn slskd in parallel so Soulseek/DNS offline states never delay startup.
    start_slskd_if_needed()

    for _ in range(60):
        try:
            with urllib.request.urlopen(HEALTH_URL, timeout=1.5) as resp:
                if resp.status == 200:
                    _touch_heartbeat()
                    return 0
        except Exception:
            pass
        time.sleep(0.25)
    return 1


if __name__ == '__main__':
    sys.exit(main())
