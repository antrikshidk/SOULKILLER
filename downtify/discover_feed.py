"""SOULKILLER Discover & Auto-Recommend Feed engine with strict cookie isolation."""

from __future__ import annotations

import asyncio
import difflib
import hashlib
import http.cookiejar
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Optional

import httpx
from fastapi import APIRouter, HTTPException
from loguru import logger
from pydantic import BaseModel
from ytmusicapi import YTMusic

from . import api, deezer
from .library_catalog import list_library_entries
from .library_paths import library_stored_path

router = APIRouter()

FEED_LIMIT = 30
AUTO_DOWNLOAD_CAP = 5
AUTO_DOWNLOAD_SLEEP_SECONDS = 3.0
HTTP_TIMEOUT = 8.0

_SAME_TAG_RE = re.compile(
    r'[([](?:(?:feat|ft|with|prod)\b|[^)\]]*(?:remaster|live|edit|version|slowed|reverb|mix))[^)\]]*[)\]]',
    re.IGNORECASE,
)
_NON_ALNUM_RE = re.compile(r'[^\w\s]+', re.UNICODE)


class DismissTrackRequest(BaseModel):
    artist: str = ''
    title: str = ''
    url: str = ''
    song_id: str = ''


def _data_dir() -> Path:
    if api.state.settings_path is not None:
        return api.state.settings_path.parent
    default_data = Path(__file__).resolve().parent.parent / 'data'
    return Path(os.getenv('DATABASE_DIR', str(default_data)))


def _download_dir() -> Path:
    if api.state.downloader is not None:
        return Path(api.state.downloader.download_dir)
    default_music = Path.home() / 'Music'
    return Path(os.getenv('DOWNLOAD_DIR', str(default_music)))


def _feed_cache_path() -> Path:
    return _data_dir() / 'discover_feed.json'


def _dismissed_path() -> Path:
    return _data_dir() / 'dismissed_tracks.json'


def _m3u_output_path() -> Path:
    return _download_dir() / 'SOULKILLER_Discover.m3u'


def _setting_str(key: str, env_key: str) -> str:
    val = str(api.state.settings.get(key) or '').strip()
    if val:
        return val
    return os.getenv(env_key, '').strip()


def _auto_download_enabled() -> bool:
    if 'auto_download_discover' in api.state.settings:
        return bool(api.state.settings.get('auto_download_discover'))
    raw = os.getenv('AUTO_DOWNLOAD_DISCOVER', '').strip().lower()
    return raw in {'1', 'true', 'yes', 'on'}


def _norm_text(text: str) -> str:
    cleaned = _SAME_TAG_RE.sub(' ', str(text or '').casefold())
    cleaned = _NON_ALNUM_RE.sub(' ', cleaned)
    return ' '.join(cleaned.split())


def _song_key(artist: str, title: str) -> str:
    first_artist = re.split(r',|;| & | feat\.? | ft\.? ', str(artist or ''), flags=re.I)[0]
    return f'{_norm_text(first_artist)}|{_norm_text(title)}'


def _load_dismissed() -> dict[str, Any]:
    path = _dismissed_path()
    if not path.is_file():
        return {'keys': [], 'urls': []}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return {
            'keys': list(dict.fromkeys(data.get('keys') or [])),
            'urls': list(dict.fromkeys(data.get('urls') or [])),
        }
    except Exception:
        return {'keys': [], 'urls': []}


def _save_dismissed(data: dict[str, Any]) -> None:
    path = _dismissed_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding='utf-8')


def _load_feed_cache() -> dict[str, Any]:
    path = _feed_cache_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_feed_cache(payload: dict[str, Any]) -> None:
    path = _feed_cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding='utf-8')


def _is_already_in_library(
    artist: str,
    title: str,
    lib_keys: set[str],
    lib_titles_by_artist: dict[str, list[str]],
) -> bool:
    key = _song_key(artist, title)
    if key in lib_keys:
        return True
    a_norm, _, t_norm = key.partition('|')
    if not t_norm:
        return False
    for existing_t in lib_titles_by_artist.get(a_norm, ()):
        if existing_t == t_norm:
            return True
        if difflib.SequenceMatcher(None, existing_t, t_norm).ratio() >= 0.90:
            return True
    return False


