"""Talking to a Roku TV in developer mode: install the PipTV app, press keys, read the debug console.

The TV's address and developer password live in config.json:  "roku": {"ip", "user", "password"}.
"""
import concurrent.futures
import hashlib
import io
import json
import os
import re
import secrets
import select
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile

from . import network, paths

APP_TITLE = 'PipTV'      # the title in roku-app/manifest
SSDP = ('239.255.255.250', 1900)    # where devices of a home network are asked "who is there?"


class Roku:
    ECP_PORT, SHELL_PORT, CONSOLE_PORT = 8060, 8080, 8085       # the installer is the address itself (port 80)

    def __init__(self, ip: str, user: str = 'rokudev', password: str = ''):
        self.ip, self.user, self.password = ip, user or 'rokudev', password
        self.host = ip.split(':')[0]

    # ------------------------------------------------------------ developer installer (port 80, digest auth)
    #
    # Every request is sent already authenticated. The usual way (send, get a 401, send again with the
    # password) does not work for the upload: the TV answers 401 and drops the connection while the package
    # is still being sent, which shows up as a random "connection aborted".
    def _challenge(self) -> dict:
        """What the installer asks for: {"realm", "nonce", "qop", ...}. Empty when it asks for nothing."""
        try:
            urllib.request.urlopen(f'http://{self.ip}/', timeout=10).close()
            return {}
        except urllib.error.HTTPError as err:
            header = err.headers.get('WWW-Authenticate', '')
            if err.code != 401 or not header.lower().startswith('digest'):
                raise
            return {k.lower(): quoted or bare for k, quoted, bare in
                    re.findall(r'(\w+)=(?:"([^"]*)"|([^,\s]+))', header.split(' ', 1)[1])}

    def _authorization(self, method: str, uri: str, challenge: dict, cnonce: str | None = None) -> dict:
        """The Authorization header (HTTP Digest, MD5) for one request."""
        if not challenge:
            return {}

        def md5(text):
            return hashlib.md5(text.encode('utf-8')).hexdigest()

        realm, nonce = challenge.get('realm', ''), challenge.get('nonce', '')
        ha1 = md5(f'{self.user}:{realm}:{self.password}')
        ha2 = md5(f'{method}:{uri}')
        parts = [f'username="{self.user}"', f'realm="{realm}"', f'nonce="{nonce}"', f'uri="{uri}"']
        if 'auth' in [q.strip() for q in challenge.get('qop', '').split(',')]:
            nc, cnonce = '00000001', cnonce or secrets.token_hex(8)
            response = md5(f'{ha1}:{nonce}:{nc}:{cnonce}:auth:{ha2}')
            parts += ['qop=auth', f'nc={nc}', f'cnonce="{cnonce}"']
        else:
            response = md5(f'{ha1}:{nonce}:{ha2}')
        parts.append(f'response="{response}"')
        if challenge.get('opaque'):
            parts.append(f'opaque="{challenge["opaque"]}"')
        return {'Authorization': 'Digest ' + ', '.join(parts)}

    def _request(self, route: str, data: bytes | None = None, headers: dict | None = None, timeout: float = 120) -> bytes:
        uri = '/' + route
        method = 'GET' if data is None else 'POST'
        headers = dict(headers or {}, **self._authorization(method, uri, self._challenge()))
        req = urllib.request.Request(f'http://{self.ip}{uri}', data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as err:
            if err.code == 401:
                raise PermissionError('the TV did not accept the developer password') from err
            raise

    def _send(self, route, fields, file=None) -> str:
        data, content_type = _multipart(fields, file)
        return self._request(route, data, {'Content-Type': content_type}).decode('utf-8', 'replace')

    def check_password(self) -> bool:
        """Does the TV accept the developer user and password? (Changes nothing on the TV.)
        Raises OSError when what answers at the address is not a Roku's developer installer."""
        if not self._challenge():
            raise ConnectionError('no developer installer at this address')     # e.g. a router's own page
        try:
            self._request('', timeout=15)
            return True
        except PermissionError:
            return False

    def install(self, app_config: dict, app_dir: str | None = None) -> list[str]:
        """Package the app with its config.json and install it (it opens by itself). Returns the TV's messages."""
        package = build_package(app_dir or paths.roku_app_dir(), app_config)
        if not self.check_password():       # find out before uploading, with a clear answer
            raise PermissionError('the TV did not accept the developer password')
        html = self._send('plugin_install', {'mysubmit': 'Install'}, ('piptv.zip', package))
        return _messages(html)

    def screenshot(self) -> bytes | None:
        """PNG/JPEG of the developer app's screen (video is never captured), or None if the app is not open."""
        html = self._send('plugin_inspect', {'mysubmit': 'Screenshot', 'passwd': ''})
        m = re.search(r'(pkgs/dev\.(?:jpg|png))', html)
        if not m:
            return None
        return self._request(f'{m.group(1)}?t={int(time.time())}', timeout=30)

    # ------------------------------------------------------------ remote control (ECP, port 8060)
    def _ecp(self, route):
        req = urllib.request.Request(f'http://{self.host}:{self.ECP_PORT}/{route}', data=b'', method='POST')
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()

    def keypress(self, key: str):
        self._ecp('keypress/' + key)

    def launch(self):
        self._ecp('launch/dev')

    def info(self) -> dict:
        with urllib.request.urlopen(f'http://{self.host}:{self.ECP_PORT}/query/device-info', timeout=5) as resp:
            xml = resp.read().decode()
        out = {}
        for field in ('friendly-device-name', 'model-name', 'software-version', 'ui-resolution', 'developer-enabled'):
            m = re.search(f'<{field}>(.*?)</{field}>', xml)
            out[field] = m.group(1) if m else '?'
        with urllib.request.urlopen(f'http://{self.host}:{self.ECP_PORT}/query/active-app', timeout=5) as resp:
            out['active-app'] = resp.read().decode()
        return out

    def status(self, ecp: str | None = None, timeout: float = 4) -> dict:
        """What the program shows about the TV. Only reads; nothing changes on the TV.

        {'name', 'model', 'power': 'PowerOn'|..., 'ecp': 'enabled'|'limited'|...,
         'app': True | False | None (the TV would not say), 'app_version', 'open': is our app on screen}
        Raises OSError when the TV does not answer.
        """
        base = f'http://{ecp or f"{self.host}:{self.ECP_PORT}"}/query/'

        def ask(what):
            with urllib.request.urlopen(base + what, timeout=timeout) as resp:
                return resp.read().decode('utf-8', 'replace')

        def field(xml, name):
            m = re.search(f'<{name}>(.*?)</{name}>', xml, re.S)
            return m.group(1).strip() if m else ''

        info = ask('device-info')
        out = {'name': field(info, 'user-device-name') or field(info, 'friendly-device-name'),
               'model': field(info, 'model-name'), 'power': field(info, 'power-mode'),
               'ecp': field(info, 'ecp-setting-mode'), 'developer': field(info, 'developer-enabled') == 'true',
               'app': None, 'app_version': '', 'open': False}
        installed = False                           # False: we could not find out
        try:
            m = re.search(r'<app id="dev"[^>]*version="([^"]*)"[^>]*>([^<]*)</app>', ask('apps'))
            installed = (m.group(2).strip(), m.group(1)) if m else None
        except urllib.error.HTTPError:
            pass                                    # restricted on this TV: we just do not know
        try:
            out['open'] = '<app id="dev"' in ask('active-app')
        except urllib.error.HTTPError:
            pass
        if installed is False and ecp is None:      # the developer shell knows even when ECP will not say
            try:
                installed = self.dev_app()
            except OSError:
                pass
        if installed is not False:
            out['app'] = installed is not None and installed[0] == APP_TITLE
            out['app_version'] = installed[1] if out['app'] else ''
            if installed is not None and not out['app']:
                out['other_app'] = installed[0]     # developer mode holds one app: installing PipTV replaces it
        return out

    def dev_app(self, port: int | None = None) -> tuple[str, str] | None:
        """(name, version) of the developer app installed on the TV, or None. Asked to the developer shell."""
        for line in self.dev_shell('plugins', port).splitlines():
            if not re.search(r'(?<![\w-])dev(?![\w-])', line):
                continue
            # "... dev [usg 0] [ref 0] cmpl  PipTV, 0.2.1": after the last bracket, a status mark and the name
            m = re.search(r'^\s*(?:\*\s+|\w+\s{2,})?(.+?),\s*([\w.]+)\s*$', line.rsplit(']', 1)[-1])
            if m:
                return m.group(1).strip(), m.group(2)
        return None

    def dev_shell(self, command: str, port: int | None = None, wait: float = 0.6) -> str:
        """Run one command in the developer shell (port 8080) and return what it printed."""
        s = socket.create_connection((self.host, port or self.SHELL_PORT), timeout=5)
        s.settimeout(1.0)

        def read():
            data = b''
            try:
                while True:
                    part = s.recv(8192)
                    if not part:
                        break
                    data += part
            except TimeoutError:
                pass
            return data.decode('utf-8', 'replace')

        try:
            read()                                  # the greeting
            s.sendall((command + '\r\n').encode())
            time.sleep(wait)
            return read()
        finally:
            s.close()

    # ------------------------------------------------------------ developer shell (port 8080)
    DEV_KEYS = {'Home': 'h', 'Up': 'u', 'Down': 'd', 'Left': 'l', 'Right': 'r', 'Select': 's', 'OK': 's',
                'Back': 'k', 'Play': 'p', 'Pause': 'v', 'Fwd': 'f', 'Rev': 'b', 'Info': 'i', 'InstantReplay': 'y'}

    def dev_press(self, keys, pause: float = 0.45, port: int | None = None) -> None:
        """Press remote keys through the developer shell.

        It works even when the TV restricts ECP ("Control by mobile apps" set to Limited answers 403 to
        keypress). Keys by name (Down, Select, Back...), 'Right*3' to repeat, 'wait=2' to wait two seconds.
        """
        s = socket.create_connection((self.host, port or self.SHELL_PORT), timeout=5)
        try:
            for key in keys:
                if key.startswith('wait='):
                    time.sleep(float(key.split('=')[1]))
                    continue
                name, _, times = key.partition('*')
                letter = self.DEV_KEYS.get(name, name)
                for _ in range(int(times or 1)):
                    s.sendall(f'press {letter}\r\n'.encode())
                    time.sleep(pause)
        finally:
            s.close()

    # ------------------------------------------------------------ debug console (port 8085)
    def console(self, seconds: float = 8) -> str:
        s = socket.create_connection((self.host, self.CONSOLE_PORT), timeout=5)
        s.settimeout(0.5)
        end = time.time() + seconds
        text = b''
        while time.time() < end:
            try:
                part = s.recv(4096)
                if not part:
                    break
                text += part
            except TimeoutError:
                pass
        s.close()
        return text.decode('utf-8', 'replace')

    def pc_address(self) -> str:
        """This computer's address as the TV sees it."""
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((self.host, self.ECP_PORT))
            return s.getsockname()[0]
        finally:
            s.close()


def app_version(app_dir: str | None = None) -> str:
    """Version of the TV app that comes with this program ('0.3.0'), from its manifest."""
    values = {}
    try:
        with open(os.path.join(app_dir or paths.roku_app_dir(), 'manifest'), encoding='utf-8') as f:
            for line in f:
                key, _, value = line.partition('=')
                values[key.strip()] = value.strip()
    except OSError:
        return ''
    return '.'.join(values.get(key, '0') for key in ('major_version', 'minor_version', 'build_version'))


def is_newer(version: str, than: str) -> bool:
    """Is `version` ('0.3.0') newer than `than`?"""
    def numbers(text):
        return [int(n) for n in re.findall(r'\d+', text or '')]
    return numbers(version) > numbers(than)


# ---------------------------------------------------------------- finding Roku devices on the home network

def describe(host: str, port: int = 8060, timeout: float = 3) -> dict | None:
    """What a device says about itself on Roku's control port; None when it is not a Roku."""
    try:
        with urllib.request.urlopen(f'http://{host}:{port}/query/device-info', timeout=timeout) as resp:
            xml = resp.read().decode('utf-8', 'replace')
    except (OSError, ValueError):
        return None
    if '<device-info' not in xml:
        return None

    def field(name):
        m = re.search(f'<{name}>(.*?)</{name}>', xml, re.S)
        return m.group(1).strip() if m else ''

    return {'ip': host, 'name': field('user-device-name') or field('friendly-device-name') or field('model-name'),
            'model': field('friendly-model-name') or field('model-name'),
            'developer': field('developer-enabled') == 'true', 'power': field('power-mode'),
            'ecp': field('ecp-setting-mode')}


def _ask_around(addresses, target, wait: float) -> set:
    """Ask every Roku on the network to say where it is (SSDP, the way Roku's own phone app finds them)."""
    question = (f'M-SEARCH * HTTP/1.1\r\nHost: {target[0]}:{target[1]}\r\nMan: "ssdp:discover"\r\n'
                'ST: roku:ecp\r\nMX: 1\r\n\r\n').encode()
    sockets = []
    for address in addresses or ['']:               # once per network this computer is on
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            if address:
                s.bind((address, 0))
                s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(address))
            s.setblocking(False)
            s.sendto(question, target)
            sockets.append(s)
        except OSError:
            s.close()
    found = set()
    end, again = time.time() + wait, time.time() + wait / 2
    try:
        while sockets and time.time() < end:
            if again and time.time() >= again:      # a lost packet is common on Wi-Fi: ask once more
                again = 0
                for s in sockets:
                    try:
                        s.sendto(question, target)
                    except OSError:
                        pass
            readable, _, _ = select.select(sockets, [], [], 0.15)
            for s in readable:
                try:
                    answer, sender = s.recvfrom(2048)
                except OSError:
                    continue
                m = re.search(rb'(?im)^location:\s*http://([^:/\s]+)(?::(\d+))?', answer)
                host = m.group(1).decode('ascii', 'replace') if m else ''
                # a device speaks for itself only: the address it gives must be the one it answered from
                if m and b'roku' in answer.lower() and host == sender[0] and \
                        (network.is_home_address(host) or host == '127.0.0.1'):
                    found.add((host, int(m.group(2) or 8060)))
    finally:
        for s in sockets:
            s.close()
    return found


