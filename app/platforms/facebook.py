"""Fanspage Facebook publik: video terbaru dari tab Video, unduh lewat yt-dlp.

Hasil uji (7 Des 2026, Page publik pihak lain, tanpa login):
- Halaman /<page>/videos memuat ±9 video terbaru ("all_videos").
- Halaman berikutnya dimuat lewat kueri GraphQL yang sama dengan yang dipakai
  browser saat menggulir (PagesCometChannelTabAllVideosCardImplPaginationQuery),
  ±6 video per halaman, lengkap dengan judul dan publish_time. Berjalan tanpa
  login. Ini API internal Facebook (bukan API resmi): bisa berubah sewaktu-waktu.
  Penggunaan disetujui pengguna dengan risiko yang sudah dijelaskan.
- Unduhan video tunggal publik berhasil lewat yt-dlp (MP4).
- Tab Reels tidak memuat data video tanpa login.
"""
from __future__ import annotations

import html as htmllib
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from ..core import session
from ..core.models import (PLATFORM_FACEBOOK, Cancelled, ParsedSource, SearchResult, SourceError,
                           VideoItem, all_downloaded_reason, skipped_note, take_newest)
from .base import FileProgressFn, Platform, ProgressFn, base_ydl_opts, new_ydl, ytdlp_download

try:
    from curl_cffi import requests as cffi_requests
except ImportError:  # pragma: no cover
    cffi_requests = None

OP_NAME = 'PagesCometChannelTabAllVideosCardImplPaginationQuery'
DOC_ID_DEFAULT = '29643863005208862'
PAGE_DELAY = 0.8          # jeda antarhalaman agar tidak membebani Facebook
MAX_EXTRA_PAGES = 200


def _videos_url(src: ParsedSource) -> str:
    if src.username.isdigit():
        return f'https://www.facebook.com/profile.php?id={src.username}&sk=videos'
    return f'https://www.facebook.com/{src.username}/videos'


def _new_session():
    if cffi_requests is None:
        raise SourceError('Komponen curl_cffi belum terpasang.')
    s = cffi_requests.Session(impersonate='chrome')
    s.headers.update({'Accept-Language': 'en-US,en;q=0.9'})
    return s


def fetch_page(url: str, http=None) -> str:
    http = http or _new_session()
    last = None
    for _ in range(2):
        try:
            r = http.get(url, timeout=30)
            if r.status_code == 200:
                return r.text
            last = f'HTTP {r.status_code}'
        except Exception as exc:  # noqa: BLE001
            last = str(exc)[:100]
    raise SourceError(f'Koneksi ke Facebook gagal ({last}). Coba lagi.', retryable=True, kind='network')


def _json_blobs(page: str):
    for blob in re.findall(r'<script type="application/json"[^>]*>(.*?)</script>', page, re.S):
        try:
            yield json.loads(blob)
        except ValueError:
            continue


def _find_first(o, key):
    """Nilai pertama untuk `key` di mana pun di dalam struktur o."""
    stack = [o]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            if cur.get(key) is not None:
                return cur[key]
            stack.extend(reversed(list(cur.values())))
        elif isinstance(cur, list):
            stack.extend(reversed(cur))
    return None


def _text(v) -> str:
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        return v.get('text') or ''
    return ''


def node_info(node: dict) -> dict:
    """id, publish_time, dan judul dari node video (halaman pertama maupun lanjutan)."""
    ts = _find_first(node, 'publish_time')
    title = (_text(node.get('video_title')) or _text(node.get('title'))
             or _text(_find_first(node, 'video_title')) or _text(node.get('savable_description')))
    return {'id': str(node.get('id') or ''), 'ts': float(ts) if isinstance(ts, (int, float)) and ts else None,
            'title': title.strip()}


