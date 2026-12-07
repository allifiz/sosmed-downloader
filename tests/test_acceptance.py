"""Skenario penerimaan dari RANCANGAN-DOWNLOADER.md yang bisa diuji tanpa jaringan."""
from __future__ import annotations

import threading
from email.utils import format_datetime
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pytest

from app.core.downloader import run_downloads
from app.core.limits import LIMIT_ERROR, InvalidLimit, resolve_limit
from app.core.models import (ST_DONE, ST_EXISTS, ST_FAILED, SearchResult, SourceError, VideoItem,
                             take_newest)
from app.core.paths import TEMP_DIRNAME, find_existing
from app.core.urls import InvalidLink, parse_source
from app.platforms.pinterest import merge_pins
from app.platforms.tiktok import _IMAGE_FLAG, scan_entries

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
NO_PROGRESS = lambda *_: None  # noqa: E731


# ---------------------------------------------------------------- pembantu
def pin(n: int, days_ago: float, video=True, media=None):
    p = {'type': 'pin', 'id': f'e1_{n}', 'title': f'Pin {n}',
         'created_at': format_datetime(NOW - timedelta(days=days_ago))}
    if video:
        h = (media or f'{n:016x}' * 2)
        p['videos'] = {'video_list': {'V_720P': {'url': f'https://v1.pinimg.com/videos/mc/720p/aa/bb/cc/{h}.mp4'}}}
    return p


def items(n, start_ts=1_000_000):
    return [VideoItem('tiktok', f'v{i}', f'Video {i}', start_ts - i * 100) for i in range(n)]


class FakePlatform:
    """Menulis file kecil; bisa disetel gagal sekali untuk ID tertentu."""

    def __init__(self, fail_once=()):
        self.fail_once = set(fail_once)
        self.calls: list[str] = []

    def download(self, item, tmp_dir: Path, on_progress, cancel):
        self.calls.append(item.id)
        part = tmp_dir / f'{item.id}.mp4.part'
        part.write_bytes(b'x' * 10)
        if item.id in self.fail_once:
            self.fail_once.discard(item.id)
            raise SourceError('Koneksi terputus saat mengunduh.', retryable=True)
        on_progress(0.5, 'mengunduh')
        final = tmp_dir / f'{item.id}.mp4'
        part.replace(final)
        return final


# --------------------------------------------------- skenario 1: 15 vs 8
def test_custom_15_source_has_8():
    limit = resolve_limit('lain', '15')
    pins = [pin(i, i) for i in range(8)]
    videos, images = merge_pins([('Board', pins)])
    res = SearchResult('pinterest', 'Board', 'board', limit, take_newest(videos, limit), 'x')
    assert len(res.items) == 8
    assert res.found_text == 'Ditemukan 8 dari 15 video'


# ------------------------------------------- skenario 2: 0 lalu preset 25
@pytest.mark.parametrize('bad', ['0', '', ' ', '-3', '2.5', 'abc'])
def test_custom_invalid_shows_message(bad):
    with pytest.raises(InvalidLimit) as e:
        resolve_limit('lain', bad)
    assert e.value.message == LIMIT_ERROR


def test_switch_back_to_preset_25_uses_preset():
    assert resolve_limit('25', '0') == 25
    assert resolve_limit('10') == 10


# ------------------------------ skenario 3: 30 video + 1 lama disematkan
def test_pinned_old_video_does_not_change_order():
    vids = [VideoItem('facebook', f'v{i}', '', 2_000_000 - i * 1000) for i in range(30)]
    pinned = VideoItem('facebook', 'pinned', '', 1_000)            # video lama di posisi teratas
    chosen = take_newest([pinned] + vids, 10)
    assert [c.id for c in chosen] == [f'v{i}' for i in range(10)]


def test_tiktok_scan_with_pinned_reads_past_pinned_and_stops_early():
    entries = [{'id': 'pinned', 'timestamp': 100}]                  # sematan, sangat lama
    entries += [{'id': f'v{i}', 'timestamp': 10_000 - i} for i in range(30)]
    consumed = []

    def gen():
        for e in entries:
            consumed.append(e['id'])
            yield e
    videos, photos, err = scan_entries(gen(), 10, lambda v: v, NO_PROGRESS, threading.Event())
    assert err is None
    top = take_newest(videos, 10)
    assert [v.id for v in top] == [f'v{i}' for i in range(10)]
    assert len(consumed) < len(entries)                             # berhenti lebih awal


def test_tiktok_photo_posts_skipped_and_limit_after_filter():
    entries = []
    for i in range(20):
        entries.append({'id': f'p{i}', 'timestamp': 10_000 - 2 * i, _IMAGE_FLAG: i % 2 == 0})
    videos, photos, err = scan_entries(iter(entries), 5, lambda v: v, NO_PROGRESS, threading.Event())
    assert photos >= 5 and all(not v.id.endswith(('0', '2', '4', '6', '8')) for v in videos)
    assert len(take_newest(videos, 5)) == 5


