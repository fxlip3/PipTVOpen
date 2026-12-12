"""The PipTV server: catalogue, images, progress and videos for the TV app.

It only runs while PipTV is open. Nothing is installed as a service and nothing starts with the computer.

For the TV (a device on the home network that knows the TV password, read only except for watch progress).
The password comes first in every address: /k/<password>/api/home. The TV app has it inside its package
(config.tv_key(), sent by "Update the app on the TV"); nobody types it. Without it only GET /api answers
(that this is a PipTV, and which version), so the app can still find the computer and say what is wrong.
  GET  /api/home                 rows of the home screen
  GET  /api/title/<id>           seasons and episodes of a title
  POST /api/progress             {"episode": id, "position": seconds, "duration": seconds}
  GET  /img/<key>/<kind>         JPEG in the TV's size (poster, landscape, episode, backdrop, thumb)
  GET  /video/<id>               the video (with Range: seeking)
  GET  /subtitle/<id>/<n>.srt    a separate subtitle, cleaned for the Roku

For this computer only (needs the token written to server.json in the data folder):
  POST /api/reload               read the library folders again (after converting something)
  POST /api/shutdown             stop the server

The TV app finds this computer by itself: it shouts "PIPTV?" to the whole home network (UDP broadcast,
port DISCOVERY_PORT) and `Beacon` answers on which port the server is.
"""
import hmac
import http.server
import ipaddress
import json
import os
import re
import secrets
import socket
import socketserver
import threading
import time
import urllib.parse

from . import __version__, config, paths, srt
from .library import Library
from .network import local_ip

TOKEN_HEADER = 'X-PipTV-Token'
APP_HEADER = 'X-PipTV-App'          # the TV app says its version in every request
API_LEVEL = 2                       # grows when an older TV app would no longer understand this server
                                    # (2: the TV password; an app of level 1 is told to update)
DISCOVERY_PORT = 8090               # UDP; fixed, because the TV app has to know it before it knows anything else
DISCOVERY_QUESTION = b'PIPTV?'
MAX_BODY = 64 * 1024                # the TV only ever posts a few bytes of progress


def is_home_network(address: str) -> bool:
    """Only devices on the local network may talk to the server."""
    try:
        ip = ipaddress.ip_address(address.split('%')[0])
    except ValueError:
        return False
    if getattr(ip, 'ipv4_mapped', None):
        ip = ip.ipv4_mapped
    return ip.is_loopback or ip.is_private or ip.is_link_local


def is_direct_address(host: str) -> bool:
    """Was this request addressed to an IP (as the TV app always does) or to "localhost"?

    A web page in a browser of the house can point a name of its own at this computer ("DNS rebinding") and then
    read the catalogue as if it were a TV. Its requests carry that name in the Host header: refusing every name
    stops it.
    """
    host = (host or '').strip()
    if host.startswith('['):                        # [IPv6]:port
        host = host[1:].split(']', 1)[0]
    elif host.count(':') == 1:                      # IPv4:port or name:port
        host = host.split(':', 1)[0]
    if host.lower() == 'localhost':
        return True
    try:
        ipaddress.ip_address(host.split('%')[0])
        return True
    except ValueError:
        return False


def hide_key(text: str) -> str:
    """The TV password never goes to the log (nor to a problem report made from it)."""
    return re.sub(r'/k/[^/\s"]+', '/k/***', text)


