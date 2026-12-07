"""Folder tujuan, nama file aman, dan deteksi file yang sudah lengkap."""
from __future__ import annotations

import os
import re
import shutil
import sys
import unicodedata
from pathlib import Path

from .models import PLATFORM_FOLDER

TEMP_DIRNAME = '.sementara'
_INCOMPLETE_SUFFIXES = ('.part', '.ytdl', '.temp', '.tmp')
_RESERVED = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}


def default_download_dir() -> Path:
    """Folder Unduhan (Downloads) milik pengguna Windows."""
    if sys.platform == 'win32':
        try:
            import ctypes
            from ctypes import wintypes
            import uuid

            class GUID(ctypes.Structure):
                _fields_ = [('Data1', wintypes.DWORD), ('Data2', wintypes.WORD),
                            ('Data3', wintypes.WORD), ('Data4', wintypes.BYTE * 8)]

            u = uuid.UUID('{374DE290-123F-4565-9164-39C4925E467B}')  # FOLDERID_Downloads
            guid = GUID(u.fields[0], u.fields[1], u.fields[2],
                        (wintypes.BYTE * 8).from_buffer_copy(u.bytes[8:]))
            out = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out)) == 0:
                path = Path(out.value)
                ctypes.windll.ole32.CoTaskMemFree(out)
                return path
        except Exception:
            pass
    return Path.home() / 'Downloads'


def safe_name(text: str, max_len: int = 80, fallback: str = 'tanpa judul') -> str:
    text = unicodedata.normalize('NFC', text or '')
    text = re.sub(r'[\r\n\t]+', ' ', text)
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', text)
    text = re.sub(r'\s+', ' ', text).strip()
    if len(text) > max_len:
        text = text[:max_len].rstrip()
    text = text.rstrip('. ')
    if not text:
        text = fallback
    if text.split('.')[0].upper() in _RESERVED:
        text = '_' + text
    return text


def source_dir(base: Path | str, platform: str, source_name: str) -> Path:
    return Path(base) / PLATFORM_FOLDER[platform] / safe_name(source_name, 60, 'sumber')


def temp_dir(folder: Path) -> Path:
    d = folder / TEMP_DIRNAME
    d.mkdir(parents=True, exist_ok=True)
    if sys.platform == 'win32':
        try:
            import ctypes
            ctypes.windll.kernel32.SetFileAttributesW(str(d), 0x02)  # FILE_ATTRIBUTE_HIDDEN
        except Exception:
            pass
    return d


def id_tag(media_id: str) -> str:
    return f'[{media_id}]'


def final_name(title: str, media_id: str, ext: str) -> str:
    ext = ext if ext.startswith('.') else '.' + ext
    return f'{safe_name(title, 80)} {id_tag(media_id)}{ext.lower()}'


def find_existing(folder: Path, media_id: str) -> Path | None:
    """File lengkap ber-ID sama. File sementara/terputus tidak pernah dihitung."""
    if not folder.is_dir():
        return None
    tag = id_tag(media_id)
    for entry in folder.iterdir():
        if not entry.is_file():
            continue
        name = entry.name
        stem, ext = os.path.splitext(name)
        if ext.lower() in _INCOMPLETE_SUFFIXES or not ext:
            continue
        if stem.endswith(tag) and entry.stat().st_size > 0:
            return entry
    return None


def existing_ids(folder: Path) -> set[str]:
    """ID media dari semua file lengkap di folder (nama berakhiran ' [ID].ext')."""
    ids: set[str] = set()
    if not folder.is_dir():
        return ids
    for entry in folder.iterdir():
        if not entry.is_file():
            continue
        stem, ext = os.path.splitext(entry.name)
        if not ext or ext.lower() in _INCOMPLETE_SUFFIXES or entry.stat().st_size == 0:
            continue
        m = re.search(r'\[([^\[\]]+)\]$', stem)
        if m:
            ids.add(m.group(1))
    return ids


def make_skip_factory(base: Path | str, platform: str):
    """skip_factory untuk pilihan 'Hanya video yang belum diunduh'."""
    def factory(source_name: str):
        ids = existing_ids(source_dir(base, platform, source_name))
        return lambda media_id: media_id in ids
    return factory


def move_into_place(tmp_file: Path, folder: Path, title: str, media_id: str) -> Path:
    """Pindahkan file selesai dari folder sementara ke nama akhirnya."""
    target = folder / final_name(title, media_id, tmp_file.suffix or '.mp4')
    os.replace(tmp_file, target)
    return target


def ffmpeg_path() -> str | None:
    """ffmpeg di samping aplikasi (build) atau di PATH."""
    candidates = []
    if getattr(sys, 'frozen', False):
        candidates.append(Path(sys.executable).parent / 'ffmpeg.exe')
    candidates.append(Path(__file__).resolve().parents[2] / 'tools' / 'ffmpeg.exe')
    for c in candidates:
        if c.is_file():
            return str(c)
    return shutil.which('ffmpeg')


def open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == 'win32':
        os.startfile(str(path))  # type: ignore[attr-defined]
    else:
        import subprocess
        subprocess.Popen(['xdg-open' if sys.platform.startswith('linux') else 'open', str(path)])
