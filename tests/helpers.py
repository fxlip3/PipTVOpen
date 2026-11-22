"""Small helpers shared by the tests."""
import hashlib
import http.server
import io
import json
import re
import socket
import socketserver
import threading
import time
import urllib.parse
import zipfile

from PIL import Image

GOOD_KEY = '0123456789abcdef0123456789abcdef'


def wait_for(condition, seconds=60, what='condition'):
    end = time.time() + seconds
    while time.time() < end:
        if condition():
            return
        time.sleep(0.05)
    raise AssertionError(f'timed out waiting for {what}')


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def jpeg(color=(200, 30, 30), size=(300, 450)) -> bytes:
    out = io.BytesIO()
    Image.new('RGB', size, color).save(out, 'JPEG')
    return out.getvalue()


def by_name(catalog, name):
    listed = next(t for t in catalog.listing()['titles'] if t['name'] == name)
    return catalog.detail(listed['id'])


# ---------------------------------------------------------------- a TMDB that lives in the test

class FakeTMDB(http.server.BaseHTTPRequestHandler):
    MOVIE = {'id': 11, 'title': 'Movie', 'original_title': 'Le Movie', 'release_date': '2019-05-01', 'popularity': 9,
             'overview': 'About the movie.', 'poster_path': '/movie-poster.jpg', 'backdrop_path': '/movie-back.jpg',
             'genres': [{'name': 'Drama'}, {'name': 'Crime'}]}
    OTHER = {'id': 12, 'title': 'Movie Two', 'release_date': '2021-01-01', 'popularity': 5, 'overview': 'The other one.',
             'poster_path': '/other-poster.jpg', 'backdrop_path': None, 'genres': [{'name': 'Comedy'}]}
    SHOW = {'id': 21, 'name': 'Show', 'original_name': 'Show', 'first_air_date': '2020-02-02', 'popularity': 7,
            'overview': 'About the show.', 'poster_path': '/show-poster.jpg', 'backdrop_path': '/show-back.jpg',
            'genres': [{'name': 'Mystery'}],
            'seasons': [{'season_number': 1, 'name': 'First Part'}, {'season_number': 2, 'name': 'Second Part'}]}
    TV_WORD = 'show'                # a search for series finds SHOW when it has this word

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(url.query)
        self.server.requests.append(url.path)
        if url.path.startswith('/t/p/'):
            return self._send(jpeg((30, 30, 200)), 'image/jpeg')
        ok = query.get('api_key') == [GOOD_KEY] or self.headers.get('Authorization') == 'Bearer eyJhbGciOi.good.key'
        if not ok:
            return self._send(b'{"success":false,"status_code":7}', 'application/json', 401)
        path = url.path[3:]
        answer = None
        if path == 'authentication':
            answer = {'success': True}
        elif path == 'search/movie':
            wanted = (query.get('query') or [''])[0].lower()
            year = (query.get('primary_release_year') or [''])[0]
            answer = {'results': [m for m in (self.MOVIE, self.OTHER) if wanted and wanted.split()[0] in m['title'].lower()
                                  and m['release_date'].startswith(year)]}
        elif path == 'search/tv':
            wanted = (query.get('query') or [''])[0].lower()
            year = (query.get('first_air_date_year') or [''])[0]
            answer = {'results': [self.SHOW] if self.TV_WORD in wanted and self.SHOW['first_air_date'].startswith(year) else []}
        elif path in ('movie/11', 'movie/12', 'tv/21'):
            answer = {'movie/11': self.MOVIE, 'movie/12': self.OTHER, 'tv/21': self.SHOW}[path]
        elif path.endswith('/images'):
            answer = {'posters': [], 'backdrops': []}
        elif path.startswith('tv/21/season/'):
            n = path.rsplit('/', 1)[1]
            answer = {'overview': f'Season {n}.', 'air_date': '2020-02-02', 'poster_path': f'/season{n}.jpg',
                      'episodes': [{'episode_number': 1, 'name': f'S{n} first', 'overview': 'It begins.', 'still_path': '/s1.jpg'},
                                   {'episode_number': 2, 'name': f'S{n} second', 'overview': '', 'still_path': None}]}
        if answer is None:
            return self._send(b'{}', 'application/json', 404)
        self._send(json.dumps(answer).encode(), 'application/json')

    def _send(self, body, kind, code=200):
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


# ---------------------------------------------------------------- a Roku TV that lives in the test

TV_USER, TV_PASSWORD, TV_REALM, TV_NONCE = 'rokudev', 's3cret', 'rokudev', 'abc123'

DEVICE_INFO = """<?xml version="1.0" encoding="UTF-8" ?>
<device-info>
  <model-name>Pretend 4K</model-name>
  <friendly-model-name>Roku TV</friendly-model-name>
  <user-device-name>{name}</user-device-name>
  <software-version>16.0.4</software-version>
  <power-mode>{power}</power-mode>
  <developer-enabled>{developer}</developer-enabled>
  <ecp-setting-mode>{mode}</ecp-setting-mode>
</device-info>"""


def _md5(text):
    return hashlib.md5(text.encode()).hexdigest()


