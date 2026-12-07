"""Antarmuka platform dan pengunduh bersama berbasis yt-dlp."""
from __future__ import annotations

import logging
import os
import re
import threading
from pathlib import Path
from typing import Any, Callable

import yt_dlp
from yt_dlp.utils import DownloadError

from ..core.models import Cancelled, ParsedSource, SearchResult, SourceError, VideoItem
from ..core.paths import ffmpeg_path

log = logging.getLogger('downloader')

ProgressFn = Callable[[str], None]               # pesan status pencarian
FileProgressFn = Callable[[float, str], None]    # (0..1, keterangan) per file

USER_AGENT = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')


class Platform:
    key = ''
    title = ''

    def search(self, src: ParsedSource, limit: int, progress: ProgressFn,
               cancel: threading.Event, skip_factory=None) -> SearchResult:
        """skip_factory: lihat models.SkipFn; None = batas berlaku untuk N video terbaru."""
        raise NotImplementedError

    def download(self, item: VideoItem, tmp_dir: Path, on_progress: FileProgressFn,
                 cancel: threading.Event) -> Path:
        raise NotImplementedError


class _YdlLogger:
    def __init__(self):
        self.errors: list[str] = []

    def debug(self, msg):
        if not msg.startswith('[debug] '):
            log.debug(msg)

    def info(self, msg):
        log.debug(msg)

    def warning(self, msg):
        log.info('yt-dlp: %s', msg)

    def error(self, msg):
        self.errors.append(msg)
        log.warning('yt-dlp: %s', msg)


def base_ydl_opts(**extra: Any) -> dict[str, Any]:
    opts: dict[str, Any] = {
        'quiet': True,
        'no_warnings': False,
        'noprogress': True,
        'logger': _YdlLogger(),
        'socket_timeout': 20,
        'retries': 3,
        'fragment_retries': 3,
        'extractor_retries': 2,
        'continuedl': True,
        'noplaylist': True,
        'windowsfilenames': True,
        'overwrites': True,
    }
    rate = os.environ.get('PENGUNDUH_RATELIMIT')  # hanya untuk pengujian (byte/detik)
    if rate and rate.isdigit():
        opts['ratelimit'] = int(rate)
    opts.update(extra)
    return opts


def friendly_error(exc: BaseException) -> str:
    msg = str(exc)
    low = msg.lower()
    if 'http error 403' in low:
        return 'Server menolak akses ke file video (HTTP 403).'
    if 'http error 404' in low or 'not found' in low:
        return 'Video tidak ditemukan atau sudah dihapus.'
    if 'login' in low or 'log in' in low or 'cookies' in low:
        return 'Video ini membutuhkan login.'
    if any(k in low for k in ('timed out', 'timeout', 'connection', 'getaddrinfo', 'network',
                              'unreachable', 'reset by peer', 'incompleteread', 'ssl', 'eof occurred')):
        return 'Koneksi terputus saat mengunduh.'
    if 'ffmpeg' in low:
        return 'FFmpeg dibutuhkan untuk menggabungkan video dan audio.'
    msg = msg.replace('ERROR: ', '')
    return msg[:200]


def new_ydl(opts: dict, cookie_platform: str | None = None) -> yt_dlp.YoutubeDL:
    """YoutubeDL dengan cookie akun tertaut (bila ada), tanpa menulis file cookie."""
    ydl = yt_dlp.YoutubeDL(opts)
    if cookie_platform:
        from ..core import session
        session.apply_to_jar(ydl.cookiejar, cookie_platform)
    return ydl


def ytdlp_download(*, url: str | None, info_dict: dict | None, key: str, tmp_dir: Path,
                   on_progress: FileProgressFn, cancel: threading.Event,
                   cookie_platform: str | None = None, item=None) -> Path:
    """Unduh satu video ke folder sementara. Mengembalikan path file selesai."""
    ff = ffmpeg_path()
    fmt_opts: dict[str, Any] = {
        # H.264 + AAC diutamakan supaya pasti bisa diputar pemutar bawaan Windows.
        'format_sort': ['vcodec:h264', 'acodec:aac', 'res:1080'],
    }
    if ff:
        fmt_opts.update({'format': 'bv*+ba/b', 'merge_output_format': 'mp4', 'ffmpeg_location': ff})
    else:
        fmt_opts.update({'format': 'b[ext=mp4]/b'})

    state = {'parts_total': 1, 'parts_done': 0, 'current': None}

    def hook(d: dict):
        if cancel.is_set():
            raise Cancelled()
        info = d.get('info_dict') or {}
        req = info.get('requested_formats')
        if req:
            state['parts_total'] = len(req)
        if d.get('status') == 'downloading':
            total = d.get('total_bytes') or d.get('total_bytes_estimate') or 0
            frac = (d.get('downloaded_bytes') or 0) / total if total else 0.0
            overall = (state['parts_done'] + min(frac, 1.0)) / max(state['parts_total'], 1)
            on_progress(min(overall, 0.99), 'mengunduh')
        elif d.get('status') == 'finished':
            state['parts_done'] += 1
            on_progress(min(state['parts_done'] / max(state['parts_total'], 1), 0.99), 'mengunduh')

    def pp_hook(d: dict):
        if d.get('status') == 'started' and d.get('postprocessor') in ('Merger', 'FFmpegMerger'):
            on_progress(0.99, 'menggabungkan')

    safe_key = key.replace('%', '%%')
    opts = base_ydl_opts(outtmpl=str(tmp_dir / f'{safe_key}.%(ext)s'),
                         progress_hooks=[hook], postprocessor_hooks=[pp_hook],
                         paths={'home': str(tmp_dir), 'temp': str(tmp_dir)}, **fmt_opts)
    try:
        with new_ydl(opts, cookie_platform) as ydl:
            if info_dict is not None:
                info = ydl.process_ie_result(dict(info_dict), download=True)
            else:
                info = ydl.extract_info(url, download=True)
    except Cancelled:
        raise
    except DownloadError as exc:
        if isinstance(getattr(exc, 'exc_info', [None, None])[1], Cancelled):
            raise Cancelled()
        raise SourceError(friendly_error(exc), retryable=True) from exc
    except Exception as exc:  # noqa: BLE001
        raise SourceError(friendly_error(exc), retryable=True) from exc
    if item is not None and not (item.title or '').strip() and info:
        # Video tanpa judul di daftar: pakai judul/deskripsi dari halaman video untuk nama file.
        title = (info.get('title') or info.get('description') or '').strip()
        title = re.sub(r'^[\d.,]+[KMB]?\s+views?\s*·\s*[\d.,]+[KMB]?\s+reactions?\s*\|\s*', '', title)
        if title and title != item.id:
            item.title = title
    path = None
    for rd in (info or {}).get('requested_downloads') or []:
        if rd.get('filepath'):
            path = Path(rd['filepath'])
    if path is None or not path.is_file() or path.stat().st_size == 0:
        raise SourceError('File hasil unduhan tidak ditemukan atau kosong.', retryable=True)
    on_progress(1.0, 'selesai')
    return path
