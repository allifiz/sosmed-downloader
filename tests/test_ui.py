"""Uji alur layar (controller yang dipakai UI) dengan platform palsu, tanpa jaringan."""
from __future__ import annotations

from pathlib import Path

from app.core.limits import LIMIT_ERROR
from app.core.models import SearchResult, SourceError, VideoItem
from conftest import wait


class FakePlatform:
    def __init__(self, n_found=7, fail_ids=(), error=None):
        self.n_found, self.fail_ids, self.error = n_found, set(fail_ids), error
        self.search_calls = []
        self.downloaded = []

    def search(self, src, limit, progress, cancel, skip_factory=None):
        self.search_calls.append((src, limit))
        progress('mencari…')
        if self.error:
            raise self.error
        items = [VideoItem(src.platform, f'id{i}', f'Video {i}', 1_800_000_000 - i * 60) for i in range(self.n_found)]
        if skip_factory:
            skip = skip_factory('Sumber Uji')
            items = [it for it in items if not skip(it.id)]
        return SearchResult(src.platform, 'Sumber Uji', src.kind, limit, items[:limit],
                            'Terbaru menurut tanggal publikasi')

    def download(self, item, tmp_dir: Path, on_progress, cancel):
        self.downloaded.append(item.id)
        if item.id in self.fail_ids:
            self.fail_ids.discard(item.id)
            raise SourceError('Koneksi terputus saat mengunduh.', retryable=True)
        f = tmp_dir / f'{item.id}.mp4'
        f.write_bytes(b'data')
        on_progress(1.0, 'selesai')
        return f


def idle(ctl):
    wait(lambda: not ctl.busy() and not ctl.searching)


def finished(ctl):
    wait(lambda: ctl.view == 'done' and not ctl.busy())


def test_form_defaults_and_limit_validation(make_ctl, tmp_path):
    fake = FakePlatform()
    ctl = make_ctl(fake)
    s = ctl.open_form('facebook')
    assert s['form']['limit'] == '10' and s['form']['only_new'] is False
    assert s['form_meta']['action'] == 'Cari video'
    chk = ctl.check({'link': 'https://www.facebook.com/NASA', 'folder': str(tmp_path), 'limit': 'lain', 'custom': '0'})
    assert chk['limit']['error'] == LIMIT_ERROR and not chk['ready']
    s = ctl.submit()
    assert fake.search_calls == [] and s['status'] == {'text': LIMIT_ERROR, 'kind': 'error'}
    chk = ctl.check({'limit': '25'})
    assert chk['limit']['ok'] and chk['ready'] and chk['summary']['jumlah'] == '25 video terbaru'
    ctl.submit()
    idle(ctl)
    assert fake.search_calls[0][1] == 25


def test_username_without_link_waits_for_correction(make_ctl, tmp_path):
    fake = FakePlatform()
    ctl = make_ctl(fake)
    for platform, example in (('tiktok', 'https://www.tiktok.com/@'), ('pinterest', 'pinterest.com'),
                              ('facebook', 'https://www.facebook.com/')):
        ctl.open_form(platform)
        s = ctl.submit({'link': 'sangkara.karya', 'folder': str(tmp_path)})
        assert example in s['check']['link']['text'] and s['status']['kind'] == 'error'
        assert s['check']['summary']['source'] == 'Periksa link'
    assert fake.search_calls == []


def test_pinterest_detects_board_vs_profile(make_ctl):
    ctl = make_ctl(FakePlatform())
    ctl.open_form('pinterest')
    link = ctl.check({'link': 'https://www.pinterest.com/studioarunika/ruang-kerja/'})['link']
    assert (link['kind'], link['name']) == ('Board terdeteksi', 'Ruang kerja')
    link = ctl.check({'link': 'https://www.pinterest.com/contohkreator/'})['link']
    assert (link['kind'], link['name']) == ('Profil terdeteksi', 'contohkreator')


def test_facebook_found_7_of_10_then_download_and_retry(make_ctl, tmp_path):
    fake = FakePlatform(n_found=7, fail_ids={'id3'})
    ctl = make_ctl(fake)
    ctl.open_form('facebook')
    ctl.submit({'link': 'https://www.facebook.com/NamaFanspage', 'folder': str(tmp_path)})
    wait(lambda: ctl.view == 'preview')
    s = ctl.snapshot()
    assert s['result']['found'] == 'Ditemukan 7 dari 10 video' and s['result']['n'] == 7
    assert len(s['result']['items']) == 7 and fake.downloaded == []          # Facebook menunggu klik
    ctl.start_download()
    finished(ctl)
    s = ctl.snapshot()
    assert s['download']['summary'] == 'Berhasil 6 · Sudah ada 0 · Gagal 1'
    assert s['download']['counts'] == {'done': 6, 'exists': 0, 'failed': 1}
    assert s['download']['processed'] == 7 and s['download']['fraction'] == 1.0
    failed = [it for it in s['result']['items'] if it['status'] == 'gagal']
    assert failed[0]['state'] == 'Gagal' and 'Koneksi terputus' in failed[0]['sub']
    assert len(list((tmp_path / 'Facebook' / 'Sumber Uji').glob('*.mp4'))) == 6
    ctl.retry_failed()
    finished(ctl)
    assert ctl.summary_text() == 'Berhasil 7 · Sudah ada 0 · Gagal 0'
    assert fake.downloaded.count('id3') == 2 and fake.downloaded.count('id0') == 1
    recent = ctl.snapshot()['recent']
    assert recent[0]['source'] == 'Sumber Uji' and recent[0]['count'] == 7 and len(recent) == 1


