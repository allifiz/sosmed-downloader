"""Validasi dan klasifikasi link untuk setiap form."""
from __future__ import annotations

import re
from urllib.parse import parse_qs, quote, unquote, urlsplit

from .models import (PLATFORM_FACEBOOK, PLATFORM_PINTEREST, PLATFORM_TIKTOK,
                     ParsedSource)

EXAMPLES = {
    PLATFORM_FACEBOOK: 'https://www.facebook.com/NamaFanspage',
    PLATFORM_PINTEREST: 'https://www.pinterest.com/contohkreator/ atau https://www.pinterest.com/contohkreator/inspirasi/',
    PLATFORM_TIKTOK: 'https://www.tiktok.com/@sangkara.karya',
}

HINTS = {
    PLATFORM_FACEBOOK: 'Tempel link fanspage Facebook.',
    PLATFORM_PINTEREST: 'Tempel link profil atau board Pinterest.',
    PLATFORM_TIKTOK: 'Tempel link profil TikTok publik.',
}


KEYWORD_HINT = 'Ketik kata kunci pencarian TikTok, misalnya: cewek joget'
KEYWORD_MAX = 100


class InvalidLink(ValueError):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _example_msg(platform: str, reason: str) -> InvalidLink:
    return InvalidLink(f'{reason} {HINTS[platform]} Contoh: {EXAMPLES[platform]}')


_FB_HOST = re.compile(r'^(?:[\w-]+\.)?(?:facebook\.com|fb\.com)$', re.I)
_PIN_HOST = re.compile(r'^(?:[\w-]+\.)?pinterest\.[a-z.]{2,8}$', re.I)
_TT_HOST = re.compile(r'^(?:www\.|m\.)?tiktok\.com$', re.I)
_TT_SHORT = re.compile(r'^(?:vm|vt)\.tiktok\.com$', re.I)


def _host_platform(host: str) -> str | None:
    host = host.lower()
    if _FB_HOST.match(host) or host in ('fb.watch', 'fb.me'):
        return PLATFORM_FACEBOOK
    if _PIN_HOST.match(host) or host == 'pin.it':
        return PLATFORM_PINTEREST
    if _TT_HOST.match(host) or _TT_SHORT.match(host):
        return PLATFORM_TIKTOK
    return None


def _split(text: str):
    text = text.strip()
    if not text:
        return None
    if not re.match(r'^https?://', text, re.I):
        # "www.tiktok.com/@x" tanpa skema tetap diterima
        if re.match(r'^(?:[\w-]+\.)+[a-z]{2,}/', text, re.I):
            text = 'https://' + text
        else:
            return None
    parts = urlsplit(text)
    if not parts.hostname:
        return None
    return parts


def parse_source(platform: str, text: str) -> ParsedSource:
    """Kembalikan sumber yang valid atau lempar InvalidLink berisi contoh link."""
    if not text or not text.strip():
        raise _example_msg(platform, 'Kolom link masih kosong.')
    parts = _split(text)
    if parts is None:
        raise _example_msg(platform, 'Isian ini bukan link (mungkin username saja).')
    host_platform = _host_platform(parts.hostname)
    if host_platform is None:
        raise _example_msg(platform, 'Link ini bukan dari platform yang dipilih.')
    if host_platform != platform:
        raise _example_msg(platform, 'Link ini milik platform lain.')
    segs = [unquote(s) for s in parts.path.split('/') if s]
    if platform == PLATFORM_TIKTOK:
        return _parse_tiktok(parts, segs)
    if platform == PLATFORM_PINTEREST:
        return _parse_pinterest(parts, segs)
    return _parse_facebook(parts, segs)


def keyword_source(keyword: str) -> ParsedSource:
    kw = ' '.join(keyword.split())
    return ParsedSource(PLATFORM_TIKTOK, 'tiktok_search',
                        'https://www.tiktok.com/search/video?q=' + quote(kw), username=kw)


def parse_keyword(text: str) -> ParsedSource:
    """Kata kunci pencarian TikTok. Link pencarian TikTok juga diterima."""
    kw = ' '.join((text or '').split())
    if not kw:
        raise InvalidLink(f'Kolom kata kunci masih kosong. {KEYWORD_HINT}')
    parts = _split(kw) if re.match(r'^(?:https?://|www\.)', kw, re.I) or '.com/' in kw.lower() else None
    if parts is not None:
        try:
            src = parse_source(PLATFORM_TIKTOK, kw)
        except InvalidLink:
            src = None
        if src is not None and src.kind == 'tiktok_search':
            return src
        raise InvalidLink('Isian ini berupa link. Untuk link profil, pilih “Profil”. '
                          f'Untuk mode ini, {KEYWORD_HINT[0].lower()}{KEYWORD_HINT[1:]}')
    if len(kw) > KEYWORD_MAX:
        raise InvalidLink(f'Kata kunci terlalu panjang (maksimal {KEYWORD_MAX} karakter).')
    return keyword_source(kw)