def _run_ytdlp_flat_with_cookies(
    url: str, cookies_path: Path, max_items: int = 25
) -> tuple[list[dict[str, Any]], str]:
    """Run yt-dlp --flat-playlist --dump-single-json using feed-only cookies."""
    ytdlp_exe = Path(sys.executable).parent / 'yt-dlp.exe'
    exe = str(ytdlp_exe) if ytdlp_exe.is_file() else 'yt-dlp'
    cmd = [
        exe,
        '--flat-playlist',
        '--dump-single-json',
        '--no-warnings',
        '--playlist-end',
        str(max_items),
        '--cookies',
        str(cookies_path),
        url,
    ]
    creationflags = (
        getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)
        if sys.platform == 'win32'
        else 0
    )
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=35,
            creationflags=creationflags,
        )
    except Exception as exc:
        logger.warning('discover_feed: yt-dlp failed for {}: {}', url, exc)
        return [], f'error:{type(exc).__name__}'

    if res.returncode != 0 or not res.stdout.strip():
        err = (res.stderr or '').strip()
        if any(tok in err.lower() for tok in ('sign in', 'login', 'cookie', '401', '403')):
            return [], 'expired'
        return [], 'error'

    try:
        data = json.loads(res.stdout)
    except Exception:
        return [], 'error'

    entries = data.get('entries') or []
    items: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        title = str(entry.get('title') or '').strip()
        if not title or title in {'[Deleted video]', '[Private video]'}:
            continue
        entry_url = str(
            entry.get('webpage_url') or entry.get('url') or ''
        ).strip()
        vid = str(entry.get('id') or '').strip()
        if not entry_url and vid:
            entry_url = f'https://music.youtube.com/watch?v={vid}'
        uploader = str(
            entry.get('artist')
            or entry.get('uploader')
            or entry.get('channel')
            or ''
        ).strip()
        thumbs = entry.get('thumbnails') or []
        cover = str(entry.get('thumbnail') or '')
        if not cover and isinstance(thumbs, list) and thumbs:
            cover = str(thumbs[-1].get('url') or '')
        items.append({
            'title': title,
            'artist': uploader,
            'artists': [uploader] if uploader else [],
            'album_name': str(entry.get('album') or ''),
            'duration': int(float(entry.get('duration') or 0)),
            'cover_url': cover,
            'url': entry_url,
            'youtube_id': vid if 'youtube' in entry_url or 'youtu.be' in entry_url else '',
        })
    return items, 'ok'


def _ytmusic_headers_from_cookies(cookies_path: Path) -> Optional[dict[str, str]]:
    """Build ytmusicapi browser headers from a Netscape cookies.txt if SAPISID exists."""
    try:
        jar = http.cookiejar.MozillaCookieJar(str(cookies_path))
        jar.load(ignore_discard=True, ignore_expires=True)
    except Exception:
        return None
    pairs: list[str] = []
    sapisid = ''
    for c in jar:
        if 'youtube.com' in (c.domain or '') or 'google.com' in (c.domain or ''):
            pairs.append(f'{c.name}={c.value}')
            if c.name in {'SAPISID', '__Secure-3PAPISID'}:
                sapisid = c.value
    if not pairs or not sapisid:
        return None
    ts = str(int(time.time()))
    origin = 'https://music.youtube.com'
    digest = hashlib.sha1(f'{ts} {sapisid} {origin}'.encode('utf-8')).hexdigest()
    return {
        'User-Agent': (
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
            '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
        ),
        'Cookie': '; '.join(pairs),
        'Authorization': f'SAPISIDHASH {ts}_{digest}',
        'X-Origin': origin,
        'Origin': origin,
    }