def _knock(hosts, port: int, timeout: float = 0.4) -> set:
    """Which of these addresses have Roku's control port open (for networks where asking around is blocked)."""
    def one(host):
        try:
            socket.create_connection((host, port), timeout).close()
            return host
        except OSError:
            return None

    if not hosts:
        return set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=64) as pool:
        return {(host, port) for host in pool.map(one, hosts) if host}


def discover(wait: float = 2.5, hosts=None, port: int | None = None, ssdp=SSDP, addresses=None) -> list[dict]:
    """The Roku devices on this computer's home network: [{'ip', 'name', 'model', 'developer', 'power', 'ecp'}].

    Two ways at the same time: asking around (SSDP) and trying Roku's control port on the addresses of the
    network. Only the home network is looked at, and nothing is changed on any device.
    """
    port = Roku.ECP_PORT if port is None else port
    addresses = network.local_addresses() if addresses is None else addresses
    if hosts is None:
        hosts = [host for address in addresses for host in network.neighbours(address)]
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        heard = pool.submit(_ask_around, addresses, ssdp, wait) if ssdp else None
        knocked = pool.submit(_knock, hosts, port)
        candidates = knocked.result() | (heard.result() if heard else set())
    if not candidates:
        return []
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        found = {d['ip']: d for d in pool.map(lambda c: describe(*c), sorted(candidates)) if d}
    return sorted(found.values(), key=lambda d: (d['name'].lower(), d['ip']))