def _parse_tiktok(parts, segs) -> ParsedSource:
    if segs and segs[0] == 'search':
        q = ' '.join((parse_qs(parts.query).get('q') or [''])[0].split())
        if q:
            return keyword_source(q[:KEYWORD_MAX])
        raise _example_msg(PLATFORM_TIKTOK, 'Link pencarian ini tidak berisi kata kunci.')
    if _TT_SHORT.match(parts.hostname):
        raise _example_msg(PLATFORM_TIKTOK, 'Link pendek TikTok biasanya mengarah ke satu video.')
    if not segs or not segs[0].startswith('@') or len(segs[0]) < 2:
        raise _example_msg(PLATFORM_TIKTOK, 'Link ini bukan link profil.')
    if len(segs) > 1 and segs[1] in ('video', 'photo'):
        raise _example_msg(PLATFORM_TIKTOK, 'Link ini mengarah ke satu konten, bukan profil.')
    user = segs[0][1:]
    if not re.fullmatch(r'[\w.\-]{1,64}', user):
        raise _example_msg(PLATFORM_TIKTOK, 'Username pada link tidak valid.')
    return ParsedSource(PLATFORM_TIKTOK, 'tiktok_profile', f'https://www.tiktok.com/@{user}', username=user)


_PIN_RESERVED = {
    'pin', 'search', 'ideas', 'today', 'explore', 'business', 'settings', 'categories',
    'topics', 'shopping', 'login', 'signup', 'password', 'about', 'news_hub',
    'homefeed', 'videos', 'notifications', 'resource', 'oauth', 'help',
}
_PIN_PROFILE_TABS = {'_saved', '_created', 'pins', '_pins', '_boards', '_profile', 'boards', '_shop', 'followers', 'following'}


def _parse_pinterest(parts, segs) -> ParsedSource:
    if parts.hostname.lower() == 'pin.it':
        raise _example_msg(PLATFORM_PINTEREST, 'Link pendek pin.it tidak bisa dipastikan tujuannya.')
    if not segs:
        raise _example_msg(PLATFORM_PINTEREST, 'Link ini belum menunjuk profil atau board.')
    first = segs[0].lower()
    if first == 'pin':
        raise _example_msg(PLATFORM_PINTEREST, 'Link ini mengarah ke satu Pin.')
    if first in _PIN_RESERVED or first.startswith('_'):
        raise _example_msg(PLATFORM_PINTEREST, 'Link ini bukan profil atau board.')
    user = segs[0]
    if len(segs) == 1 or segs[1].lower() in _PIN_PROFILE_TABS:
        return ParsedSource(PLATFORM_PINTEREST, 'profile', f'https://www.pinterest.com/{user}/', username=user)
    board = segs[1]
    if board.startswith('_'):
        raise _example_msg(PLATFORM_PINTEREST, 'Bagian link setelah nama profil tidak dikenali.')
    return ParsedSource(PLATFORM_PINTEREST, 'board', f'https://www.pinterest.com/{user}/{board}/',
                        username=user, board=board)


_FB_SINGLE = {'watch', 'reel', 'reels', 'story.php', 'permalink.php', 'photo', 'photo.php', 'photos',
              'video.php', 'posts', 'share', 'events', 'groups', 'gaming', 'live', 'stories', 'hashtag',
              'marketplace', 'messages', 'notes', 'media', 'ads', 'login', 'login.php', 'help',
              'search', 'friends', 'pages', 'plugins', 'dialog', 'sharer', 'sharer.php', 'l.php', 'flx'}
_FB_PAGE_TABS = {'videos', 'reels', 'about', 'photos', 'posts', 'community', 'mentions', 'reviews', 'live_videos', 'events', 'shop', 'videos_by'}


def _parse_facebook(parts, segs) -> ParsedSource:
    host = parts.hostname.lower()
    if host in ('fb.watch', 'fb.me'):
        raise _example_msg(PLATFORM_FACEBOOK, 'Link ini mengarah ke satu video atau tautan pendek.')
    if not segs:
        raise _example_msg(PLATFORM_FACEBOOK, 'Link ini belum menunjuk fanspage.')
    first = segs[0].lower()
    if first == 'profile.php':
        pid = (parse_qs(parts.query).get('id') or [''])[0]
        if not pid.isdigit():
            raise _example_msg(PLATFORM_FACEBOOK, 'Link profile.php tidak memuat ID.')
        return ParsedSource(PLATFORM_FACEBOOK, 'page', f'https://www.facebook.com/profile.php?id={pid}', username=pid)
    if first == 'people' and len(segs) >= 3 and segs[2].isdigit():
        return ParsedSource(PLATFORM_FACEBOOK, 'page', f'https://www.facebook.com/profile.php?id={segs[2]}', username=segs[2])
    if first == 'pg' and len(segs) >= 2:
        segs = segs[1:]
        first = segs[0].lower()
    if first in _FB_SINGLE:
        raise _example_msg(PLATFORM_FACEBOOK, 'Link ini mengarah ke satu konten atau halaman lain, bukan fanspage.')
    if len(segs) >= 2:
        tab = segs[1].lower()
        if tab in ('videos', 'posts', 'photos', 'reel') and len(segs) >= 3:
            raise _example_msg(PLATFORM_FACEBOOK, 'Link ini mengarah ke satu konten, bukan fanspage.')
        if tab not in _FB_PAGE_TABS:
            raise _example_msg(PLATFORM_FACEBOOK, 'Link ini bukan link fanspage.')
    slug = segs[0]
    if not re.fullmatch(r'[\w.\-]{2,100}', slug):
        raise _example_msg(PLATFORM_FACEBOOK, 'Nama fanspage pada link tidak valid.')
    return ParsedSource(PLATFORM_FACEBOOK, 'page', f'https://www.facebook.com/{slug}', username=slug)
