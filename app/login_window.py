"""Jendela login (WebView2) yang dijalankan sebagai proses terpisah.

    PengunduhVideo.exe --login facebook|tiktok|pinterest

Kode keluar: 0 = berhasil tertaut, 2 = jendela ditutup sebelum login, 1 = galat.
"""
from __future__ import annotations

import logging
import sys
import threading
import time
from email.utils import parsedate_to_datetime

from .core import session
from .core.models import PLATFORM_FOLDER

log = logging.getLogger('downloader')
TITLES = {'facebook': 'Facebook', 'tiktok': 'TikTok', 'pinterest': 'Pinterest'}


def _to_dicts(simple_cookies) -> list[dict]:
    out = []
    for sc in simple_cookies or []:
        for name, m in sc.items():
            exp = None
            if m['expires']:
                try:
                    exp = int(parsedate_to_datetime(m['expires']).timestamp())
                except Exception:
                    exp = None
            out.append({'name': name, 'value': m.value, 'domain': m['domain'], 'path': m['path'] or '/',
                        'expires': exp, 'secure': bool(m['secure']), 'httponly': bool(m['httponly'])})
    return out


def run(platform: str) -> int:
    import webview

    if platform not in PLATFORM_FOLDER:
        return 1
    result = {'ok': False}
    profile = session.webview_profile(platform)
    profile.mkdir(parents=True, exist_ok=True)
    window = webview.create_window(
        f'Tautkan akun {TITLES[platform]} — Pengunduh Video', session.LOGIN_URL[platform],
        width=520, height=760, resizable=True)

    def watch():
        # Tunggu sampai cookie login muncul, lalu simpan sesi dan tutup jendela.
        closed = threading.Event()
        window.events.closed += closed.set
        while not closed.is_set():
            try:
                cookies = _to_dicts(window.get_cookies())
            except Exception:
                cookies = []
            if session.is_logged_in(platform, cookies):
                time.sleep(2.5)  # biarkan cookie pelengkap ikut tersetel
                try:
                    cookies = _to_dicts(window.get_cookies()) or cookies
                    url = window.get_current_url() or ''
                    if session.DOMAIN[platform] in url and session.HOME_URL[platform] not in url:
                        window.load_url(session.HOME_URL[platform])
                        time.sleep(3)
                        cookies = _to_dicts(window.get_cookies()) or cookies
                except Exception:
                    pass
                session.save(platform, cookies)
                result['ok'] = True
                window.destroy()
                return
            closed.wait(1.5)

    webview.start(watch, private_mode=False, storage_path=str(profile))
    return 0 if result['ok'] else 2


def main(argv: list[str]) -> int:
    try:
        return run(argv[0] if argv else '')
    except Exception:
        log.exception('jendela login gagal')
        return 1