def _ytmusic_item_to_track(raw: dict[str, Any], reason: str) -> Optional[dict[str, Any]]:
    vid = str(raw.get('videoId') or '').strip()
    title = str(raw.get('title') or '').strip()
    if not vid or not title:
        return None
    artists_list = [
        str(a.get('name') or '').strip()
        for a in (raw.get('artists') or [])
        if isinstance(a, dict) and str(a.get('name') or '').strip()
    ]
    artist_str = ', '.join(artists_list) or str(raw.get('author') or '').strip()
    album_obj = raw.get('album')
    album_name = (
        str(album_obj.get('name') or '').strip()
        if isinstance(album_obj, dict)
        else ''
    )
    thumbs = raw.get('thumbnails') or raw.get('thumbnail') or []
    cover = ''
    if isinstance(thumbs, list) and thumbs:
        cover = str(thumbs[-1].get('url') or '')
    dur = raw.get('duration_seconds') or 0
    if not dur and raw.get('length'):
        parts = str(raw['length']).split(':')
        try:
            dur = sum(int(p) * (60**i) for i, p in enumerate(reversed(parts)))
        except ValueError:
            dur = 0
    return {
        'song_id': vid,
        'youtube_id': vid,
        'name': title,
        'title': title,
        'artist': artist_str,
        'artists': artists_list or ([artist_str] if artist_str else []),
        'album_name': album_name,
        'duration': int(dur or 0),
        'cover_url': cover,
        'url': f'https://music.youtube.com/watch?v={vid}',
        'source_feed': 'ytmusic',
        'source_label': 'YT Music Feed',
        'reason': reason,
    }


def _fetch_ytmusic_feed(
    cookies_file: str, seed_artists: list[str]
) -> tuple[list[dict[str, Any]], str]:
    if not cookies_file:
        return [], 'unconfigured'
    path = Path(cookies_file)
    if not path.is_file():
        return [], 'missing'

    results: list[dict[str, Any]] = []
    headers = _ytmusic_headers_from_cookies(path)
    if headers:
        try:
            yt = YTMusic(auth=json.dumps(headers))
            home = yt.get_home(limit=6)
            for shelf in home or []:
                shelf_title = str(shelf.get('title') or 'YT Music Home')
                for item in shelf.get('contents') or []:
                    if item.get('videoId'):
                        tr = _ytmusic_item_to_track(item, shelf_title)
                        if tr:
                            results.append(tr)
                    elif item.get('playlistId'):
                        try:
                            pl = yt.get_playlist(item['playlistId'], limit=10)
                            for pt in (pl.get('tracks') or [])[:12]:
                                tr = _ytmusic_item_to_track(pt, shelf_title)
                                if tr:
                                    results.append(tr)
                        except Exception:
                            pass
                if len(results) >= 60:
                    break
            try:
                liked = yt.get_liked_songs(limit=15)
                for pt in liked.get('tracks') or []:
                    vid = str(pt.get('videoId') or '').strip()
                    if vid:
                        wp = yt.get_watch_playlist(videoId=vid, limit=10)
                        for wt in wp.get('tracks') or []:
                            tr = _ytmusic_item_to_track(wt, 'YT Music Mix')
                            if tr:
                                results.append(tr)
                        break
            except Exception:
                pass
            if results:
                return results, 'ok'
        except Exception as exc:
            logger.debug('discover_feed: ytmusicapi auth feed fallback: {}', exc)

    # Fallback: yt-dlp --flat-playlist --dump-single-json --cookies
    items, status = _run_ytdlp_flat_with_cookies(
        'https://music.youtube.com/playlist?list=LM', path, max_items=20
    )
    yt_anon = YTMusic()
    for raw in items[:5]:
        vid = raw.get('youtube_id')
        if vid:
            try:
                wp = yt_anon.get_watch_playlist(videoId=vid, limit=8)
                for wt in wp.get('tracks') or []:
                    tr = _ytmusic_item_to_track(wt, 'YT Music Radio')
                    if tr:
                        results.append(tr)
            except Exception:
                pass
    if not results and items:
        for raw in items:
            results.append({
                'song_id': raw['youtube_id'] or raw['url'],
                'youtube_id': raw['youtube_id'],
                'name': raw['title'],
                'title': raw['title'],
                'artist': raw['artist'],
                'artists': raw['artists'],
                'album_name': raw['album_name'],
                'duration': raw['duration'],
                'cover_url': raw['cover_url'],
                'url': raw['url'],
                'source_feed': 'ytmusic',
                'source_label': 'YT Music Feed',
                'reason': 'YT Music Liked Radio',
            })
    if not results and seed_artists and status == 'ok':
        return [], 'ok'
    return results, status if not results else 'ok'


