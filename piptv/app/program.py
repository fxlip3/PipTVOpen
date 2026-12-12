"""Everything the PipTV window can do, in one object: turn the server on and off, add videos, change
settings, look at the TV. The window (and the tests) only talk to this.

Nothing here starts by itself with the computer: it lives while the program is open and `close()` stops
it all.
"""
from __future__ import annotations

import collections
import contextlib
import errno
import os
import queue
import threading
import time

from .. import __version__, config, encoders, network, paths, report, roku, tmdb
from ..library import Library
from ..network import local_ip
from ..power import KeepAwake
from ..server import DISCOVERY_PORT, Server
from .catalog import Catalog
from .jobs import Jobs

LANGUAGES = ('auto', 'pt-BR', 'en-US')
SUBTITLE_LANGUAGES = ('pt', 'en', 'es', 'fr', 'de', 'it', 'ja')


class Program:
    def __init__(self, dialogs=None, scan=True, watch_tv=True, persist=True):
        self.cfg = config.load()
        self.dialogs = dialogs              # set by the window: native "choose files" and "choose folder"
        self.lock = threading.RLock()
        self.log_lines = collections.deque(maxlen=300)
        self.library = Library(config.libraries(self.cfg))
        self.counts = None                  # (titles, videos) once the library has been read
        self.scanning = False
        self._scan_again = False
        self._scan_lock = threading.Lock()
        self.library_revision = 0           # grows every time the library is read again
        self._fetches = 0                   # how many things are asking TMDB for posters and overviews right now
        self._drops = queue.Queue()         # files dropped on the window, until the page says where they landed
        self.catalog = Catalog(self)
        self.server = None
        self.server_error = ''              # '' | 'already_on' | 'port_busy' | text
        self.on_finished = None             # set by the window: called when a batch of conversions ends
        self.jobs = Jobs(self.library.roots[0], config.language(self.cfg), config.subtitle_languages(self.cfg),
                         on_added=lambda _path: self.rescan(), on_finished=self._finished, persist=persist)
        self.jobs.matcher = self.candidates
        self.jobs.refresh_matches()
        self.awake = KeepAwake()
        self.tv = {'state': 'none'}         # none | checking | ok | unreachable  (+ what the TV said)
        self.tv_message = None              # result of the last thing asked to the TV; the window shows it for a while
        self.scan = {'state': 'idle', 'found': []}      # looking for Roku devices on the home network
        self.diagnosis = {'state': 'idle', 'findings': []}
        self._closed = threading.Event()
        self._watch_tv = watch_tv
        threading.Thread(target=self._tick, name='piptv-tick', daemon=True).start()
        if scan:
            self.rescan()

    # ------------------------------------------------------------ log
    def log(self, text):
        self.log_lines.append(f'{time.strftime("%H:%M:%S")} {text}')

    # ------------------------------------------------------------ library
    def rescan(self):
        """Read the library folders again, in the background."""
        with self.lock:
            if self.scanning:
                self._scan_again = True
                return
            self.scanning = True
        threading.Thread(target=self._scan, name='piptv-scan', daemon=True).start()

    def rescan_now(self):
        """Read the library folders again and wait for it (after a change made in the Library screen)."""
        with self._scan_lock:
            try:
                self.counts = self.library.scan()
            except Exception as exc:  # noqa: BLE001 - a broken folder must not take the program down
                self.log(f'could not read the library: {exc}')
        self.library_revision += 1

    def _scan(self):
        while True:
            self.rescan_now()
            with self.lock:
                if not self._scan_again:
                    self.scanning = False
                    break
                self._scan_again = False
        self._fetch()

    @property
    def fetching(self) -> bool:
        return self._fetches > 0

    @contextlib.contextmanager
    def _asking_tmdb(self):
        """While TMDB is being asked: the window says so, and no internet is not a reason to stop."""
        with self.lock:
            self._fetches += 1
        try:
            yield
        except Exception as exc:  # noqa: BLE001 - no internet: carry on with what there is
            self.log(f'TMDB not available now: {exc}')
        finally:
            with self.lock:
                self._fetches -= 1

    def _fetch(self):
        """Posters and overviews from TMDB for what is missing (when in use), then the pictures in the TV's sizes."""
        library = self.library
        if tmdb.client(config.load()) is not None:
            with self._asking_tmdb():
                tmdb.complete(library.roots, log=self.log)
                if library is self.library:
                    self.rescan_now()
        library.prepare_images()

    def refill(self, folder) -> None:
        """Ask TMDB again about one title, in the background (a picture of the user's was taken away)."""
        api = tmdb.client(self.cfg)
        if api is None:
            return

        def work():
            with self._asking_tmdb():
                if tmdb.refresh(api, folder, self.log):
                    self.rescan_now()
            self.library.prepare_images()

        threading.Thread(target=work, name='piptv-refill', daemon=True).start()

    # ------------------------------------------------------------ server
    def turn_on(self) -> bool:
        with self.lock:
            if self.server is not None:
                return True
            self.cfg = config.load()
            wanted = int(self.cfg.get('port') or 8090)
            server = None
            for port in range(wanted, wanted + 10):     # the usual port may be taken: the next free one will do,
                try:                                    # because the TV app finds the computer by itself
                    server = Server(self.library, port, log=self.log, use_tmdb=False)
                    break
                except OSError as exc:
                    busy = exc.errno in (errno.EADDRINUSE, 10048) or getattr(exc, 'winerror', 0) == 10048
                    if not busy:
                        self.server_error = str(exc)
                        return False
                    if port == wanted and network.piptv_at(port):
                        self.server_error = 'already_on'        # another PipTV on this computer: two would only confuse
                        return False
            if server is None:
                self.server_error = 'port_busy'
                return False
            self.server, self.server_error = server, ''
            threading.Thread(target=server.serve_forever, name='piptv-server', daemon=True).start()
            config.write_json(paths.server_state_file(),
                              {'pid': os.getpid(), 'port': server.port, 'token': server.token})
            self.log(f'PipTV is on: http://{local_ip()}:{server.port}/')
        return True

    def turn_off(self) -> bool:
        with self.lock:
            server, self.server = self.server, None
        if server is not None:
            server.shutdown()
            server.server_close()
            try:
                os.remove(paths.server_state_file())
            except OSError:
                pass
            self.log('PipTV is off.')
        return True

    # ------------------------------------------------------------ adding videos
    def choose(self, kind='files') -> dict:
        """Open the system's "choose" window and add what the user picked."""
        if self.dialogs is None:
            return {'added': 0, 'found': 0, 'no_dialog': True}
        picked = self.dialogs.choose_folder() if kind == 'folder' else self.dialogs.choose_files()
        return self.jobs.add(picked) if picked else {'added': 0, 'found': 0, 'cancelled': True}

    def note_drop(self, dropped) -> None:
        """The window tells which files were just dropped on it (a web page is not given their paths)."""
        self._drops.put((time.time(), list(dropped)))

    def dropped(self, target='add') -> dict:
        """The page tells where the files just dropped landed: 'add', or 'image:<id>:<poster|fanart|thumb>'."""
        picked = None
        deadline = time.time() + 3
        while picked is None and time.time() < deadline:
            try:
                when, paths_ = self._drops.get(timeout=0.2)
            except queue.Empty:
                continue
            if time.time() - when < 6:          # anything older belongs to a drop nobody asked about
                picked = paths_
        if not picked:
            return {'added': 0, 'found': 0, 'no_paths': True}
        target = str(target)
        if target.startswith('image:') and target.count(':') == 2:
            _, ident, which = target.split(':')
            return {'image': self.catalog.set_image(ident, which, picked[0])}
        return self.jobs.add(picked)

    def choose_image(self, id, which) -> bool:  # noqa: A002
        """Open the system's "choose" window for a picture and use it as poster, fanart or episode image."""
        if self.dialogs is None:
            return False
        picked = self.dialogs.choose_image()
        return bool(picked) and self.catalog.set_image(id, which, picked[0])

    # ------------------------------------------------------------ posters and overviews
    def set_covers(self, choice) -> bool:
        """How titles get posters and texts: 'tmdb' (with the user's own key), 'manual' or 'generic'."""
        if choice not in ('tmdb', 'manual', 'generic'):
            return False
        self.cfg = config.update(covers=choice, tmdb_enabled=choice == 'tmdb')
        self.jobs.refresh_matches()
        if choice == 'tmdb':
            self.rescan()
        return True

    def tmdb_save(self, key='') -> dict:
        """Check a key with TMDB itself and start using it if it is accepted.
        {'valid': True | False | None}: None means TMDB could not be reached."""
        key = tmdb.extract_key(str(key))
        if not key:
            return {'valid': False}
        valid = tmdb.check_key(key)
        if valid:
            self.cfg = config.update(tmdb_key=key, tmdb_enabled=True, covers='tmdb')
            self.jobs.refresh_matches()
            self.rescan()
        return {'valid': valid}

    def tmdb_forget(self) -> bool:
        self.cfg = config.update(tmdb_key='', tmdb_enabled=False, covers='manual')
        self.jobs.refresh_matches()
        return True

    def candidates(self, kind, title, year=None):
        """TMDB entries that may be this title; None when TMDB is not in use or cannot be reached."""
        api = tmdb.client(self.cfg)
        if api is None:
            return None
        try:
            return tmdb.search(api, title, 'movie' if kind == 'movie' else 'tv', year, 6)
        except (OSError, ValueError, KeyError):
            return None

    def tmdb_search(self, query='', kind='any', year=None) -> dict:
        api = tmdb.client(self.cfg)
        if api is None:
            return {'error': 'off', 'results': []}
        year = int(year) if str(year or '').isdigit() else None
        try:
            return {'results': tmdb.search(api, str(query).strip(), kind if kind in ('movie', 'tv') else 'any', year)}
        except (OSError, ValueError, KeyError):
            return {'error': 'offline', 'results': []}

    def title_match(self, id, match=None, replace=True) -> bool:  # noqa: A002
        """Say which TMDB entry a title is: {'kind', 'id'}, None (look for it again) or False (never use
        TMDB for it). With `replace`, the texts and pictures the old entry filled in are swapped."""
        what, title, _, _ = self.catalog._find(id)
        if what != 'title' or not title.get('folder'):
            return False
        if match not in (None, False) and not (isinstance(match, dict) and str(match.get('id', '')).isdigit()):
            return False
        with self._asking_tmdb():               # no internet: the choice is saved, the rest comes later
            tmdb.rematch(tmdb.client(self.cfg), title['folder'], match, bool(replace), self.log)
        self.rescan_now()
        threading.Thread(target=self.library.prepare_images, daemon=True).start()
        return True

    LINKS = {'tmdb_signup': 'https://www.themoviedb.org/signup', 'tmdb_key': 'https://www.themoviedb.org/settings/api',
             'tmdb': 'https://www.themoviedb.org'}

    def open_link(self, name) -> bool:
        """Open one of the few web pages the program points to, in the user's browser."""
        import webbrowser
        return name in self.LINKS and webbrowser.open(self.LINKS[name])

    def _finished(self, reached_the_end: bool):
        if reached_the_end and self.on_finished:
            try:
                self.on_finished()
            except Exception as exc:  # noqa: BLE001 - a notification must never break the program
                self.log(f'could not notify: {exc}')

    # ------------------------------------------------------------ settings
    def set_settings(self, library=None, language=None, subtitle_language=None) -> bool:
        with self.lock:
            cfg = config.load()
            if language in LANGUAGES:
                cfg['language'] = language
            if subtitle_language in SUBTITLE_LANGUAGES:
                cfg['subtitle_languages'] = [subtitle_language]
            if library:
                library = os.path.abspath(library)
                os.makedirs(library, exist_ok=True)
                cfg['libraries'] = [library]
            config.save(cfg)
            self.cfg = cfg
            self.library = Library(config.libraries(cfg))
            self.counts = None
            if self.server is not None:
                self.server.library = self.library
            self.jobs.set_root(self.library.roots[0], config.language(cfg), config.subtitle_languages(cfg))
        self.rescan()
        return True

    def choose_library(self) -> bool:
        if self.dialogs is None:
            return False
        picked = self.dialogs.choose_folder()
        return bool(picked) and self.set_settings(library=picked[0])

    def open_folder(self, path=None) -> bool:
        """Show a folder of the library (or the data folder) in the file manager."""
        target = os.path.abspath(path or self.library.roots[0])

        def inside(root):
            root = os.path.normcase(os.path.abspath(root))
            try:
                return os.path.commonpath([os.path.normcase(target), root]) == root
            except ValueError:              # another drive
                return False

        if not any(inside(root) for root in (*self.library.roots, paths.data_dir())):
            return False
        while not os.path.isdir(target):
            parent = os.path.dirname(target)
            if parent == target:
                return False
            target = parent
        if not hasattr(os, 'startfile'):
            return False
        os.startfile(target)  # noqa: S606 - a folder of the user's own library
        return True

    # ------------------------------------------------------------ TV
    @property
    def tv_message(self):
        return self._tv_message

    @tv_message.setter
    def tv_message(self, message):
        self._tv_message, self._tv_message_at = message, time.time()

    def _tv_news(self):
        """The last result, while it is still news (an installation in progress always is)."""
        message = self._tv_message
        fresh = time.time() - self._tv_message_at < 40
        return message if message and (fresh or message.get('code') == 'installing') else None

    def _roku(self) -> roku.Roku | None:
        tv = self.cfg.get('roku') or {}
        return roku.Roku(tv['ip'], tv.get('user', 'rokudev'), tv.get('password', '')) if tv.get('ip') else None

    def tv_save(self, ip='', password=None) -> bool:
        ip = str(ip).strip()
        tv = dict(self.cfg.get('roku') or {})
        if tv.get('ip') != ip:
            tv.pop('password', None)            # the password of one TV is never offered to another device
        tv['ip'] = ip
        if password is not None and str(password) != '':
            tv['password'] = str(password)
        self.cfg = config.update(roku=tv if ip else {})
        self.tv, self.tv_message = {'state': 'checking', 'ip': ip} if ip else {'state': 'none'}, None
        if ip:
            threading.Thread(target=self.tv_refresh, daemon=True).start()
        return True

    def tv_refresh(self, check_password=False) -> dict:
        """Ask the TV how it is (reads only). With check_password, also try the developer password."""
        tv = self._roku()
        if tv is None:
            self.tv = {'state': 'none'}
            return self.tv
        try:
            status = tv.status()
        except OSError:
            self.tv = {'state': 'unreachable', 'ip': tv.ip}
            return self.tv
        status.update(state='ok', ip=tv.ip, has_password=bool(tv.password))
        server = self.server
        installed = status.get('app_version') or (server.apps.get(tv.ip.split(':')[0], '') if server else '')
        status['bundled'] = roku.app_version()
        status['update'] = bool(status.get('app') is not False and installed
                                and roku.is_newer(status['bundled'], installed))
        if check_password:
            try:
                status['password_ok'] = tv.check_password()
            except OSError:
                status['password_ok'] = None
        elif 'password_ok' in self.tv and self.tv.get('ip') == tv.ip:
            status['password_ok'] = self.tv['password_ok']
        self.tv = status
        return status

    def tv_test(self) -> bool:
        self.tv_message = None
        threading.Thread(target=lambda: self.tv_refresh(check_password=True), daemon=True).start()
        return True

    def tv_scan(self) -> bool:
        """Look for Roku devices on the home network, in the background (the window shows `scan`)."""
        with self.lock:
            if self.scan.get('state') == 'scanning':
                return True
            self.scan = {'state': 'scanning', 'found': self.scan.get('found', [])}

        def work():
            try:
                found = roku.discover()
            except OSError as exc:
                self.log(f'could not look for the TV: {exc}')
                found = []
            self.scan = {'state': 'done', 'found': found}

        threading.Thread(target=work, name='piptv-scan-tv', daemon=True).start()
        return True

    def tv_password(self, password='') -> dict:
        """Try the developer password on the TV and keep it when it is accepted.
        {'accepted': True | False | None}: None means the TV's installer did not answer."""
        tv = dict(self.cfg.get('roku') or {})
        if not tv.get('ip'):
            return {'accepted': None}
        if str(password or '') != '':
            tv['password'] = str(password)
        try:
            accepted = roku.Roku(tv['ip'], tv.get('user', 'rokudev'), tv.get('password', '')).check_password()
        except OSError:
            accepted = None
        if accepted:
            self.cfg = config.update(roku=tv)
        if self.tv.get('ip') == tv['ip']:
            saved = (self.cfg.get('roku') or {}).get('password')
            self.tv = dict(self.tv, password_ok=accepted, has_password=bool(saved))
        return {'accepted': accepted}

    def tv_install(self) -> bool:
        """Put (or update) the PipTV app on the TV. PipTV is turned on first: the app opens by itself on the
        TV and looks for this computer right away."""
        tv = self._roku()
        if tv is None:
            return False
        self.tv_message = {'code': 'installing'}

        def work():
            self.turn_on()
            server = self.server
            port = server.port if server else int(self.cfg.get('port') or 8090)
            try:
                messages = tv.install({'server': roku.server_url(tv, port), 'key': config.tv_key()})
                ok = any('success' in m.lower() for m in messages)
                self.tv_message = {'code': 'installed' if ok else 'install_failed', 'detail': ' '.join(messages)}
            except PermissionError:
                self.tv_message = {'code': 'wrong_password'}
            except OSError as exc:
                self.tv_message = {'code': 'install_failed', 'detail': f'{exc.__class__.__name__}: {exc}'}
            self.tv_refresh()

        threading.Thread(target=work, daemon=True).start()
        return True

    def tv_open(self) -> bool:
        """Open the PipTV app on the TV."""
        import urllib.error
        tv = self._roku()
        if tv is None:
            return False
        try:
            tv.launch()
            self.tv_message = {'code': 'opened'}
            return True
        except urllib.error.HTTPError as err:
            self.tv_message = {'code': 'ecp_restricted' if err.code == 403 else 'open_failed'}
        except OSError:
            self.tv_message = {'code': 'open_failed'}
        return False

    # ------------------------------------------------------------ when the TV and the computer do not meet
    def diagnose(self) -> bool:
        """Look at everything between this computer and the TV, in the background (the window shows `diagnosis`)."""
        with self.lock:
            if self.diagnosis.get('state') == 'running':
                return True
            self.diagnosis = {'state': 'running', 'findings': self.diagnosis.get('findings', [])}

        def work():
            try:
                known = network.facts()
                tv = self.tv_refresh() if self._roku() is not None else {'state': 'none'}
                server = self.server
                wanted = int(self.cfg.get('port') or 8090)
                talked = None
                if server is not None:
                    ages = [server.talked(a) for a in ([tv['ip'].split(':')[0]] if tv.get('ip') else server.clients)]
                    talked = min((a for a in ages if a is not None), default=None)
                found = network.findings(on=server is not None, port=server.port if server else wanted,
                                         wanted_port=wanted, addresses=network.local_addresses(), tv=tv,
                                         talked=talked, known=known, programs=network.program_paths())
            except Exception as exc:  # noqa: BLE001 - a check that breaks must not leave the window waiting forever
                self.log(f'could not check the connection: {exc.__class__.__name__}: {exc}')
                found = [{'code': 'failed', 'level': 'info'}]
            self.diagnosis = {'state': 'done', 'findings': found}

        threading.Thread(target=work, name='piptv-diagnose', daemon=True).start()
        return True

    def report(self) -> dict:
        """What to paste when asking for help: versions, states and codes, nothing personal (see report.py)."""
        return {'text': report.build(self)}

    def open_system(self, name) -> bool:
        """Open one of Windows' own settings pages (the firewall's list of allowed programs, the network)."""
        return network.open_system(str(name))

    # ------------------------------------------------------------ housekeeping
    def _tick(self):
        next_tv = 0.0
        while not self._closed.wait(2):
            server = self.server
            self.awake.set(self.jobs.busy() or (server is not None and server.watching()))
            if self._watch_tv and time.time() >= next_tv and self._roku() is not None:
                next_tv = time.time() + 30
                threading.Thread(target=self.tv_refresh, daemon=True).start()

    def busy(self) -> bool:
        """Is something going on that closing the window would interrupt?"""
        server = self.server
        return self.jobs.running or (server is not None and server.watching(60))

    def close(self):
        if self._closed.is_set():
            return
        self._closed.set()
        self.jobs.close()
        self.turn_off()
        self.awake.close()

    # ------------------------------------------------------------ for the window
    def snapshot(self) -> dict:
        server = self.server
        jobs = self.jobs.snapshot()
        cfg = self.cfg
        counts = self.counts
        wanted = int(cfg.get('port') or 8090)
        port = server.port if server else wanted
        address = local_ip()
        return {
            'version': __version__,
            'language': config.language(cfg),
            'server': {'on': server is not None, 'error': self.server_error, 'port': port, 'wanted': wanted,
                       'address': f'http://{address}:{port}/' if server else '',
                       # what a person types on the TV when the app asks for this computer's address
                       'short': (address if port == DISCOVERY_PORT else f'{address}:{port}') if server else '',
                       'watching': bool(server and server.watching(30)), 'seen': server.seen() if server else []},
            'library': {'folder': self.library.roots[0], 'scanning': self.scanning,
                        'revision': self.library_revision, 'fetching': self.fetching,
                        'titles': counts[0] if counts else None, 'videos': counts[1] if counts else None},
            'tv': dict(self.tv), 'tv_message': self._tv_news(),
            'tv_scan': dict(self.scan), 'diagnosis': dict(self.diagnosis),
            'jobs': jobs,
            'settings': {'library': self.library.roots[0], 'language': cfg.get('language') or 'auto',
                         'subtitle_language': config.subtitle_languages(cfg)[0],
                         'languages': list(LANGUAGES), 'subtitle_languages': list(SUBTITLE_LANGUAGES),
                         'data': paths.data_dir(), 'covers': cfg.get('covers') or '',
                         'tmdb': {'has_key': bool(cfg.get('tmdb_key')),
                                  'enabled': bool(cfg.get('tmdb_key')) and bool(cfg.get('tmdb_enabled', True))}},
            'encoders': {'available': jobs['encoders'], 'chosen': jobs['encoder'], 'names': encoders.NAMES,
                         'beta': [e for e in encoders.ORDER if e not in encoders.CALIBRATED]},
            'awake': self.awake.awake,
            'dialogs': self.dialogs is not None,
        }
