"""The local web server the PipTV window talks to.

It listens on this computer only (127.0.0.1), on a port chosen by the system, and every request that
reads or changes something needs the secret that only the window received. The TV never sees this
server: the TV has its own (piptv/server.py), which is on only while PipTV is on.

  GET  /                   the window's page (and /app.js, /style.css, /i18n.js, /fonts/..., /logo.png)
  GET  /api/state          everything the window shows
  POST /api/<action>       something the user asked for; the body is JSON with the arguments
"""
import hmac
import http.server
import json
import os
import secrets
import urllib.parse

from .. import paths
from ..server import TOKEN_HEADER, is_direct_address

UI = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ui')
MAX_BODY = 1 << 20       # the window only sends small JSON (paths, names, settings)
TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
         '.css': 'text/css; charset=utf-8', '.png': 'image/png', '.ttf': 'font/ttf', '.svg': 'image/svg+xml'}

# what the window may ask for: action -> (program) -> function taking the JSON body as keyword arguments
ACTIONS = {
    'power': lambda p: lambda on=True: p.turn_on() if on else p.turn_off(),
    'add': lambda p: p.jobs.add,
    'choose': lambda p: p.choose,
    'item': lambda p: p.jobs.set_item,
    'group': lambda p: p.jobs.set_group,
    'remove': lambda p: p.jobs.remove,
    'clear': lambda p: p.jobs.clear,
    'options': lambda p: p.jobs.set_options,
    'start': lambda p: p.jobs.start,
    'pause': lambda p: p.jobs.pause,
    'resume': lambda p: p.jobs.resume,
    'stop': lambda p: p.jobs.stop,
    'settings': lambda p: p.set_settings,
    'choose_library': lambda p: p.choose_library,
    'open_folder': lambda p: p.open_folder,
    'rescan': lambda p: lambda: p.rescan() or True,
    'tv_save': lambda p: p.tv_save,
    'tv_test': lambda p: p.tv_test,
    'tv_install': lambda p: p.tv_install,
    'tv_open': lambda p: p.tv_open,
    'tv_scan': lambda p: p.tv_scan,
    'tv_password': lambda p: p.tv_password,
    'diagnose': lambda p: p.diagnose,
    'system': lambda p: p.open_system,
    'report': lambda p: p.report,
    'dropped': lambda p: p.dropped,
    # the Library screen
    'edit': lambda p: p.catalog.edit,
    'move': lambda p: p.catalog.move,
    'watched': lambda p: p.catalog.watched,
    'delete': lambda p: p.catalog.remove,
    'image_set': lambda p: p.catalog.set_image,
    'image_clear': lambda p: p.catalog.clear_image,
    'image_choose': lambda p: p.choose_image,
    'frame_use': lambda p: p.catalog.use_frame,
    'covers': lambda p: p.set_covers,
    'tmdb_save': lambda p: p.tmdb_save,
    'tmdb_forget': lambda p: p.tmdb_forget,
    'tmdb_search': lambda p: p.tmdb_search,
    'match': lambda p: p.title_match,
    'link': lambda p: p.open_link,
}


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def _send(self, body: bytes, content_type: str, code: int = 200):
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def _json(self, data, code=200):
        self._send(json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8'),
                   'application/json; charset=utf-8', code)

    def _authorized(self) -> bool:
        token = self.headers.get(TOKEN_HEADER) or ''
        if hmac.compare_digest(token, self.server.token):
            return True
        self._json({'ok': False, 'error': 'not from the PipTV window'}, 403)
        return False

    def _static(self, folder: str, name: str):
        name = os.path.basename(name)               # no folders: nothing outside `folder` can be asked for
        path = os.path.join(folder, name)
        kind = TYPES.get(os.path.splitext(name)[1].lower())
        if not kind or not os.path.isfile(path):
            return self._json({'ok': False, 'error': 'not found'}, 404)
        with open(path, 'rb') as f:
            self._send(f.read(), kind)

    def _addressed_right(self) -> bool:
        """Only "127.0.0.1:<port>" (or localhost): a page of another site renamed to point here is refused."""
        if is_direct_address(self.headers.get('Host', '')):
            return True
        self._json({'ok': False, 'error': 'only by address'}, 403)
        return False

    def do_GET(self):
        if not self._addressed_right():
            return
        url = urllib.parse.urlsplit(self.path)
        route = url.path
        program = self.server.program
        if route == '/api/state':
            if self._authorized():
                self._json(program.snapshot())
        elif route == '/api/library':
            if self._authorized():
                self._json(program.catalog.listing())
        elif route.startswith('/api/title/'):
            if self._authorized():
                # a title that is no longer there is a normal answer (it was just removed), not an error
                self._json(program.catalog.detail(route[11:]) or {'gone': True})
        elif route.startswith('/img/') and route.count('/') == 3:
            # pictures of the library: their addresses cannot be guessed, so <img> can load them as they are
            _, _, key, kind = route.split('/')
            path = program.library.image(key, kind)
            if path:
                with open(path, 'rb') as f:
                    self._send(f.read(), 'image/jpeg')
            else:
                self._json({'ok': False, 'error': 'not found'}, 404)
        elif route.startswith('/frame/'):
            # a frame of a video, for choosing pictures; <img> cannot send the secret as a header
            query = urllib.parse.parse_qs(url.query)
            if not hmac.compare_digest((query.get('k') or [''])[0], self.server.token):
                return self._json({'ok': False, 'error': 'not from the PipTV window'}, 403)
            try:
                seconds = float((query.get('t') or ['0'])[0])
            except ValueError:
                seconds = 0.0
            data = program.catalog.frame(route[7:], seconds)
            if data:
                self._send(data, 'image/jpeg')
            else:
                self._json({'ok': False, 'error': 'not found'}, 404)
        elif route in ('/', '/index.html'):
            self._static(UI, 'index.html')
        elif route.startswith('/fonts/'):
            self._static(os.path.join(paths.roku_app_dir(), 'fonts'), route[7:])
        elif route == '/logo.png':
            self._static(os.path.join(paths.roku_app_dir(), 'images'), 'logo_hd.png')
        elif route in ('/icon.png', '/favicon.ico'):
            self._static(os.path.join(paths.roku_app_dir(), 'images'), 'icone_hd.png')
        else:
            self._static(UI, route.lstrip('/'))

    def do_POST(self):
        if not self._addressed_right():
            self.close_connection = True
            return
        route = urllib.parse.urlsplit(self.path).path
        if not route.startswith('/api/') or not self._authorized():
            self.close_connection = True            # the body was not read: do not reuse the connection
            if not route.startswith('/api/'):
                self._json({'ok': False, 'error': 'not found'}, 404)
            return
        try:
            length = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            self.close_connection = True
            return self._json({'ok': False, 'error': 'body too large'}, 413)
        raw = self.rfile.read(length) if length else b''
        action = ACTIONS.get(route[5:])
        if action is None:
            return self._json({'ok': False, 'error': 'unknown action'}, 404)
        try:
            body = json.loads(raw or b'{}')
            if not isinstance(body, dict):
                raise TypeError('the body must be a JSON object')
            result = action(self.server.program)(**body)
        except (ValueError, TypeError) as exc:
            return self._json({'ok': False, 'error': str(exc)}, 400)
        self._json({'ok': bool(result) if not isinstance(result, dict) else True,
                    'result': result if isinstance(result, dict) else None})

    def handle(self):
        try:
            super().handle()
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            pass                            # the page stopped waiting for an answer (a picture it no longer shows)

    def log_message(self, fmt, *args):
        pass


class Control(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, program, port: int = 0):
        self.program = program
        self.token = secrets.token_urlsafe(24)
        super().__init__(('127.0.0.1', port), Handler)

    @property
    def url(self) -> str:
        """Address of the window's page. The secret travels after the #, which browsers never send anywhere."""
        return f'http://127.0.0.1:{self.server_address[1]}/#token={self.token}'