def is_this_computer(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split('%')[0])
    except ValueError:
        return False
    if getattr(ip, 'ipv4_mapped', None):
        ip = ip.ipv4_mapped
    return ip.is_loopback


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    IDLE_SECONDS = 60       # a connection that sends no request for this long is closed (one thread each)

    def handle_one_request(self):
        self.connection.settimeout(self.IDLE_SECONDS)      # waiting for the request and reading it
        super().handle_one_request()

    @property
    def library(self) -> Library:
        return self.server.library

    # ------------------------------------------------------------ answers
    def _json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def _error(self, code, message=''):
        self._json({'error': message or str(code)}, code)

    def _file(self, path, content_type, cache=False):
        size = os.path.getsize(path)
        start, end, partial = 0, size - 1, False
        m = re.match(r'bytes=(\d*)-(\d*)$', (self.headers.get('Range') or '').strip())
        if m:
            a, b = m.groups()
            if a == '':
                start, end = max(0, size - int(b or 0)), size - 1
            else:
                start, end = int(a), min(int(b) if b else size - 1, size - 1)
            if start >= size or start > end:
                self.send_response(416)
                self.send_header('Content-Range', f'bytes */{size}')
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
            partial = True
        self.send_response(206 if partial else 200)
        self.send_header('Content-Type', content_type)
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(end - start + 1))
        if partial:
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        self.send_header('Cache-Control', 'max-age=31536000' if cache else 'no-cache')
        self.end_headers()
        if self.command == 'HEAD':
            return
        self.connection.settimeout(None)    # a paused video stops reading for as long as it likes
        with open(path, 'rb') as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                block = f.read(min(1 << 18, left))
                if not block:
                    break
                self.wfile.write(block)
                left -= len(block)

    def _subtitle(self, path):
        with open(path, 'rb') as f:
            body = srt.for_tv(f.read()).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'text/plain; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    # ------------------------------------------------------------ who is asking
    def _allowed(self) -> bool:
        """Addressed by IP, from the home network. Also splits the address: self.parts, self.key_given."""
        path = urllib.parse.urlsplit(self.path).path
        self.parts = [urllib.parse.unquote(p) for p in path.strip('/').split('/')]
        self.key_given = None
        if len(self.parts) >= 2 and self.parts[0] == 'k':        # /k/<password>/the/route
            self.key_given, self.parts = self.parts[1], self.parts[2:] or ['']
        if not is_direct_address(self.headers.get('Host', '')):
            self._error(403, 'only by address')
            return False
        if is_home_network(self.client_address[0]):
            self.server.note_client(self.client_address[0], '/' + '/'.join(self.parts),
                                    self.headers.get(APP_HEADER) or '')
            return True
        self._error(403, 'only devices on the home network')
        return False

    def _key_ok(self) -> bool:
        return self.key_given is not None and hmac.compare_digest(self.key_given.encode('utf-8'),
                                                                  self.server.key.encode('utf-8'))

    def _wrong_key(self):
        # "piptv" in the answer: the app knows it found a PipTV, only without the right password
        self._json({'piptv': 'ok', 'error': 'key'}, 403)

    def _admin(self) -> bool:
        """Requests that change things on the PC: from this computer, with the token from server.json."""
        token = self.headers.get(TOKEN_HEADER) or ''
        if is_this_computer(self.client_address[0]) and hmac.compare_digest(token, self.server.token):
            return True
        self._error(403, 'only from the PipTV program on this computer')
        return False

    # ------------------------------------------------------------ routes
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self._allowed():
            return
        parts = self.parts
        if parts == [''] or parts == ['api']:                   # "are you a PipTV?": open, it shows nothing
            if self.key_given is not None and not self._key_ok():
                return self._wrong_key()
            return self._json({'piptv': 'ok', 'version': __version__, 'api': API_LEVEL,
                               'key': self.key_given is not None})
        if not self._key_ok():
            return self._wrong_key()
        lib = self.library
        try:
            if parts[:2] == ['api', 'home']:
                return self._json(lib.home())
            if parts[:2] == ['api', 'title'] and len(parts) == 3:
                t = lib.title(parts[2])
                return self._json(t) if t else self._error(404, 'title not found')
            if parts[0] == 'img' and len(parts) == 3:
                path = lib.image(parts[1], parts[2])
                return self._file(path, 'image/jpeg', cache=True) if path else self._error(404)
            if parts[0] == 'video' and len(parts) == 2:
                path = lib.video(parts[1])
                kind = 'video/x-matroska' if (path or '').lower().endswith('.mkv') else 'video/mp4'
                return self._file(path, kind) if path and os.path.exists(path) else self._error(404)
            if parts[0] == 'subtitle' and len(parts) == 3:
                path = lib.subtitle(parts[1], parts[2].split('.')[0])
                return self._subtitle(path) if path else self._error(404)
            self._error(404)
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            pass  # the TV drops connections when seeking: normal

    def do_POST(self):
        if not self._allowed():
            self.close_connection = True                # what was sent is not read: this conversation is over
            return
        try:
            length = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            self.close_connection = True
            return self._error(413, 'body too large')
        body = self.rfile.read(length) if length else b''
        route = '/' + '/'.join(self.parts).rstrip('/')
        if route == '/api/shutdown':
            if self._admin():
                self._json({'ok': True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        if route == '/api/reload':
            if self._admin():
                titles, episodes = self.library.scan()
                threading.Thread(target=self.server.update_metadata, daemon=True).start()   # TMDB + images
                self._json({'titles': titles, 'episodes': episodes})
            return
        if route == '/api/progress':
            if not self._key_ok():
                return self._wrong_key()
            try:
                d = json.loads(body or b'{}')
                ok = self.library.record(d['episode'], d['position'], d.get('duration'))
            except (ValueError, KeyError, TypeError):
                return self._error(400, 'invalid progress')
            return self._json({'ok': ok}, 200 if ok else 404)
        self._error(404)

    def handle(self):
        try:
            super().handle()
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            pass
        except OSError:
            if not self.server.closed:      # turned off in the middle of an answer: the connection was cut on purpose
                raise

    def log_message(self, fmt, *args):
        line = hide_key(str(args[0] if args else ''))
        if self.server.log and '/img/' not in line and not re.match(r'GET (/k/\S+)?/api HTTP', line):
            self.server.log(f'[{self.client_address[0]}] ' + hide_key(fmt % args))


class Beacon(threading.Thread):
    """Answers the TV app when it shouts on the home network, looking for this computer (UDP).

    The answer says on which port the server is. The app takes the computer's address from where the answer
    came from, so a computer with several addresses needs no guessing here.
    """

    def __init__(self, http_port: int, port: int | None = None):
        super().__init__(name='piptv-beacon', daemon=True)
        self.http_port = http_port
        self._closed = threading.Event()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            # a shout to everybody reaches every program listening on the port: another one there is no problem
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.sock.bind(('0.0.0.0', DISCOVERY_PORT if port is None else port))
            self.sock.settimeout(1)
        except OSError:
            self.sock.close()
            raise
        self.port = self.sock.getsockname()[1]

    def answer(self) -> bytes:
        return json.dumps({'piptv': 'ok', 'port': self.http_port, 'api': API_LEVEL,
                           'version': __version__}).encode('utf-8')

    def run(self):
        while not self._closed.is_set():
            try:
                question, sender = self.sock.recvfrom(512)
            except (TimeoutError, ConnectionResetError):    # Windows reports here an answer nobody received
                continue
            except OSError:
                return
            if question.strip().upper().startswith(DISCOVERY_QUESTION) and is_home_network(sender[0]):
                try:
                    self.sock.sendto(self.answer(), sender)
                except OSError:
                    pass

    def close(self):
        self._closed.set()
        try:
            self.sock.close()
        except OSError:
            pass


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    # On Windows, "reuse address" would let a second server take a port that is already in use.
    allow_reuse_address = os.name != 'nt'

    def __init__(self, library: Library, port: int, token: str | None = None, log=None, use_tmdb: bool = True,
                 discovery_port: int | None = None, key: str | None = None):
        self.library = library
        self.token = token or secrets.token_urlsafe(24)
        self.key = key or config.tv_key()       # the TV password
        self.log = log
        self.use_tmdb = use_tmdb
        self._metadata_lock = threading.Lock()
        self.clients = {}           # address of each TV -> when it last asked for something
        self.apps = {}              # address of each TV -> version of the PipTV app on it
        self.last_playback = 0.0    # when a TV last asked for video or saved progress
        self.beacon = None
        self.closed = False
        self._talking = set()       # connections in use: a TV keeps one open and goes on asking through it
        self._talking_lock = threading.Lock()
        super().__init__(('0.0.0.0', port), Handler)
        try:
            self.beacon = Beacon(self.port, discovery_port)
            self.beacon.start()
        except OSError as exc:      # the TV app still has the address it used last time, and its "type it" screen
            self.say(f'the TV app will not find this computer by itself: {exc}')

    @property
    def port(self) -> int:
        return self.server_address[1]

    def process_request(self, request, client_address):
        with self._talking_lock:
            self._talking.add(request)
        super().process_request(request, client_address)

    def shutdown_request(self, request):
        with self._talking_lock:
            self._talking.discard(request)
        super().shutdown_request(request)

    def server_close(self):
        """Off means off: besides not taking new connections, the ones a TV already has open are cut. Otherwise
        the TV would go on getting answers through them and never notice that PipTV was turned off."""
        self.closed = True
        if self.beacon is not None:
            self.beacon.close()
        super().server_close()
        with self._talking_lock:
            talking = list(self._talking)
        for request in talking:
            try:
                request.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def note_client(self, address: str, path: str, app: str = '') -> None:
        """Remember that a device talked to us (this computer's own programs do not count as a TV)."""
        if is_this_computer(address):
            return
        now = time.time()
        self.clients[address] = now
        if app:
            self.apps[address] = app
        if path.startswith(('/video/', '/api/progress')):
            self.last_playback = now

    def talked(self, address: str) -> float | None:
        """How many seconds ago this device last asked for something; None when it never did."""
        when = self.clients.get(address)
        return None if when is None else max(0.0, time.time() - when)

    def watching(self, within: float = 900) -> bool:
        """Is a TV in the middle of something? (A paused film counts for a while: the PC must not sleep.)"""
        return time.time() - self.last_playback < within

    def seen(self, within: float = 30) -> list[str]:
        now = time.time()
        return [a for a, t in self.clients.items() if now - t < within]

    def say(self, text):
        if self.log:
            self.log(text)

    def update_metadata(self):
        """Fetch what is missing from TMDB, read the library again and prepare the images (one run at a time)."""
        if not self._metadata_lock.acquire(blocking=False):
            return
        try:
            if self.use_tmdb:
                try:
                    from . import tmdb
                    if tmdb.complete(self.library.roots, log=self.say):
                        self.library.scan()
                        self.say('Posters and overviews from TMDB updated.')
                except Exception as exc:  # noqa: BLE001 - no internet: carry on with what there is
                    self.say(f'TMDB not available now: {exc}')
            self.library.prepare_images()
        finally:
            self._metadata_lock.release()


def serve(port: int | None = None, roots=None, log=print) -> None:
    """Run the server until it is told to stop (Ctrl+C or POST /api/shutdown)."""
    cfg = config.load()
    library = Library(roots or config.libraries(cfg))
    log('Reading the library…')
    titles, episodes = library.scan()
    log(f'{titles} title(s), {episodes} episode(s) in: ' + ', '.join(library.roots))
    state_file = paths.server_state_file()
    with Server(library, port or cfg.get('port', 8090), log=log) as srv:
        config.write_json(state_file, {'pid': os.getpid(), 'port': srv.port, 'token': srv.token})
        threading.Thread(target=srv.update_metadata, daemon=True).start()
        log(f'PipTV is on: http://{local_ip()}:{srv.port}/')
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            try:
                os.remove(state_file)
            except OSError:
                pass
            log('Off.')
