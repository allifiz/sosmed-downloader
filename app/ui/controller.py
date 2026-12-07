"""Logika layar aplikasi, terpisah dari tampilan.

Tampilan (HTML di WebView2, lihat webapp.py) hanya membaca `snapshot()` dan memanggil
aksi di sini. Semua aksi aman dipanggil dari thread mana pun.

Alur layar: home -> form -> (preview) -> progress -> done
- Facebook/Pinterest: form -> preview (periksa daftar) -> progress -> done
- TikTok: form -> progress -> done (daftar dibekukan saat pencarian selesai)
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime
from pathlib import Path

from .. import __version__
from ..core import session
from ..core.downloader import Summary, run_downloads
from ..core.limits import CUSTOM, DEFAULT_PRESET, InvalidLimit, resolve_limit
from ..core.models import (PLATFORM_FACEBOOK, PLATFORM_FOLDER, PLATFORM_PINTEREST, PLATFORM_TIKTOK,
                           ST_DONE, ST_DOWNLOADING, ST_EXISTS, ST_FAILED, ST_PENDING, Cancelled,
                           ParsedSource, SearchResult, SourceError, VideoItem)
from ..core.paths import default_download_dir, make_skip_factory, open_folder, source_dir
from ..core.urls import HINTS, KEYWORD_HINT, InvalidLink, parse_keyword, parse_source
from ..platforms import get_platform

log = logging.getLogger('downloader')

PLATFORMS = (PLATFORM_FACEBOOK, PLATFORM_PINTEREST, PLATFORM_TIKTOK)
PLATFORM_NAME = {PLATFORM_FACEBOOK: 'Facebook', PLATFORM_PINTEREST: 'Pinterest', PLATFORM_TIKTOK: 'TikTok'}
PLATFORM_SUB = {PLATFORM_FACEBOOK: 'Fanspage Facebook', PLATFORM_PINTEREST: 'Profil atau board',
                PLATFORM_TIKTOK: 'Profil publik atau kata kunci'}
FIELD_LABEL = {PLATFORM_FACEBOOK: 'Link fanspage Facebook', PLATFORM_PINTEREST: 'Link profil atau board Pinterest',
               PLATFORM_TIKTOK: 'Link profil TikTok publik'}
PLACEHOLDER = {PLATFORM_FACEBOOK: 'https://www.facebook.com/NamaFanspage',
               PLATFORM_PINTEREST: 'https://www.pinterest.com/nama/board/',
               PLATFORM_TIKTOK: 'https://www.tiktok.com/@nama'}
ACCOUNT_BENEFIT = {
    PLATFORM_FACEBOOK: 'Opsional. Login membantu membuka video yang hanya terlihat oleh pengguna yang login.',
    PLATFORM_PINTEREST: 'Opsional. Login membuka board rahasia milik Anda atau yang dibagikan ke Anda.',
    PLATFORM_TIKTOK: 'Opsional. Login membantu membaca akun privat dan mengurangi captcha pada pencarian.',
}
LINK_WARNING = (
    'Aplikasi akan membuka jendela login {name}. Login dilakukan langsung di situs {name}; '
    'kata sandi tidak disimpan oleh aplikasi, hanya sesi login yang disimpan terenkripsi di komputer ini.\n\n'
    'Perhatian: mengunduh secara otomatis dengan akun yang login bisa dianggap melanggar ketentuan {name} '
    'dan dapat memicu pemeriksaan keamanan atau pembatasan akun. Sebaiknya gunakan akun cadangan.')
BULAN = ('Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des')
RECENT_MAX = 5


# ------------------------------------------------------------------ pengaturan
def settings_path() -> Path:
    base = Path(os.environ.get('APPDATA') or Path.home()) / 'PengunduhVideo'
    base.mkdir(parents=True, exist_ok=True)
    return base / 'settings.json'


def load_settings() -> dict:
    try:
        return json.loads(settings_path().read_text(encoding='utf-8'))
    except Exception:
        return {}


def save_settings(data: dict) -> None:
    try:
        settings_path().write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    except Exception:
        pass


# ------------------------------------------------------------------ format
def tanggal(ts: float | None) -> str:
    if not ts:
        return '—'
    d = datetime.fromtimestamp(ts)
    return f'{d.day} {BULAN[d.month - 1]} {d.year}'


def detect_label(src: ParsedSource) -> tuple[str, str]:
    """(jenis terdeteksi, nama sumber) untuk baris di bawah kolom link."""
    if src.kind == 'board':
        return 'Board terdeteksi', src.board.replace('-', ' ').strip().capitalize() or src.board
    if src.kind == 'profile':
        return 'Profil terdeteksi', src.username
    if src.kind == 'tiktok_profile':
        return 'Profil publik terdeteksi', f'@{src.username}'
    if src.kind == 'tiktok_search':
        return 'Kata kunci', f'“{src.username}”'
    return 'Fanspage terdeteksi', src.username


def default_form(platform: str = '', folder: str = '') -> dict:
    return {'link': '', 'mode': 'profile', 'limit': str(DEFAULT_PRESET), 'custom': '',
            'only_new': False, 'folder': folder}


class Controller:
    def __init__(self, settings: dict | None = None):
        self.lock = threading.RLock()
        self.settings = load_settings() if settings is None else settings
        self.version = 0
        self.view = 'home'
        self.platform = PLATFORM_FACEBOOK
        self.form = default_form(folder=self._folder_setting())
        self.searching = False
        self.status = {'text': '', 'kind': ''}
        self.can_retry = False
        self.result: SearchResult | None = None
        self.target_folder: Path | None = None
        self.dl_items: list[VideoItem] = []
        self.dl_running = False
        self.dl_total = {'processed': 0, 'total': 0, 'current': ''}
        self.dl_cancelled = False
        self.dl_error = ''
        self.cancel = threading.Event()
        self.worker: threading.Thread | None = None
        self.platform_obj = None
        self.login: dict | None = None             # {'platform', 'proc'}
        self.account_msg: dict[str, tuple[str, bool]] = {}

    # ------------------------------------------------------------ bantuan
    def _folder_setting(self) -> str:
        return self.settings.get('folder') or str(default_download_dir())

    def _bump(self) -> None:
        self.version += 1

    def busy(self) -> bool:
        return self.worker is not None and self.worker.is_alive()

    # ------------------------------------------------------------ navigasi
    def go_home(self) -> dict:
        with self.lock:
            if not self.busy():
                self.view = 'home'
                self._bump()
            return self.snapshot()

    def open_form(self, platform: str, keep: bool = False) -> dict:
        with self.lock:
            if self.busy() or platform not in PLATFORMS:
                return self.snapshot()
            if not keep or platform != self.platform:
                self.form = default_form(folder=self._folder_setting())
            self.platform = platform
            self.view = 'form'
            self.status = {'text': '', 'kind': ''}
            self.can_retry = False
            self._bump()
            return self.snapshot()

    def back_to_form(self) -> dict:
        return self.open_form(self.platform, keep=True)

    # ------------------------------------------------------------ validasi
    def _source(self, form: dict) -> ParsedSource:
        if self.platform == PLATFORM_TIKTOK and form.get('mode') == 'keyword':
            return parse_keyword(form.get('link', ''))
        return parse_source(self.platform, form.get('link', ''))

    def check(self, form: dict | None = None) -> dict:
        """Validasi langsung untuk form (tanpa efek selain menyimpan isian)."""
        with self.lock:
            if form is not None:
                self.form.update({k: v for k, v in form.items() if k in self.form})
            f = self.form
            keyword = self.platform == PLATFORM_TIKTOK and f['mode'] == 'keyword'
            link = {'state': 'empty', 'text': self._hint(keyword), 'kind': '', 'name': ''}
            src = None
            if f['link'].strip():
                try:
                    src = self._source(f)
                    kind, name = detect_label(src)
                    link = {'state': 'ok', 'text': '', 'kind': kind, 'name': name}
                except InvalidLink as e:
                    link = {'state': 'error', 'text': e.message, 'kind': '', 'name': ''}
            try:
                n = resolve_limit(f['limit'], f['custom'])
                limit = {'ok': True, 'value': n, 'error': ''}
            except InvalidLimit as e:
                n = None
                limit = {'ok': False, 'value': None, 'error': e.message}
            folder = f['folder'].strip()
            jumlah = (f'{n} video' if keyword else f'{n} video terbaru') if n else '—'
            return {
                'link': link, 'limit': limit,
                'summary': {'source': link['name'] if src else 'Periksa link' if link['state'] == 'error' else '—',
                            'jumlah': jumlah, 'folder': self._folder_short(folder)},
                'ready': bool(src) and limit['ok'] and bool(folder),
            }

    def _hint(self, keyword: bool) -> str:
        if not keyword:
            return HINTS[self.platform]
        hint = KEYWORD_HINT + '. Hasil mengikuti urutan pencarian TikTok.'
        if not session.load(PLATFORM_TIKTOK):
            hint += (' Disarankan menautkan akun TikTok: tanpa login, TikTok sering meminta verifikasi '
                     '(captcha) yang harus diselesaikan sendiri di jendela yang muncul.')
        return hint

    def _folder_short(self, folder: str) -> str:
        name = PLATFORM_NAME[self.platform]
        if not folder:
            return 'Belum dipilih'
        try:
            if Path(folder).resolve() == default_download_dir().resolve():
                return f'Unduhan / {name}'
        except OSError:
            pass
        return f'{folder.rstrip(chr(92) + "/")} / {name}'

    def set_folder(self, folder: str) -> dict:
        with self.lock:
            if folder:
                self.form['folder'] = os.path.normpath(folder)
                self._bump()
            return self.snapshot()

    # ------------------------------------------------------------ pencarian
    def submit(self, form: dict | None = None) -> dict:
        with self.lock:
            if self.busy():
                return self.snapshot()
            chk = self.check(form)
            if not chk['ready']:
                if chk['link']['state'] != 'ok':
                    self.status = {'text': chk['link']['text'] if chk['link']['state'] == 'error'
                                   else 'Isi kolom link terlebih dahulu.', 'kind': 'error'}
                elif not chk['limit']['ok']:
                    self.status = {'text': chk['limit']['error'], 'kind': 'error'}
                else:
                    self.status = {'text': 'Pilih folder tujuan terlebih dahulu.', 'kind': 'error'}
                self.can_retry = False
                self._bump()
                return self.snapshot()
            src = self._source(self.form)
            limit = chk['limit']['value']
            folder = self.form['folder'].strip()
            self.settings['folder'] = folder
            save_settings(self.settings)
            self.search_ctx = {'src': src, 'limit': limit, 'folder': Path(folder)}
            self.platform_obj = get_platform(self.platform)
            skip_factory = make_skip_factory(folder, self.platform) if self.form['only_new'] else None
            self.searching = True
            self.can_retry = False
            self.status = {'text': 'Mencari video…', 'kind': 'busy'}
            self.cancel.clear()
            platform = self.platform_obj
            self._bump()

            def progress(msg: str) -> None:
                with self.lock:
                    self.status = {'text': msg, 'kind': 'busy'}
                    self._bump()

            def work():
                try:
                    res = platform.search(src, limit, progress, self.cancel, skip_factory)
                    self._search_done(res)
                except Cancelled:
                    self._search_failed('Pencarian dibatalkan.', False, 'muted')
                except SourceError as e:
                    self._search_failed(e.message, e.retryable)
                except Exception as e:  # noqa: BLE001
                    log.exception('pencarian gagal')
                    self._search_failed(f'Terjadi kesalahan tak terduga: {e}', True)

            self.worker = threading.Thread(target=work, daemon=True)
            self.worker.start()
            return self.snapshot()

    def _search_failed(self, message: str, retryable: bool, kind: str = 'error') -> None:
        with self.lock:
            self.searching = False
            self.status = {'text': message, 'kind': kind}
            self.can_retry = retryable
            self._bump()

    def _search_done(self, res: SearchResult) -> None:
        with self.lock:
            self.searching = False
            self.status = {'text': '', 'kind': ''}
            self.result = res
            self.target_folder = source_dir(self.search_ctx['folder'], res.platform, res.source_name)
            self.dl_items = []
            self.dl_cancelled = False
            self.dl_error = ''
            self.dl_total = {'processed': 0, 'total': 0, 'current': ''}
            autostart = res.platform == PLATFORM_TIKTOK and bool(res.items)
            self.view = 'preview'
            if autostart:
                self.view, self.dl_running = 'progress', True
                self.dl_items = list(res.items)
                self.dl_total = {'processed': 0, 'total': len(res.items), 'current': ''}
            self._bump()
        if autostart:
            # Pekerja pencarian masih hidup sampai fungsi ini selesai; mulai unduhan di thread baru.
            threading.Thread(target=self._autostart, daemon=True).start()

    def _autostart(self) -> None:
        if self.worker is not None:
            self.worker.join(10)
        self.start_download()

    def retry_search(self) -> dict:
        self.open_form(self.platform, keep=True)
        return self.submit()

    def cancel_work(self) -> dict:
        self.cancel.set()
        return self.snapshot()

    # ------------------------------------------------------------ unduhan
    def start_download(self, items: list[VideoItem] | None = None) -> dict:
        with self.lock:
            if self.busy() or self.result is None:
                return self.snapshot()
            items = list(self.result.items if items is None else items)
            if not items:
                return self.snapshot()
            for it in items:
                it.status, it.progress, it.error = ST_PENDING, 0.0, ''
            self.dl_items = items
            self.dl_running = True
            self.dl_cancelled = False
            self.dl_error = ''
            self.dl_total = {'processed': 0, 'total': len(items), 'current': ''}
            self.cancel.clear()
            self.view = 'progress'
            platform, folder = self.platform_obj, self.target_folder
            self._bump()
            last: dict[int, tuple] = {}

            def emit(kind, data):
                if kind == 'progress':  # batasi frekuensi pembaruan
                    it = data['item']
                    key = (int(it.progress * 100), data.get('note'))
                    if last.get(id(it)) == key:
                        return
                    last[id(it)] = key
                    it.extra['_note'] = data.get('note') or ''
                with self.lock:
                    if kind == 'total':
                        self.dl_total = dict(data)
                    self._bump()

            def work():
                try:
                    summary = run_downloads(platform, items, folder, emit, self.cancel)
                except Exception as e:  # noqa: BLE001
                    log.exception('antrean gagal')
                    summary = Summary(failed=len(items))
                    with self.lock:
                        self.dl_error = f'Antrean berhenti: {e}'
                self._download_finished(summary)

            self.worker = threading.Thread(target=work, daemon=True)
            self.worker.start()
            return self.snapshot()

    def retry_failed(self) -> dict:
        with self.lock:
            failed = [it for it in (self.result.items if self.result else []) if it.status == ST_FAILED]
        return self.start_download(failed)

    def _download_finished(self, s: Summary) -> None:
        with self.lock:
            self.dl_running = False
            self.dl_cancelled = s.cancelled
            self.dl_total['processed'] = self.dl_total.get('total', 0) if not s.cancelled else \
                sum(it.status in (ST_DONE, ST_EXISTS, ST_FAILED) for it in self.dl_items)
            self.view = 'done'
            counts = self.counts()
            if self.result is not None and (counts['done'] or counts['exists']):
                self._remember(counts)
            self._bump()

    def counts(self) -> dict:
        items = self.result.items if self.result else []
        return {'done': sum(it.status == ST_DONE for it in items),
                'exists': sum(it.status == ST_EXISTS for it in items),
                'failed': sum(it.status == ST_FAILED for it in items)}

    def summary_text(self) -> str:
        c = self.counts()
        return f'Berhasil {c["done"]} · Sudah ada {c["exists"]} · Gagal {c["failed"]}'

    def _remember(self, counts: dict) -> None:
        rec = {'platform': self.result.platform, 'source': self.result.source_name, 'ts': time.time(),
               'count': counts['done'] + counts['exists'], 'folder': str(self.target_folder)}
        recent = [r for r in self.settings.get('recent') or [] if r.get('folder') != rec['folder']]
        self.settings['recent'] = [rec] + recent[:RECENT_MAX - 1]
        save_settings(self.settings)

    # ------------------------------------------------------------ folder
    def open_target(self) -> None:
        if self.target_folder:
            open_folder(self.target_folder)

    def open_downloads(self) -> None:
        open_folder(Path(self._folder_setting()))

    def open_recent(self, index: int) -> None:
        recent = self.settings.get('recent') or []
        if 0 <= index < len(recent):
            open_folder(Path(recent[index]['folder']))

    # ------------------------------------------------------------ akun
    def link_account(self, platform: str) -> dict:
        with self.lock:
            if self.login is not None:
                return self.snapshot()
            try:
                proc = session.launch_login(platform)
            except Exception as e:  # noqa: BLE001
                self.account_msg[platform] = (f'Jendela login gagal dibuka: {e}', True)
                self._bump()
                return self.snapshot()
            self.login = {'platform': platform, 'proc': proc}
            self.account_msg[platform] = (f'Silakan login di jendela {PLATFORM_NAME[platform]} yang terbuka. '
                                          'Jendela akan tertutup otomatis setelah login berhasil.', False)
            self._bump()
            return self.snapshot()

    def cancel_login(self) -> dict:
        with self.lock:
            if self.login and self.login['proc'].poll() is None:
                self.login['proc'].terminate()
            return self.snapshot()

    def poll_login(self) -> None:
        with self.lock:
            if self.login is None:
                return
            code = self.login['proc'].poll()
            if code is None:
                return
            p = self.login['platform']
            self.login = None
            if code == 0 and session.load(p):
                msg = ('Akun berhasil ditautkan. Pencarian dan unduhan berikutnya memakai akun ini.', False)
            elif code == 2:
                msg = ('Jendela login ditutup sebelum login selesai.', True)
            elif code == 1:
                msg = ('Jendela login gagal berjalan. Pastikan Microsoft Edge WebView2 Runtime terpasang, '
                       'lalu coba lagi.', True)
            else:
                msg = ('Login dibatalkan.', True)
            self.account_msg[p] = msg
            self._bump()

    def disconnect(self, platform: str) -> dict:
        with self.lock:
            session.disconnect(platform)
            self.account_msg[platform] = ('Akun diputuskan. Sesi login sudah dihapus dari komputer ini.', False)
            self._bump()
            return self.snapshot()

    def _account(self, platform: str) -> dict:
        data = session.load(platform)
        msg, err = self.account_msg.get(platform, (ACCOUNT_BENEFIT[platform], False))
        logging_in = bool(self.login and self.login['platform'] == platform)
        if data:
            since = datetime.fromtimestamp(data.get('saved_at') or 0).strftime('%d-%m-%Y')
            hint = f' ({data["hint"]})' if data.get('hint') else ''
            label = f'Tertaut{hint} · sejak {since}'
        else:
            label = 'Belum tertaut'
        return {'linked': bool(data), 'label': label, 'message': msg, 'error': err, 'logging_in': logging_in,
                'warning': LINK_WARNING.format(name=PLATFORM_NAME[platform])}

    # ------------------------------------------------------------ snapshot
    def _item(self, n: int, it: VideoItem) -> dict:
        note = it.extra.get('_note', '')
        if it.status == ST_DOWNLOADING:
            state = 'Menggabungkan…' if note == 'menggabungkan' else f'Mengunduh · {int(it.progress * 100)}%'
            sub = note.capitalize() if note and note not in ('menggabungkan', 'selesai') else 'Sedang mengunduh'
        elif it.status == ST_DONE:
            state, sub = 'Tersimpan', ''
        elif it.status == ST_EXISTS:
            state, sub = 'Sudah ada', 'File dengan ID ini sudah ada di folder tujuan'
        elif it.status == ST_FAILED:
            state, sub = 'Gagal', it.error
        else:
            state, sub = 'Menunggu', ''
        name = Path(it.filepath).name if it.filepath and it.status in (ST_DONE, ST_EXISTS) else ''
        return {'no': n, 'id': it.id, 'title': it.label if it.title else '(tanpa judul)', 'file': name,
                'date': tanggal(it.timestamp), 'status': it.status, 'state': state, 'sub': sub,
                'progress': it.progress}

    def snapshot(self) -> dict:
        self.poll_login()
        with self.lock:
            p = self.platform
            snap = {
                'version': self.version, 'view': self.view, 'platform': p, 'app_version': __version__,
                'platforms': [{'key': k, 'name': PLATFORM_NAME[k], 'sub': PLATFORM_SUB[k]} for k in PLATFORMS],
                'recent': [{'platform': r['platform'], 'name': PLATFORM_NAME.get(r['platform'], ''),
                            'source': r['source'], 'date': tanggal(r.get('ts')), 'count': r.get('count', 0)}
                           for r in (self.settings.get('recent') or [])[:3]],
                'busy': self.busy(),
            }
            if self.view == 'form':
                keyword = p == PLATFORM_TIKTOK and self.form['mode'] == 'keyword'
                snap['form'] = dict(self.form)
                snap['form_meta'] = {
                    'name': PLATFORM_NAME[p], 'sub': PLATFORM_SUB[p],
                    'field': 'Kata kunci pencarian TikTok' if keyword else FIELD_LABEL[p],
                    'placeholder': 'cewek joget' if keyword else PLACEHOLDER[p],
                    'limit_label': 'Jumlah video' if keyword else 'Jumlah video terbaru',
                    'action': 'Unduh video' if p == PLATFORM_TIKTOK else 'Cari video',
                    'modes': p == PLATFORM_TIKTOK,
                }
                snap['check'] = self.check()
                snap['searching'] = self.searching
                snap['status'] = dict(self.status)
                snap['can_retry'] = self.can_retry
                snap['account'] = self._account(p)
            elif self.view in ('preview', 'progress', 'done') and self.result is not None:
                res = self.result
                c = self.counts()
                snap['result'] = {
                    'source': res.source_name, 'platform_name': PLATFORM_NAME[res.platform],
                    'found': res.found_text if res.items else 'Tidak ada video yang bisa diunduh',
                    'order': res.order_label, 'note': res.note, 'empty': res.empty_reason if not res.items else '',
                    'retryable': (not res.complete and res.retryable) or (not res.items and res.retryable),
                    'n': len(res.items),
                    'items': [self._item(i, it) for i, it in enumerate(res.items, 1)],
                    'folder': str(self.target_folder or ''),
                }
                total = self.dl_total.get('total') or len(self.dl_items) or 1
                processed = self.dl_total.get('processed', 0)
                current = next((it for it in self.dl_items if it.status == ST_DOWNLOADING), None)
                frac = (processed + (current.progress if current else 0)) / total if self.dl_items else 0
                if self.view == 'done':
                    frac = processed / total
                snap['download'] = {
                    'running': self.dl_running, 'cancelled': self.dl_cancelled, 'error': self.dl_error,
                    'processed': processed, 'total': total, 'fraction': min(1.0, frac),
                    'current': current.label if current else '',
                    'counts': c, 'summary': self.summary_text(),
                    'ids': [it.id for it in self.dl_items],
                }
            return snap
