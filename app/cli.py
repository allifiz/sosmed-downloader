"""Mode baris perintah untuk pengujian: python -m app.cli <platform> <link> [--limit N] [--folder F] [--download]"""
from __future__ import annotations

import argparse
import logging
import sys
import threading
from pathlib import Path

from .core.downloader import run_downloads
from .core.models import SourceError
from .core.paths import default_download_dir, source_dir
from .core.urls import InvalidLink, parse_keyword, parse_source
from .platforms import get_platform


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('platform', choices=['facebook', 'pinterest', 'tiktok'])
    ap.add_argument('link')
    ap.add_argument('--limit', type=int, default=10)
    ap.add_argument('--folder', default=str(default_download_dir()))
    ap.add_argument('--download', action='store_true')
    ap.add_argument('--only', help='unduh hanya ID ini (dipisah koma)')
    ap.add_argument('--only-new', action='store_true', help='hanya video yang belum diunduh')
    ap.add_argument('--keyword', action='store_true', help='TikTok: link = kata kunci pencarian')
    ap.add_argument('-v', action='store_true')
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.v else logging.WARNING)
    try:
        src = parse_keyword(a.link) if a.keyword else parse_source(a.platform, a.link)
    except InvalidLink as e:
        print('LINK TIDAK VALID:', e.message)
        return 2
    print('Sasaran:', src.describe())
    plat = get_platform(a.platform)
    cancel = threading.Event()
    try:
        from .core.paths import make_skip_factory
        skip = make_skip_factory(a.folder, a.platform) if a.only_new else None
        res = plat.search(src, a.limit, lambda m: print('  ..', m), cancel, skip)
    except SourceError as e:
        print('GAGAL:', e.message, '(bisa dicoba lagi)' if e.retryable else '')
        return 1
    print(f'{res.source_name}: {res.found_text} | {res.order_label} | lengkap={res.complete}')
    if res.note:
        print('Catatan:', res.note)
    if res.empty_reason:
        print('Kosong:', res.empty_reason)
    for i, it in enumerate(res.items, 1):
        print(f'{i:3}. {it.id}  {it.date_text}  {it.label[:60]}')
    if a.download and res.items:
        items = res.items
        if a.only:
            ids = set(a.only.split(','))
            items = [i for i in items if i.id in ids]
        folder = source_dir(a.folder, a.platform, res.source_name)
        print('Folder:', folder)

        def emit(kind, d):
            if kind == 'item':
                it = d['item']
                print(f'  [{it.status}] {it.id} {it.error} {Path(it.filepath).name if it.filepath else ""}')
        s = run_downloads(plat, items, folder, emit, cancel)
        print('Ringkasan:', s.text)
        return 0 if s.failed == 0 else 3
    return 0


if __name__ == '__main__':
    sys.exit(main())
