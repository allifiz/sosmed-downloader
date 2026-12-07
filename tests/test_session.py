"""Sesi akun tertaut: penyimpanan terenkripsi, deteksi login, dan tombol akun di UI."""
from __future__ import annotations

import http.cookiejar

import pytest

from app.core import session
from conftest import wait
from test_ui import FakePlatform

FB = [{'name': 'c_user', 'value': '1000123', 'domain': '.facebook.com', 'path': '/', 'expires': 2_000_000_000,
       'secure': True, 'httponly': False},
      {'name': 'xs', 'value': 'rahasia', 'domain': '.facebook.com', 'path': '/', 'expires': None,
       'secure': True, 'httponly': True},
      {'name': 'lain', 'value': 'x', 'domain': '.contoh.com', 'path': '/'}]


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))


def test_login_detection_per_platform():
    assert session.is_logged_in('facebook', FB)
    assert not session.is_logged_in('facebook', FB[:1])
    assert session.is_logged_in('tiktok', [{'name': 'sessionid', 'value': 'a', 'domain': '.tiktok.com'}])
    assert not session.is_logged_in('pinterest', [{'name': '_auth', 'value': '0', 'domain': '.pinterest.com'},
                                                  {'name': '_pinterest_sess', 'value': 'a', 'domain': '.pinterest.com'}])
    assert session.is_logged_in('pinterest', [{'name': '_auth', 'value': '1', 'domain': '.pinterest.com'},
                                              {'name': '_pinterest_sess', 'value': 'a', 'domain': '.pinterest.com'}])


def test_saved_encrypted_and_only_platform_cookies(tmp_path):
    session.save('facebook', FB)
    raw = session.session_file('facebook').read_bytes()
    assert b'rahasia' not in raw and b'c_user' not in raw          # terenkripsi DPAPI
    data = session.load('facebook')
    assert data['hint'] == 'ID 1000123'
    assert {c['name'] for c in data['cookies']} == {'c_user', 'xs'}   # cookie domain lain dibuang
    assert session.cookie_dict('facebook') == {'c_user': '1000123', 'xs': 'rahasia'}


def test_cookiejar_and_disconnect():
    session.save('facebook', FB)
    session.webview_profile('facebook').mkdir(parents=True)
    jar = http.cookiejar.CookieJar()
    assert session.apply_to_jar(jar, 'facebook')
    assert {c.name for c in jar} == {'c_user', 'xs'}
    session.disconnect('facebook')
    assert session.load('facebook') is None
    assert not session.webview_profile('facebook').exists()
    assert session.apply_to_jar(http.cookiejar.CookieJar(), 'facebook') is False


def test_corrupt_or_logged_out_session_ignored():
    session.session_file('tiktok').write_bytes(b'bukan data dpapi')
    assert session.load('tiktok') is None
    session.save('tiktok', [{'name': 'ttwid', 'value': 'x', 'domain': '.tiktok.com'}])  # tanpa sessionid
    assert session.load('tiktok') is None


class FakeProc:
    def __init__(self, code, on_finish=None):
        self.code, self.on_finish, self.polls = code, on_finish, 0

    def poll(self):
        self.polls += 1
        if self.polls < 2:
            return None
        if self.on_finish:
            self.on_finish(); self.on_finish = None
        return self.code

    def terminate(self):
        self.code = -1


def test_ui_link_and_disconnect(make_ctl, monkeypatch):
    ctl = make_ctl(FakePlatform())
    acc = ctl.open_form('facebook')['account']
    assert (acc['linked'], acc['label']) == (False, 'Belum tertaut')
    assert 'akun cadangan' in acc['warning']
    # Jendela login ditutup tanpa login
    monkeypatch.setattr(session, "launch_login", lambda p: FakeProc(2))
    ctl.link_account('facebook')
    wait(lambda: 'ditutup sebelum login' in ctl.snapshot()['account']['message'])
    assert ctl.snapshot()['account']['error']
    # Login berhasil
    monkeypatch.setattr(session, "launch_login", lambda p: FakeProc(0, lambda: session.save("facebook", FB)))
    assert ctl.link_account('facebook')['account']['logging_in']
    wait(lambda: 'berhasil ditautkan' in ctl.snapshot()['account']['message'])
    acc = ctl.snapshot()['account']
    assert acc['linked'] and acc['label'].startswith('Tertaut (ID 1000123)')
    ctl.disconnect('facebook')
    assert session.load('facebook') is None and not ctl.snapshot()['account']['linked']


def test_tiktok_sends_only_core_auth_cookies():
    session.save('tiktok', [{'name': n, 'value': 'v', 'domain': '.tiktok.com', 'path': '/'}
                            for n in ('sessionid', 'sid_tt', 'uid_tt', 'msToken', 'ttwid', 'tt_chain_token')])
    jar = http.cookiejar.CookieJar()
    session.apply_to_jar(jar, 'tiktok')
    assert {c.name for c in jar} == {'sessionid', 'sid_tt', 'uid_tt'}
    assert session.load('tiktok') is not None                      # sesi lengkap tetap tersimpan
