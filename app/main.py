"""Titik masuk aplikasi desktop."""
from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


def _setup_logging() -> None:
    base = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'PengunduhVideo'
    base.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(base / 'app.log', maxBytes=1_000_000, backupCount=2, encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    root = logging.getLogger('downloader')
    root.setLevel(logging.INFO)
    root.addHandler(handler)


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == '--login':  # jendela login akun (proses terpisah)
        _setup_logging()
        from .login_window import main as login_main
        sys.exit(login_main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == '--tiktok-search':  # pencarian kata kunci (proses terpisah)
        _setup_logging()
        from .tiktok_search_window import main as search_main
        sys.exit(search_main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == '--cli':  # mode uji/diagnostik tanpa jendela
        if sys.stdout is None:  # build --windowed tidak punya konsol
            out = open(os.environ.get('PENGUNDUH_CLI_LOG', 'pengunduh-cli.txt'), 'w', encoding='utf-8')
            sys.stdout = sys.stderr = out
        from .cli import main as cli_main
        sys.exit(cli_main(sys.argv[2:]))
    if sys.platform == 'win32':
        try:  # teks tajam pada layar dengan skala DPI tinggi
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    _setup_logging()
    from .ui.webapp import run
    run()


if __name__ == '__main__':
    main()
