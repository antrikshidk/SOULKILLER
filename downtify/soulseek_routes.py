"""SOULKILLER Soulseek lossless pull engine powered by sockseek.exe."""

from __future__ import annotations

import asyncio
import multiprocessing
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Request
from loguru import logger
from pydantic import BaseModel

from . import api
from .auth import auth_disabled_from_env
from .library_catalog import AUDIO_EXTENSIONS, list_library_entries

router = APIRouter()

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
SOCKSEEK_EXE = Path(
    os.getenv(
        'SOULKILLER_SOCKSEEK_EXE',
        str(_PROJECT_ROOT / 'bin' / 'sockseek.exe'),
    )
)
SOCKSEEK_CONF = Path(
    os.getenv(
        'SOULKILLER_SOCKSEEK_CONF',
        str(_PROJECT_ROOT / 'data' / 'sockseek.conf'),
    )
)
PULLS_FOLDER_NAME = 'SOULKILLER_Pulls'

_JOBS: dict[str, dict[str, Any]] = {}
_LOCK = asyncio.Lock()

BOOT_GRACE_SECONDS = 30.0
HEARTBEAT_TIMEOUT_SECONDS = 30.0
HUD_STALE_SECONDS = 45.0
_boot_time: float = time.time()
_last_seen: Optional[float] = None
_hud_open: bool = False
_hud_last_seen: float = 0.0
_shutdown_cb: Optional[Any] = None

_ACTIVE_STREAM_PREFIXES = (
    '/api/heartbeat',
    '/api/stream',
    '/api/queue',
    '/api/songs',
    '/tracks',
    '/media/',
    '/stream',
    '/cover',
)


def set_shutdown_handler(cb: Optional[Any]) -> None:
    global _shutdown_cb
    _shutdown_cb = cb


def mark_boot() -> None:
    global _boot_time, _last_seen, _hud_open, _hud_last_seen
    _boot_time = time.time()
    _last_seen = None
    _hud_open = False
    _hud_last_seen = 0.0


def touch_activity(path: str = '') -> None:
    """Refresh watchdog activity during audio streaming or API playback."""
    global _last_seen
    if _last_seen is None:
        return
    if not path or any(path.startswith(p) for p in _ACTIVE_STREAM_PREFIXES):
        _last_seen = time.time()


def _has_active_clients_or_jobs() -> bool:
    """True while any browser WebSocket, open HUD PiP window, or download job is active."""
    if _hud_open and (time.time() - _hud_last_seen <= HUD_STALE_SECONDS):
        return True
    conns = getattr(api.state, 'connections', None)
    clients = getattr(conns, '_clients', None)
    if clients:
        return True
    jobs = getattr(api.state, 'download_jobs', None)
    if isinstance(jobs, dict):
        for job in list(jobs.values()):
            if str(job.get('status') or '') in {'queued', 'downloading', 'replacing'}:
                return True
    return False


