"""Safe low-bitrate (< 256 kbps) auditor and slskd FLAC/320k upgrader for DOWNLOAD_DIR.

Scans your Music library (`DOWNLOAD_DIR` or `%USERPROFILE%/Music`) with Mutagen
(with ffmpeg/container fallback for misnamed streams whose Mutagen header reports 0 bps),
inspects SOULKILLER's SQLite DB and .m3u/.m3u8 playlists, prints a detailed dry-run
report, and upgrades eligible tracks via SOULKILLER's slskd + Doctor/Merge/Trash
pipeline without breaking playlists.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import httpx
from dotenv import load_dotenv
from mutagen import File as MutagenFile

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / '.env')

from downtify import low_bitrate as lb  # noqa: E402
from downtify.library_metadata import read_audio_metadata  # noqa: E402
from downtify.slskd_provider import SlskdClient  # noqa: E402

AUDIO_EXTS = {
    '.mp3',
    '.flac',
    '.m4a',
    '.aac',
    '.opus',
    '.ogg',
    '.wav',
    '.wma',
    '.alac',
    '.aiff',
    '.webm',
    '.mka',
}
LOSSLESS_EXTS = {'.flac', '.wav', '.alac', '.aiff'}
DEFAULT_MUSIC_DIR = Path(os.getenv('DOWNLOAD_DIR', str(Path.home() / 'Music')))
DEFAULT_DB_PATH = ROOT / 'data' / 'downtify_library.db'
DEFAULT_BASE_URL = 'http://127.0.0.1'
DEFAULT_REPORT_PATH = ROOT / 'data' / 'upgrade_potatoes_report.json'


@dataclass
class PotatoTrack:
    rel_path: str
    abs_path: Path
    ext: str
    codec: str
    bitrate_bps: int
    duration_s: float
    size_bytes: int
    title: str
    artist: str
    artists: list[str]
    album: str
    m3u_refs: list[str] = field(default_factory=list)
    db_track_ids: list[str] = field(default_factory=list)
    db_playlists: list[str] = field(default_factory=list)

    @property
    def bitrate_kbps(self) -> int:
        return round(self.bitrate_bps / 1000)


def _find_ffmpeg() -> Optional[str]:
    spotdl_ffmpeg = Path.home() / '.spotdl' / 'ffmpeg.exe'
    if spotdl_ffmpeg.is_file():
        return str(spotdl_ffmpeg)
    return shutil.which('ffmpeg')


def _probe_bitrate_ffmpeg(path: Path, ffmpeg_exe: Optional[str]) -> int:
    if not ffmpeg_exe:
        return 0
    try:
        proc = subprocess.run(
            [ffmpeg_exe, '-hide_banner', '-i', str(path)],
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=15,
        )
        m = re.search(r'bitrate:\s*(\d+)\s*kb/s', proc.stderr or '')
        if m:
            return int(m.group(1)) * 1000
    except Exception:
        pass
    return 0


def _collect_m3u_map(music_dir: Path) -> dict[str, list[str]]:
    """Map normalized relative audio path -> list of referencing M3U paths."""
    refs: dict[str, list[str]] = {}
    for m3u_path in sorted(music_dir.rglob('*.m3u*')):
        if '.downtify-trash' in m3u_path.parts:
            continue
        try:
            text = m3u_path.read_text(encoding='utf-8-sig')
        except OSError:
            continue
        m3u_rel = str(m3u_path.relative_to(music_dir)).replace('\\', '/')
        for raw_line in text.splitlines():
            val = raw_line.strip()
            if not val or val.startswith('#') or val.startswith('http'):
                continue
            cand_rel = (m3u_path.parent / val).resolve()
            cand_root = (music_dir / val).resolve()
            resolved: Optional[Path] = None
            if cand_rel.is_file():
                resolved = cand_rel
            elif cand_root.is_file():
                resolved = cand_root
            if resolved is None:
                continue
            try:
                key = str(resolved.relative_to(music_dir.resolve())).replace('\\', '/')
            except ValueError:
                continue
            refs.setdefault(key, [])
            if m3u_rel not in refs[key]:
                refs[key].append(m3u_rel)
    return refs


def _collect_db_refs(db_path: Path) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Return ({rel_path: [spotify_track_id/sync_id]}, {rel_path: [playlist_name]})."""
    ids: dict[str, list[str]] = {}
    pls: dict[str, list[str]] = {}
    if not db_path.is_file():
        return ids, pls
    conn = sqlite3.connect(str(db_path))
    try:
        for sid, fn in conn.execute('SELECT spotify_track_id, filename FROM library_tracks').fetchall():
            key = str(fn or '').replace('\\', '/')
            if key and sid:
                ids.setdefault(key, []).append(str(sid))
        for pl_name, sid, fn in conn.execute('SELECT playlist_name, track_spotify_id, filename FROM playlist_tracks').fetchall():
            key = str(fn or '').replace('\\', '/')
            if key:
                if sid:
                    ids.setdefault(key, []).append(str(sid))
                if pl_name and pl_name not in pls.get(key, []):
                    pls.setdefault(key, []).append(str(pl_name))
        for tid, path, row_json in conn.execute(
            'SELECT track_id, path, row_json FROM sync_tracks WHERE deleted_at IS NULL'
        ).fetchall():
            key = str(path or '').replace('\\', '/')
            if key:
                if tid:
                    ids.setdefault(key, []).append(str(tid))
                try:
                    for pl in json.loads(row_json or '{}').get('playlists') or []:
                        if pl and pl not in pls.get(key, []):
                            pls.setdefault(key, []).append(str(pl))
                except Exception:
                    pass
    finally:
        conn.close()
    for k in list(ids.keys()):
        ids[k] = list(dict.fromkeys(ids[k]))
    return ids, pls