def _sc_extract_oauth(path: Path) -> str:
    """Read SoundCloud oauth_token strictly from the feed-only cookie jar."""
    jar = http.cookiejar.MozillaCookieJar(str(path))
    jar.load(ignore_discard=True, ignore_expires=True)
    for cookie in jar:
        if cookie.name == 'oauth_token' and cookie.value:
            return str(cookie.value).strip()
    return ''


def _sc_resolve_client_id(client: httpx.Client) -> str:
    """Discover SoundCloud's public web client_id from page bundles."""
    page = client.get('https://soundcloud.com').text
    scripts = re.findall(r'https://a-v2\.sndcdn\.com/assets/[^"]+\.js', page)
    for script_url in reversed(scripts[-6:]):
        try:
            js = client.get(script_url).text
            match = re.search(
                r'client_id\s*[:=]\s*["\']([A-Za-z0-9]{20,40})["\']', js
            )
            if match:
                return match.group(1)
        except Exception:
            continue
    return ''


def _sc_track_to_item(
    tr: dict[str, Any], reason: str
) -> Optional[dict[str, Any]]:
    """Convert an api-v2.soundcloud.com track object into a Discover item."""
    if not isinstance(tr, dict):
        return None
    title = str(tr.get('title') or '').strip()
    sc_url = str(tr.get('permalink_url') or '').strip()
    if not title or not sc_url:
        return None
    user = tr.get('user') or {}
    artist = str(
        user.get('username') or user.get('permalink') or 'Unknown'
    ).strip()
    art = str(tr.get('artwork_url') or user.get('avatar_url') or '').strip()
    if art:
        art = art.replace('-large.', '-t500x500.')
    duration_sec = int(round((tr.get('duration') or 0) / 1000))
    return {
        'song_id': f"sc:{hashlib.sha1(sc_url.encode()).hexdigest()[:12]}",
        'youtube_id': '',
        'soundcloud_url': sc_url,
        'name': title,
        'title': title,
        'artist': artist,
        'artists': [artist],
        'album_name': '',
        'duration': max(0, duration_sec),
        'cover_url': art,
        'url': sc_url,
        'source_feed': 'soundcloud',
        'source_label': 'SoundCloud Stream',
        'reason': reason,
    }


