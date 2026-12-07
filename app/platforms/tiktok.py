"""Profil TikTok publik: daftar video terbaru lalu unduh per video lewat yt-dlp.

Hasil uji kelayakan (7 Des 2026, tanpa login, akun pihak lain):
- Daftar unggahan dibaca dari API web yang dipakai yt-dlp (urut terbaru -> terlama).
- Postingan foto (slideshow) memakai halaman /video/ yang ditolak (HTTP 403) dan
  bukan video, jadi ditandai dan dilewati.
- Unduhan video asli berhasil (MP4 H.264) lewat ekstraktor video tunggal yt-dlp.
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import threading
import time
from pathlib import Path

import yt_dlp
from yt_dlp.extractor.tiktok import TikTokBaseIE
from yt_dlp.utils import DownloadError, ExtractorError, traverse_obj

from ..core import session
from ..core.models import (PLATFORM_TIKTOK, Cancelled, ParsedSource, SearchResult,
                           SourceError, VideoItem, all_downloaded_reason, skipped_note)
from .base import Platform, ProgressFn, FileProgressFn, base_ydl_opts, new_ydl, ytdlp_download

_IMAGE_FLAG = '_dl_image_post'

# Tandai postingan foto pada entri daftar. yt-dlp tidak menyimpan informasi ini
# pada entri "flat", padahal data mentahnya (imagePost) tersedia.
_orig_parse = TikTokBaseIE._parse_aweme_video_web
if not getattr(_orig_parse, '_dl_patched', False):
    def _parse_with_image_flag(self, aweme_detail, webpage_url, video_id, extract_flat=False):
        info = _orig_parse(self, aweme_detail, webpage_url, video_id, extract_flat)
        if isinstance(info, dict) and isinstance(aweme_detail, dict):
            info[_IMAGE_FLAG] = bool(aweme_detail.get('imagePost'))
        return info
    _parse_with_image_flag._dl_patched = True  # type: ignore[attr-defined]
    TikTokBaseIE._parse_aweme_video_web = _parse_with_image_flag


ERR_PRIVATE = 'Akun ini privat'
ERR_NOT_FOUND = 'Profil TikTok tidak ditemukan'
ERR_CONNECTION = 'Koneksi ke TikTok gagal. Coba lagi.'


def _kth_newest(timestamps: list[float], k: int) -> float | None:
    if len(timestamps) < k:
        return None
    return sorted(timestamps, reverse=True)[k - 1]


def scan_entries(entries, limit: int, make_url, progress: ProgressFn, cancel: threading.Event,
                 skip=None, stats: dict | None = None):
    """Baca entri (urut terbaru->terlama, video sematan bisa di awal) sampai hasil terbaru pasti.

    Berhenti ketika entri yang sedang dibaca lebih lama daripada video ke-N terbaru
    yang sudah terkumpul; entri sesudahnya pasti lebih lama lagi.
    `skip(id)` = True membuat video yang sudah diunduh tidak dihitung ke batas;
    jumlahnya dicatat di stats['skipped'].
    Mengembalikan (video, jumlah_foto, error_atau_None).
    """
    videos: list[VideoItem] = []
    seen: set[str] = set()
    photos = 0
    stats = stats if stats is not None else {}
    stats.setdefault('skipped', 0)
    try:
        for entry in entries:
            if cancel.is_set():
                raise Cancelled()
            vid = str(entry.get('id') or '')
            if not vid or vid in seen:
                continue
            seen.add(vid)
            ts = entry.get('timestamp')
            if entry.get(_IMAGE_FLAG):
                photos += 1
            elif skip is not None and skip(vid):
                stats['skipped'] += 1
            else:
                videos.append(VideoItem(
                    platform=PLATFORM_TIKTOK, id=vid,
                    title=(entry.get('title') or entry.get('description') or '').strip(),
                    timestamp=float(ts) if ts else None, url=make_url(vid)))
            extra = f', {stats["skipped"]} sudah diunduh' if stats['skipped'] else ''
            progress(f'Membaca unggahan… {len(videos)} video, {photos} postingan foto dilewati{extra}')
            kth = _kth_newest([v.timestamp or 0 for v in videos], limit)
            if kth is not None and ts and ts < kth:
                break
    except Cancelled:
        raise
    except Exception as exc:  # pembacaan terputus di tengah
        return videos, photos, exc
    return videos, photos, None


class TikTokPlatform(Platform):
    key = PLATFORM_TIKTOK
    title = 'TikTok'

    # ---- pengecekan profil -------------------------------------------------
    def _check_profile(self, ydl: yt_dlp.YoutubeDL, username: str, allow_private: bool = False) -> dict:
        """Gunakan halaman embed publik untuk membedakan tidak ditemukan / privat."""
        ie = ydl.get_info_extractor('TikTokUser')
        try:
            webpage = ie._download_webpage(
                f'https://www.tiktok.com/embed/@{username}', username, note=False,
                errnote=False, fatal=False, expected_status=lambda _: True) or ''
        except Exception:
            webpage = ''
        if not webpage:
            raise SourceError(ERR_CONNECTION, retryable=True, kind='network')
        state = ie._search_json(r'<script[^>]+\bid=[\'"]__FRONTITY_CONNECT_STATE__[\'"][^>]*>',
                                webpage, 'state', username, default={}, fatal=False)
        data = traverse_obj(state, ('source', 'data', f'/embed/@{username}', {dict})) or {}
        user = data.get('userInfo') or {}
        code = data.get('errorCode')
        if code == 10221:
            raise SourceError(ERR_NOT_FOUND, kind='not_found')
        if (code == 10222 or user.get('privateAccount')) and not allow_private:
            raise SourceError(ERR_PRIVATE + '. Tautkan akun yang mengikuti akun ini untuk mencoba membacanya.',
                              kind='private')
        return {'nickname': user.get('nickname') or '', 'uniqueId': user.get('uniqueId') or username,
                'embed_error': code}

    # ---- pencarian ---------------------------------------------------------
    def search(self, src: ParsedSource, limit: int, progress: ProgressFn,
               cancel: threading.Event, skip_factory=None) -> SearchResult:
        if src.kind == 'tiktok_search':
            return self.search_keyword(src, limit, progress, cancel, skip_factory)
        username = src.username
        progress(f'Memeriksa profil @{username}…')
        logged_in = bool(session.load(self.key))
        with new_ydl(base_ydl_opts(extract_flat='in_playlist'), self.key) as ydl:
            profile = self._check_profile(ydl, username, allow_private=logged_in)
            source_name = f'@{profile["uniqueId"]}'
            if profile['nickname']:
                source_name = f'{profile["nickname"]} (@{profile["uniqueId"]})'

            entries = None
            last_exc: Exception | None = None
            for attempt in range(3):
                if cancel.is_set():
                    raise Cancelled()
                try:
                    res = ydl.extract_info(src.url, download=False, process=False)
                    entries = iter(res.get('entries') or [])
                    break
                except (DownloadError, ExtractorError) as exc:
                    last_exc = exc
                    msg = str(exc).lower()
                    if 'private' in msg:
                        raise SourceError(ERR_PRIVATE if not logged_in else
                                          ERR_PRIVATE + ' dan akun tertaut tidak punya akses.',
                                          kind='private') from exc
                    if 'does not have any videos' in msg:
                        return self._result(source_name, limit, [], True,
                                            empty='Akun ini belum memublikasikan video.')
                    if attempt < 2:
                        progress(f'TikTok belum memberi data profil, mencoba lagi ({attempt + 2}/3)…')
                        time.sleep(1.5 * (attempt + 1))
            if entries is None:
                raise SourceError(f'{ERR_CONNECTION} ({_short(last_exc)})', retryable=True, kind='network')

            uid = profile['uniqueId']
            stats: dict = {}
            skip = skip_factory(source_name) if skip_factory else None
            videos, photos, err = scan_entries(
                entries, limit, lambda vid: f'https://www.tiktok.com/@{uid}/video/{vid}', progress, cancel,
                skip=skip, stats=stats)
        skipped = stats.get('skipped', 0)
        if err is not None:
            note = f'Pembacaan terputus ({_short(err)}). Daftar ini hanya hasil sementara.'
            return self._result(source_name, limit, videos, False, note=note, photos=photos, skipped=skipped)
        return self._result(source_name, limit, videos, True, photos=photos, skipped=skipped)

    def _result(self, source_name, limit, videos, complete, note='', empty='', photos=0, skipped=0):
        from ..core.models import all_downloaded_reason, skipped_note, take_newest
        items = take_newest(videos, limit)
        if photos:
            note = (note + ' ' if note else '') + f'{photos} postingan foto dilewati.'
        if skipped:
            note = (note + ' ' if note else '') + skipped_note(skipped)
        if not items and skipped and complete and not empty:
            empty = all_downloaded_reason(skipped)
        if not items and not empty:
            empty = ('Pembacaan gagal sebelum ada video yang terbaca.' if not complete
                     else 'Akun ini tidak memiliki video publik (hanya postingan foto atau kosong).')
        return SearchResult(platform=self.key, source_name=source_name, source_kind='tiktok_profile',
                            requested=limit, items=items,
                            order_label='Terbaru menurut waktu publikasi',
                            complete=complete, note=note.strip(), empty_reason=empty,
                            retryable=not complete)

    # ---- pencarian kata kunci ---------------------------------------------
    def search_keyword(self, src: ParsedSource, limit: int, progress: ProgressFn,
                       cancel: threading.Event, skip_factory=None) -> SearchResult:
        """Hasil pencarian TikTok dibaca lewat jendela WebView2 (lihat tiktok_search_window)."""
        kw = src.username
        source_name = f'Pencarian - {kw}'
        skip = skip_factory(source_name) if skip_factory else None
        work = Path(tempfile.mkdtemp(prefix='pengunduh-cari-'))
        status_file, stop_file = work / 'status.json', work / 'berhenti'
        (work / 'tugas.json').write_text(json.dumps({
            'keyword': kw, 'target': min(limit * 3 + 60, SEARCH_MAX), 'status_file': str(status_file),
            'stop_file': str(stop_file)}, ensure_ascii=False), encoding='utf-8')
        progress(f'Mencari “{kw}” di TikTok…')
        state: dict = {}
        try:
            proc = self._launch_search(str(work / 'tugas.json'))
            deadline = time.time() + SEARCH_TIMEOUT
            last_msg = ''
            while True:
                if cancel.is_set():
                    stop_file.touch()
                    _end(proc)
                    raise Cancelled()
                state = _read_json(status_file) or state
                videos, _photos, _skipped = keyword_items(state.get('items'), skip)
                if len(videos) >= limit and not stop_file.exists():
                    stop_file.touch()
                msg = (state.get('message') if state.get('status') == 'captcha'
                       else f'Membaca hasil pencarian… {len(videos)} video' if state.get('items') else '')
                if msg and msg != last_msg:
                    progress(msg)
                    last_msg = msg
                if proc.poll() is not None:
                    break
                if time.time() > deadline:
                    _end(proc)
                    state.setdefault('message', 'Pencarian TikTok melewati batas waktu.')
                    state['status'] = 'error'
                    break
                time.sleep(SEARCH_POLL)
            state = _read_json(status_file) or state
        finally:
            shutil.rmtree(work, ignore_errors=True)

        videos, photos, skipped = keyword_items(state.get('items'), skip)
        status = state.get('status')
        if status != 'done' and not videos:
            raise SourceError(state.get('message') or 'Pencarian TikTok gagal. Coba lagi.',
                              retryable=True, kind='network')
        complete = status == 'done'
        exhausted = complete and len(videos) < limit
        note = '' if complete else f'{state.get("message") or "Pencarian terputus."} Daftar ini hasil sementara.'
        if photos:
            note += f' {photos} postingan foto dilewati.'
        if skipped:
            note += ' ' + skipped_note(skipped)
        if exhausted and videos:
            note += ' TikTok tidak memberi hasil lebih banyak untuk kata kunci ini.'
        items = videos[:limit]
        empty = ''
        if not items:
            empty = (all_downloaded_reason(skipped) if skipped
                     else state.get('message') or 'Tidak ada video untuk kata kunci ini.')
        return SearchResult(platform=self.key, source_name=source_name, source_kind='tiktok_search',
                            requested=limit, items=items, order_label='Urutan hasil pencarian TikTok',
                            complete=complete, note=note.strip(), empty_reason=empty,
                            retryable=not complete)

    @staticmethod
    def _launch_search(job_file: str):
        return session.launch_helper('--tiktok-search', job_file)

    # ---- unduhan -----------------------------------------------------------
    def download(self, item: VideoItem, tmp_dir: Path, on_progress: FileProgressFn,
                 cancel: threading.Event) -> Path:
        # Halaman video TikTok kadang menolak (HTTP 403) secara intermiten; coba lagi dengan jeda.
        delays = (0, 4, 10)
        last: SourceError | None = None
        for n, delay in enumerate(delays):
            if delay:
                on_progress(0.0, f'ditolak TikTok, mencoba lagi ({n + 1}/{len(delays)})')
                if cancel.wait(delay):
                    raise Cancelled()
            try:
                return ytdlp_download(url=item.url, info_dict=None, key=item.id, tmp_dir=tmp_dir,
                                      on_progress=on_progress, cancel=cancel, cookie_platform=self.key)
            except SourceError as exc:
                last = exc
                if '403' not in exc.message:
                    raise
        assert last is not None
        raise SourceError('TikTok menolak akses ke video ini (HTTP 403) setelah 3 percobaan. '
                          'Coba “Ulangi yang gagal” beberapa saat lagi.', retryable=True)


SEARCH_MAX = 600
SEARCH_TIMEOUT = 480
SEARCH_POLL = 0.5


def keyword_items(raw, skip=None) -> tuple[list[VideoItem], int, int]:
    """Kartu hasil pencarian -> (video urut hasil, jumlah foto, jumlah dilewati karena sudah ada)."""
    videos: list[VideoItem] = []
    seen: set[str] = set()
    photos = skipped = 0
    for it in raw or []:
        href = it.get('href') or ''
        m = re.search(r'tiktok\.com/@([^/?#]+)/(video|photo)/(\d+)', href)
        if not m or m.group(3) in seen:
            continue
        user, kind, vid = m.groups()
        seen.add(vid)
        if kind == 'photo':
            photos += 1
            continue
        if skip and skip(vid):
            skipped += 1
            continue
        title = ' '.join((it.get('desc') or '').split())
        videos.append(VideoItem(platform=PLATFORM_TIKTOK, id=vid, title=title,
                                timestamp=float(int(vid) >> 32) or None,
                                url=f'https://www.tiktok.com/@{user}/video/{vid}',
                                extra={'author': it.get('user') or user}))
    return videos, photos, skipped


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _end(proc) -> None:
    try:
        proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _short(exc) -> str:
    s = str(exc or '').replace('ERROR: ', '')
    return s[:120]