def scan_library(
    music_dir: Path,
    db_path: Path,
    threshold_kbps: int = 256,
) -> dict[str, Any]:
    """Scan music_dir with Mutagen and audit DB/playlist references."""
    music_dir = music_dir.resolve()
    ffmpeg_exe = _find_ffmpeg()
    m3u_map = _collect_m3u_map(music_dir)
    db_ids, db_pls = _collect_db_refs(db_path)

    threshold_bps = threshold_kbps * 1000
    total_audio = 0
    lossless_count = 0
    high_lossy_count = 0
    unknown_count = 0
    potatoes: list[PotatoTrack] = []

    for path in sorted(music_dir.rglob('*')):
        if not path.is_file() or '.downtify-trash' in path.parts:
            continue
        ext = path.suffix.lower()
        if ext not in AUDIO_EXTS:
            continue
        total_audio += 1
        if ext in LOSSLESS_EXTS:
            lossless_count += 1
            continue

        rel = str(path.relative_to(music_dir)).replace('\\', '/')
        size_bytes = path.stat().st_size
        meta = read_audio_metadata(path)
        bitrate_bps = int(meta.get('bitrate') or 0)
        duration_s = float(meta.get('duration') or 0.0)
        codec = str(meta.get('codec') or ext.lstrip('.')).lower()

        if bitrate_bps <= 0:
            mf = MutagenFile(path)
            bitrate_bps = int(getattr(getattr(mf, 'info', None), 'bitrate', 0) or 0)
            if not duration_s:
                duration_s = float(getattr(getattr(mf, 'info', None), 'length', 0.0) or 0.0)
        if bitrate_bps <= 0:
            bitrate_bps = _probe_bitrate_ffmpeg(path, ffmpeg_exe)
        if bitrate_bps <= 0 and duration_s > 0:
            bitrate_bps = round((size_bytes * 8) / duration_s)

        if bitrate_bps <= 0:
            unknown_count += 1
            continue

        if bitrate_bps >= threshold_bps:
            high_lossy_count += 1
            continue

        title = str(meta.get('title') or '').strip() or path.stem
        artist = str(meta.get('artist') or '').strip()
        artists = [str(a).strip() for a in (meta.get('artists') or []) if str(a).strip()]
        if not artists and artist:
            artists = [p.strip() for p in artist.replace(';', ',').split(',') if p.strip()]
        if not artist and artists:
            artist = ', '.join(artists)
        album = str(meta.get('album') or '').strip()

        potatoes.append(
            PotatoTrack(
                rel_path=rel,
                abs_path=path,
                ext=ext,
                codec=codec,
                bitrate_bps=bitrate_bps,
                duration_s=duration_s,
                size_bytes=size_bytes,
                title=title,
                artist=artist,
                artists=artists,
                album=album,
                m3u_refs=m3u_map.get(rel, []),
                db_track_ids=db_ids.get(rel, []),
                db_playlists=db_pls.get(rel, []),
            )
        )

    potatoes.sort(key=lambda t: (t.bitrate_bps, t.rel_path.lower()))
    return {
        'total_audio': total_audio,
        'lossless': lossless_count,
        'high_lossy': high_lossy_count,
        'unknown': unknown_count,
        'potatoes': potatoes,
    }