def _fetch_soundcloud_feed(cookies_file: str) -> tuple[list[dict[str, Any]], str]:
    if not cookies_file:
        return [], 'unconfigured'
    path = Path(cookies_file)
    if not path.is_file():
        return [], 'missing'

    try:
        oauth_token = _sc_extract_oauth(path)
    except Exception as exc:
        logger.debug('discover_feed: soundcloud cookie parse error: {}', exc)
        return [], 'error'
    if not oauth_token:
        return [], 'expired'

    results: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    overall_status = 'error'

    def add_track(tr: dict[str, Any], reason: str) -> None:
        item = _sc_track_to_item(tr, reason)
        if item and item['url'] not in seen_urls:
            seen_urls.add(item['url'])
            results.append(item)

    headers = {
        'Authorization': f'OAuth {oauth_token}',
        'User-Agent': (
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
            'AppleWebKit/537.36 (KHTML, like Gecko) '
            'Chrome/131.0.0.0 Safari/537.36'
        ),
        'Accept': 'application/json',
    }
    try:
        with httpx.Client(
            headers=headers, timeout=HTTP_TIMEOUT, follow_redirects=True
        ) as client:
            client_id = _sc_resolve_client_id(client)
            me_url = 'https://api-v2.soundcloud.com/me'
            if client_id:
                me_url += f'?client_id={client_id}'
            me_resp = client.get(me_url)
            if me_resp.status_code in {401, 403}:
                return [], 'expired'
            if me_resp.status_code >= 400:
                return [], 'error'
            overall_status = 'ok'
            uid = me_resp.json().get('id')

            if client_id:
                qs = f'client_id={client_id}'
                endpoints = [
                    (
                        f'https://api-v2.soundcloud.com/stream?limit=20&{qs}',
                        'SoundCloud Stream',
                    ),
                ]
                if uid:
                    endpoints.append((
                        f'https://api-v2.soundcloud.com/users/{uid}/likes?limit=20&{qs}',
                        'SoundCloud Likes',
                    ))
                for ep_url, reason in endpoints:
                    resp = client.get(ep_url)
                    if resp.status_code != 200:
                        continue
                    for entry in resp.json().get('collection') or []:
                        tr = entry.get('track') if isinstance(entry, dict) else None
                        if tr:
                            add_track(tr, reason)

                # Pull personalized "More of what you like" / "Mixed for you" picks
                mixed = client.get(
                    f'https://api-v2.soundcloud.com/mixed-selections?variant=home&{qs}'
                )
                if mixed.status_code == 200:
                    for sel in (mixed.json().get('collection') or [])[:4]:
                        sel_title = str(sel.get('title') or 'SoundCloud Mix')
                        col = (sel.get('items') or {}).get('collection') or []
                        for pl in col[:2]:
                            for tr in (pl.get('tracks') or [])[:5]:
                                add_track(tr, sel_title)
                                if len(results) >= 35:
                                    break
                            if len(results) >= 35:
                                break
                        if len(results) >= 35:
                            break
    except Exception as exc:
        logger.debug('discover_feed: soundcloud feed fetch error: {}', exc)
        if not results:
            return [], 'error'

    return results, overall_status


def _listenbrainz_similar_artists(artist_name: str) -> list[str]:
    try:
        r_mb = httpx.get(
            'https://musicbrainz.org/ws/2/artist',
            params={'query': f'artist:"{artist_name}"', 'fmt': 'json', 'limit': 1},
            headers={'User-Agent': 'SOULKILLER/3.14 (local)'},
            timeout=HTTP_TIMEOUT,
        )
        artists = r_mb.json().get('artists') or []
        if not artists:
            return []
        mbid = artists[0].get('id')
        if not mbid:
            return []
        r_lb = httpx.post(
            'https://labs.api.listenbrainz.org/similar-artists/json',
            json=[{
                'artist_mbids': [mbid],
                'algorithm': (
                    'session_based_days_7500_session_300_contribution_5_'
                    'threshold_10_limit_100_filter_True_skip_30'
                ),
            }],
            timeout=HTTP_TIMEOUT,
        )
        if r_lb.status_code != 200:
            return []
        rows = r_lb.json()
        return [
            str(row.get('name') or '').strip()
            for row in (rows or [])[:6]
            if str(row.get('name') or '').strip()
        ]
    except Exception:
        return []


def _lastfm_similar_artists(artist_name: str) -> list[str]:
    api_key = os.getenv('LASTFM_API_KEY', '').strip()
    if not api_key:
        return []
    try:
        r = httpx.get(
            'https://ws.audioscrobbler.com/2.0/',
            params={
                'method': 'artist.getSimilar',
                'artist': artist_name,
                'api_key': api_key,
                'format': 'json',
                'limit': 6,
            },
            timeout=HTTP_TIMEOUT,
        )
        rows = (r.json().get('similarartists') or {}).get('artist') or []
        return [str(row.get('name') or '').strip() for row in rows if row.get('name')]
    except Exception:
        return []


