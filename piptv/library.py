"""The PipTV catalogue: reads the library folders, probes the videos and makes images in the TV's sizes.

Folder layout (inside each library):
  <Series>\\<Season>\\episodes.mp4     series with several seasons
  <Series>\\episodes.mp4               series with a single season
  <Movie>\\movie.mp4  or a loose movie.mp4
Optional in any folder: info.json, poster.jpg and fanart.jpg (see metadata.py). Without images, a frame
of the video itself is used.
"""
import hashlib
import json
import math
import os
import re
import subprocess
import threading
import time

from PIL import Image

from . import config, i18n, langs, metadata, naming, paths
from . import ffmpeg as ff

VIDEO_EXTENSIONS = {'.mp4', '.m4v', '.mov', '.mkv'}

# Sizes the app uses (the TV interface is 1280x720).
SIZES = {'poster': (160, 240), 'landscape': (288, 162), 'episode': (266, 150), 'backdrop': (1280, 720),
         'thumb': (200, 112), 'cover': (320, 480)}     # 'cover' is for the program window, not the TV

CREDITS_CHAPTERS = ('ED', 'Ending', 'Credits')


def natural(s):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r'(\d+)', s)]


def ident(*parts):
    return hashlib.sha1('|'.join(parts).encode('utf-8')).hexdigest()[:12]


def sidecar_subtitles(video, ui_language='en', wanted=()):
    """Separate subtitles next to the video: <base>.<language>[.forced][.N].srt"""
    folder, name = os.path.split(video)
    base = os.path.splitext(name)[0]
    result = []
    try:
        files = sorted(os.listdir(folder), key=natural)
    except OSError:
        return result
    for f in files:
        if not (f.startswith(base + '.') and f.lower().endswith('.srt')):
            continue
        parts = f[len(base) + 1:-4].split('.')
        language = parts[0].lower() if parts and parts[0] else 'und'
        forced = 'forced' in parts or 'forcada' in parts
        label = langs.name(language, ui_language)
        if forced:
            label += ' (' + i18n.t('forced', ui_language) + ')'
        result.append({'file': os.path.join(folder, f), 'language': language, 'name': label, 'forced': forced,
                       'preferred': not forced and any(langs.matches(c, language) for c in wanted)})
    return result


def episode_number(name, default):
    base = os.path.splitext(name)[0]
    for rx in (r'[Ss]\d{1,2}[Ee](\d{1,3})', r'\s-\s(\d{1,3})(?:v\d+)?(?:\s|\[|$)',
               r'(?i)(?:^|[\s._\[(-])(?:ep|episode|epis[oó]dio)[\s._]*(\d{1,3})(?!\d)', r'^(\d{1,3})(?!\d)'):
        m = re.search(rx, base)
        if m:
            return int(m.group(1))
    return default


def episode_number_in_folder(name, default, info):
    """Episode number inside the folder. "first_episode": N in info.json = the file numbered N is episode 1
    (a folder that holds episodes 06..09 of a longer season shows them as 1..4)."""
    n = episode_number(name, default)
    first = info.get('first_episode')
    if isinstance(first, int) and first > 1:
        n = n - first + 1 if n >= first else default
    return n


