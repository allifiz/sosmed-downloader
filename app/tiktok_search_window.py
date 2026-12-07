"""Pencarian kata kunci TikTok lewat WebView2 (proses terpisah).

    PengunduhVideo.exe --tiktok-search <berkas_tugas.json>

Berkas tugas: {"keyword": "...", "target": n, "status_file": "...", "stop_file": "..."}.
Pengumpulan berhenti bila hasil habis, `target` video terkumpul, atau proses utama
membuat `stop_file` (proses utama yang tahu video mana yang sudah diunduh).

yt-dlp tidak punya pencarian kata kunci TikTok (ekstraktor hashtag-nya rusak) dan
permintaan pencarian web TikTok bertanda tangan khusus. Karena itu halaman
pencarian dibuka di mesin browser milik aplikasi, digulir seperti pengguna biasa,
lalu tautan video pada kartu hasil dibaca. Jendela diletakkan di luar layar (jendela
tersembunyi tidak memuat hasil lanjutan) dan dipindah ke layar bila TikTok
meminta verifikasi.

Berkas status (JSON) diperbarui berkala:
    {"status": "running"|"captcha"|"done"|"error", "count": n, "items": [...], "message": "..."}
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
import urllib.parse
from pathlib import Path

from .core import session

log = logging.getLogger('downloader')

LOAD_TIMEOUT = 25        # detik menunggu kartu hasil pertama
CAPTCHA_TIMEOUT = 180    # detik menunggu pengguna menyelesaikan verifikasi
TOTAL_TIMEOUT = 420
SCROLL_PAUSE = 2.2
MAX_STALE = 5            # putaran gulir tanpa hasil baru sebelum dianggap habis

JS_STATE = r"""
(() => {
  const items = [];
  document.querySelectorAll('[data-e2e="search_video-item"]').forEach(card => {
    const a = card.querySelector('a[href*="/video/"], a[href*="/photo/"]');
    if (!a) return;
    const box = card.closest('[class*="DivItemContainer"]') || card.parentElement || card;
    const desc = box.querySelector('[data-e2e="search-card-video-caption"]');
    const user = box.querySelector('[data-e2e="search-card-user-unique-id"]');
    items.push({href: a.href, desc: desc ? desc.textContent : '', user: user ? user.textContent : ''});
  });
  const visible = el => { if (!el) return false; const r = el.getBoundingClientRect();
    return r.width > 80 && r.height > 80 && getComputedStyle(el).visibility !== 'hidden'; };
  const captcha = [...document.querySelectorAll('#captcha-verify-container-main-page, [id*="captcha_container"], .captcha-verify-container, [class*="captcha_verify"]')].some(visible);
  const login = !!document.querySelector('[data-e2e="login-modal"], #loginContainer, [class*="LoginModal"]');
  const empty = !!document.querySelector('[data-e2e="search-error-container"], [class*="DivNoResult"]');
  const retry = [...document.querySelectorAll('button')].some(b => /^(try again|coba lagi)$/i.test(b.textContent.trim()));
  return JSON.stringify({items, captcha, login, empty, retry});
})()
"""
JS_RETRY = r"""
(() => { const b = [...document.querySelectorAll('button')].find(b => /^(try again|coba lagi)$/i.test(b.textContent.trim()));
  if (b) b.click(); return !!b; })()
"""
MAX_RETRY_CLICKS = 3
JS_DIAG = r"""
(() => JSON.stringify({url: location.href, title: document.title,
  caps: [...document.querySelectorAll('[id*="captcha"], [class*="captcha"], iframe')].slice(0, 8).map(e => {
    const r = e.getBoundingClientRect(); return e.tagName + '#' + e.id + '.' + String(e.className).slice(0, 40) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height); }),
  text: document.body ? document.body.innerText.slice(0, 300) : ''}))()
"""
JS_SCROLL = r"""
(() => { const it = document.querySelectorAll('[data-e2e="search_video-item"]');
  if (it.length) it[it.length - 1].scrollIntoView({block: 'end'}); window.scrollBy(0, 2000); })()