def parse_videos_page(page: str) -> dict:
    """Ambil nama Page, status Page, daftar video, dan data untuk halaman berikutnya."""
    out = {'name': '', 'is_page': False, 'is_profile': False, 'order': [], 'meta': {},
           'has_next': False, 'cursor': None, 'owner': None, 'lsd': None, 'exists': True}
    m = re.search(r'<meta property="og:title" content="([^"]*)"', page) or re.search(r'<title>([^<]*)', page)
    if m:
        out['name'] = htmllib.unescape(m.group(1)).replace(' | Facebook', '').strip()
    has_profile_id = bool(re.search(r'"pageID":"\d+"', page) or re.search(r'"userID":"\d+"', page))
    if not has_profile_id and out['name'] in ('', 'Facebook', 'Error'):
        out['exists'] = False
        return out
    path = re.search(r'"profile_plus_transition_path":(null|"([A-Z_]+)")', page)
    if path and path.group(2) and path.group(2).startswith('PAGE_TO'):
        out['is_page'] = True
    elif path and path.group(1) == 'null':
        out['is_profile'] = True
    lsd = re.search(r'"LSD",\[\],\{"token":"([^"]+)"', page)
    out['lsd'] = lsd.group(1) if lsd else None

    meta: dict[str, dict] = {}

    def walk(o):
        if isinstance(o, dict):
            if o.get('__typename') == 'Video' and o.get('id'):
                d = meta.setdefault(str(o['id']), {})
                if o.get('publish_time') and not d.get('ts'):
                    d['ts'] = float(o['publish_time'])
                t = o.get('title') or o.get('savable_title') or {}
                if isinstance(t, dict) and t.get('text') and not d.get('title'):
                    d['title'] = t['text']
                desc = o.get('savable_description') or {}
                if isinstance(desc, dict) and desc.get('text') and not d.get('desc'):
                    d['desc'] = desc['text']
            av = o.get('all_videos')
            if isinstance(av, dict) and isinstance(av.get('edges'), list) and not out['order']:
                for e in av['edges']:
                    node = (e or {}).get('node') or {}
                    if node.get('id'):
                        info = node_info(node)
                        out['order'].append(info['id'])
                        d = meta.setdefault(info['id'], {})
                        if info['ts'] and not d.get('ts'):
                            d['ts'] = info['ts']
                        if info['title'] and not d.get('title'):
                            d['title'] = info['title']
                pi = av.get('page_info') or {}
                out['has_next'] = bool(pi.get('has_next_page'))
                out['cursor'] = pi.get('end_cursor')
                out['owner'] = str(o.get('id') or '') or None
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    for blob in _json_blobs(page):
        walk(blob)
    out['meta'] = meta
    return out


def clean_title(title: str) -> str:
    """Buang awalan statistik seperti '1.6M views · 21K reactions | '."""
    return re.sub(r'^[\d.,]+[KMB]?\s+views?\s*·\s*[\d.,]+[KMB]?\s+reactions?\s*\|\s*', '', title or '').strip()


# ------------------------------------------------------- halaman berikutnya
class PageFeedError(Exception):
    def __init__(self, message: str, doc_id_problem: bool = False):
        super().__init__(message)
        self.doc_id_problem = doc_id_problem


def _doc_id_cache() -> Path:
    return session.data_dir() / 'facebook_docid.json'


def current_doc_id() -> str:
    try:
        return json.loads(_doc_id_cache().read_text(encoding='utf-8'))['doc_id']
    except Exception:
        return DOC_ID_DEFAULT


def discover_doc_id(page: str, http, cancel: threading.Event, progress: ProgressFn) -> str | None:
    """Cari doc_id kueri lanjutan di bundel JavaScript halaman (bila Facebook memperbaruinya)."""
    urls = sorted(set(re.findall(r'https://static\.xx\.fbcdn\.net/rsrc\.php/[^"\'\s]+?\.js[^"\'\s]*',
                                 page.replace('\\/', '/'))))
    pat = re.compile(re.escape(OP_NAME) + r'_facebookRelayOperation",\[\],\(function\([^)]*\)\{[^}]*?'
                     r'\.exports="(\d+)"')
    found: list[str] = []

    def scan(u):
        if found or cancel.is_set():
            return None
        try:
            m = pat.search(http.get(u, timeout=30).text)
            return m.group(1) if m else None
        except Exception:  # noqa: BLE001
            return None

    progress('Facebook memperbarui sistemnya; mencari kueri halaman berikutnya (sekali saja)…')
    with ThreadPoolExecutor(8) as ex:
        futures = [ex.submit(scan, u) for u in urls]
        for f in as_completed(futures):
            if f.result():
                found.append(f.result())
                break
    if found:
        try:
            _doc_id_cache().write_text(json.dumps({'doc_id': found[0], 'saved_at': time.time()}), encoding='utf-8')
        except OSError:
            pass
        return found[0]
    return None