def _stop_local_slskd() -> None:
    """Terminate local slskd.exe processes cleanly on SOULKILLER exit."""
    if sys.platform != 'win32':
        return
    default_slskd = os.path.join(
        os.environ.get('LOCALAPPDATA', os.path.expanduser('~')),
        'slskd',
        'slskd.exe',
    )
    target_exe = os.path.normcase(os.path.abspath(os.getenv('SLSKD_EXE', default_slskd)))
    pid_file = Path(__file__).resolve().parent.parent / 'data' / 'slskd.pid'
    candidate_pids: set[int] = set()
    try:
        if pid_file.is_file():
            raw_pid = pid_file.read_text(encoding='utf-8').strip()
            if raw_pid.isdigit():
                candidate_pids.add(int(raw_pid))
            pid_file.unlink(missing_ok=True)
    except Exception:
        pass

    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        TH32CS_SNAPPROCESS = 0x00000002
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        PROCESS_TERMINATE = 0x0001

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [
                ('dwSize', wintypes.DWORD),
                ('cntUsage', wintypes.DWORD),
                ('th32ProcessID', wintypes.DWORD),
                ('th32DefaultHeapID', ctypes.c_size_t),
                ('th32ModuleID', wintypes.DWORD),
                ('cntThreads', wintypes.DWORD),
                ('th32ParentProcessID', wintypes.DWORD),
                ('pcPriClassBase', ctypes.c_long),
                ('dwFlags', wintypes.DWORD),
                ('szExeFile', wintypes.WCHAR * 260),
            ]

        snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snap and snap != ctypes.c_void_p(-1).value:
            try:
                entry = PROCESSENTRY32W()
                entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
                if kernel32.Process32FirstW(snap, ctypes.byref(entry)):
                    while True:
                        exe_name = str(entry.szExeFile or '').lower()
                        if exe_name == 'slskd.exe':
                            candidate_pids.add(int(entry.th32ProcessID))
                        if not kernel32.Process32NextW(snap, ctypes.byref(entry)):
                            break
            finally:
                kernel32.CloseHandle(snap)

        for pid in sorted(candidate_pids):
            handle = kernel32.OpenProcess(
                PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_TERMINATE, False, pid
            )
            if not handle:
                continue
            try:
                buf = ctypes.create_unicode_buffer(1024)
                size = wintypes.DWORD(len(buf))
                if kernel32.QueryFullProcessImageNameW(
                    handle, 0, buf, ctypes.byref(size)
                ):
                    exe_path = os.path.normcase(os.path.abspath(buf.value))
                    if exe_path == target_exe:
                        kernel32.TerminateProcess(handle, 0)
                        logger.info(
                            'SOULKILLER // Stopped local slskd.exe (PID {})',
                            pid,
                        )
            finally:
                kernel32.CloseHandle(handle)
    except Exception:
        logger.opt(exception=True).debug('Could not stop local slskd.exe')


def _terminate_child_processes() -> None:
    _stop_local_slskd()
    for proc in multiprocessing.active_children():
        try:
            proc.terminate()
        except Exception:
            pass


def _trigger_clean_exit(loop: Optional[asyncio.AbstractEventLoop] = None) -> None:
    _terminate_child_processes()
    if _shutdown_cb is not None:
        try:
            _shutdown_cb()
        except Exception:
            pass
    target_loop = loop
    if target_loop is None:
        try:
            target_loop = asyncio.get_running_loop()
        except RuntimeError:
            target_loop = None
    if target_loop is not None:
        target_loop.call_later(4.0, os._exit, 0)
    else:
        os._exit(0)


def desktop_mode_enabled() -> bool:
    raw = os.getenv('SOULKILLER_DESKTOP_MODE', '').strip().lower()
    return raw in {'1', 'true', 'yes', 'on'}


async def heartbeat_watchdog() -> None:
    """Shut down the server cleanly once browser windows close and downloads finish."""
    global _last_seen
    if desktop_mode_enabled():
        logger.info('SOULKILLER // Desktop mode active: idle watchdog disabled')
        return
    logger.info(
        'SOULKILLER watchdog active (boot grace={}s, idle timeout={}s)',
        int(BOOT_GRACE_SECONDS),
        int(HEARTBEAT_TIMEOUT_SECONDS),
    )
    while True:
        await asyncio.sleep(1.0)
        now = time.time()
        if _has_active_clients_or_jobs():
            if _last_seen is not None:
                _last_seen = now
            continue
        if now - _boot_time < BOOT_GRACE_SECONDS:
            continue
        if _last_seen is not None and (now - _last_seen > HEARTBEAT_TIMEOUT_SECONDS):
            logger.info(
                'SOULKILLER // Browser disconnected and idle for {:.1f}s; exiting cleanly.',
                now - _last_seen,
            )
            _trigger_clean_exit(asyncio.get_running_loop())
            return


class HudStateRequest(BaseModel):
    open: bool = True


@router.post('/api/hud/state')
def set_hud_state(payload: HudStateRequest) -> dict[str, Any]:
    global _hud_open, _hud_last_seen, _last_seen
    now = time.time()
    _hud_open = bool(payload.open)
    if _hud_open:
        _hud_last_seen = now
        _last_seen = now
    else:
        _hud_last_seen = 0.0
    return {'status': 'ok', 'hud_open': _hud_open, 'last_seen': _last_seen}


@router.post('/api/heartbeat')
async def heartbeat(request: Request) -> dict[str, Any]:
    global _last_seen, _hud_open, _hud_last_seen
    now = time.time()
    _last_seen = now
    try:
        raw = await request.body()
        if raw and b'"hud"' in raw:
            _hud_open = True
            _hud_last_seen = now
    except Exception:
        pass
    return {'status': 'ok', 'last_seen': _last_seen, 'hud_open': _hud_open}


