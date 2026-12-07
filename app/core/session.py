"""Sesi akun yang ditautkan lewat jendela login di dalam aplikasi.

Cookie disimpan terenkripsi dengan Windows DPAPI (hanya bisa dibuka oleh akun
Windows yang sama) dan dimuat langsung ke memori yt-dlp / requests / curl_cffi.
"""
from __future__ import annotations

import ctypes
import http.cookiejar
import json
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

from .models import PLATFORM_FACEBOOK, PLATFORM_PINTEREST, PLATFORM_TIKTOK

LOGIN_URL = {
    PLATFORM_FACEBOOK: 'https://www.facebook.com/login/',
    PLATFORM_TIKTOK: 'https://www.tiktok.com/login',
    PLATFORM_PINTEREST: 'https://www.pinterest.com/login/',
}
HOME_URL = {
    PLATFORM_FACEBOOK: 'https://www.facebook.com/',
    PLATFORM_TIKTOK: 'https://www.tiktok.com/',
    PLATFORM_PINTEREST: 'https://www.pinterest.com/',
}
DOMAIN = {
    PLATFORM_FACEBOOK: 'facebook.com',
    PLATFORM_TIKTOK: 'tiktok.com',
    PLATFORM_PINTEREST: 'pinterest.com',
}


def is_logged_in(platform: str, cookies: list[dict]) -> bool:
    names = {c['name']: c.get('value', '') for c in cookies if DOMAIN[platform] in (c.get('domain') or '')}
    if platform == PLATFORM_FACEBOOK:
        return bool(names.get('c_user')) and bool(names.get('xs'))
    if platform == PLATFORM_TIKTOK:
        return bool(names.get('sessionid'))
    if platform == PLATFORM_PINTEREST:
        return names.get('_auth') == '1' and bool(names.get('_pinterest_sess'))
    return False


def account_hint(platform: str, cookies: list[dict]) -> str:
    for c in cookies:
        if platform == PLATFORM_FACEBOOK and c['name'] == 'c_user':
            return f'ID {c["value"]}'
    return ''


# ------------------------------------------------------------------ lokasi
def data_dir() -> Path:
    d = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'PengunduhVideo'
    d.mkdir(parents=True, exist_ok=True)
    return d


def session_file(platform: str) -> Path:
    d = data_dir() / 'sesi'
    d.mkdir(parents=True, exist_ok=True)
    return d / f'{platform}.bin'


def webview_profile(platform: str) -> Path:
    return data_dir() / 'webview' / platform


# ------------------------------------------------------------------ DPAPI
class _Blob(ctypes.Structure):
    _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    if sys.platform != 'win32':  # pragma: no cover - aplikasi ditujukan untuk Windows
        return data
    buf = ctypes.create_string_buffer(data, len(data))
    src = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = _Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(src), None, None, None, None, 0x01, ctypes.byref(out))  # UI_FORBIDDEN
    if not ok:
        raise OSError('DPAPI gagal')
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


# ---------------------------------------------------------- simpan / muat
def save(platform: str, cookies: list[dict]) -> None:
    keep = [c for c in cookies if DOMAIN[platform] in (c.get('domain') or '')]
    payload = json.dumps({'saved_at': time.time(), 'hint': account_hint(platform, keep),
                          'cookies': keep}).encode('utf-8')
    tmp = session_file(platform).with_suffix('.tmp')
    tmp.write_bytes(_dpapi(payload, True))
    os.replace(tmp, session_file(platform))


def load(platform: str) -> dict | None:
    f = session_file(platform)
    if not f.is_file():
        return None
    try:
        data = json.loads(_dpapi(f.read_bytes(), False).decode('utf-8'))
    except Exception:
        return None
    if not is_logged_in(platform, data.get('cookies') or []):
        return None
    return data


def cookies(platform: str) -> list[dict]:
    data = load(platform)
    return (data or {}).get('cookies') or []


def disconnect(platform: str) -> None:
    """Hapus sesi tersimpan dan profil jendela login (agar benar-benar keluar)."""
    try:
        session_file(platform).unlink()
    except FileNotFoundError:
        pass
    shutil.rmtree(webview_profile(platform), ignore_errors=True)


def mark_expired(platform: str) -> None:
    try:
        session_file(platform).unlink()
    except FileNotFoundError:
        pass


# --------------------------------------------------------- pemakai cookie
# TikTok menolak (HTTP 403) bila cookie perangkat dari jendela login (msToken, ttwid,
# tt_chain_token, s_v_web_id, ...) dikirim bersama sidik jari browser tiruan yt-dlp.
# Hanya cookie autentikasi inti yang dikirim (diuji 7 Des 2026).
TIKTOK_AUTH = {'sessionid', 'sessionid_ss', 'sid_tt', 'sid_guard', 'uid_tt', 'uid_tt_ss',
               'sid_ucp_v1', 'ssid_ucp_v1'}


def usable_cookies(platform: str) -> list[dict]:
    items = cookies(platform)
    if platform == PLATFORM_TIKTOK:
        items = [c for c in items if c['name'] in TIKTOK_AUTH]
    return items


def to_cookiejar_items(platform: str) -> list[http.cookiejar.Cookie]:
    out = []
    for c in usable_cookies(platform):
        domain = c.get('domain') or ''
        out.append(http.cookiejar.Cookie(
            0, c['name'], c.get('value', ''), None, False, domain, True, domain.startswith('.'),
            c.get('path') or '/', True, bool(c.get('secure')), c.get('expires') or None, False,
            None, None, {'HttpOnly': ''} if c.get('httponly') else {}))
    return out


def apply_to_jar(jar, platform: str) -> bool:
    items = to_cookiejar_items(platform)
    for ck in items:
        jar.set_cookie(ck)
    return bool(items)


def cookie_dict(platform: str) -> dict[str, str]:
    return {c['name']: c.get('value', '') for c in usable_cookies(platform)}


# --------------------------------------------------------- jendela login
def launch_helper(*args: str) -> subprocess.Popen:
    """Jalankan aplikasi ini sebagai proses pembantu (jendela WebView2 terpisah)."""
    if getattr(sys, 'frozen', False):
        cmd = [sys.executable, *args]
    else:
        cmd = [sys.executable, '-m', 'app', *args]
    flags = 0x08000000 if sys.platform == 'win32' else 0  # CREATE_NO_WINDOW
    return subprocess.Popen(cmd, creationflags=flags, cwd=str(Path(__file__).resolve().parents[2]))


def launch_login(platform: str) -> subprocess.Popen:
    return launch_helper('--login', platform)
