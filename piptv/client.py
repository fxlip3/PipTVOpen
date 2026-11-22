"""Talking to a running PipTV server from this computer (the converter, the command line, the window)."""
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

from . import config, paths
from .server import TOKEN_HEADER


def state() -> dict:
    """{"pid", "port", "token"} of the running server, or {} when there is none."""
    return config.read_json(paths.server_state_file())


def _url(route: str, st: dict) -> str:
    return f"http://127.0.0.1:{st.get('port') or config.load().get('port', 8090)}/{route}"


def is_running(timeout: float = 1.5) -> bool:
    st = state()
    if not st:
        return False
    try:
        with urllib.request.urlopen(_url('api', st), timeout=timeout) as resp:
            return json.load(resp).get('piptv') == 'ok'
    except (OSError, ValueError):
        return False


def _post(route: str, timeout: float):
    st = state()
    if not st:
        return None
    req = urllib.request.Request(_url(route, st), data=b'{}', method='POST',
                                 headers={TOKEN_HEADER: st.get('token', ''), 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.load(resp)
    except (OSError, ValueError):
        return None


def reload(timeout: float = 20) -> bool:
    """If PipTV is on, ask it to read the library again (and fetch posters/overviews of the new titles)."""
    return _post('api/reload', timeout) is not None


def shutdown(wait: float = 5) -> bool:
    """Stop the server. True when it is off at the end."""
    st = state()
    if not st:
        return True
    _post('api/shutdown', 3)
    end = time.time() + wait
    while time.time() < end and is_running(0.5):
        time.sleep(0.25)
    if is_running(0.5) and str(st.get('pid', '')).isdigit() and os.name == 'nt':     # did not answer: force it
        subprocess.run(['taskkill', '/PID', str(st['pid']), '/T', '/F'], capture_output=True,
                       creationflags=0x08000000)
    if is_running(0.5):
        return False
    try:
        os.remove(paths.server_state_file())
    except OSError:
        pass
    return True