def test_tiktok_scan_interrupted_returns_partial():
    def gen():
        yield {'id': 'a', 'timestamp': 10}
        raise ConnectionError('putus')
    videos, _, err = scan_entries(gen(), 10, lambda v: v, NO_PROGRESS, threading.Event())
    assert [v.id for v in videos] == ['a'] and err is not None


# ----------------- skenario 4: profil Pinterest, 2 board, 12 unik + 1 ganda
def test_pinterest_profile_merge_dedup_and_limit():
    shared = 'f' * 32
    board_a = [pin(i, i + 1) for i in range(6)] + [pin(100, 30, media=shared)]
    board_b = [pin(i, i + 0.5) for i in range(6, 12)] + [pin(101, 0.1, media=shared)]  # disimpan lebih baru
    videos, images = merge_pins([('A', board_a), ('B', board_b)])
    assert len(videos) == 13                                       # 12 unik + 1 Pin bersama
    shared_items = [v for v in videos if v.id == shared[:16]]
    assert len(shared_items) == 1 and shared_items[0].extra['board'] == 'B'
    top = take_newest(videos, 10)
    assert len(top) == 10 and top[0].id == shared[:16]             # waktu simpan terbaru dipakai
    assert len({v.id for v in top}) == 10


# --------------------------------------- skenario 5: link board = satu board
def test_board_link_detected_as_single_board():
    src = parse_source('pinterest', 'https://www.pinterest.com/contohkreator/inspirasi/')
    assert (src.kind, src.username, src.board) == ('board', 'contohkreator', 'inspirasi')
    prof = parse_source('pinterest', 'https://id.pinterest.com/contohkreator/')
    assert prof.kind == 'profile'


# ---------------------------- skenario 6: board campuran 6 video + 20 gambar
def test_mixed_board_offers_6_videos():
    pins = [pin(i, i) for i in range(6)] + [pin(50 + i, i, video=False) for i in range(20)]
    videos, images = merge_pins([('Campuran', pins)])
    res = take_newest(videos, 10)
    assert len(res) == 6 and images == 20


# --------------------- skenario 8: username tanpa link -> contoh link
@pytest.mark.parametrize('platform,text,example', [
    ('tiktok', 'sangkara.karya', 'https://www.tiktok.com/@'),
    ('tiktok', '@sangkara.karya', 'https://www.tiktok.com/@'),
    ('pinterest', 'contohkreator', 'Tempel link profil atau board Pinterest.'),
    ('facebook', 'NamaFanspage', 'https://www.facebook.com/'),
])
def test_username_without_link_shows_example(platform, text, example):
    with pytest.raises(InvalidLink) as e:
        parse_source(platform, text)
    assert example in e.value.message


@pytest.mark.parametrize('platform,text', [
    ('tiktok', 'https://www.tiktok.com/@sangkara.karya/video/7711023251568332040'),
    ('tiktok', 'https://vm.tiktok.com/ZMabc/'),
    ('tiktok', 'https://www.pinterest.com/x/'),
    ('pinterest', 'https://www.pinterest.com/pin/123456/'),
    ('pinterest', 'https://pin.it/abc'),
    ('facebook', 'https://www.facebook.com/NASA/videos/1196498732708107/'),
    ('facebook', 'https://www.facebook.com/reel/123456'),
    ('facebook', 'https://fb.watch/abc/'),
    ('facebook', 'https://www.facebook.com/watch/?v=1'),
    ('facebook', 'https://www.tiktok.com/@x'),
])
def test_single_content_or_other_platform_rejected(platform, text):
    with pytest.raises(InvalidLink):
        parse_source(platform, text)


@pytest.mark.parametrize('platform,text,kind,user', [
    ('tiktok', 'https://www.tiktok.com/@sangkara.karya', 'tiktok_profile', 'sangkara.karya'),
    ('tiktok', 'tiktok.com/@sangkara.karya?lang=id', 'tiktok_profile', 'sangkara.karya'),
    ('facebook', 'https://web.facebook.com/NASA/videos', 'page', 'NASA'),
    ('facebook', 'https://m.facebook.com/profile.php?id=100064', 'page', '100064'),
    ('facebook', 'https://www.facebook.com/people/Nama-Toko/100012345/', 'page', '100012345'),
])
def test_valid_links(platform, text, kind, user):
    src = parse_source(platform, text)
    assert (src.kind, src.username) == (kind, user)


