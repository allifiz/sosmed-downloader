"""Pencarian kata kunci TikTok dengan jendela pencarian tiruan (tanpa jaringan)."""
from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from app.core.urls import InvalidLink, parse_keyword
from app.platforms import tiktok as tt

NOP = lambda *_: None  # noqa: E731
BASE = 7_700_000_000_000_000_000


def card(i, kind='video', user='penari'):
    vid = BASE + i * (1 << 32)
    return {'href': f'https://www.tiktok.com/@{user}/{kind}/{vid}', 'desc': f' Joget  {i} ', 'user': user}


def test_parse_keyword():
    src = parse_keyword('  cewek   joget ')
    assert src.kind == 'tiktok_search' and src.username == 'cewek joget'
    assert src.url == 'https://www.tiktok.com/search/video?q=cewek%20joget'
    assert src.describe() == 'Pencarian TikTok “cewek joget”'
    assert parse_keyword('https://www.tiktok.com/search?q=kucing+lucu').username == 'kucing lucu'
    for bad in ('', '   ', 'https://www.tiktok.com/@sangkara.karya', 'x' * 101):
        with pytest.raises(InvalidLink):
            parse_keyword(bad)


def test_keyword_items_dedupes_skips_photos_and_downloaded():
    raw = [card(1), card(2, 'photo'), card(1), card(3), card(4)]
    done = {str(BASE + 3 * (1 << 32))}
    videos, photos, skipped = tt.keyword_items(raw, done.__contains__)
    assert [v.id for v in videos] == [str(BASE + (1 << 32)), str(BASE + 4 * (1 << 32))]
    assert (photos, skipped) == (1, 1)
    v = videos[0]
    assert v.title == 'Joget 1' and v.timestamp == float(int(v.id) >> 32)
    assert v.url == f'https://www.tiktok.com/@penari/video/{v.id}'


class FakeProc:
    """Meniru jendela pencarian: menulis berkas status bertahap, berhenti bila diminta."""

    def __init__(self, job_file, cards, final='done', message=''):
        self.job = json.loads(Path(job_file).read_text(encoding='utf-8'))
        self.cards, self.final, self.message = cards, final, message
        self.shown = 0
        self.code = None

    def _write(self, status):
        Path(self.job['status_file']).write_text(json.dumps(
            {'status': status, 'items': self.cards[:self.shown], 'message': self.message}), encoding='utf-8')

    def poll(self):
        if self.code is not None:
            return self.code
        if Path(self.job['stop_file']).exists() or self.shown >= len(self.cards):
            self._write(self.final)
            self.code = 0
            return 0
        self.shown += 6
        self._write('running')
        return None

    def wait(self, timeout=None):
        self.code = 0

    def kill(self):
        self.code = 1


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(tt, 'SEARCH_POLL', 0)
    made = {}

    def install(cards, **kw):
        def launch(job_file):
            made['proc'] = FakeProc(job_file, cards, **kw)
            return made['proc']
        monkeypatch.setattr(tt.TikTokPlatform, '_launch_search', staticmethod(launch))
        return made
    return install


def test_search_keeps_search_order_and_stops_early(fake):
    made = fake([card(i) for i in range(100)])
    res = tt.TikTokPlatform().search(parse_keyword('joget'), 10, NOP, threading.Event())
    assert res.source_name == 'Pencarian - joget' and res.found_text == 'Ditemukan 10 dari 10 video'
    assert [it.title for it in res.items] == [f'Joget {i}' for i in range(10)]   # urutan hasil, bukan tanggal
    assert res.complete and made['proc'].shown < 30                               # tidak menggulir semua hasil


def test_search_only_new_continues(fake):
    fake([card(i) for i in range(40)])
    done = {str(BASE + i * (1 << 32)) for i in range(10)}
    res = tt.TikTokPlatform().search(parse_keyword('joget'), 10, NOP, threading.Event(),
                                     skip_factory=lambda name: done.__contains__)
    assert [it.title for it in res.items] == [f'Joget {i}' for i in range(10, 20)]
    assert '10 video yang sudah diunduh dilewati.' in res.note


def test_search_fewer_results_than_limit(fake):
    fake([card(i) for i in range(7)])
    res = tt.TikTokPlatform().search(parse_keyword('langka'), 25, NOP, threading.Event())
    assert res.found_text == 'Ditemukan 7 dari 25 video' and 'tidak memberi hasil lebih banyak' in res.note


def test_search_error_without_results_is_retryable(fake):
    fake([], final='error', message='TikTok meminta login untuk pencarian. Tautkan akun TikTok, lalu coba lagi.')
    with pytest.raises(tt.SourceError) as e:
        tt.TikTokPlatform().search(parse_keyword('joget'), 10, NOP, threading.Event())
    assert e.value.retryable and 'Tautkan akun' in e.value.message


def test_search_cancel(fake):
    fake([card(i) for i in range(100)])
    ev = threading.Event()
    ev.set()
    with pytest.raises(tt.Cancelled):
        tt.TikTokPlatform().search(parse_keyword('joget'), 10, NOP, ev)


def test_form_switches_to_keyword_mode(make_ctl):
    from test_ui import FakePlatform
    ctl = make_ctl(FakePlatform())
    s = ctl.open_form('tiktok')
    assert s['form_meta']['field'] == 'Link profil TikTok publik' and s['form_meta']['modes']
    ctl.check({'mode': 'keyword', 'link': 'cewek joget'})
    s = ctl.snapshot()
    assert s['form_meta']['field'] == 'Kata kunci pencarian TikTok'
    assert s['form_meta']['limit_label'] == 'Jumlah video'
    assert (s['check']['link']['kind'], s['check']['link']['name']) == ('Kata kunci', '“cewek joget”')
    assert s['check']['summary']['jumlah'] == '10 video'
    assert ctl._source(ctl.form).kind == 'tiktok_search'
    chk = ctl.check({'mode': 'profile'})
    assert chk['link']['state'] == 'error' and 'bukan link' in chk['link']['text']