@router.post('/api/shutdown')
async def shutdown_server() -> dict[str, str]:
    if not auth_disabled_from_env():
        raise HTTPException(
            status_code=403,
            detail='Shutdown endpoint requires DOWNTIFY_DISABLE_AUTH=true',
        )
    loop = asyncio.get_running_loop()
    logger.info('SOULKILLER // Shutdown requested via /api/shutdown')
    loop.call_later(0.25, _trigger_clean_exit, loop)
    return {'status': 'shutting_down'}


class SoulseekPullRequest(BaseModel):
    artist: str = ''
    title: str = ''
    album: str = ''
    query: str = ''
    mode: str = 'song'  # 'song' or 'album'
    song_id: str = ''
    url: str = ''


def _pulls_dir() -> Path:
    download_dir = (
        Path(api.state.downloader.download_dir)
        if api.state.downloader is not None
        else Path(os.getenv('DOWNLOAD_DIR', str(Path.home() / 'Music')))
    )
    return download_dir / PULLS_FOLDER_NAME


def _flatten_new_files(pulls_dir: Path, before_files: set[Path]) -> list[Path]:
    """Move any newly pulled audio files out of nested temp folders into pulls_dir."""
    moved: list[Path] = []
    if not pulls_dir.exists():
        return moved
    for path in list(pulls_dir.rglob('*')):
        if not path.is_file():
            continue
        if path.suffix.lower() not in AUDIO_EXTENSIONS:
            continue
        resolved = path.resolve()
        if resolved in before_files:
            continue
        if path.parent.resolve() != pulls_dir.resolve():
            dest = pulls_dir / path.name
            if dest.exists():
                dest = pulls_dir / f'{path.stem}_{int(time.time())}{path.suffix}'
            shutil.move(str(path), str(dest))
            moved.append(dest.resolve())
        else:
            moved.append(resolved)

    # Remove empty subdirectories or sockseek _index artifacts inside pulls_dir
    for item in list(pulls_dir.iterdir()):
        if item.is_dir():
            shutil.rmtree(item, ignore_errors=True)
        elif item.name.startswith('_index') or item.name.startswith('_'):
            if item.suffix.lower() in {'.json', '.m3u', '.m3u8'}:
                try:
                    item.unlink()
                except OSError:
                    pass
    return moved


def _rebuild_pulls_m3u(pulls_dir: Path) -> int:
    if not pulls_dir.exists():
        return 0
    files = sorted(
        p.name
        for p in pulls_dir.iterdir()
        if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS
    )
    if not files:
        return 0
    m3u_path = pulls_dir / f'{PULLS_FOLDER_NAME}.m3u'
    m3u_path.write_text('#EXTM3U\n' + '\n'.join(files) + '\n', encoding='utf-8')
    return len(files)