def fetch_next(http, *, owner: str, cursor: str, lsd: str, doc_id: str, referer: str) -> dict:
    data = {'av': '0', '__user': '0', '__a': '1', 'lsd': lsd, 'fb_api_caller_class': 'RelayModern',
            'fb_api_req_friendly_name': OP_NAME, 'doc_id': doc_id, 'server_timestamps': 'true',
            'variables': json.dumps({'alwaysIncludeAudioRooms': False, 'count': 9, 'cursor': cursor,
                                     'id': owner, 'pageID': owner, 'scale': 1, 'showReactions': True,
                                     'useDefaultActor': False})}
    try:
        r = http.post('https://www.facebook.com/api/graphql/', data=data, timeout=30,
                      headers={'X-FB-LSD': lsd, 'X-FB-Friendly-Name': OP_NAME, 'Origin': 'https://www.facebook.com',
                               'Referer': referer, 'Content-Type': 'application/x-www-form-urlencoded'})
    except Exception as exc:  # noqa: BLE001
        raise PageFeedError(f'koneksi terputus ({str(exc)[:80]})') from exc
    if r.status_code != 200:
        raise PageFeedError(f'HTTP {r.status_code}')
    try:
        j = json.loads(r.text.split('\n', 1)[0])
    except ValueError as exc:
        raise PageFeedError('respons bukan JSON') from exc
    av = ((j.get('data') or {}).get('node') or {}).get('all_videos')
    if not isinstance(av, dict):
        msgs = '; '.join(e.get('message', '')[:80] for e in j.get('errors') or [])
        raise PageFeedError(msgs or 'data video tidak ada di respons', doc_id_problem=True)
    nodes = [node_info(e['node']) for e in av.get('edges') or [] if (e or {}).get('node', {}).get('id')]
    pi = av.get('page_info') or {}
    return {'nodes': nodes, 'has_next': bool(pi.get('has_next_page')), 'cursor': pi.get('end_cursor')}


def _enough(fresh: list[VideoItem], limit: int, last_page_ts: list[float]) -> bool:
    """Cukup bila sudah ada N video baru dan halaman terakhir lebih lama dari video ke-N terbaru."""
    dated = sorted((it.timestamp for it in fresh if it.timestamp), reverse=True)
    if len(fresh) < limit or len(dated) < limit:
        return False
    kth = dated[limit - 1]
    return bool(last_page_ts) and min(last_page_ts) < kth