def build_package(app_dir: str, app_config: dict) -> bytes:
    """Zip of the Roku app with config.json (the server's address and the TV password) inside."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for root, _, files in os.walk(app_dir):
            for name in files:
                full = os.path.join(root, name)
                rel = os.path.relpath(full, app_dir).replace('\\', '/')
                if rel == 'config.json' or name.startswith('.'):
                    continue
                # images and fonts are already compressed: store them as they are
                method = zipfile.ZIP_STORED if name.lower().endswith(('.png', '.jpg', '.ttf')) else zipfile.ZIP_DEFLATED
                z.write(full, rel, compress_type=method)
        z.writestr('config.json', json.dumps(app_config, ensure_ascii=False))
    return buf.getvalue()


def _multipart(fields, file=None):
    boundary = uuid.uuid4().hex
    body = io.BytesIO()
    for k, v in fields.items():
        body.write(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    name, data = file or ('', b'')
    body.write(f'--{boundary}\r\nContent-Disposition: form-data; name="archive"; filename="{name}"\r\n'
               f'Content-Type: application/octet-stream\r\n\r\n'.encode())
    body.write(data + b'\r\n')
    body.write(f'--{boundary}--\r\n'.encode())
    return body.getvalue(), f'multipart/form-data; boundary={boundary}'


def _messages(html):
    m = re.search(r'"messages":(\[.*?\]|null)', html)
    try:
        return [x.get('text', '') for x in (json.loads(m.group(1)) or [])] if m else []
    except ValueError:
        return []


def server_url(roku: Roku, port: int) -> str:
    return f'http://{roku.pc_address()}:{port}/'


def quote_video(path: str) -> str:
    return urllib.parse.quote(path)