# ------------- skenario 9: 12 video, batas 10, dua file sudah lengkap
def test_two_existing_files_marked_exists(tmp_path):
    vids = take_newest(items(12), 10)
    (tmp_path / f'Video 0 [{vids[0].id}].mp4').write_bytes(b'done')
    (tmp_path / f'Judul lama [{vids[1].id}].mp4').write_bytes(b'done')
    plat = FakePlatform()
    s = run_downloads(plat, vids, tmp_path, NO_PROGRESS, threading.Event())
    assert (s.done, s.exists, s.failed) == (8, 2, 0)
    assert len(plat.calls) == 8
    assert not (tmp_path / TEMP_DIRNAME).exists()                  # folder sementara dibersihkan


# ------------- skenario 10: koneksi putus pada satu file, lalu ulangi
def test_connection_drop_then_retry_failed_only(tmp_path):
    vids = items(5)
    plat = FakePlatform(fail_once={'v2'})
    s = run_downloads(plat, vids, tmp_path, NO_PROGRESS, threading.Event())
    assert (s.done, s.failed) == (4, 1)
    assert vids[2].status == ST_FAILED and 'Koneksi' in vids[2].error
    assert find_existing(tmp_path, 'v2') is None                   # file terputus tidak dianggap ada
    assert (tmp_path / TEMP_DIRNAME / 'v2.mp4.part').exists()      # sisa parsial disimpan untuk dilanjutkan
    before = {p.name: p.stat().st_mtime_ns for p in tmp_path.glob('*.mp4')}
    failed = [v for v in vids if v.status == ST_FAILED]
    s2 = run_downloads(plat, failed, tmp_path, NO_PROGRESS, threading.Event())
    assert (s2.done, s2.failed) == (1, 0)
    assert plat.calls.count('v2') == 2 and plat.calls.count('v0') == 1
    after = {p.name: p.stat().st_mtime_ns for p in tmp_path.glob('*.mp4')}
    assert all(after[k] == v for k, v in before.items())           # file lengkap tidak disentuh
    assert all(v.status == ST_DONE for v in vids)


def test_incomplete_files_never_count_as_existing(tmp_path):
    (tmp_path / 'Video [abc].mp4.part').write_bytes(b'x')
    (tmp_path / 'Video [abc].mp4.ytdl').write_bytes(b'x')
    (tmp_path / 'Video [abc].mp4').write_bytes(b'')                 # kosong
    assert find_existing(tmp_path, 'abc') is None
    (tmp_path / 'Video [abc].mp4').write_bytes(b'ok')
    assert find_existing(tmp_path, 'abc') is not None


def test_same_title_different_id_kept_separately(tmp_path):
    vids = [VideoItem('tiktok', 'id1', 'Sama', 2), VideoItem('tiktok', 'id2', 'Sama', 1)]
    run_downloads(FakePlatform(), vids, tmp_path, NO_PROGRESS, threading.Event())
    names = sorted(p.name for p in tmp_path.glob('*.mp4'))
    assert names == ['Sama [id1].mp4', 'Sama [id2].mp4']


# ------------------------------- pilihan "Hanya video yang belum diunduh"
def test_existing_ids_and_skip_factory(tmp_path):
    from app.core.paths import existing_ids, make_skip_factory, source_dir
    folder = source_dir(tmp_path, 'tiktok', 'Akun')
    folder.mkdir(parents=True)
    (folder / 'Judul [v1].mp4').write_bytes(b'x')
    (folder / 'Judul [v2].mp4.part').write_bytes(b'x')              # belum lengkap
    (folder / 'Kosong [v3].mp4').write_bytes(b'')                   # kosong
    assert existing_ids(folder) == {'v1'}
    skip = make_skip_factory(tmp_path, 'tiktok')('Akun')
    assert skip('v1') and not skip('v2') and not skip('v3')


def test_tiktok_scan_only_new_reads_further_and_counts_skipped():
    entries = [{'id': f'v{i}', 'timestamp': 10_000 - i} for i in range(20)]
    done = {f'v{i}' for i in range(10)}
    stats = {}
    videos, _, err = scan_entries(iter(entries), 10, lambda v: v, NO_PROGRESS, threading.Event(),
                                  skip=done.__contains__, stats=stats)
    assert err is None and stats['skipped'] == 10
    assert [v.id for v in take_newest(videos, 10)] == [f'v{i}' for i in range(10, 20)]


def test_pinterest_only_new_filters_before_limit():
    from app.platforms.pinterest import PinterestPlatform
    pins = [pin(i, i) for i in range(8)]
    videos, _ = merge_pins([('B', pins)])
    newest3 = {v.id for v in take_newest(videos, 3)}
    rest = [v for v in videos if v.id not in newest3]
    assert len(take_newest(rest, 10)) == 5