class Library:
    def __init__(self, roots, ui_language=None, subtitle_languages=None):
        cfg = config.load()
        self.roots = [os.path.abspath(r) for r in roots]
        self.ui_language = ui_language or config.language(cfg)
        self.subtitle_languages = list(subtitle_languages or config.subtitle_languages(cfg))
        self.lock = threading.Lock()
        self.titles = []
        self.episodes = {}     # id -> episode (with 'file')
        self.images = {}       # key -> ('file', path, 0) | ('frame', video, fraction)
        self._image_locks = {}
        self.probes = config.read_json(paths.probe_cache_file())
        saved = {k: _progress_entry(v) for k, v in config.read_json(paths.progress_file()).items()}
        self.progress = {k: v for k, v in saved.items() if v is not None}
        self._tools = None

    def _ffmpeg(self):
        if self._tools is None:
            self._tools = ff.find()
        return self._tools

    # ------------------------------------------------------------ scanning
    def scan(self):
        titles, episodes, images = [], {}, {}
        for root in self.roots:
            os.makedirs(root, exist_ok=True)
            for name in sorted(os.listdir(root), key=natural):
                path = os.path.join(root, name)
                if os.path.isdir(path):
                    t = self._title(path, episodes, images)
                elif os.path.splitext(name)[1].lower() in VIDEO_EXTENSIONS:
                    t = self._loose_movie(path, episodes, images)
                else:
                    t = None
                if t:
                    titles.append(t)
        config.write_json(paths.probe_cache_file(), self.probes)
        with self.lock:
            self.titles, self.episodes, self.images = titles, episodes, images
        return len(titles), len(episodes)

    def _videos(self, folder):
        try:
            return sorted((n for n in os.listdir(folder) if os.path.splitext(n)[1].lower() in VIDEO_EXTENSIONS),
                          key=natural)
        except OSError:
            return []

    def _image(self, images, folder, which, video, frac):
        """Key of an image: the official one (which = 'still' | 'poster' | 'fanart' | ''), else the clean
        frame the converter saved next to the video, else a frame taken from the video."""
        path = metadata.find_still(video) if which == 'still' else \
            (metadata.find_image(folder, which) if folder and which else '')
        if not path:
            frame = metadata.clean_frame(video)
            if os.path.exists(frame):
                path = frame
        if path:
            key = ident('arq', path, str(os.path.getmtime(path)))
            images[key] = ('file', path, 0)
        else:
            key = ident('quadro', video, str(frac))
            images[key] = ('frame', video, frac)
        return key

    def _season(self, folder, default_name, title_id, episodes, images, title_info, title_folder=None):
        info = metadata.effective_info(folder)
        videos = self._videos(folder)
        if not videos:
            return None
        sid = ident('temp', folder)
        ep_names = info.get('episodes') or []
        ep_overviews = info.get('episode_overviews') or {}
        items = []
        for i, v in enumerate(videos):
            file = os.path.join(folder, v)
            p = self._probe(file)
            n = episode_number_in_folder(v, i + 1, info)
            ep_title = ep_names[n - 1] if isinstance(ep_names, list) and 0 < n <= len(ep_names) else \
                (ep_names.get(str(n), '') if isinstance(ep_names, dict) else '')
            eid = ident('ep', file)
            ep_overview = ep_overviews.get(str(n), '')
            if not ep_title or not ep_overview:             # a Kodi/Jellyfin .nfo next to the video
                nfo = metadata.episode_nfo(file)
                ep_title, ep_overview = ep_title or nfo.get('name', ''), ep_overview or nfo.get('overview', '')
            ep = {'id': eid, 'number': n, 'title': ep_title, 'duration': p['duration'], 'chapters': p['chapters'],
                  'overview': ep_overview,
                  'subtitles': sidecar_subtitles(file, self.ui_language, self.subtitle_languages),
                  'audio': p.get('audio', []),
                  'thumb': self._image(images, None, 'still', file, 0.42), 'file': file,
                  'title_id': title_id, 'season_id': sid}
            episodes[eid] = ep
            items.append(ep)
        items.sort(key=lambda e: e['number'])
        middle = items[len(items) // 2]['file']
        # fanart: the season's > the series' > a frame of an episode
        fanart_folder = folder
        if not metadata.find_image(folder, 'fanart') and title_folder and metadata.find_image(title_folder, 'fanart'):
            fanart_folder = title_folder
        poster = self._image(images, folder, 'poster', items[0]['file'], 0.3)
        number = re.search(r'(\d+)', os.path.basename(folder))
        if number and title_folder and not metadata.find_image(folder, 'poster'):
            # Kodi keeps season posters in the series folder: season02-poster.jpg
            kodi = os.path.join(title_folder, f'season{int(number.group(1)):02d}-poster.jpg')
            if os.path.exists(kodi):
                poster = ident('arq', kodi, str(os.path.getmtime(kodi)))
                images[poster] = ('file', kodi, 0)
        return {'id': sid, 'name': info.get('name', default_name), 'year': info.get('year', title_info.get('year')),
                'order': info.get('order'), 'overview': info.get('overview', ''), 'folder': folder,
                'poster': poster,
                'backdrop': self._image(images, fanart_folder, 'fanart', middle, 0.35), 'episodes': items}

    def _title(self, folder, episodes, images):
        info = metadata.effective_info(folder)
        name = info.get('name', os.path.basename(folder))
        m_year = re.match(r'^(.*?)\s*\((\d{4})\)$', name)       # "Movie (2026)" -> name "Movie", year 2026
        if m_year and 'name' not in info:
            name = m_year.group(1)
            info.setdefault('year', int(m_year.group(2)))
        tid = ident('titulo', folder)
        subs = sorted((d for d in os.listdir(folder) if os.path.isdir(os.path.join(folder, d))), key=natural)
        seasons = [s for s in (self._season(os.path.join(folder, d), d, tid, episodes, images, info, folder)
                               for d in subs) if s]
        # "order" in the season's info.json rules (story order, for instance); without it, by name
        seasons.sort(key=lambda s: s['order'] if isinstance(s.get('order'), (int, float)) else 9999)
        if self._videos(folder):
            s = self._season(folder, name, tid, episodes, images, info)
            if s:
                seasons.insert(0, s)
        if not seasons:
            return None
        kind = info.get('kind') or ('movie' if len(seasons) == 1 and len(seasons[0]['episodes']) == 1 and not subs
                                    else 'series')
        first = seasons[0]
        first_file = first['episodes'][0]['file']
        return {'id': tid, 'name': name, 'kind': kind, 'year': info.get('year', first.get('year')), 'folder': folder,
                'overview': info.get('overview', '') or first['overview'], 'genres': info.get('genres', ''),
                'poster': self._image(images, folder, 'poster', first_file, 0.3)
                if metadata.find_image(folder, 'poster') else first['poster'],
                'backdrop': self._image(images, folder, 'fanart', first_file, 0.35)
                if metadata.find_image(folder, 'fanart') else first['backdrop'],
                'seasons': seasons}

    def _loose_movie(self, file, episodes, images):
        name = re.sub(r'\s*\[TV\]$', '', os.path.splitext(os.path.basename(file))[0])
        guessed = naming.guess(file, siblings=[])        # "Some.Movie.2019.1080p" -> "Some Movie", 2019
        year = None
        if guessed.kind == 'movie' and guessed.title:
            name, year = guessed.title, guessed.year
        tid = ident('titulo', file)
        p = self._probe(file)
        eid = ident('ep', file)
        ep = {'id': eid, 'number': 1, 'title': name, 'duration': p['duration'], 'chapters': p['chapters'],
              'subtitles': sidecar_subtitles(file, self.ui_language, self.subtitle_languages),
              'audio': p.get('audio', []),
              'thumb': self._image(images, None, 'still', file, 0.42), 'file': file,
              'title_id': tid, 'season_id': tid}
        episodes[eid] = ep
        poster = self._image(images, None, '', file, 0.3)
        backdrop = self._image(images, None, '', file, 0.35)
        return {'id': tid, 'name': name, 'kind': 'movie', 'year': year, 'overview': '', 'genres': '',
                'poster': poster, 'backdrop': backdrop, 'folder': None,
                'seasons': [{'id': tid, 'name': name, 'year': year, 'overview': '', 'poster': poster, 'folder': None,
                             'backdrop': backdrop, 'episodes': [ep]}]}

    def _probe(self, file):
        st = os.stat(file)
        key = f'{st.st_size}:{int(st.st_mtime)}'
        cached = self.probes.get(file)
        if cached and cached.get('key') == key and 'audio' in cached:
            return cached
        r = subprocess.run([self._ffmpeg()[1], '-v', 'error', '-print_format', 'json', '-show_format',
                            '-show_chapters', '-show_streams', '-select_streams', 'a', file],
                           capture_output=True, text=True, encoding='utf-8', errors='replace',
                           creationflags=ff.NO_WINDOW)
        try:
            d = json.loads(r.stdout or '{}')
        except ValueError:
            d = {}
        chapters = [{'name': c.get('tags', {}).get('title', ''), 'start': round(float(c['start_time']), 2),
                     'finish': round(float(c['end_time']), 2)} for c in d.get('chapters', [])]
        audio = []
        for s in d.get('streams', []):
            tags = s.get('tags', {})
            handler = tags.get('handler_name', '')
            audio.append({'language': tags.get('language', 'und'),
                          'name': handler if handler not in ('SoundHandler', '') else '',
                          'is_default': bool(s.get('disposition', {}).get('default')), 'channels': s.get('channels')})
        result = {'key': key, 'duration': round(float(d.get('format', {}).get('duration') or 0), 2),
                  'chapters': chapters, 'audio': audio}
        self.probes[file] = result
        return result

    # ------------------------------------------------------------ images
    def image(self, key, kind):
        """Path of the JPEG in the size of the requested kind (made and kept the first time)."""
        if kind not in SIZES or key not in self.images:
            return None
        w, h = SIZES[kind]
        cache = paths.image_cache_dir()
        target = os.path.join(cache, f'{key}_{kind}.jpg')
        if os.path.exists(target):
            return target
        entry = self.images.get(key)
        if entry is None:
            return None
        source, file, frac = entry
        base = os.path.join(cache, f'{key}_base.jpg')
        os.makedirs(cache, exist_ok=True)
        # The TV and the background preparation may ask for the same picture at the same moment: one makes
        # it, the other waits. Files appear under their final name only when complete.
        with self._image_lock(key):
            if os.path.exists(target):
                return target
            if source == 'file':
                base = file
            elif not os.path.exists(base):
                duration = self._probe(file)['duration'] or 60
                part = os.path.join(cache, f'{key}_base.part.jpg')
                subprocess.run([self._ffmpeg()[0], '-hide_banner', '-loglevel', 'error', '-y',
                                '-ss', f'{duration * frac:.1f}', '-i', file,
                                '-vf', 'thumbnail=48,scale=1280:-2', '-frames:v', '1', '-q:v', '3', part],
                               creationflags=ff.NO_WINDOW)
                if not os.path.exists(part):
                    return None
                os.replace(part, base)
            try:
                with Image.open(base) as im:
                    im = im.convert('RGB')
                    scale = max(w / im.width, h / im.height)        # fill and crop (like object-fit: cover)
                    nw, nh = round(im.width * scale), round(im.height * scale)
                    im = im.resize((nw, nh), Image.LANCZOS)
                    x, y = (nw - w) // 2, (nh - h) // 2
                    im.crop((x, y, x + w, y + h)).save(target + '.part', 'JPEG', quality=84, optimize=True,
                                                       progressive=False)
                os.replace(target + '.part', target)
            except OSError:                                         # a picture that cannot be read: do without it
                return None
        return target

    def _image_lock(self, key):
        with self.lock:
            return self._image_locks.setdefault(key, threading.Lock())

    def prepare_images(self):
        """Make ahead the images the home screen uses (runs in the background while the server is open)."""
        with self.lock:
            titles = list(self.titles)
        for t in titles:
            for season in t['seasons']:
                self.image(season['poster'], 'poster')
                self.image(season['backdrop'], 'backdrop')
                for ep in season['episodes']:
                    self.image(ep['thumb'], 'episode')

    # ------------------------------------------------------------ progress
    def record(self, ep_id, position, duration):
        ep = self.episodes.get(ep_id)
        if not ep:
            return False
        position = _seconds(position)                       # ValueError for NaN, infinity, negative
        duration = _seconds(duration) if duration else float(ep['duration'] or 0)
        if duration > 0:
            position = min(position, duration)
        with self.lock:
            self.progress[ep_id] = {'position': round(position, 1), 'duration': round(duration, 1),
                                    'when': int(time.time())}
            config.write_json(paths.progress_file(), self.progress)
        return True

    def set_watched(self, ep_ids, watched: bool) -> int:
        """Mark episodes as watched (the TV offers the next one) or as never started. Returns how many changed."""
        changed = 0
        with self.lock:
            for ep_id in ep_ids:
                ep = self.episodes.get(ep_id)
                if watched and ep:
                    duration = round(float(ep['duration']), 1)
                    self.progress[ep_id] = {'position': duration, 'duration': duration, 'when': int(time.time())}
                elif watched or self.progress.pop(ep_id, None) is None:
                    continue
                changed += 1
            if changed:
                config.write_json(paths.progress_file(), self.progress)
        return changed

    def fraction(self, ep):
        """How much of the episode was watched, 0..1 (1 = reached the credits)."""
        p = self.progress.get(ep['id'])
        if not p or not ep['duration']:
            return 0.0
        credits = next((c['start'] for c in ep['chapters'] if c['name'] in CREDITS_CHAPTERS), None)
        if p['position'] >= (credits if credits else ep['duration'] * 0.92):
            return 1.0
        return min(p['position'] / ep['duration'], 0.99)

    # ------------------------------------------------------------ API answers
    def _episode_api(self, ep):
        p = self.progress.get(ep['id'], {})
        wanted = self.subtitle_languages
        return {'id': ep['id'], 'number': ep['number'], 'title': ep['title'], 'duration': ep['duration'],
                'chapters': ep['chapters'], 'overview': ep.get('overview', ''),
                'audio': [dict(a, preferred=any(langs.matches(c, a['language']) for c in wanted))
                          for a in ep.get('audio', [])],
                'container': os.path.splitext(ep['file'])[1].lower().lstrip('.'),
                'subtitles': [{'url': f"subtitle/{ep['id']}/{i}.srt", 'language': s['language'], 'name': s['name'],
                               'forced': s['forced'], 'preferred': s['preferred']}
                              for i, s in enumerate(ep.get('subtitles', []))],
                'thumb': f"img/{ep['thumb']}/episode", 'video': f"video/{ep['id']}",
                'progress': round(self.fraction(ep), 3), 'position': p.get('position', 0)}

    def _up_next(self, season):
        """Episode for "Continue": the first unfinished one after the last one watched."""
        last = -1
        for i, ep in enumerate(season['episodes']):
            if self.fraction(ep) > 0:
                last = i
        if last >= 0 and self.fraction(season['episodes'][last]) < 1:
            return season['episodes'][last]
        return season['episodes'][min(last + 1, len(season['episodes']) - 1)]

    def _card(self, t, season):
        eps = season['episodes']
        watched = sum(self.fraction(e) for e in eps) / len(eps)
        up_next = self._up_next(season)
        own_name = season['name'] != t['name']     # season with a name of its own (Series › Season)
        return {'title_id': t['id'], 'season_id': season['id'], 'kind': t['kind'],
                'name': season['name'] if own_name else t['name'],
                'series': t['name'] if own_name else '',
                'year': season.get('year') or t.get('year'), 'overview': season['overview'] or t['overview'],
                'genres': t['genres'], 'episode_count': len(eps),
                'poster': f"img/{season['poster']}/poster", 'backdrop': f"img/{season['backdrop']}/backdrop",
                'progress': round(watched, 3), 'up_next': self._episode_api(up_next)}

    def home(self):
        with self.lock:
            titles = list(self.titles)
        rows = []
        # Continue watching: seasons with something started and not finished, most recent first
        cont = []
        for t in titles:
            for season in t['seasons']:
                when = max((self.progress.get(e['id'], {}).get('when', 0) for e in season['episodes']), default=0)
                up_next = self._up_next(season)
                if when and self.fraction(up_next) < 1 and any(self.fraction(e) > 0 for e in season['episodes']):
                    card = self._card(t, season)
                    card['landscape'] = f"img/{up_next['thumb']}/landscape"
                    cont.append((when, card))
        cont.sort(key=lambda x: -x[0])
        if cont:
            rows.append(self._row('continue', 'landscape', [c for _, c in cont]))
        single, movies = [], []
        for t in titles:
            if t['kind'] == 'movie':
                movies.append(self._card(t, t['seasons'][0]))
            elif len(t['seasons']) > 1:
                rows.append({'id': 'title:' + t['id'], 'name': t['name'], 'style': 'poster',
                             'cards': [self._card(t, s) for s in t['seasons']]})
            else:
                single.append(self._card(t, t['seasons'][0]))
        if single:
            rows.append(self._row('series', 'poster', single))
        rows.append(self._row('movies', 'poster', movies))
        # Featured on the banner: the last thing watched; with nothing in progress, the first card.
        featured = cont[0][1] if cont else next((c for r in rows for c in r['cards']), None)
        return {'featured': featured, 'rows': rows}

    def _row(self, row_id, style, cards):
        return {'id': row_id, 'name': i18n.t('row_' + row_id, self.ui_language), 'style': style, 'cards': cards}

    def title(self, tid):
        with self.lock:
            t = next((x for x in self.titles if x['id'] == tid), None)
        if not t:
            return None
        return {'id': t['id'], 'name': t['name'], 'kind': t['kind'], 'genres': t['genres'],
                'seasons': [dict(self._card(t, s), episodes=[self._episode_api(e) for e in s['episodes']])
                            for s in t['seasons']]}

    def video(self, ep_id):
        ep = self.episodes.get(ep_id)
        return ep['file'] if ep else None

    def subtitle(self, ep_id, index):
        ep = self.episodes.get(ep_id)
        try:
            return ep['subtitles'][int(index)]['file'] if ep else None
        except (IndexError, ValueError):
            return None


def _seconds(value) -> float:
    """A time in seconds sent from outside: a plain number, not NaN, infinity or negative (ValueError)."""
    if isinstance(value, bool):
        raise ValueError('not a number of seconds')
    seconds = float(value)
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError('not a number of seconds')
    return seconds


def _progress_entry(entry):
    """Progress saved before the project was published used pos/dur/quando. None for an entry that is not usable
    (NaN or infinity would make every answer to the TV invalid JSON)."""
    if isinstance(entry, dict) and 'position' not in entry and 'pos' in entry:
        entry = {'position': entry.get('pos', 0), 'duration': entry.get('dur', 0), 'when': entry.get('quando', 0)}
    if not isinstance(entry, dict):
        return None
    try:
        _seconds(entry.get('position', 0))
        _seconds(entry.get('duration', 0) or 0)
    except (TypeError, ValueError):
        return None
    return entry
