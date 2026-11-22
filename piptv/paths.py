"""Where PipTV keeps things.

The program and the user's data live in different places:

  program   the folder PipTV was installed to (or the repository, when running from source)
  data      settings, cache, watch progress, logs   -> %APPDATA%\\PipTV on Windows
  library   the converted videos                    -> chosen by the user (default: Videos\\PipTV)

Set the PIPTV_DATA environment variable to keep the data somewhere else (tests and portable installs do).
"""
import os
import sys

APP_NAME = 'PipTV'


def app_dir() -> str:
    """Folder with the program's own files (ffmpeg, the Roku app, ...)."""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def data_dir() -> str:
    env = os.environ.get('PIPTV_DATA')
    if env:
        return os.path.abspath(env)
    home = os.path.expanduser('~')
    if os.name == 'nt':
        return os.path.join(os.environ.get('APPDATA') or os.path.join(home, 'AppData', 'Roaming'), APP_NAME)
    if sys.platform == 'darwin':
        return os.path.join(home, 'Library', 'Application Support', APP_NAME)
    return os.path.join(os.environ.get('XDG_CONFIG_HOME') or os.path.join(home, '.config'), APP_NAME.lower())


def config_file() -> str:
    return os.path.join(data_dir(), 'config.json')


def progress_file() -> str:
    return os.path.join(data_dir(), 'progress.json')


def server_state_file() -> str:
    """Written while the server runs: {"pid", "port", "token"}."""
    return os.path.join(data_dir(), 'server.json')


def cache_dir() -> str:
    return os.path.join(data_dir(), 'cache')


def image_cache_dir() -> str:
    return os.path.join(cache_dir(), 'img')


def probe_cache_file() -> str:
    return os.path.join(cache_dir(), 'probe.json')


def log_dir() -> str:
    return os.path.join(data_dir(), 'logs')


def default_library() -> str:
    return os.path.join(os.path.expanduser('~'), 'Videos', APP_NAME)


def roku_app_dir() -> str:
    return os.path.join(app_dir(), 'roku-app')


def bundled_ffmpeg_dir() -> str:
    """Where the installer puts ffmpeg.exe and ffprobe.exe."""
    return os.path.join(app_dir(), 'ffmpeg')
