"""Antrean unduhan bersama: file sementara, lewati yang sudah ada, ulangi yang gagal."""
from __future__ import annotations

import logging
import shutil
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .models import (ST_DONE, ST_DOWNLOADING, ST_EXISTS, ST_FAILED, ST_PENDING, Cancelled,
                     SourceError, VideoItem)
from .paths import TEMP_DIRNAME, find_existing, move_into_place, temp_dir

log = logging.getLogger('downloader')

EventFn = Callable[[str, dict], None]


@dataclass
class Summary:
    done: int = 0
    exists: int = 0
    failed: int = 0
    cancelled: bool = False

    @property
    def text(self) -> str:
        return f'Berhasil {self.done} · Sudah ada {self.exists} · Gagal {self.failed}'


def run_downloads(platform, items: list[VideoItem], folder: Path, emit: EventFn,
                  cancel: threading.Event) -> Summary:
    """Proses item berurutan. `emit(kind, data)` dipanggil dari thread pekerja."""
    folder.mkdir(parents=True, exist_ok=True)
    total = len(items)
    summary = Summary()
    for idx, item in enumerate(items):
        if cancel.is_set():
            summary.cancelled = True
            break
        emit('total', {'processed': idx, 'total': total, 'current': item.label})
        existing = find_existing(folder, item.id)
        if existing is not None:
            item.status, item.filepath, item.progress, item.error = ST_EXISTS, str(existing), 1.0, ''
            summary.exists += 1
            emit('item', {'item': item})
            continue
        item.status, item.progress, item.error = ST_DOWNLOADING, 0.0, ''
        emit('item', {'item': item})

        def on_progress(frac: float, note: str, item=item):
            item.progress = frac
            emit('progress', {'item': item, 'note': note})

        try:
            tmp = temp_dir(folder)
            tmp_file = platform.download(item, tmp, on_progress, cancel)
            final = move_into_place(tmp_file, folder, item.title or item.id, item.id)
            item.status, item.filepath, item.progress = ST_DONE, str(final), 1.0
            summary.done += 1
        except Cancelled:
            item.status, item.error = ST_FAILED, 'Dibatalkan'
            summary.failed += 1
            summary.cancelled = True
            emit('item', {'item': item})
            break
        except SourceError as exc:
            item.status, item.error = ST_FAILED, exc.message
            summary.failed += 1
        except Exception as exc:  # noqa: BLE001
            log.exception('unduhan gagal: %s', item.id)
            item.status, item.error = ST_FAILED, str(exc)[:200]
            summary.failed += 1
        emit('item', {'item': item})
    # Item yang belum tersentuh karena dibatalkan tetap bisa diulang.
    for item in items:
        if item.status in (ST_PENDING, ST_DOWNLOADING):
            item.status, item.error = ST_FAILED, 'Dibatalkan'
            summary.failed += 1
            emit('item', {'item': item})
    _cleanup_temp(folder, items)
    emit('total', {'processed': total, 'total': total, 'current': ''})
    return summary


def _cleanup_temp(folder: Path, items: list[VideoItem]) -> None:
    tmp = folder / TEMP_DIRNAME
    if not tmp.is_dir():
        return
    failed_ids = {i.id for i in items if i.status == ST_FAILED}
    for f in tmp.iterdir():
        # Sisakan file parsial milik item gagal agar bisa dilanjutkan saat diulang.
        if not any(f.name.startswith(fid) for fid in failed_ids):
            try:
                f.unlink() if f.is_file() else shutil.rmtree(f, ignore_errors=True)
            except OSError:
                pass
    try:
        tmp.rmdir()
    except OSError:
        pass