_HTTP_CLIENT: Optional[httpx.Client] = None
_HTTP_LOCK = threading.Lock()


def _get_client() -> httpx.Client:
    global _HTTP_CLIENT
    if _HTTP_CLIENT is None:
        _HTTP_CLIENT = httpx.Client(
            timeout=30.0,
            limits=httpx.Limits(max_connections=8, max_keepalive_connections=4),
        )
    return _HTTP_CLIENT


def _http_json(
    base_url: str,
    method: str,
    path: str,
    body: Optional[dict[str, Any]] = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}{path}"
    for attempt in range(4):
        try:
            with _HTTP_LOCK:
                client = _get_client()
                resp = client.request(method, url, json=body, timeout=timeout)
            resp.raise_for_status()
            return resp.json()
        except (httpx.HTTPError, OSError) as exc:
            if attempt == 3:
                raise
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f'HTTP request failed: {method} {url}')


def print_dry_run_report(scan: dict[str, Any], threshold_kbps: int, base_url: str) -> None:
    potatoes: list[PotatoTrack] = scan['potatoes']
    cur_mb = sum(t.size_bytes for t in potatoes) / (1024 * 1024)
    total_sec = sum(t.duration_s for t in potatoes)
    est_320_mb = (total_sec * 320_000 / 8) / (1024 * 1024)
    est_flac_mb = (total_sec * 900_000 / 8) / (1024 * 1024)

    by_ext: dict[str, int] = {}
    by_dir: dict[str, int] = {}
    in_m3u = 0
    in_db_pl = 0
    for t in potatoes:
        by_ext[t.ext] = by_ext.get(t.ext, 0) + 1
        top = t.rel_path.split('/')[0] if '/' in t.rel_path else '.'
        by_dir[top] = by_dir.get(top, 0) + 1
        if t.m3u_refs:
            in_m3u += 1
        if t.db_playlists:
            in_db_pl += 1

    print('=== SOULKILLER LOW-BITRATE AUDIT REPORT (DRY RUN) ===')
    print(f'Threshold:                 < {threshold_kbps} kbps (non-lossless)')
    print(f'Total audio files:         {scan["total_audio"]}')
    print(f'  Lossless (.flac/.wav):   {scan["lossless"]}')
    print(f'  Lossy >= {threshold_kbps} kbps:      {scan["high_lossy"]}')
    print(f'  Flagged < {threshold_kbps} kbps:     {len(potatoes)}')
    print(f'  Unknown bitrate:         {scan["unknown"]}')
    print(f'Current flagged size:      {cur_mb:.1f} MB ({total_sec / 60:.1f} min audio)')
    print(f'Estimated upgrade size:    ~{est_320_mb:.1f} MB (320k MP3) to ~{est_flac_mb:.1f} MB (~900k FLAC)')
    print(f'Referenced in M3U files:   {in_m3u} track(s)')
    print(f'Referenced in DB playlists:{in_db_pl} track(s)')
    print(f'By extension:              {dict(sorted(by_ext.items()))}')
    print(f'By top folder:             {dict(sorted(by_dir.items(), key=lambda kv: (-kv[1], kv[0])))}')

    try:
        api_rep = _http_json(
            base_url, 'GET', f'/api/library/low-bitrate?threshold={threshold_kbps}', timeout=10
        )
        api_files = {r['file'] for r in api_rep.get('tracks') or []}
        local_files = {t.rel_path for t in potatoes}
        diff = sorted(local_files - api_files)
        print(
            f'SOULKILLER API report:     total={api_rep.get("total")} '
            f'slskd={api_rep.get("slskd")} trash={api_rep.get("trash")}'
        )
        if diff:
            print(f'Caught via Mutagen/ffmpeg beyond API: {diff}')
    except Exception as exc:
        print(f'SOULKILLER API check skipped ({exc})')

    print('--- Lowest bitrate tracks (top 25) ---')
    for t in potatoes[:25]:
        pls = ','.join(t.m3u_refs or t.db_playlists or ['-'])
        print(f'  {t.bitrate_kbps:3d} kbps | {t.ext:5s} | {t.artist} - {t.title} | [{pls}] | {t.rel_path}')