class FakeRoku(http.server.BaseHTTPRequestHandler):
    """A pretend TV on one port: the control protocol (no password) and the developer installer (HTTP Digest),
    which behaves like the real one: without the password it answers at once and drops the connection."""
    protocol_version = 'HTTP/1.1'

    def _answer(self, body=b'', code=200):
        self.send_response(code)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _control(self) -> bool:
        tv, path = self.server, self.path
        if path == '/query/device-info':
            self._answer(DEVICE_INFO.format(name=tv.name, power=tv.power, mode=tv.mode,
                                            developer=str(tv.developer).lower()).encode())
        elif path in ('/query/apps', '/query/active-app') or path.startswith(('/launch/', '/keypress/')):
            if tv.mode != 'enabled' and path != '/query/active-app':
                self._answer(code=403)                  # "Control by mobile apps" is restricted on this TV
            elif path == '/query/apps':
                dev = f'<app id="dev" type="appl" version="{tv.dev_app[1]}">{tv.dev_app[0]}</app>' if tv.dev_app else ''
                self._answer(f'<apps><app id="12" type="appl" version="5.0.1">Some Channel</app>{dev}</apps>'.encode())
            elif path == '/query/active-app':
                app = f'<app id="dev" version="{tv.dev_app[1]}">{tv.dev_app[0]}</app>' if tv.opened and tv.dev_app \
                    else '<app>Roku</app>'
                self._answer(f'<active-app>{app}</active-app>'.encode())
            else:
                if path.startswith('/launch/'):
                    tv.opened = True
                tv.asked.append(path)
                self._answer()
        else:
            return False
        return True

    def _authorized(self):
        header = self.headers.get('Authorization', '')
        f = {k: quoted or bare for k, quoted, bare in re.findall(r'(\w+)=(?:"([^"]*)"|([^,\s]+))', header)}
        if not header.startswith('Digest ') or f.get('username') != TV_USER or f.get('nonce') != TV_NONCE:
            return False
        expected = _md5(f"{_md5(f'{TV_USER}:{TV_REALM}:{self.server.password}')}:{TV_NONCE}:{f.get('nc')}:"
                        f"{f.get('cnonce')}:auth:{_md5(f'{self.command}:{self.path}')}")
        return f.get('response') == expected and f.get('uri') == self.path

    def _deny(self):
        self.server.denied.append(self.command)
        self.send_response(401)
        self.send_header('WWW-Authenticate', f'Digest qop="auth", realm="{TV_REALM}", nonce="{TV_NONCE}"')
        self.send_header('Content-Length', '0')
        self.send_header('Connection', 'close')
        self.end_headers()
        self.close_connection = True

    def do_GET(self):
        if self._control():
            return
        if not self.server.developer:               # no developer mode: there is no installer to talk to
            self.close_connection = True
            return self.connection.close()
        if not self._authorized():
            return self._deny()
        self._answer(b'\x89PNG fake screen' if self.path.startswith('/pkgs/dev.png') else b'<title>Installer</title>')

    def do_POST(self):
        if self.path.startswith(('/launch/', '/keypress/')):
            self.rfile.read(int(self.headers.get('Content-Length') or 0))
            self._control()
            return
        if not self._authorized():
            return self._deny()
        data = self.rfile.read(int(self.headers['Content-Length']))
        tv = self.server
        tv.uploads.append((self.path, data))
        if self.path == '/plugin_install':
            try:
                with zipfile.ZipFile(io.BytesIO(data[data.index(b'PK\x03\x04'):])) as package:
                    names = package.namelist()
                    manifest = dict(line.split('=', 1) for line in package.read('manifest').decode().split() if '=' in line)
                    tv.config = json.loads(package.read('config.json')) if 'config.json' in names else {}
            except (ValueError, KeyError, zipfile.BadZipFile):
                manifest = {}
            tv.dev_app = (manifest.get('title', '?'), '.'.join(manifest.get(k, '0') for k in
                                                               ('major_version', 'minor_version', 'build_version')))
            tv.opened = True
            self._answer(b'<script>var params = {"messages":[{"text":"Install Success.","type":"success"}]};</script>')
        else:
            self._answer(b'<img src="pkgs/dev.png?time=1">')

    def log_message(self, *args):
        pass


class FakeShell(socketserver.StreamRequestHandler):
    """The TV's developer shell: it knows which developer app is installed even when the control protocol
    will not say, and it presses keys."""

    def handle(self):
        tv = self.server.tv
        try:
            self.wfile.write(b'Roku developer shell\r\n> ')
            for line in self.rfile:
                command = line.decode('utf-8', 'replace').strip()
                if command == 'plugins':
                    listing = '   12 [usg 1] [ref 3] cmpl  Some Channel, 5.0.1\r\n'
                    if tv.dev_app:
                        listing += f'  dev [usg 0] [ref 0] cmpl  {tv.dev_app[0]}, {tv.dev_app[1]}\r\n'
                    self.wfile.write(listing.encode())
                    return                              # hang up: the program does not have to wait for silence
                if command.startswith('press '):
                    tv.keys.append(command[6:])
        except OSError:
            pass                                        # the program hung up


def start_fake_roku(name='TV da Sala', mode='enabled', developer=True, dev_app=None, password=TV_PASSWORD):
    """A pretend TV: `.server_port` answers the control protocol and the installer, `.shell_port` the developer
    shell. `mode` is the TV's "Control by mobile apps" setting ('enabled' or 'limited'). Stop it with `.stop()`."""
    tv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), FakeRoku)
    tv.name, tv.mode, tv.developer, tv.dev_app, tv.password = name, mode, developer, dev_app, password
    tv.power, tv.opened, tv.config = 'PowerOn', False, None
    tv.denied, tv.uploads, tv.asked, tv.keys = [], [], [], []
    shell = socketserver.ThreadingTCPServer(('127.0.0.1', 0), FakeShell)
    shell.daemon_threads = True
    shell.tv = tv
    tv.shell_port = shell.server_address[1]
    threads = [threading.Thread(target=s.serve_forever, daemon=True) for s in (tv, shell)]
    for thread in threads:
        thread.start()

    def stop():
        for s in (tv, shell):
            s.shutdown()
            s.server_close()
        for thread in threads:
            thread.join(5)

    tv.stop = stop
    return tv