class FacebookPlatform(Platform):
    key = PLATFORM_FACEBOOK
    title = 'Fanspage Facebook'

    def search(self, src: ParsedSource, limit: int, progress: ProgressFn,
               cancel: threading.Event, skip_factory=None) -> SearchResult:
        progress('Membuka fanspage…')
        http = _new_session()
        referer = _videos_url(src)
        page = fetch_page(referer, http)
        info = parse_videos_page(page)
        if not info['exists']:
            raise SourceError('Fanspage tidak ditemukan atau tidak bisa dibuka.', kind='not_found')
        if info['is_profile'] and not info['is_page']:
            raise SourceError('Link ini mengarah ke profil pribadi, bukan fanspage. '
                              'Tempel link fanspage Facebook. Contoh: https://www.facebook.com/NamaFanspage',
                              kind='not_page')
        if not info['is_page']:
            raise SourceError('Tidak bisa memastikan link ini adalah fanspage. Periksa kembali link-nya.',
                              kind='not_page')
        name = info['name'] or src.username
        if not info['order']:
            return SearchResult(platform=self.key, source_name=name, source_kind='page', requested=limit,
                                items=[], order_label='Terbaru menurut tanggal publikasi', complete=False,
                                empty_reason='Facebook tidak menampilkan video untuk Page ini, '
                                             'atau Page ini belum punya video.')

        def video_url(vid: str) -> str:
            if src.username.isdigit():
                return f'https://www.facebook.com/watch/?v={vid}'
            return f'https://www.facebook.com/{src.username}/videos/{vid}/'

        skip = skip_factory(name) if skip_factory else (lambda _id: False)
        seen: set[str] = set()
        fresh: list[VideoItem] = []
        skipped = 0

        def add(vid: str, ts, title: str) -> float | None:
            nonlocal skipped
            if not vid or vid in seen:
                return ts
            seen.add(vid)
            if skip(vid):
                skipped += 1
            else:
                fresh.append(VideoItem(platform=self.key, id=vid, title=title, timestamp=ts, url=video_url(vid)))
            return ts

        first_ts = []
        for vid in info['order']:
            m = info['meta'].get(vid, {})
            ts = add(vid, m.get('ts'), (m.get('title') or m.get('desc') or '').strip())
            if ts:
                first_ts.append(ts)

        # Halaman berikutnya, sampai hasil terbaru pasti atau sumber habis.
        has_next, cursor = info['has_next'], info['cursor']
        complete, partial_note, last_ts = True, '', first_ts
        doc_id = current_doc_id()
        rediscovered = False
        pages = 1
        while has_next and cursor and not _enough(fresh, limit, last_ts):
            if cancel.is_set():
                raise Cancelled()
            if not info['lsd'] or not info['owner'] or pages > MAX_EXTRA_PAGES:
                complete = False
                partial_note = 'Facebook tidak memberi data untuk memuat halaman berikutnya.'
                break
            time.sleep(PAGE_DELAY)
            progress(f'Membaca halaman video {pages + 1}… {len(fresh)} video'
                     + (f', {skipped} sudah diunduh' if skipped else ''))
            try:
                res = fetch_next(http, owner=info['owner'], cursor=cursor, lsd=info['lsd'],
                                 doc_id=doc_id, referer=referer)
            except PageFeedError as exc:
                if exc.doc_id_problem and not rediscovered:
                    rediscovered = True
                    new_id = discover_doc_id(page, http, cancel, progress)
                    if new_id and new_id != doc_id:
                        doc_id = new_id
                        continue
                complete = False
                partial_note = (f'Facebook berhenti memberi halaman berikutnya ({exc}). '
                                'Daftar ini hasil sementara; coba lagi beberapa saat lagi.')
                break
            pages += 1
            last_ts = [n['ts'] for n in res['nodes'] if n['ts']]
            for n in res['nodes']:
                add(n['id'], n['ts'], n['title'])
            has_next, cursor = res['has_next'], res['cursor']

        # Lengkapi tanggal yang belum ada (umumnya hanya sedikit) agar urutan publikasi pasti.
        missing = [it for it in fresh if not it.timestamp]
        failed_detail = 0
        if missing:
            with new_ydl(base_ydl_opts(), self.key) as ydl:
                for n, it in enumerate(missing, 1):
                    if cancel.is_set():
                        raise Cancelled()
                    progress(f'Membaca tanggal video {n}/{len(missing)}…')
                    try:
                        d = ydl.extract_info(it.url, download=False, process=False)
                        if d.get('timestamp'):
                            it.timestamp = float(d['timestamp'])
                        if not it.title and d.get('title'):
                            it.title = clean_title(d['title'])
                    except Exception:  # noqa: BLE001
                        failed_detail += 1
        for it in fresh:
            it.title = clean_title(it.title)
        chosen = take_newest(fresh, limit)

        notes = [partial_note] if partial_note else []
        if failed_detail:
            notes.append(f'Tanggal {failed_detail} video tidak terbaca; video tersebut diletakkan di akhir.')
        if skipped:
            notes.append(skipped_note(skipped))
        notes.append('Reels hanya ikut bila tampil di tab Video.')
        empty = ''
        if not chosen:
            empty = (all_downloaded_reason(skipped) if skipped and complete
                     else 'Pembacaan Facebook terhenti sebelum ada video yang bisa diunduh.')
        return SearchResult(platform=self.key, source_name=name, source_kind='page', requested=limit,
                            items=chosen, order_label='Terbaru menurut tanggal publikasi',
                            complete=complete, note=' '.join(notes), empty_reason=empty,
                            retryable=not complete)

    def download(self, item: VideoItem, tmp_dir: Path, on_progress: FileProgressFn,
                 cancel: threading.Event) -> Path:
        return ytdlp_download(url=item.url, info_dict=None, key=item.id, tmp_dir=tmp_dir,
                              on_progress=on_progress, cancel=cancel, cookie_platform=self.key, item=item)