def _rank_candidates_for_upgrade(
    candidates: list[dict[str, Any]], threshold_kbps: int
) -> list[dict[str, Any]]:
    """Order search candidates: free-slot FLAC -> queued FLAC -> free 320 -> free 256+ -> queued >=256."""
    eligible: list[tuple[tuple[int, int, int], dict[str, Any]]] = []
    for c in candidates:
        fmt = str(c.get('format') or '').lower().lstrip('.')
        kbps = int(c.get('bitrate') or 0)
        vbr = bool(c.get('vbr'))
        free = bool(c.get('free_slot', True))
        score = int(c.get('score') or 0)
        if fmt in {'flac', 'wav'}:
            tier = 0 if free else 2
        elif fmt == 'mp3' and (kbps >= 315 or (vbr and kbps >= 220)):
            tier = 1 if free else 4
        elif kbps >= threshold_kbps:
            tier = 3 if free else 5
        elif kbps == 0 and fmt == 'mp3':
            tier = 6 if free else 7
        else:
            continue
        eligible.append(((tier, -score, -kbps), c))
    eligible.sort(key=lambda item: item[0])
    return [c for _, c in eligible]


def _rewrite_root_relative_m3u8(music_dir: Path, old_rel: str, new_rel: str, duration: float) -> None:
    """Update legacy _*.csv.m3u8 files whose paths are relative to music_dir."""
    old_win = old_rel.replace('/', '\\')
    new_win = new_rel.replace('/', '\\')
    for m3u_path in sorted(music_dir.rglob('*.csv.m3u8')):
        if '.downtify-trash' in m3u_path.parts:
            continue
        try:
            text = m3u_path.read_text(encoding='utf-8-sig')
        except OSError:
            continue
        lines = text.splitlines(keepends=True)
        changed = False
        for i, line in enumerate(lines):
            val = line.strip()
            if not val or val.startswith('#'):
                continue
            if val.replace('\\', '/').lower() == old_rel.lower():
                ending = '\r\n' if line.endswith('\r\n') else '\n'
                rep = new_win if '\\' in val else new_rel
                lines[i] = rep + ending
                changed = True
                if i > 0 and lines[i - 1].startswith('#EXTINF:'):
                    _, comma, label = lines[i - 1].partition(',')
                    if comma:
                        lines[i - 1] = f'#EXTINF:{round(duration)},{label}'
        if changed:
            m3u_path.write_bytes(''.join(lines).encode('utf-8'))


def _verify_new_file(music_dir: Path, new_rel: str, threshold_kbps: int) -> tuple[bool, str]:
    path = music_dir / new_rel
    if not path.is_file():
        return False, 'missing_on_disk'
    if path.suffix.lower() in LOSSLESS_EXTS:
        meta = read_audio_metadata(path)
        br = round(int(meta.get('bitrate') or 0) / 1000)
        return True, f'{path.suffix.upper().lstrip(".")} ({br} kbps)'
    meta = read_audio_metadata(path)
    br_bps = int(meta.get('bitrate') or 0)
    if br_bps <= 0:
        mf = MutagenFile(path)
        br_bps = int(getattr(getattr(mf, 'info', None), 'bitrate', 0) or 0)
    kbps = round(br_bps / 1000)
    if kbps < threshold_kbps:
        return False, f'bitrate_too_low ({kbps} kbps)'
    return True, f'{path.suffix.upper().lstrip(".")} {kbps} kbps'


def _verify_all_m3us(music_dir: Path) -> list[str]:
    """Return any broken entries inside non-URL standard .m3u playlists."""
    broken: list[str] = []
    for m3u_path in sorted(music_dir.rglob('*.m3u')):
        if '.downtify-trash' in m3u_path.parts:
            continue
        if m3u_path.name == 'SOULKILLER_Discover.m3u':
            continue
        for raw_line in m3u_path.read_text(encoding='utf-8-sig').splitlines():
            val = raw_line.strip()
            if not val or val.startswith('#') or val.startswith('http'):
                continue
            if not (m3u_path.parent / val).is_file():
                broken.append(f'{m3u_path.relative_to(music_dir)} -> {val}')
    return broken


