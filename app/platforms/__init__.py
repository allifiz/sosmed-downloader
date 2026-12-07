"""Registri platform."""
from ..core.models import PLATFORM_FACEBOOK, PLATFORM_PINTEREST, PLATFORM_TIKTOK


def get_platform(key: str):
    if key == PLATFORM_TIKTOK:
        from .tiktok import TikTokPlatform
        return TikTokPlatform()
    if key == PLATFORM_PINTEREST:
        from .pinterest import PinterestPlatform
        return PinterestPlatform()
    if key == PLATFORM_FACEBOOK:
        from .facebook import FacebookPlatform
        return FacebookPlatform()
    raise KeyError(key)
