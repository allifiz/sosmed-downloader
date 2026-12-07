"""Logika halaman lanjutan Facebook dengan respons tiruan (tanpa jaringan)."""
from __future__ import annotations

import threading

import pytest

from app.core.models import ParsedSource
from app.platforms import facebook as fb

NOP = lambda *_: None  # noqa: E731
SRC = ParsedSource('facebook', 'page', 'https://www.facebook.com/Contoh', username='Contoh')


def test_node_info_reads_nested_publish_time_and_title():
    node = {'id': '42', 'video_title': 'Judul', 'channel_tab_thumbnail_renderer': {'x': {'publish_time': 1700}}}
    assert fb.node_info(node) == {'id': '42', 'ts': 1700.0, 'title': 'Judul'}
    assert fb.node_info({'id': '7', 'title': {'text': 'T'}})['title'] == 'T'


def make_feed(n_total=30, pinned_old=True, fail_at_page=None, bad_doc_id=None):
    """Page dengan n_total video (terbaru dulu), 9 di halaman pertama, 6 per halaman lanjutan."""
    vids = [{'id': f'v{i}', 'ts': 2_000_000.0 - i * 1000, 'title': f'Video {i}'} for i in range(n_total)]
    first = vids[:9]
    if pinned_old:
        first = [{'id': 'pinned', 'ts': 5.0, 'title': 'Lama disematkan'}] + vids[:8]
        rest = vids[8:]
    else:
        rest = vids[9:]
    pages = [rest[i:i + 6] for i in range(0, len(rest), 6)]
    calls = {'next': 0, 'doc_ids': []}

    def parse(_page):
        return {'name': 'Contoh Page', 'is_page': True, 'is_profile': False, 'exists': True,
                'order': [v['id'] for v in first], 'meta': {v['id']: {'ts': v['ts'], 'title': v['title']} for v in first},
                'has_next': bool(pages), 'cursor': 'c0', 'owner': '99', 'lsd': 'tok'}

    def fetch_next(_http, *, owner, cursor, lsd, doc_id, referer):
        calls['next'] += 1
        calls['doc_ids'].append(doc_id)
        if bad_doc_id and doc_id == bad_doc_id:
            raise fb.PageFeedError('doc_id usang', doc_id_problem=True)
        idx = int(cursor[1:])
        if fail_at_page is not None and idx == fail_at_page:
            raise fb.PageFeedError('koneksi terputus')
        return {'nodes': pages[idx], 'has_next': idx + 1 < len(pages), 'cursor': f'c{idx + 1}'}
    return parse, fetch_next, calls


@pytest.fixture
def patched(monkeypatch, tmp_path):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    monkeypatch.setattr(fb, 'fetch_page', lambda url, http=None: '<html></html>')
    monkeypatch.setattr(fb, 'PAGE_DELAY', 0)
    monkeypatch.setattr(fb, '_new_session', lambda: object())

    def apply(parse, fetch_next):
        monkeypatch.setattr(fb, 'parse_videos_page', parse)
        monkeypatch.setattr(fb, 'fetch_next', fetch_next)
    return apply


def test_pinned_old_video_and_30_videos_limit_10(patched):
    parse, fetch_next, calls = make_feed(30, pinned_old=True)
    patched(parse, fetch_next)
    res = fb.FacebookPlatform().search(SRC, 10, NOP, threading.Event())
    assert [it.id for it in res.items] == [f'v{i}' for i in range(10)]
    assert res.complete and calls['next'] < 4                     # berhenti lebih awal


def test_reads_all_pages_when_source_smaller_than_limit(patched):
    parse, fetch_next, calls = make_feed(20, pinned_old=False)
    patched(parse, fetch_next)
    res = fb.FacebookPlatform().search(SRC, 50, NOP, threading.Event())
    assert len(res.items) == 20 and res.found_text == 'Ditemukan 20 dari 50 video' and res.complete


def test_only_new_continues_past_downloaded(patched):
    parse, fetch_next, _ = make_feed(30, pinned_old=False)
    patched(parse, fetch_next)
    done = {f'v{i}' for i in range(10)}
    res = fb.FacebookPlatform().search(SRC, 10, NOP, threading.Event(),
                                       skip_factory=lambda name: done.__contains__)
    assert [it.id for it in res.items] == [f'v{i}' for i in range(10, 20)]
    assert '10 video yang sudah diunduh dilewati.' in res.note


def test_stale_doc_id_is_rediscovered(patched, monkeypatch):
    parse, fetch_next, calls = make_feed(30, pinned_old=False, bad_doc_id=fb.DOC_ID_DEFAULT)
    patched(parse, fetch_next)
    monkeypatch.setattr(fb, 'discover_doc_id', lambda page, http, cancel, progress: '123')
    res = fb.FacebookPlatform().search(SRC, 20, NOP, threading.Event())
    assert len(res.items) == 20 and res.complete
    assert calls['doc_ids'][0] == fb.DOC_ID_DEFAULT and set(calls['doc_ids'][1:]) == {'123'}


def test_interrupted_paging_gives_partial_result_with_retry(patched):
    parse, fetch_next, _ = make_feed(30, pinned_old=False, fail_at_page=1)
    patched(parse, fetch_next)
    res = fb.FacebookPlatform().search(SRC, 25, NOP, threading.Event())
    assert len(res.items) == 15 and not res.complete and res.retryable
    assert 'hasil sementara' in res.note