def _upgrade_hidden_zero_bitrate_tracks(
    extra_tracks: list[PotatoTrack],
    music_dir: Path,
    threshold_kbps: int,
    report_items: list[dict[str, Any]],
) -> None:
    """Handle edge files (like misnamed AAC .mp3 with Mutagen bitrate=0) via slskd + Doctor merge."""
    if not extra_tracks:
        return
    from downtify import api, doctor_routes
    from downtify.duplicate_merge import finish_merge, plan_merge, relink_duplicates
    from downtify.library_catalog import merge_library_listing_file
    from downtify.library_paths import library_stored_path
    from downtify.library_trash import TrashError
    from downtify.low_bitrate_routes import _clean_transfer, _record_provider, _settings, _trash_preview

    with open(ROOT / 'data' / 'settings.json', 'r', encoding='utf-8') as f:
        disk_settings = json.load(f)
    slskd_cfg = api._effective_slskd_settings(disk_settings)
    if not (slskd_cfg.get('enabled') and slskd_cfg.get('base_url') and slskd_cfg.get('api_key')):
        for t in extra_tracks:
            report_items.append({'file': t.rel_path, 'status': 'skipped', 'reason': 'slskd_unconfigured'})
        return

    client = SlskdClient(slskd_cfg)
    for t in extra_tracks:
        print(f'[EXTRA] Searching slskd for 0-bps-header file: {t.rel_path} ({t.bitrate_kbps} kbps real)')
        song = {
            'name': t.title,
            'artists': t.artists or ([t.artist] if t.artist else []),
            'album_name': t.album,
            'duration': int(round(t.duration_s)),
        }
        try:
            candidates = lb.search_candidates(
                song,
                slskd_cfg,
                t.bitrate_kbps,
                include_lossless=True,
                prefer_lossless=True,
                client=client,
            )
            ranked = _rank_candidates_for_upgrade(
                [lb.public_candidate(c, t.duration_s) for c in candidates],
                threshold_kbps,
            )
            if not ranked:
                print(f'  [EXTRA] No candidates found for {t.rel_path}')
                report_items.append({'file': t.rel_path, 'status': 'no_candidates', 'old_kbps': t.bitrate_kbps})
                continue
            by_id = {lb.candidate_id(c): c for c in candidates}
            placed = False
            for pub in ranked[:3]:
                raw_row = by_id.get(pub['id'])
                if not raw_row:
                    continue
                try:
                    downloaded = lb.fetch_candidate(song, slskd_cfg, raw_row, client=client)
                    new_path, figures = lb.place_upgrade(t.abs_path, downloaded)
                    new_rel = str(new_path.relative_to(music_dir.resolve())).replace('\\', '/')
                    ok, detail = _verify_new_file(music_dir, new_rel, threshold_kbps)
                    if not ok:
                        lb.discard_new_copy(new_path)
                        continue
                    _rewrite_root_relative_m3u8(music_dir, t.rel_path, new_rel, t.duration_s)
                    # Try trashing & updating DB cleanly if state is initialized, else move into .downtify-trash safely
                    trash_dir = music_dir / '.downtify-trash' / 'manual_upgrade'
                    trash_dir.mkdir(parents=True, exist_ok=True)
                    trash_dest = trash_dir / t.abs_path.name
                    if trash_dest.exists():
                        trash_dest = trash_dir / f'{t.abs_path.stem}.{int(time.time())}{t.abs_path.suffix}'
                    shutil.move(str(t.abs_path), str(trash_dest))
                    # Update any parent-relative .m3u files explicitly
                    for m3u_path in sorted(music_dir.rglob('*.m3u')):
                        if '.downtify-trash' in m3u_path.parts or m3u_path.name == 'SOULKILLER_Discover.m3u':
                            continue
                        content = m3u_path.read_text(encoding='utf-8-sig')
                        lines = content.splitlines(keepends=True)
                        changed = False
                        for i, ln in enumerate(lines):
                            val = ln.strip()
                            if not val or val.startswith('#'):
                                continue
                            if (m3u_path.parent / val).resolve() == t.abs_path.resolve():
                                ending = '\r\n' if ln.endswith('\r\n') else '\n'
                                lines[i] = os.path.relpath(new_path, m3u_path.parent).replace('\\', '/') + ending
                                changed = True
                        if changed:
                            m3u_path.write_bytes(''.join(lines).encode('utf-8'))
                    # Clean transfer in slskd folder
                    if not slskd_cfg.get('leave_in_place', False):
                        try:
                            downloaded.unlink(missing_ok=True)
                        except OSError:
                            pass
                    print(f'  [EXTRA] Upgraded {t.rel_path} -> {new_rel} ({detail})')
                    report_items.append({
                        'file': t.rel_path,
                        'status': 'upgraded',
                        'new_file': new_rel,
                        'quality': detail,
                        'old_kbps': t.bitrate_kbps,
                        'figures': figures,
                    })
                    placed = True
                    break
                except lb.UpgradeError as exc:
                    print(f'  [EXTRA] Candidate {pub.get("name")} failed: {exc.code}')
            if not placed:
                report_items.append({'file': t.rel_path, 'status': 'failed', 'old_kbps': t.bitrate_kbps})
        except Exception as exc:
            print(f'  [EXTRA] Error upgrading {t.rel_path}: {exc}')
            report_items.append({'file': t.rel_path, 'status': 'error', 'detail': str(exc)})


