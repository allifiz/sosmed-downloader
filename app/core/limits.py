"""Batas jumlah video (10 / 25 / 50 / Jumlah lain)."""
from __future__ import annotations

PRESETS = (10, 25, 50)
DEFAULT_PRESET = 10
CUSTOM = 'lain'
LIMIT_ERROR = 'Isi jumlah video dengan bilangan bulat minimal 1'
MAX_LIMIT = 5000


class InvalidLimit(ValueError):
    def __init__(self, message: str = LIMIT_ERROR):
        super().__init__(message)
        self.message = message


def resolve_limit(choice: str, custom_text: str = '') -> int:
    """choice adalah '10', '25', '50', atau 'lain'."""
    if choice != CUSTOM:
        value = int(choice)
        if value not in PRESETS:
            raise InvalidLimit()
        return value
    text = (custom_text or '').strip()
    if not text.isdigit():           # menolak kosong, negatif, desimal, huruf
        raise InvalidLimit()
    value = int(text)
    if value < 1:
        raise InvalidLimit()
    if value > MAX_LIMIT:
        raise InvalidLimit(f'Jumlah maksimal {MAX_LIMIT} video per pencarian')
    return value
