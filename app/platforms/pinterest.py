"""Profil dan board Pinterest lewat resource API publik (tanpa login).

Hasil uji kelayakan (7 Des 2026, sumber publik pihak lain):
- Board: BoardFeed membaca seluruh Pin; Pin video menyediakan MP4 720p dan HLS.
- Profil: Boards mencantumkan board publik; tiap board dibaca seperti di atas.
- Urutan feed board mengikuti susunan pemilik, bukan waktu, sehingga seluruh board
  dibaca lalu diurutkan menurut created_at (waktu Pin disimpan ke board).
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests
import yt_dlp

from ..core import session
from ..core.models import (PLATFORM_PINTEREST, all_downloaded_reason, skipped_note, Cancelled, ParsedSource, SearchResult,
                           SourceError, VideoItem, take_newest)
from .base import FileProgressFn, Platform, ProgressFn, USER_AGENT, base_ydl_opts, ytdlp_download

API = 'https://www.pinterest.com/resource/{}Resource/get/'
PAGE_SIZE = 250


def _ts(created_at: str | None) -> float | None:
    if not created_at:
        return None
    try:
        return parsedate_to_datetime(created_at).timestamp()
    except Exception:
        return None


def video_urls(pin: dict) -> list[str]:
    """Semua URL video dari Pin unggahan langsung atau Idea/Story Pin."""
    urls = []
    vl = (pin.get('videos') or {}).get('video_list') or {}
    for v in vl.values():
        if isinstance(v, dict) and v.get('url'):
            urls.append(v['url'])
    for page in ((pin.get('story_pin_data') or {}).get('pages') or []):
        for block in (page or {}).get('blocks') or []:
            vl2 = ((block or {}).get('video') or {}).get('video_list') or {}
            for v in vl2.values():
                if isinstance(v, dict) and v.get('url'):
                    urls.append(v['url'])
    return urls


def external_embed(pin: dict) -> str | None:
    domain = (pin.get('domain') or '').lower()
    src = (pin.get('embed') or {}).get('src')
    if src and domain != 'uploaded by user':
        return src
    return None


def media_key(pin: dict) -> str | None:
    """Kunci stabil untuk media: Pin yang sama di dua board menghasilkan kunci sama."""
    for u in video_urls(pin):
        m = re.search(r'/([0-9a-f]{32})\.', u)
        if m:
            return m.group(1)[:16]
    emb = external_embed(pin)
    if emb:
        return 'e' + hashlib.sha1(emb.encode()).hexdigest()[:15]
    if video_urls(pin):
        return 'p' + hashlib.sha1(str(pin.get('id')).encode()).hexdigest()[:15]
    return None


def pin_title(pin: dict) -> str:
    for k in ('title', 'grid_title', 'seo_title'):
        if (pin.get(k) or '').strip():
            return pin[k].strip()
    desc = (pin.get('description') or pin.get('grid_description') or '').strip()
    return desc[:80]


def merge_pins(pins_by_board: list[tuple[str, list[dict]]]) -> tuple[list[VideoItem], int]:
    """Saring Pin video, hitung media yang sama satu kali dengan waktu simpan terbaru."""
    best: dict[str, VideoItem] = {}
    images = 0
    for board_name, pins in pins_by_board:
        for pin in pins:
            if not isinstance(pin, dict) or pin.get('type') != 'pin':
                continue
            key = media_key(pin)
            if not key:
                images += 1
                continue
            ts = _ts(pin.get('created_at'))
            item = VideoItem(platform=PLATFORM_PINTEREST, id=key, title=pin_title(pin), timestamp=ts,
                             url=f'https://www.pinterest.com/pin/{pin.get("id")}/',
                             extra={'pin': pin, 'board': board_name})
            cur = best.get(key)
            if cur is None or (ts or 0) > (cur.timestamp or 0):
                best[key] = item
    return list(best.values()), images


class PinterestClient:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update({'User-Agent': USER_AGENT, 'Accept': 'application/json',
                               'X-Pinterest-PWS-Handler': 'www/[username].js',
                               'Accept-Language': 'en-US,en;q=0.9'})
        jar = session.cookie_dict(PLATFORM_PINTEREST)
        self.logged_in = bool(jar)
        if jar:
            self.s.cookies.update(jar)
            if jar.get('csrftoken'):
                self.s.headers['X-CSRFToken'] = jar['csrftoken']

    def call(self, resource: str, options: dict, source_url: str = '/') -> dict:
        last = None
        for attempt in range(3):
            try:
                r = self.s.get(API.format(resource), timeout=30,
                               params={'source_url': source_url, 'data': json.dumps({'options': options})})
            except requests.RequestException as exc:
                last = exc
                time.sleep(1 + attempt)
                continue
            if r.status_code == 404:
                return {'_status': 404}
            if r.status_code in (401, 403):
                if self.logged_in:
                    raise SourceError('Pinterest menolak akses dengan akun tertaut. Sesi mungkin kedaluwarsa; '
                                      'tautkan ulang akun.', kind='login')
                raise SourceError('Pinterest meminta login untuk sumber ini. Tautkan akun lalu coba lagi.',
                                  kind='login')
            if r.status_code >= 500 or r.status_code == 429:
                last = SourceError(f'Pinterest sedang menolak permintaan (HTTP {r.status_code}).')
                time.sleep(2 + attempt * 2)
                continue
            try:
                return r.json().get('resource_response') or {}
            except ValueError as exc:
                last = exc
        raise SourceError(f'Koneksi ke Pinterest gagal ({str(last)[:100]}). Coba lagi.', retryable=True,
                          kind='network')

    def user(self, username: str) -> dict | None:
        res = self.call('User', {'username': username, 'field_set_key': 'profile'}, f'/{username}/')
        return res.get('data') if res.get('_status') != 404 else None

    def boards(self, username: str):
        bookmark = None
        while True:
            opts = {'username': username, 'page_size': 50, 'privacy_filter': 'all',
                    'sort': 'last_pinned_to', 'field_set_key': 'profile_grid_item'}
            if bookmark:
                opts['bookmarks'] = [bookmark]
            res = self.call('Boards', opts, f'/{username}/')
            for b in res.get('data') or []:
                if isinstance(b, dict) and b.get('type', 'board') == 'board':
                    yield b
            bookmark = res.get('bookmark')
            if not bookmark or bookmark == '-end-':
                return

    def board(self, username: str, slug: str) -> dict | None:
        res = self.call('Board', {'slug': slug, 'username': username}, f'/{username}/{slug}/')
        if res.get('_status') == 404:
            return None
        return res.get('data')

    def board_pins(self, board_id: str, source_url: str, cancel: threading.Event, on_page=None):
        bookmark = None
        while True:
            if cancel.is_set():
                raise Cancelled()
            opts = {'board_id': board_id, 'page_size': PAGE_SIZE}
            if bookmark:
                opts['bookmarks'] = [bookmark]
            res = self.call('BoardFeed', opts, source_url)
            data = res.get('data') or []
            yield from data
            if on_page:
                on_page(len(data))
            bookmark = res.get('bookmark')
            if not bookmark or bookmark == '-end-' or not data:
                return


class PinterestPlatform(Platform):
    key = PLATFORM_PINTEREST
    title = 'Pinterest'

    def search(self, src: ParsedSource, limit: int, progress: ProgressFn,
               cancel: threading.Event, skip_factory=None) -> SearchResult:
        cli = PinterestClient()
        progress('Membuka Pinterest…')
        if src.kind == 'board':
            board = cli.board(src.username, src.board)
            if not board:
                raise SourceError('Board Pinterest tidak ditemukan atau tidak publik.', kind='not_found')
            boards = [board]
            source_name = f'{board.get("name") or src.board} ({src.username})'
        else:
            user = cli.user(src.username)
            if not user:
                raise SourceError('Profil Pinterest tidak ditemukan.', kind='not_found')
            progress('Membaca daftar board…')
            boards = list(cli.boards(src.username))
            source_name = user.get('full_name') or src.username
            if user.get('full_name') and user['full_name'] != src.username:
                source_name = f'{user["full_name"]} ({src.username})'

        collected: list[tuple[str, list[dict]]] = []
        complete = True
        note = ''
        for i, b in enumerate(boards, 1):
            name = b.get('name') or b.get('id')
            total = b.get('pin_count')
            pins: list[dict] = []
            read = [0]

            def on_page(n, name=name, i=i, total=total):
                read[0] += n
                progress(f'Board {i}/{len(boards)} “{name}”: {read[0]}'
                         + (f' dari ±{total}' if total else '') + ' Pin terbaca')
            try:
                for pin in cli.board_pins(b['id'], b.get('url') or '/', cancel, on_page):
                    pins.append(pin)
            except Cancelled:
                raise
            except SourceError as exc:
                complete = False
                note = f'Pembacaan board “{name}” terputus: {exc.message} Hasil ini sementara.'
                collected.append((name, pins))
                break
            collected.append((name, pins))

        videos, images = merge_pins(collected)
        skipped = 0
        if skip_factory:
            skip = skip_factory(source_name)
            fresh = [v for v in videos if not skip(v.id)]
            skipped = len(videos) - len(fresh)
            videos = fresh
        items = take_newest(videos, limit)
        extra_notes = [skipped_note(skipped)]
        if images:
            extra_notes.append(f'{images} Pin gambar dilewati.')
        if src.kind == 'profile':
            extra_notes.append(f'{len(boards)} board publik dibaca; Pin yang sama di beberapa board dihitung sekali.')
        note = ' '.join(filter(None, [note, *extra_notes]))
        empty = ''
        if not items:
            if skipped and complete:
                empty = all_downloaded_reason(skipped)
            elif not complete:
                empty = 'Pembacaan gagal sebelum ada Pin video yang terbaca.'
            elif not boards:
                empty = 'Profil ini tidak memiliki board publik.'
            else:
                empty = 'Sumber ini tidak berisi Pin video yang bisa diakses tanpa login.'
        return SearchResult(platform=self.key, source_name=source_name, source_kind=src.kind,
                            requested=limit, items=items,
                            order_label='Terbaru menurut waktu Pin disimpan ke board',
                            complete=complete, note=note, empty_reason=empty, retryable=not complete)

    def download(self, item: VideoItem, tmp_dir: Path, on_progress: FileProgressFn,
                 cancel: threading.Event) -> Path:
        pin = item.extra.get('pin') or {}
        emb = external_embed(pin)
        if emb:
            return ytdlp_download(url=emb, info_dict=None, key=item.id, tmp_dir=tmp_dir,
                                  on_progress=on_progress, cancel=cancel)  # situs lain: tanpa cookie Pinterest
        with yt_dlp.YoutubeDL(base_ydl_opts()) as ydl:
            ie = ydl.get_info_extractor('Pinterest')
            info = ie._extract_video(pin, extract_formats=True)
        info = dict(info, id=item.id, title=item.title or item.id)
        if not info.get('formats'):
            raise SourceError('Pin ini tidak menyediakan file video.')
        return ytdlp_download(url=None, info_dict=info, key=item.id, tmp_dir=tmp_dir,
                              on_progress=on_progress, cancel=cancel, cookie_platform=self.key)