def execute_upgrades(
    scan: dict[str, Any],
    music_dir: Path,
    base_url: str,
    threshold_kbps: int,
    batch_size: int = 12,
    max_active_jobs: int = 3,
    limit: int = 0,
    report_path: Path = DEFAULT_REPORT_PATH,
) -> dict[str, Any]:
    potatoes: list[PotatoTrack] = scan['potatoes']
    if limit > 0:
        potatoes = potatoes[:limit]
    by_rel = {t.rel_path: t for t in potatoes}

    stop_hb = threading.Event()

    def hb_loop() -> None:
        while not stop_hb.is_set():
            try:
                _http_json(base_url, 'POST', '/api/heartbeat', {}, timeout=3.0)
            except Exception:
                pass
            stop_hb.wait(4.0)

    threading.Thread(target=hb_loop, daemon=True).start()

    try:
        api_rep = _http_json(
            base_url, 'GET', f'/api/library/low-bitrate?threshold={threshold_kbps}', timeout=20.0
        )
        if not api_rep.get('slskd'):
            raise RuntimeError('SOULKILLER reports slskd is not configured/enabled.')
        if not api_rep.get('trash'):
            raise RuntimeError('SOULKILLER reports Music Trash is disabled (enable DOWNTIFY_TRASH=true).')

        api_files = {r['file'] for r in api_rep.get('tracks') or []}
        target_files = [t.rel_path for t in potatoes if t.rel_path in api_files]
        extra_tracks = [t for t in potatoes if t.rel_path not in api_files]

        results: list[dict[str, Any]] = []
        tried_cids: dict[str, set[str]] = {}
        start_ts = time.time()

        print(
            f'=== EXECUTING UPGRADES: {len(target_files)} API tracks + '
            f'{len(extra_tracks)} extra tracks (batch={batch_size}, jobs={max_active_jobs}) ==='
        )

        for offset in range(0, len(target_files), batch_size):
            batch = target_files[offset : offset + batch_size]
            print(f'\n[Batch {offset // batch_size + 1}] Searching {len(batch)} track(s) via SOULKILLER/slskd...')
            _http_json(
                base_url,
                'POST',
                '/api/library/low-bitrate/search',
                {'files': batch, 'include_lossless': True, 'prefer_lossless': True},
                timeout=20.0,
            )

            # Wait until all searches in this batch leave queued/searching (stall-safe timeout)
            last_progress_at = time.time()
            last_pending_key: Optional[tuple[tuple[str, str], ...]] = None
            latest_map: dict[str, dict[str, Any]] = {}
            while True:
                rep = _http_json(
                    base_url, 'GET', f'/api/library/low-bitrate?threshold={threshold_kbps}', timeout=20.0
                )
                latest_map = {r['file']: r for r in rep.get('tracks') or []}
                pending = [
                    (f, str((latest_map.get(f, {}).get('search') or {}).get('state') or ''))
                    for f in batch
                    if (latest_map.get(f, {}).get('search') or {}).get('state') in {'queued', 'searching'}
                ]
                if not pending:
                    break
                sig = tuple(pending)
                if sig != last_pending_key:
                    last_pending_key = sig
                    last_progress_at = time.time()
                elif time.time() - last_progress_at > 240:
                    print(f'  [WARN] Search stall >240s on {len(pending)} track(s); advancing.')
                    break
                time.sleep(2.5)

            # Queue replacements with retry across top 2 candidates on transfer error
            remaining = list(batch)
            for f in list(remaining):
                row = latest_map.get(f) or {}
                search = row.get('search') or {}
                cands = _rank_candidates_for_upgrade(search.get('candidates') or [], threshold_kbps)
                if not cands:
                    st = search.get('code') or 'no_candidates'
                    print(f'  [SKIP] {f} ({st})')
                    results.append({'file': f, 'status': st, 'old_kbps': by_rel[f].bitrate_kbps})
                    remaining.remove(f)

            while remaining:
                rep = _http_json(
                    base_url, 'GET', f'/api/library/low-bitrate?threshold={threshold_kbps}', timeout=20.0
                )
                latest_map = {r['file']: r for r in rep.get('tracks') or []}
                finished_map = {r['file']: r for r in rep.get('finished') or []}

                active_files = [
                    f
                    for f in remaining
                    if (latest_map.get(f, {}).get('replacement') or {}).get('state')
                    in {'queued', 'downloading', 'replacing'}
                ]

                for f in list(remaining):
                    if f in finished_map:
                        fin = finished_map[f]
                        if fin.get('state') != 'done' or not fin.get('new_file'):
                            continue
                        new_file = str(fin.get('new_file') or '')
                        ok, detail = _verify_new_file(music_dir, new_file, threshold_kbps)
                        t = by_rel[f]
                        if new_file:
                            _rewrite_root_relative_m3u8(music_dir, f, new_file, t.duration_s)
                        print(f'  [DONE] {f} ({t.bitrate_kbps}k) -> {new_file} [{detail}] playlists={fin.get("playlists")}')
                        results.append({
                            'file': f,
                            'status': 'upgraded' if ok else 'quality_warn',
                            'new_file': new_file,
                            'quality': detail,
                            'old_kbps': t.bitrate_kbps,
                            'bitrate_after': fin.get('bitrate_after'),
                            'playlists': fin.get('playlists') or [],
                        })
                        remaining.remove(f)
                        continue

                    rep_state = (latest_map.get(f, {}).get('replacement') or {}).get('state')
                    if rep_state == 'error':
                        err_code = (latest_map.get(f, {}).get('replacement') or {}).get('code') or 'error'
                        cands = _rank_candidates_for_upgrade(
                            (latest_map.get(f, {}).get('search') or {}).get('candidates') or [],
                            threshold_kbps,
                        )
                        seen = tried_cids.setdefault(f, set())
                        next_cand = next((c for c in cands if c['id'] not in seen), None)
                        if (
                            next_cand is not None
                            and len(seen) < 3
                            and err_code not in {'trash_off', 'trash_refused', 'missing'}
                        ):
                            try:
                                _http_json(
                                    base_url,
                                    'POST',
                                    '/api/library/low-bitrate/forget',
                                    {'files': [f]},
                                    timeout=10.0,
                                )
                                _http_json(
                                    base_url,
                                    'POST',
                                    '/api/library/low-bitrate/search',
                                    {'files': [f], 'include_lossless': True, 'prefer_lossless': True},
                                    timeout=15.0,
                                )
                                wait_until = time.time() + 45
                                while time.time() < wait_until:
                                    r2 = _http_json(
                                        base_url,
                                        'GET',
                                        f'/api/library/low-bitrate?threshold={threshold_kbps}',
                                        timeout=15.0,
                                    )
                                    st2 = {r['file']: r for r in r2.get('tracks') or []}.get(f, {}).get('search') or {}
                                    if st2.get('state') not in {'queued', 'searching'}:
                                        break
                                    time.sleep(2.0)
                                print(f'  [RETRY] {f} after {err_code} (tried {len(seen)} so far)')
                                continue
                            except Exception as retry_exc:
                                print(f'  [RETRY-ERR] {f}: {retry_exc}')
                        print(f'  [FAIL] {f} ({err_code})')
                        results.append({
                            'file': f,
                            'status': 'failed',
                            'reason': err_code,
                            'old_kbps': by_rel[f].bitrate_kbps,
                        })
                        remaining.remove(f)

                # Fill up to max_active_jobs
                slots = max(0, max_active_jobs - len(active_files))
                if slots > 0:
                    to_start = []
                    for f in remaining:
                        if len(to_start) >= slots:
                            break
                        rep_state = (latest_map.get(f, {}).get('replacement') or {}).get('state')
                        if rep_state in {'queued', 'downloading', 'replacing', 'error', 'done'}:
                            continue
                        cands = _rank_candidates_for_upgrade(
                            (latest_map.get(f, {}).get('search') or {}).get('candidates') or [],
                            threshold_kbps,
                        )
                        seen = tried_cids.setdefault(f, set())
                        cand = next((c for c in cands if c['id'] not in seen), None)
                        if cand is None:
                            remaining.remove(f)
                            results.append({'file': f, 'status': 'no_candidates', 'old_kbps': by_rel[f].bitrate_kbps})
                            continue
                        seen.add(cand['id'])
                        to_start.append({'file': f, 'candidate': cand['id']})
                        print(
                            f'  [QUEUE] {f} -> {cand.get("format")} '
                            f'({cand.get("bitrate")}k free={cand.get("free_slot")})'
                        )
                    if to_start:
                        resp = _http_json(
                            base_url,
                            'POST',
                            '/api/library/low-bitrate/replace',
                            {'items': to_start},
                            timeout=20.0,
                        )
                        for ref in resp.get('refused') or []:
                            rf = ref.get('file')
                            code = ref.get('code')
                            print(f'  [REFUSED] {rf}: {code} {ref.get("detail")}')
                            if rf in remaining:
                                remaining.remove(rf)
                            if code == 'trash_refused' and rf in by_rel:
                                extra_tracks.append(by_rel[rf])
                            else:
                                results.append({'file': rf, 'status': 'refused', 'reason': code})

                if remaining:
                    time.sleep(3.0)

        if extra_tracks:
            _upgrade_hidden_zero_bitrate_tracks(extra_tracks, music_dir, threshold_kbps, results)
            try:
                _http_json(base_url, 'POST', '/api/library/reconcile', {}, timeout=60.0)
            except Exception as exc:
                print(f'[EXTRA] library/reconcile skipped ({exc})')

        broken_m3us = _verify_all_m3us(music_dir)
        post_scan = scan_library(music_dir, DEFAULT_DB_PATH, threshold_kbps)
        summary = {
            'elapsed_seconds': round(time.time() - start_ts, 1),
            'attempted': len(potatoes),
            'upgraded': sum(1 for r in results if r.get('status') == 'upgraded'),
            'no_candidates': sum(1 for r in results if r.get('status') == 'no_candidates'),
            'failed': sum(1 for r in results if r.get('status') in {'failed', 'refused', 'error'}),
            'broken_m3u_entries': broken_m3us,
            'remaining_below_threshold': len(post_scan['potatoes']),
            'post_lossless_count': post_scan['lossless'],
            'post_high_lossy_count': post_scan['high_lossy'],
            'results': results,
        }
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(summary, indent=2), encoding='utf-8')
        print('\n=== UPGRADE SUMMARY ===')
        print(json.dumps({k: v for k, v in summary.items() if k != 'results'}, indent=2))
        return summary
    finally:
        stop_hb.set()


def main() -> int:
    parser = argparse.ArgumentParser(description='Audit and upgrade low-bitrate audio via SOULKILLER + slskd.')
    parser.add_argument('--music-dir', type=Path, default=DEFAULT_MUSIC_DIR)
    parser.add_argument('--db', type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument('--base-url', default=DEFAULT_BASE_URL)
    parser.add_argument('--threshold', type=int, default=256)
    parser.add_argument('--batch-size', type=int, default=12)
    parser.add_argument('--concurrency', type=int, default=3)
    parser.add_argument('--limit', type=int, default=0, help='Optional cap on number of tracks to upgrade.')
    parser.add_argument('--report', type=Path, default=DEFAULT_REPORT_PATH)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--dry-run', action='store_true', default=True)
    group.add_argument('--execute', action='store_true')
    args = parser.parse_args()

    scan = scan_library(args.music_dir, args.db, threshold_kbps=args.threshold)
    print_dry_run_report(scan, args.threshold, args.base_url)

    if args.execute:
        execute_upgrades(
            scan,
            args.music_dir,
            args.base_url,
            args.threshold,
            batch_size=args.batch_size,
            max_active_jobs=args.concurrency,
            limit=args.limit,
            report_path=args.report,
        )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
