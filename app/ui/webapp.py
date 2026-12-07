"""Jendela utama: antarmuka HTML (app/ui/web) di WebView2, terhubung ke Controller.

Halaman memanggil metode kelas Api lewat `window.pywebview.api.*` dan membaca status
dengan `state()` secara berkala. Semua teks dari internet di-escape di sisi halaman.
"""
from __future__ import annotations

import logging
from pathlib import Path

from ..core import session
from .controller import Controller

log = logging.getLogger('downloader')

WEB_DIR = Path(__file__).resolve().parent / 'web'
TITLE = 'Arus · Pengunduh video'


class Api:
    def __init__(self, controller: Controller):
        self._ctl = controller
        self._window = None

    # -- status
    def state(self):
        return self._ctl.snapshot()

    def check(self, form):
        return self._ctl.check(form)

    # -- navigasi
    def home(self):
        return self._ctl.go_home()

    def open_form(self, platform):
        return self._ctl.open_form(platform)

    def back(self):
        return self._ctl.back_to_form()

    # -- pencarian & unduhan
    def submit(self, form):
        return self._ctl.submit(form)

    def retry_search(self):
        return self._ctl.retry_search()

    def cancel(self):
        return self._ctl.cancel_work()

    def download(self):
        return self._ctl.start_download()

    def retry_failed(self):
        return self._ctl.retry_failed()

    # -- folder
    def choose_folder(self, current=''):
        import webview
        try:
            picked = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=current or '')
        except Exception:
            log.exception('dialog folder gagal')
            picked = None
        if picked:
            return self._ctl.set_folder(picked[0] if isinstance(picked, (list, tuple)) else picked)
        return None

    def open_target(self):
        self._ctl.open_target()

    def open_downloads(self):
        self._ctl.open_downloads()

    def open_recent(self, index):
        self._ctl.open_recent(int(index))

    # -- akun
    def link(self, platform):
        return self._ctl.link_account(platform)

    def cancel_login(self):
        return self._ctl.cancel_login()

    def disconnect(self, platform):
        return self._ctl.disconnect(platform)


def run() -> None:
    import webview

    ctl = Controller()
    api = Api(ctl)
    height = 850
    try:  # jangan melebihi layar (laptop 768 px tetap bisa menggulir form)
        height = max(640, min(height, int(webview.screens[0].height) - 50))
    except Exception:
        pass
    window = webview.create_window(TITLE, str(WEB_DIR / 'index.html'), js_api=api,
                                   width=1120, height=height, min_size=(980, 620),
                                   background_color='#F7F8F4', text_select=False)
    api._window = window

    def on_closing():
        ctl.cancel.set()
        ctl.cancel_login()

    window.events.closing += on_closing
    storage = session.data_dir() / 'webview' / 'ui'
    storage.mkdir(parents=True, exist_ok=True)
    webview.start(http_server=True, private_mode=True, storage_path=str(storage))