async def _run_soulseek_job(job_id: str, req: SoulseekPullRequest, query: str) -> None:
    pulls_dir = _pulls_dir()
    pulls_dir.mkdir(parents=True, exist_ok=True)
    job = _JOBS[job_id]
    job['status'] = 'downloading'
    job['message'] = f'Soulseek search: {query}'

    song_payload = {
        'song_id': req.song_id or req.url or f'slsk:{job_id}',
        'url': req.url or f'slsk:{job_id}',
        'name': req.title or req.album or query,
        'artists': [req.artist] if req.artist else [],
        'artist': req.artist,
        'album_name': req.album,
    }
    await api.state.connections.broadcast({
        'type': 'soulseek_job',
        'job_id': job_id,
        'status': 'downloading',
        'provider': 'slskd',
        'progress': 15,
        'message': job['message'],
        'song': song_payload,
    })

    before_files = {
        p.resolve()
        for p in pulls_dir.rglob('*')
        if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS
    }

    mode_flag = '-a' if req.mode == 'album' else '-s'
    cmd = [
        str(SOCKSEEK_EXE),
        query,
        mode_flag,
        '-c',
        str(SOCKSEEK_CONF),
        '-o',
        str(pulls_dir),
        '--pref-format',
        'flac',
        '--cond',
        'f=flac,mp3,opus',
        '--fast-search',
    ]

    async with _LOCK:
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                creationflags=(
                    getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)
                    if sys.platform == 'win32'
                    else 0
                ),
            )
            stdout_bytes, _ = await asyncio.wait_for(
                proc.communicate(), timeout=240
            )
            output_text = (stdout_bytes or b'').decode('utf-8', errors='replace')
            job['log'] = output_text[-4000:]
            moved = await asyncio.to_thread(
                _flatten_new_files, pulls_dir, before_files
            )
            await asyncio.to_thread(_rebuild_pulls_m3u, pulls_dir)

            if moved:
                api.invalidate_library_paths_cache(drop_entries=True)
                ctx = api.library_context()
                await asyncio.to_thread(list_library_entries, ctx)
                rel_files = []
                download_root = ctx.download_dir.resolve()
                for m in moved:
                    try:
                        rel_files.append(m.relative_to(download_root).as_posix())
                    except ValueError:
                        rel_files.append(f'{PULLS_FOLDER_NAME}/{m.name}')

                job['status'] = 'done'
                job['files'] = rel_files
                job['message'] = f'Pulled {len(rel_files)} lossless file(s)'
                await api.state.connections.broadcast({
                    'type': 'library_changed',
                })
                await api.state.connections.broadcast({
                    'type': 'playlists_changed',
                })
                await api.state.connections.broadcast({
                    'type': 'soulseek_job',
                    'job_id': job_id,
                    'status': 'done',
                    'provider': 'slskd',
                    'progress': 100,
                    'filename': rel_files[0],
                    'files': rel_files,
                    'message': job['message'],
                    'song': song_payload,
                })
                logger.info(
                    'SOULKILLER Soulseek pull succeeded ({}): {}',
                    query,
                    rel_files,
                )
            else:
                job['status'] = 'error'
                job['message'] = (
                    f'No Soulseek FLAC/MP3/Opus files downloaded (exit {proc.returncode})'
                )
                await api.state.connections.broadcast({
                    'type': 'soulseek_job',
                    'job_id': job_id,
                    'status': 'error',
                    'provider': 'slskd',
                    'progress': 0,
                    'message': job['message'],
                    'song': song_payload,
                })
                logger.warning(
                    'SOULKILLER Soulseek pull found nothing for {!r}', query
                )
        except Exception as exc:
            job['status'] = 'error'
            job['message'] = str(exc)
            logger.exception('SOULKILLER Soulseek pull failed for {!r}', query)
            await api.state.connections.broadcast({
                'type': 'soulseek_job',
                'job_id': job_id,
                'status': 'error',
                'provider': 'slskd',
                'progress': 0,
                'message': job['message'],
                'song': song_payload,
            })


@router.get('/api/soulseek/status')
def soulseek_status() -> dict[str, Any]:
    return {
        'available': SOCKSEEK_EXE.is_file() and SOCKSEEK_CONF.is_file(),
        'exe': str(SOCKSEEK_EXE),
        'pulls_dir': str(_pulls_dir()),
    }


@router.get('/api/soulseek/jobs')
def soulseek_jobs() -> list[dict[str, Any]]:
    return sorted(
        _JOBS.values(), key=lambda j: j.get('created_at', 0), reverse=True
    )[:50]


@router.post('/api/soulseek/pull')
async def soulseek_pull(req: SoulseekPullRequest) -> dict[str, Any]:
    if not SOCKSEEK_EXE.is_file():
        raise HTTPException(
            status_code=503,
            detail=f'sockseek.exe not found at {SOCKSEEK_EXE}',
        )
    if not SOCKSEEK_CONF.is_file():
        raise HTTPException(
            status_code=503,
            detail=f'sockseek.conf not found at {SOCKSEEK_CONF}',
        )
    query = req.query.strip()
    if not query:
        target = req.album.strip() if req.mode == 'album' else req.title.strip()
        parts = [p for p in (req.artist.strip(), target) if p]
        query = ' - '.join(parts)
    if not query:
        raise HTTPException(status_code=400, detail='Search query is required')

    job_id = uuid.uuid4().hex[:12]
    _JOBS[job_id] = {
        'job_id': job_id,
        'query': query,
        'mode': req.mode,
        'status': 'queued',
        'message': f'Queued Soulseek lossless pull: {query}',
        'files': [],
        'created_at': time.time(),
    }
    api.spawn_task(
        _run_soulseek_job(job_id, req, query),
        name=f'soulseek-pull-{job_id}',
    )
    return _JOBS[job_id]
