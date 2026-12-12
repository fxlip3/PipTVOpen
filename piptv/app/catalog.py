"""What the Library screen sees and changes: the titles, seasons and episodes in the library folders.

Texts go to the folder's info.json, pictures next to it (poster.jpg, fanart.jpg, <video>-thumb.jpg), the
same files the TV server reads. Removing sends things to the Recycle Bin. A video sitting loose in the
library folder (no folder of its own) can be watched and removed, but has nowhere to keep texts.
"""
from __future__ import annotations

import io
import os
import subprocess
import time

from .. import converter, metadata, tmdb, trash
from .. import ffmpeg as ff


class Catalog:
    def __init__(self, program):
        self.program = program

    @property
    def library(self):
        return self.program.library

    # ------------------------------------------------------------ finding things
    def _find(self, ident):
        """(what, title, season, episode) for the id of a title, a season or an episode."""
        with self.library.lock:
            titles = list(self.library.titles)
        for t in titles:
            if t['id'] == ident:
                return 'title', t, None, None
            for s in t['seasons']:
                if s['id'] == ident:
                    return 'season', t, s, None
                for e in s['episodes']:
                    if e['id'] == ident:
                        return 'episode', t, s, e
        return None, None, None, None

    def _inside_library(self, path) -> bool:
        path = os.path.normcase(os.path.abspath(path))
        for root in self.library.roots:
            root = os.path.normcase(os.path.abspath(root))
            try:
                if path != root and os.path.commonpath([path, root]) == root:
                    return True
            except ValueError:
                pass
        return False

    # ------------------------------------------------------------ what the screen shows
    def listing(self) -> dict:
        with self.library.lock:
            titles = list(self.library.titles)
        out = []
        for t in titles:
            episodes = [e for s in t['seasons'] for e in s['episodes']]
            out.append({'id': t['id'], 'name': t['name'], 'kind': t['kind'], 'year': t.get('year'),
                        'poster': f"img/{t['poster']}/cover", 'seasons': len(t['seasons']), 'videos': len(episodes),
                        'watched': sum(1 for e in episodes if self.library.fraction(e) >= 1)})
        return {'titles': out}

    def detail(self, ident) -> dict | None:
        what, t, _, _ = self._find(ident)
        if what != 'title':
            return None
        folder = t.get('folder')
        info = metadata.effective_info(folder) if folder else {}
        tm = info.get('tmdb')
        from_tmdb = isinstance(tm, dict) and tmdb.client(self.program.cfg) is not None

        def chosen(path) -> bool:
            """A picture the user put there: what "back to automatic" would take away. One that TMDB
            sent, while TMDB is in use for the title, is the automatic one already."""
            return bool(path) and not (from_tmdb and metadata.from_tmdb(path))

        seasons = []
        for s in t['seasons']:
            own = bool(s.get('folder')) and s['folder'] != folder
            seasons.append({
                'id': s['id'], 'name': s['name'], 'year': s.get('year'), 'overview': s.get('overview', '') if own else '',
                'own': own, 'poster': f"img/{s['poster']}/cover",
                'custom_poster': own and chosen(metadata.find_image(s['folder'], 'poster')),
                'episodes': [{'id': e['id'], 'number': e['number'], 'title': e['title'], 'overview': e.get('overview', ''),
                              'duration': e['duration'], 'thumb': f"img/{e['thumb']}/episode",
                              'custom_thumb': chosen(metadata.find_still(e['file'])), 'file': os.path.basename(e['file']),
                              'progress': round(self.library.fraction(e), 3)} for e in s['episodes']]})
        return {
            'id': t['id'], 'name': t['name'], 'kind': t['kind'], 'year': t.get('year'),
            'overview': info.get('overview', ''), 'genres': info.get('genres', ''), 'editable': bool(folder),
            'folder': folder or os.path.dirname(t['seasons'][0]['episodes'][0]['file']),
            'poster': f"img/{t['poster']}/cover", 'backdrop': f"img/{t['backdrop']}/backdrop",
            'custom_poster': chosen(folder and metadata.find_image(folder, 'poster')),
            'custom_backdrop': chosen(folder and metadata.find_image(folder, 'fanart')),
            'tmdb': {'state': 'off' if tm is False else 'matched' if isinstance(tm, dict) else 'none',
                     'id': tm.get('id') if isinstance(tm, dict) else None,
                     'kind': tm.get('kind') if isinstance(tm, dict) else None,
                     'auto': bool(isinstance(tm, dict) and tm.get('auto'))},
            'seasons': seasons}

    # ------------------------------------------------------------ texts
    def edit(self, id, name=None, year=None, overview=None, genres=None, kind=None, title=None) -> bool:  # noqa: A002
        """Change texts. None leaves a field alone; '' clears it (the automatic value comes back).
        Titles: name, year, overview, genres, kind. Seasons: name, year, overview. Episodes: title, overview."""
        what, t, s, e = self._find(id)
        folder = (t or {}).get('folder') if what == 'title' else (s or {}).get('folder')
        if what is None or not folder:
            return False
        with metadata.lock(t.get('folder') or folder):
            self._edit(what, e, folder, name, year, overview, genres, kind, title)
        self.program.rescan_now()
        return True

    @staticmethod
    def _edit(what, e, folder, name, year, overview, genres, kind, title):
        info = metadata.read_info(folder)

        def put(key, value):
            if value is None:
                return
            value = str(value).strip()
            if value:
                info[key] = value
            else:
                info.pop(key, None)

        if what == 'episode':
            number = str(e['number'])
            for key, value in (('episodes', title), ('episode_overviews', overview)):
                if value is None:
                    continue
                current = info.get(key)
                if isinstance(current, list):       # older files keep titles as a list: one entry per number
                    current = {str(i + 1): v for i, v in enumerate(current) if v}
                current = dict(current or {})
                if str(value).strip():
                    current[number] = str(value).strip()
                else:
                    current.pop(number, None)
                if current:
                    info[key] = current
                else:
                    info.pop(key, None)
        else:
            put('name', name)
            put('overview', overview)
            if year is not None:
                text = str(year).strip()
                if text.isdigit() and 1800 <= int(text) <= 2200:
                    info['year'] = int(text)
                elif text == '':
                    info.pop('year', None)
            if what == 'title':
                put('genres', genres)
                if kind in ('movie', 'series'):
                    info['kind'] = kind
        metadata.write_info(folder, info)

    def move(self, id, direction) -> bool:  # noqa: A002
        """Move a season up (-1) or down (+1) among the seasons of its title."""
        what, t, s, _ = self._find(id)
        if what != 'season' or not s.get('folder') or s['folder'] == t.get('folder'):
            return False
        own = [x for x in t['seasons'] if x.get('folder') and x['folder'] != t.get('folder')]
        index = own.index(s)
        other = index + (1 if int(direction) > 0 else -1)
        if not 0 <= other < len(own):
            return False
        own[index], own[other] = own[other], own[index]
        with metadata.lock(t['folder']):
            for position, season in enumerate(own, 1):
                info = metadata.read_info(season['folder'])
                if info.get('order') != position:
                    info['order'] = position
                    metadata.write_info(season['folder'], info)
        self.program.rescan_now()
        return True

    def watched(self, id, value=True) -> bool:  # noqa: A002
        """Mark an episode, a season or a whole title as watched (or as never started)."""
        what, t, s, e = self._find(id)
        if what is None:
            return False
        episodes = [e] if what == 'episode' else s['episodes'] if what == 'season' else \
            [x for season in t['seasons'] for x in season['episodes']]
        self.library.set_watched([x['id'] for x in episodes], bool(value))
        self.program.library_revision += 1
        return True

    # ------------------------------------------------------------ removing
    @staticmethod
    def _files_of(video) -> list[str]:
        """A video and what belongs to it: subtitles, pictures, .nfo."""
        folder, name = os.path.split(video)
        base = os.path.splitext(name)[0]
        try:
            names = os.listdir(folder)
        except OSError:
            names = []
        # "Show.Extended.mkv" and its subtitles belong to another video, not to "Show.mkv"
        others = [os.path.splitext(n)[0] for n in names if n != name and os.path.splitext(n)[1].lower() in converter.VIDEO_EXTENSIONS
                  and n.startswith(base + '.')]

        def mine(n):
            if n == name or not (n.startswith(base + '.') or n.startswith(base + '-thumb.')):
                return False
            return not any(n.startswith(other + '.') or n.startswith(other + '-thumb.') for other in others)

        return [video] + [os.path.join(folder, n) for n in names if mine(n)]

    def remove(self, id) -> bool:  # noqa: A002
        """Send an episode, a season or a title to the Recycle Bin."""
        what, t, s, e = self._find(id)
        if what is None:
            return False
        title_folder = t.get('folder')
        if what == 'episode' and sum(len(x['episodes']) for x in t['seasons']) == 1:
            what = 'title'                              # the only video of a title: the title goes with it
        elif what == 'episode' and len(s['episodes']) == 1 and s.get('folder') != title_folder:
            what = 'season'
        if what == 'season' and (not s.get('folder') or s['folder'] == title_folder):
            what = 'title'
        if what == 'episode':
            paths, episodes = self._files_of(e['file']), [e]
        elif what == 'season':
            paths, episodes = [s['folder']], s['episodes']
        else:
            episodes = [x for season in t['seasons'] for x in season['episodes']]
            paths = [title_folder] if title_folder else self._files_of(episodes[0]['file'])
        if not all(self._inside_library(p) for p in paths):
            return False
        if not self._trash(paths):
            return False
        self.library.set_watched([x['id'] for x in episodes], False)
        self.program.rescan_now()
        return True

    def _trash(self, paths, seconds=4.0) -> bool:
        """Send to the Recycle Bin, insisting for a moment: a file may be busy for an instant (a thumbnail
        being made). If it stays busy (a TV is playing it), give up and say so."""
        deadline = time.time() + seconds
        while True:
            try:
                trash.send_to_trash(paths)
                return True
            except trash.Cancelled:
                return False                        # asked once, the answer was no: do not ask again
            except OSError as exc:
                if time.time() >= deadline:
                    self.program.log(f'could not remove: {exc}')
                    return False
                time.sleep(0.4)

    # ------------------------------------------------------------ pictures
    def _picture_target(self, ident, which) -> tuple[str, str] | None:
        """(file to write, kind of picture) for 'poster'/'fanart' of a title or season, or 'thumb' of an episode."""
        what, t, s, e = self._find(ident)
        if what == 'episode' and which == 'thumb':
            return metadata.still_target(e['file']), 'thumb'
        folder = (t or {}).get('folder') if what == 'title' else (s or {}).get('folder') if what == 'season' else None
        if folder and which in ('poster', 'fanart'):
            return metadata.image_target(folder, which), which
        return None

    def set_image(self, id, which, path) -> bool:  # noqa: A002
        """Use a picture file as poster, fanart or episode image."""
        target = self._picture_target(id, which)
        if target is None:
            return False
        try:
            metadata.save_image(path, *target)
        except (OSError, ValueError, SyntaxError) as exc:
            self.program.log(f'not a usable picture: {exc}')
            return False
        self.program.rescan_now()
        return True

    def clear_image(self, id, which) -> bool:  # noqa: A002
        """Go back to the automatic picture (the chosen file goes to the Recycle Bin)."""
        what, t, s, e = self._find(id)
        if what == 'episode' and which == 'thumb':
            files = metadata.stills(e['file'])
        else:
            folder = (t or {}).get('folder') if what == 'title' else (s or {}).get('folder') if what == 'season' else None
            files = metadata.custom_images(folder, which) if folder and which in ('poster', 'fanart') else []
        if not files or not all(self._inside_library(f) for f in files) or not self._trash(files):
            return False
        self.program.rescan_now()
        if t.get('folder'):
            self.program.refill(t['folder'])        # with TMDB in use, the automatic picture is TMDB's
        return True

    def frame(self, episode, t=0.0, width=640) -> bytes | None:
        """A frame of an episode at `t` seconds, as JPEG."""
        what, _, _, e = self._find(episode)
        if what != 'episode':
            return None
        try:
            seconds = min(max(float(t), 0.0), max(float(e['duration']) - 0.5, 0.0))
            r = subprocess.run([ff.find()[0], '-hide_banner', '-loglevel', 'error', '-ss', f'{seconds:.2f}', '-i', e['file'],
                                '-frames:v', '1', '-vf', f'scale={int(width)}:-2', '-q:v', '4', '-f', 'image2pipe',
                                '-vcodec', 'mjpeg', '-'], capture_output=True, creationflags=ff.NO_WINDOW, timeout=30)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return None
        return r.stdout if r.returncode == 0 and r.stdout[:2] == b'\xff\xd8' else None

    def use_frame(self, episode, t, id, which) -> bool:  # noqa: A002
        """Use a frame of an episode as the picture of that episode, of its season or of the title."""
        target = self._picture_target(id, which)
        data = self.frame(episode, t, 1280) if target else None
        if not data:
            return False
        metadata.save_image(io.BytesIO(data), *target)
        self.program.rescan_now()
        return True