"""


def _write(path: Path, data: dict) -> None:
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    os.replace(tmp, path)


def video_id(href: str) -> str | None:
    m = re.search(r'/video/(\d+)', href)
    return m.group(1) if m else None


def run(status_file: str, target: int, keyword: str, stop_file: str = '') -> int:
    import webview

    stop = Path(stop_file) if stop_file else None
    out = Path(status_file)
    url = 'https://www.tiktok.com/search/video?q=' + urllib.parse.quote(keyword)
    profile = session.webview_profile('tiktok')
    profile.mkdir(parents=True, exist_ok=True)
    state = {'status': 'running', 'count': 0, 'items': [], 'message': ''}
    _write(out, state)
    window = webview.create_window(f'Pencarian TikTok — {keyword}', url, width=1100, height=850,
                                   x=-3000, y=40)

    def collect():
        seen: dict[str, dict] = {}
        start = time.time()
        stale = 0
        retries = 0
        load_deadline = start + LOAD_TIMEOUT
        on_screen = False
        try:
            while time.time() - start < TOTAL_TIMEOUT:
                if stop is not None and stop.exists():
                    break
                try:
                    d = json.loads(window.evaluate_js(JS_STATE) or '{}')
                except Exception:
                    d = {}
                if d.get('captcha') and not d.get('items'):
                    if not on_screen:
                        window.move(120, 80)
                        window.restore()
                        on_screen = True
                    state.update(status='captcha', message='TikTok meminta verifikasi. Selesaikan di jendela '
                                                           'TikTok yang muncul.')
                    _write(out, state)
                    if time.time() - start > CAPTCHA_TIMEOUT:
                        state.update(status='error', message='Verifikasi TikTok tidak diselesaikan.')
                        break
                    time.sleep(2)
                    continue
                if on_screen:
                    window.move(-3000, 40)
                    on_screen = False
                before = len(seen)
                for it in d.get('items') or []:
                    href = it['href'].split('?')[0]
                    seen.setdefault(href, {'href': href, 'desc': (it.get('desc') or '').strip(),
                                           'user': (it.get('user') or '').strip()})
                if not seen:
                    if d.get('empty'):
                        state.update(status='done', message='Tidak ada hasil untuk kata kunci ini.')
                        break
                    if d.get('retry') and retries < MAX_RETRY_CLICKS and time.time() > start + 6 * (retries + 1):
                        retries += 1          # "Something went wrong — Try again" dari server TikTok
                        window.evaluate_js(JS_RETRY)
                        load_deadline = max(load_deadline, time.time() + 12)
                        time.sleep(3)
                        continue
                    if time.time() > load_deadline:
                        try:
                            log.info('pencarian tiktok tanpa hasil: %s', window.evaluate_js(JS_DIAG))
                        except Exception:
                            pass
                        msg = ('TikTok meminta login untuk pencarian. Tautkan akun TikTok, lalu coba lagi.'
                               if d.get('login') or not session.load('tiktok')
                               else 'Hasil pencarian TikTok tidak termuat. Coba lagi beberapa saat lagi.')
                        state.update(status='error', message=msg)
                        break
                    time.sleep(1.5)
                    continue
                fresh = sum(1 for h in seen if video_id(h))
                state.update(status='running', count=fresh, items=list(seen.values()))
                _write(out, state)
                if fresh >= target:
                    break
                stale = stale + 1 if len(seen) == before else 0
                if stale >= MAX_STALE:
                    break           # hasil habis
                window.evaluate_js(JS_SCROLL)
                time.sleep(SCROLL_PAUSE)
            else:
                if not seen:
                    state.update(status='error', message='Pencarian TikTok melewati batas waktu.')
            if state['status'] in ('running', 'captcha'):
                state.update(status='done')
            state.update(items=list(seen.values()))
        except Exception as exc:  # noqa: BLE001
            log.exception('pencarian tiktok gagal')
            state.update(status='error', message=f'Pencarian gagal: {exc}', items=list(seen.values()))
        _write(out, state)
        window.destroy()

    webview.start(collect, private_mode=False, storage_path=str(profile))
    return 0 if state['status'] == 'done' else 1


def main(argv: list[str]) -> int:
    job: dict = {}
    try:
        job = json.loads(Path(argv[0]).read_text(encoding='utf-8'))
        return run(job['status_file'], int(job['target']), job['keyword'], job.get('stop_file') or '')
    except Exception:
        log.exception('jendela pencarian gagal')
        try:
            _write(Path(job.get('status_file') or argv[0] + '.status'), {'status': 'error', 'count': 0, 'items': [],
                                   'message': 'Jendela pencarian gagal berjalan (WebView2).'})
        except Exception:
            pass
        return 1