def _fetch_library_graph_feed(
    entries: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Cookie-free local library graph: seed weights + ListenBrainz/Deezer/YTMusic."""
    artist_scores: Counter[str] = Counter()
    artist_sample_track: dict[str, str] = {}
    for entry in entries:
        artist = str(entry.get('album_artist') or entry.get('artist') or '').strip()
        if not artist and entry.get('artists'):
            artist = str(entry['artists'][0]).strip()
        if not artist or artist.casefold() in {'various artists', 'unknown'}:
            continue
        artist_scores[artist] += 1
        if artist not in artist_sample_track:
            artist_sample_track[artist] = str(entry.get('title') or '').strip()

    # Boost by local listen counts if available
    if api.state.discover is not None:
        try:
            for row in api.state.discover.listens():
                name = str(row.get('name') or '').strip()
                plays = int(row.get('plays') or 0)
                if name and plays > 0:
                    artist_scores[name] += plays * 3
        except Exception:
            pass

    top_seeds = [name for name, _ in artist_scores.most_common(6)]
    if not top_seeds:
        return [], []

    yt = YTMusic()
    candidates: list[dict[str, Any]] = []
    similar_artist_seeds: list[tuple[str, str]] = []

    for seed in top_seeds[:4]:
        # 1. ListenBrainz Labs similar artists (or Last.fm if key present)
        sim = _lastfm_similar_artists(seed) or _listenbrainz_similar_artists(seed)
        # 2. Deezer keyless related artists
        try:
            dz_id = deezer.find_artist_id(seed)
            if dz_id:
                for rel in deezer.related_artists(dz_id, limit=5):
                    rname = str(rel.get('name') or '').strip()
                    if rname and rname not in sim:
                        sim.append(rname)
        except Exception:
            pass
        for s_name in sim[:4]:
            if s_name.casefold() != seed.casefold():
                similar_artist_seeds.append((s_name, seed))

        # 3. Direct YTMusic "Up Next" radio from the user's top artist
        try:
            q = f'{seed} {artist_sample_track.get(seed, "")}'.strip()
            hits = yt.search(q, filter='songs', limit=1)
            if hits and hits[0].get('videoId'):
                wp = yt.get_watch_playlist(videoId=hits[0]['videoId'], limit=10)
                for wt in wp.get('tracks') or []:
                    tr = _ytmusic_item_to_track(wt, f'Similar to {seed}')
                    if tr:
                        tr['source_feed'] = 'library_graph'
                        tr['source_label'] = 'Based on Your Library'
                        candidates.append(tr)
        except Exception:
            pass

    # Query top tracks for ListenBrainz/Deezer similar artists
    seen_sim: set[str] = set()
    for sim_artist, origin_seed in similar_artist_seeds:
        k = sim_artist.casefold()
        if k in seen_sim:
            continue
        seen_sim.add(k)
        try:
            hits = yt.search(sim_artist, filter='songs', limit=3)
            for h in hits or []:
                tr = _ytmusic_item_to_track(h, f'Fans of {origin_seed} also play {sim_artist}')
                if tr:
                    tr['source_feed'] = 'library_graph'
                    tr['source_label'] = 'Based on Your Library'
                    candidates.append(tr)
        except Exception:
            pass
        if len(seen_sim) >= 8:
            break

    return candidates, top_seeds


def _write_discover_m3u(
    tracks: list[dict[str, Any]],
    lib_entries: list[dict[str, Any]],
) -> str:
    m3u_path = _m3u_output_path()
    download_dir = _download_dir()
    by_key = {
        _song_key(str(e.get('artist') or ''), str(e.get('title') or '')): str(e.get('file') or '')
        for e in lib_entries
    }
    lines = ['#EXTM3U']
    for tr in tracks[:FEED_LIMIT]:
        artist = str(tr.get('artist') or '').strip()
        title = str(tr.get('title') or tr.get('name') or '').strip()
        dur = int(tr.get('duration') or -1)
        label = ' - '.join(p for p in (artist, title) if p)
        lines.append(f'#EXTINF:{dur},{label}')
        local_rel = by_key.get(_song_key(artist, title))
        if local_rel and (download_dir / local_rel).is_file():
            lines.append(local_rel)
        else:
            lines.append(str(tr.get('url') or ''))
    m3u_path.parent.mkdir(parents=True, exist_ok=True)
    m3u_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return str(m3u_path)


def _auto_download_top_tracks(tracks: list[dict[str, Any]]) -> list[str]:
    """Safely auto-pull up to AUTO_DOWNLOAD_CAP tracks via cookie-free yt-dlp."""
    downloader = api.state.downloader
    if downloader is None:
        return []
    pulls_dir = _download_dir() / 'SOULKILLER_Discover'
    pulls_dir.mkdir(parents=True, exist_ok=True)
    downloaded: list[str] = []
    for tr in tracks[:AUTO_DOWNLOAD_CAP]:
        video_id = str(tr.get('youtube_id') or tr.get('soundcloud_url') or '').strip()
        if not video_id:
            continue
        artist = str(tr.get('artist') or 'Unknown').strip()
        title = str(tr.get('title') or tr.get('name') or 'Track').strip()
        safe_base = re.sub(r'[<>:"/\\|?*]', '_', f'{artist} - {title}').strip()
        try:
            out_path = downloader.fetch_audio(
                video_id,
                pulls_dir,
                safe_base,
                song=tr,
                provider='youtube-music' if tr.get('youtube_id') else 'soundcloud',
            )
            if out_path and out_path.is_file():
                rel = library_stored_path(out_path, _download_dir())
                downloaded.append(rel)
        except Exception as exc:
            logger.warning('discover_feed auto-download failed for {}: {}', safe_base, exc)
        time.sleep(AUTO_DOWNLOAD_SLEEP_SECONDS)
    if downloaded:
        api.invalidate_library_paths_cache(drop_entries=True)
    return downloaded


def build_discover_feed_sync() -> dict[str, Any]:
    ctx = api.library_context()
    lib_entries = list_library_entries(ctx)
    lib_keys: set[str] = set()
    lib_titles_by_artist: dict[str, list[str]] = {}
    for entry in lib_entries:
        artist = str(entry.get('artist') or '').strip()
        title = str(entry.get('title') or '').strip()
        key = _song_key(artist, title)
        lib_keys.add(key)
        a_norm, _, t_norm = key.partition('|')
        if t_norm:
            lib_titles_by_artist.setdefault(a_norm, []).append(t_norm)

    dismissed = _load_dismissed()
    dismissed_keys = set(dismissed['keys'])
    dismissed_urls = set(dismissed['urls'])

    yt_cookies = _setting_str('ytmusic_cookies_file', 'YTMUSIC_COOKIES_FILE')
    sc_cookies = _setting_str('soundcloud_cookies_file', 'SOUNDCLOUD_COOKIES_FILE')

    graph_tracks, top_seeds = _fetch_library_graph_feed(lib_entries)
    yt_tracks, yt_status = _fetch_ytmusic_feed(yt_cookies, top_seeds)
    sc_tracks, sc_status = _fetch_soundcloud_feed(sc_cookies)

    def _filter_list(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        kept: list[dict[str, Any]] = []
        seen_local: set[str] = set()
        for item in items:
            artist = str(item.get('artist') or '').strip()
            title = str(item.get('title') or item.get('name') or '').strip()
            url = str(item.get('url') or '').strip()
            if not title:
                continue
            k = _song_key(artist, title)
            if k in seen_local or k in dismissed_keys or (url and url in dismissed_urls):
                continue
            if _is_already_in_library(artist, title, lib_keys, lib_titles_by_artist):
                continue
            seen_local.add(k)
            kept.append(item)
        return kept

    yt_clean = _filter_list(yt_tracks)
    sc_clean = _filter_list(sc_tracks)
    graph_clean = _filter_list(graph_tracks)

    # Interleave / rank so top 30 preserves configured sources cleanly
    combined: list[dict[str, Any]] = []
    seen_global: set[str] = set()
    buckets = [yt_clean, sc_clean, graph_clean]
    max_len = max((len(b) for b in buckets), default=0)
    for i in range(max_len):
        for bucket in buckets:
            if i >= len(bucket):
                continue
            item = bucket[i]
            k = _song_key(item.get('artist', ''), item.get('title', ''))
            if k in seen_global:
                continue
            seen_global.add(k)
            combined.append(item)
            if len(combined) >= FEED_LIMIT:
                break
        if len(combined) >= FEED_LIMIT:
            break

    auto_downloaded: list[str] = []
    if _auto_download_enabled() and combined:
        auto_downloaded = _auto_download_top_tracks(combined)
        if auto_downloaded:
            lib_entries = list_library_entries(api.library_context())

    m3u_path = _write_discover_m3u(combined, lib_entries)
    payload = {
        'tracks': combined,
        'seeds': top_seeds,
        'sources': {
            'ytmusic': {'status': yt_status, 'count': sum(1 for t in combined if t['source_feed'] == 'ytmusic')},
            'soundcloud': {'status': sc_status, 'count': sum(1 for t in combined if t['source_feed'] == 'soundcloud')},
            'library_graph': {'status': 'ok', 'count': sum(1 for t in combined if t['source_feed'] == 'library_graph')},
        },
        'm3u_path': m3u_path,
        'auto_download_discover': _auto_download_enabled(),
        'auto_downloaded': auto_downloaded,
        'dismissed_count': len(dismissed_keys),
        'updated_at': int(time.time()),
    }
    _save_feed_cache(payload)
    return payload


@router.get('/api/discover/feed')
def get_discover_feed() -> dict[str, Any]:
    cached = _load_feed_cache()
    if cached and isinstance(cached.get('tracks'), list):
        return {
            **cached,
            'auto_download_discover': _auto_download_enabled(),
        }
    return {
        'tracks': [],
        'seeds': [],
        'sources': {
            'ytmusic': {'status': 'unconfigured' if not _setting_str('ytmusic_cookies_file', 'YTMUSIC_COOKIES_FILE') else 'ready', 'count': 0},
            'soundcloud': {'status': 'unconfigured' if not _setting_str('soundcloud_cookies_file', 'SOUNDCLOUD_COOKIES_FILE') else 'ready', 'count': 0},
            'library_graph': {'status': 'ready', 'count': 0},
        },
        'm3u_path': str(_m3u_output_path()),
        'auto_download_discover': _auto_download_enabled(),
        'auto_downloaded': [],
        'dismissed_count': len(_load_dismissed()['keys']),
        'updated_at': 0,
    }


@router.post('/api/discover/refresh')
async def refresh_discover_feed() -> dict[str, Any]:
    payload = await asyncio.to_thread(build_discover_feed_sync)
    if payload.get('auto_downloaded'):
        await api.state.connections.broadcast({'type': 'library_changed'})
    return payload


@router.post('/api/discover/dismiss')
def dismiss_discover_track(req: DismissTrackRequest) -> dict[str, Any]:
    key = _song_key(req.artist, req.title)
    url = req.url.strip()
    if not key.strip('|') and not url:
        raise HTTPException(status_code=400, detail='Track artist/title or url required')

    dismissed = _load_dismissed()
    if key.strip('|') and key not in dismissed['keys']:
        dismissed['keys'].append(key)
    if url and url not in dismissed['urls']:
        dismissed['urls'].append(url)
    _save_dismissed(dismissed)

    cached = _load_feed_cache()
    if cached and isinstance(cached.get('tracks'), list):
        remaining = [
            t
            for t in cached['tracks']
            if _song_key(t.get('artist', ''), t.get('title', '')) != key
            and (not url or t.get('url') != url)
        ]
        cached['tracks'] = remaining
        cached['dismissed_count'] = len(dismissed['keys'])
        for src in ('ytmusic', 'soundcloud', 'library_graph'):
            if src in (cached.get('sources') or {}):
                cached['sources'][src]['count'] = sum(
                    1 for t in remaining if t.get('source_feed') == src
                )
        _save_feed_cache(cached)
        _write_discover_m3u(remaining, list_library_entries(api.library_context()))

    return {'ok': True, 'dismissed_count': len(dismissed['keys'])}