def test_tiktok_unduh_video_starts_immediately(make_ctl, tmp_path):
    fake = FakePlatform(n_found=12)
    ctl = make_ctl(fake)
    s = ctl.open_form('tiktok')
    assert s['form_meta']['action'] == 'Unduh video'
    folder = tmp_path / 'TikTok' / 'Sumber Uji'
    folder.mkdir(parents=True)
    (folder / 'Video 0 [id0].mp4').write_bytes(b'x')
    (folder / 'Video 1 [id1].mp4').write_bytes(b'x')
    ctl.submit({'link': 'https://www.tiktok.com/@sangkara.karya', 'folder': str(tmp_path)})
    finished(ctl)
    assert fake.search_calls[0][0].username == 'sangkara.karya'
    assert ctl.summary_text() == 'Berhasil 8 · Sudah ada 2 · Gagal 0'
    assert len(ctl.snapshot()['result']['items']) == 10


def test_search_error_offers_retry(make_ctl, tmp_path):
    fake = FakePlatform(error=SourceError('Koneksi ke TikTok gagal. Coba lagi.', retryable=True))
    ctl = make_ctl(fake)
    ctl.open_form('tiktok')
    ctl.submit({'link': 'https://www.tiktok.com/@sangkara.karya', 'folder': str(tmp_path)})
    idle(ctl)
    s = ctl.snapshot()
    assert s['status'] == {'text': 'Koneksi ke TikTok gagal. Coba lagi.', 'kind': 'error'} and s['can_retry']
    fake.error = SourceError('Akun ini privat')
    ctl.retry_search()
    idle(ctl)
    s = ctl.snapshot()
    assert s['status']['text'] == 'Akun ini privat' and not s['can_retry']
    assert len(fake.search_calls) == 2 and s['form']['link'] == 'https://www.tiktok.com/@sangkara.karya'


def test_only_new_continues_to_older_videos(make_ctl, tmp_path):
    """20 video, batas 10, dijalankan dua kali dengan pilihan 'Hanya video yang belum diunduh'."""
    fake = FakePlatform(n_found=20)
    ctl = make_ctl(fake)
    for expected in ([f'id{i}' for i in range(10)], [f'id{i}' for i in range(10, 20)]):
        ctl.open_form('tiktok')
        ctl.submit({'link': 'https://www.tiktok.com/@sangkara.karya', 'folder': str(tmp_path), 'only_new': True})
        finished(ctl)
        assert [it.id for it in ctl.result.items] == expected
        assert ctl.summary_text() == 'Berhasil 10 · Sudah ada 0 · Gagal 0'
    assert len(list((tmp_path / 'TikTok' / 'Sumber Uji').glob('*.mp4'))) == 20


def test_without_only_new_reruns_same_newest(make_ctl, tmp_path):
    fake = FakePlatform(n_found=20)
    ctl = make_ctl(fake)
    for _ in (1, 2):
        s = ctl.open_form('tiktok')
        assert s['form']['only_new'] is False                       # bawaan: mati
        ctl.submit({'link': 'https://www.tiktok.com/@sangkara.karya', 'folder': str(tmp_path)})
        finished(ctl)
    assert ctl.summary_text() == 'Berhasil 0 · Sudah ada 10 · Gagal 0'


def test_cancel_download_marks_stopped(make_ctl, tmp_path):
    fake = FakePlatform(n_found=5)
    ctl = make_ctl(fake)
    ctl.open_form('facebook')
    ctl.submit({'link': 'https://www.facebook.com/NamaFanspage', 'folder': str(tmp_path)})
    wait(lambda: ctl.view == 'preview')
    ctl.cancel.set()                      # dihentikan sebelum item pertama
    orig = ctl.cancel.clear
    ctl.cancel.clear = lambda: None
    try:
        ctl.start_download()
        finished(ctl)
    finally:
        ctl.cancel.clear = orig
    s = ctl.snapshot()
    assert s['download']['cancelled'] and s['download']['counts']['done'] == 0
    assert s['recent'] == []                                         # tidak ada yang tersimpan


def test_folder_label_and_navigation(make_ctl, tmp_path):
    from app.core.paths import default_download_dir
    ctl = make_ctl(FakePlatform())
    s = ctl.open_form('pinterest')
    ctl.set_folder(str(default_download_dir()))
    assert ctl.check()['summary']['folder'] == 'Unduhan / Pinterest'
    ctl.set_folder(str(tmp_path))
    assert ctl.check()['summary']['folder'].endswith(' / Pinterest')
    assert ctl.go_home()['view'] == 'home'
