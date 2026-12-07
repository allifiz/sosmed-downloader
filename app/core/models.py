"""Struktur data bersama untuk semua platform."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

PLATFORM_FACEBOOK = 'facebook'
PLATFORM_PINTEREST = 'pinterest'
PLATFORM_TIKTOK = 'tiktok'

PLATFORM_FOLDER = {
    PLATFORM_FACEBOOK: 'Facebook',
    PLATFORM_PINTEREST: 'Pinterest',
    PLATFORM_TIKTOK: 'TikTok',
}

# Status item unduhan
ST_PENDING = 'menunggu'
ST_DOWNLOADING = 'mengunduh'
ST_DONE = 'berhasil'
ST_EXISTS = 'sudah ada'
ST_FAILED = 'gagal'


@dataclass
class ParsedSource:
    """Hasil validasi link sebelum pencarian."""
    platform: str
    kind: str            # 'page' | 'profile' | 'board' | 'tiktok_profile' | 'tiktok_search'
    url: str             # link yang dinormalkan
    username: str = ''   # Pinterest/TikTok username, slug/ID Page Facebook
    board: str = ''      # slug board Pinterest

    def describe(self) -> str:
        if self.platform == PLATFORM_PINTEREST:
            if self.kind == 'board':
                return f'Board “{self.board}” milik {self.username}'
            return f'Profil Pinterest {self.username} (semua board yang bisa diakses)'
        if self.platform == PLATFORM_TIKTOK:
            if self.kind == 'tiktok_search':
                return f'Pencarian TikTok “{self.username}”'
            return f'Profil TikTok @{self.username}'
        return f'Fanspage Facebook {self.username}'


@dataclass
class VideoItem:
    platform: str
    id: str                      # ID media yang dipakai di nama file
    title: str
    timestamp: float | None      # waktu publikasi / waktu Pin disimpan (UTC epoch)
    url: str = ''                # halaman video (jika ada)
    extra: dict[str, Any] = field(default_factory=dict)
    status: str = ST_PENDING
    error: str = ''
    filepath: str = ''
    progress: float = 0.0        # 0..1 untuk file yang sedang berjalan

    @property
    def date_text(self) -> str:
        if not self.timestamp:
            return '—'
        return datetime.fromtimestamp(self.timestamp).strftime('%d-%m-%Y %H:%M')

    @property
    def label(self) -> str:
        text = ' '.join((self.title or '').split())
        return text or self.id


@dataclass
class SearchResult:
    platform: str
    source_name: str
    source_kind: str
    requested: int
    items: list[VideoItem]
    order_label: str                 # dasar urutan yang ditampilkan ke pengguna
    complete: bool = True            # False bila pembacaan terputus / terbatas
    note: str = ''                   # penjelasan tambahan (batas login, dsb.)
    empty_reason: str = ''           # penjelasan bila tidak ada video
    retryable: bool = False          # tampilkan tombol coba lagi

    @property
    def found_text(self) -> str:
        return f'Ditemukan {len(self.items)} dari {self.requested} video'


class SourceError(Exception):
    """Kesalahan yang pesannya siap ditampilkan ke pengguna."""

    def __init__(self, message: str, *, retryable: bool = False, kind: str = 'error'):
        super().__init__(message)
        self.message = message
        self.retryable = retryable
        self.kind = kind


class Cancelled(Exception):
    pass


# skip_factory(nama_sumber) -> fungsi(id_media) -> True bila file sudah lengkap di folder tujuan.
# Dipakai oleh pilihan "Hanya video yang belum diunduh".
SkipFn = 'Callable[[str], bool]'


def skipped_note(n: int) -> str:
    return f'{n} video yang sudah diunduh dilewati.' if n else ''


def all_downloaded_reason(n: int) -> str:
    return (f'Semua {n} video yang terbaca sudah ada di folder tujuan. '
            'Tidak ada video baru yang belum diunduh.')


def take_newest(items: list[VideoItem], limit: int) -> list[VideoItem]:
    """Urutkan dari yang terbaru lalu ambil sebanyak batas.

    Item tanpa waktu diletakkan di akhir dengan urutan sumber dipertahankan.
    """
    indexed = list(enumerate(items))
    indexed.sort(key=lambda p: (p[1].timestamp is None, -(p[1].timestamp or 0), p[0]))
    return [it for _, it in indexed[:limit]]
