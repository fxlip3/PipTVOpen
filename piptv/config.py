"""Settings (config.json in the data folder) and small JSON helpers."""
import json
import locale
import os
import secrets

from . import paths

DEFAULTS = {
    'port': 8090,
    'libraries': [],             # folders with the converted videos; empty = paths.default_library()
    'language': 'auto',          # interface and metadata language: 'auto', 'pt-BR', 'en-US', ...
    'subtitle_languages': [],    # preferred subtitle/audio languages ('pt', 'en', ...); empty = from 'language'
    'tmdb_key': '',              # the user's own TMDB key (v4 token or v3 key); empty = TMDB is not used
    'roku': {},                  # {"ip", "user", "password"} of the TV in developer mode
    'encoders': {},              # result of the encoder detection (see encoders.py)
    'tv_key': '',                # the TV password (made by tv_key(); the TV app gets it inside its package)
}


def read_json(path, default=None):
    try:
        with open(path, encoding='utf-8-sig') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {} if default is None else default


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def load() -> dict:
    cfg = dict(DEFAULTS)
    saved = read_json(paths.config_file())
    if isinstance(saved, dict):
        cfg.update(saved)
    return cfg


def save(cfg: dict) -> None:
    write_json(paths.config_file(), cfg)


def update(**changes) -> dict:
    cfg = load()
    cfg.update(changes)
    save(cfg)
    return cfg


def tv_key() -> str:
    """The password the TV app shows in every request. Made once, at random, and kept in config.json: nobody
    types it. "Update the app on the TV" puts it inside the app's package."""
    key = load().get('tv_key')
    if not isinstance(key, str) or len(key) < 20:
        key = secrets.token_urlsafe(24)          # letters, digits, - and _: fine inside an address
        update(tv_key=key)
    return key


def system_language() -> str:
    """Language of the operating system as 'pt-BR', 'en-US', ..."""
    tag = ''
    if os.name == 'nt':
        try:
            import ctypes
            tag = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), '')
        except (AttributeError, OSError):
            tag = ''
    if not tag:
        tag = (os.environ.get('LC_ALL') or os.environ.get('LANG') or locale.getlocale()[0] or '')
    tag = tag.split('.')[0].replace('_', '-')
    return tag if len(tag) >= 2 and tag[:2].isalpha() else 'en-US'


def language(cfg: dict | None = None) -> str:
    cfg = load() if cfg is None else cfg
    chosen = cfg.get('language') or 'auto'
    return system_language() if chosen == 'auto' else chosen


def subtitle_languages(cfg: dict | None = None) -> list[str]:
    cfg = load() if cfg is None else cfg
    chosen = [str(c).lower()[:2] for c in cfg.get('subtitle_languages') or [] if c]
    return chosen or [language(cfg)[:2].lower()]


def libraries(cfg: dict | None = None) -> list[str]:
    cfg = load() if cfg is None else cfg
    return [os.path.abspath(p) for p in cfg.get('libraries') or [paths.default_library()]]
