"""Posters, fanart, episode images and overviews from TMDB, in the user's language.

TMDB is optional and uses the user's own key (config.json: "tmdb_key"). Without a key nothing here runs
and the library shows frames of the videos and the folder/file names.

It only fills in what is missing. It never sets the "name" and never overwrites a text that is already
in info.json. What it saves, always inside the library folder:

  <Series>\\info.json              "tmdb": {"kind": "tv"|"movie", "id": N}  (+ overview/year/genres if missing)
  <Series>\\poster.jpg, fanart.jpg official poster and wide image
  <Season>\\info.json              "tmdb_season": N  (+ overview/year if missing; episode titles only if none)
  <Season>\\poster.jpg             season poster
  <video>-thumb.jpg               official episode image (when the number matches TMDB)
  info.json of the folder         "tmdb_files": {"poster.jpg": bytes}  which pictures came from here

To fix a wrong match: edit "id"/"tmdb_season" in info.json and run again with redo.
  "tmdb": false                 never use TMDB for this title (personal videos)
  "tmdb_season": false          do not use TMDB in this season folder
  "tmdb_poster_only": true      season numbered differently from TMDB: only poster/overview/year of the season
  "tmdb_images_only": true      the title is not the TMDB work itself (a fan edit using the original's images):
                                only poster/fanart, no overview, year or genres
  "tmdb_first_episode": N       this folder is a slice of a TMDB season: our episode 1 is TMDB's episode N
  "tmdb_map": {"ours": tmdb}    crooked numbering, episode by episode

This product uses the TMDB API but is not endorsed or certified by TMDB.
"""
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from . import config, metadata
from .library import VIDEO_EXTENSIONS, episode_number_in_folder, natural

API = 'https://api.themoviedb.org/3/'
IMAGE_BASE = 'https://image.tmdb.org/t/p/'
TEXT_FIELDS = ('overview', 'year', 'genres', 'episodes', 'episode_overviews')      # what TMDB fills in


def extract_key(text):
    """Find the key in whatever the user pasted (v4 token or v3 key, with or without labels around it)."""
    m = re.search(r'eyJ[\w-]+\.[\w-]+\.[\w-]+', text or '') or re.search(r'\b[0-9a-f]{32}\b', text or '')
    return m.group(0) if m else None


class TMDB:
    def __init__(self, key, language='en-US'):
        self.key = key
        self.language = language
        self.bearer = key.startswith('eyJ')
        self.cache = {}

    def get(self, path, **params):
        params.setdefault('language', self.language)
        if not self.bearer:
            params['api_key'] = self.key
        url = API + path + '?' + urllib.parse.urlencode(params)
        if url in self.cache:
            return self.cache[url]
        headers = {'Accept': 'application/json'}
        if self.bearer:
            headers['Authorization'] = f'Bearer {self.key}'
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=15) as resp:
            data = json.load(resp)
        self.cache[url] = data
        return data

    def download(self, image_path, size, target, redo=False):
        if not image_path or (os.path.exists(target) and not redo):
            return False
        with urllib.request.urlopen(IMAGE_BASE + size + image_path, timeout=30) as resp:
            data = resp.read()
        tmp = target + '.tmp'
        with open(tmp, 'wb') as f:
            f.write(data)
        os.replace(tmp, target)
        return True

    def best_image(self, kind, ident, which):
        """Poster: prefers the user's language, then no text, then English, then Japanese. Fanart: no text first."""
        lang = self.language[:2].lower()
        try:
            im = self.get(f'{kind}/{ident}/images', language='',
                          include_image_language=','.join(dict.fromkeys([lang, 'null', 'en', 'ja'])))
        except Exception:  # noqa: BLE001
            return None
        images = im.get('posters' if which == 'poster' else 'backdrops', [])
        order = {'ja': 3, 'en': 2}
        order.update({lang: 0, None: 1} if which == 'poster' else {None: 0, lang: 1})
        images.sort(key=lambda x: (order.get(x.get('iso_639_1'), 9), -x.get('vote_average', 0)))
        return images[0]['file_path'] if images else None


def clean_name(name):
    n = re.sub(r'\[[^\]]*\]|\([^)]*\)', ' ', name)
    n = re.sub(r'(?i)\b(series|s[eé]rie|completa|complete|bd|1080p|720p)\b', ' ', n)
    return re.sub(r'\s+', ' ', n).strip()


def year_of(date):
    return int(date[:4]) if date and date[:4].isdigit() else None


def has_videos(folder):
    try:
        return any(os.path.splitext(n)[1].lower() in VIDEO_EXTENSIONS for n in os.listdir(folder))
    except OSError:
        return False


def client(cfg=None, key=None, language=None):
    """A TMDB connection with the user's key, or None when TMDB is not in use."""
    cfg = config.load() if cfg is None else cfg
    if key is None and not cfg.get('tmdb_enabled', True):
        return None
    key = extract_key(key if key is not None else cfg.get('tmdb_key'))
    return TMDB(key, language or config.language(cfg)) if key else None


def check_key(key):
    """True: TMDB accepts the key. False: it does not. None: could not reach TMDB (no internet?)."""
    key = extract_key(key)
    if not key:
        return False
    try:
        return bool(TMDB(key).get('authentication', language='').get('success', True))
    except urllib.error.HTTPError as err:
        return False if err.code in (401, 403) else None
    except (OSError, ValueError):
        return None


def search(api, query, kind='any', year=None, limit=8):
    """Titles matching a name: [{'kind': 'movie'|'tv', 'id', 'name', 'original', 'year', 'overview', 'poster'}]."""
    found = []
    for tm_kind in (('movie', 'tv') if kind == 'any' else (kind,)):
        flt = {('primary_release_year' if tm_kind == 'movie' else 'first_air_date_year'): str(year)} if year else {}
        results = (api.get(f'search/{tm_kind}', query=query, **flt).get('results') or []) if flt else []
        if len(results) < limit:        # the year in a file name is often one off, or wrong: the others come after
            seen = {r['id'] for r in results}
            results += [r for r in api.get(f'search/{tm_kind}', query=query).get('results') or [] if r['id'] not in seen]
        for r in results[:limit]:
            found.append({'kind': tm_kind, 'id': r['id'], 'name': r.get('title') or r.get('name') or '',
                          'original': r.get('original_title') or r.get('original_name') or '',
                          'year': year_of(r.get('release_date') or r.get('first_air_date')),
                          'overview': (r.get('overview') or '')[:300],
                          'poster': IMAGE_BASE + 'w154' + r['poster_path'] if r.get('poster_path') else '',
                          'popularity': r.get('popularity') or 0})
    if kind == 'any':
        found.sort(key=lambda r: -r['popularity'])
    return [{k: v for k, v in r.items() if k != 'popularity'} for r in found[:limit]]


def rematch(api, folder, match, replace=True, log=print):
    """Point a title at another TMDB entry. `match`: {'kind', 'id'}, None (let PipTV look for it again) or
    False (never use TMDB for this title). With `replace`, what the previous entry had filled in (texts and
    pictures) gives way to the new one. Returns how many images were downloaded."""
    with metadata.lock(folder):
        return _rematch(api, folder, match, replace, log)


def refresh(api, folder, log=print):
    """Fill in what is missing in one title (the user took a picture of theirs away, say)."""
    with metadata.lock(folder):
        return _title(api, folder, False, log)


def _rematch(api, folder, match, replace, log):
    info = metadata.read_info(folder)
    if match is False:
        info['tmdb'] = False
        metadata.write_info(folder, info)
        return 0
    if match is None:
        info.pop('tmdb', None)
    else:
        info['tmdb'] = {'kind': 'movie' if match['kind'] == 'movie' else 'tv', 'id': int(match['id'])}
    if replace:
        for field in TEXT_FIELDS:
            info.pop(field, None)
        for name in os.listdir(folder):
            sub = os.path.join(folder, name)
            if os.path.isfile(os.path.join(sub, 'info.json')):
                season = metadata.read_info(sub)
                for field in (*TEXT_FIELDS, 'tmdb_season'):
                    season.pop(field, None)
                metadata.write_info(sub, season)
    metadata.write_info(folder, info)
    return _title(api, folder, replace, log) if api is not None else 0


def complete(roots, redo=False, log=print, key=None, language=None):
    """Fill in what is missing in every title of the libraries. Returns how many images were downloaded."""
    api = client(key=key, language=language)
    if api is None:
        log('TMDB: not in use; skipping.')
        return 0
    changed = 0
    for root in roots:
        if not os.path.isdir(root):
            continue
        for name in sorted(os.listdir(root), key=natural):
            folder = os.path.join(root, name)
            if not os.path.isdir(folder):
                continue
            try:
                with metadata.lock(folder):
                    changed += _title(api, folder, redo, log)
            except Exception as exc:  # noqa: BLE001 - no internet etc.: carry on without metadata
                log(f'TMDB: {name}: {exc}')
    return changed


def _download(api, info, image_path, size, target, redo):
    """Download a picture and note in `info` that it came from TMDB, to tell it from one the user chose."""
    if not api.download(image_path, size, target, redo):
        return 0
    info.setdefault('tmdb_files', {})[os.path.basename(target)] = os.path.getsize(target)
    return 1


def _title(api, folder, redo, log):
    info = metadata.effective_info(folder)        # a .nfo may already say which TMDB entry it is
    name = info.get('name', os.path.basename(folder))
    subs = [os.path.join(folder, d) for d in sorted(os.listdir(folder), key=natural)
            if os.path.isdir(os.path.join(folder, d)) and has_videos(os.path.join(folder, d))]
    tm = info.get('tmdb')
    if tm is False:         # "tmdb": false = title without TMDB: only what is in info.json
        return 0
    if not tm:
        direct = [v for v in os.listdir(folder) if os.path.splitext(v)[1].lower() in VIDEO_EXTENSIONS]
        kind = info.get('kind') or ('movie' if not subs and len(direct) == 1 else 'series')
        kind = 'movie' if kind == 'movie' else 'tv'
        m_year = re.search(r'\b(19\d{2}|20\d{2})\b', name)
        flt = {}
        if m_year:
            flt = {'primary_release_year': m_year.group(1)} if kind == 'movie' else {'first_air_date_year': m_year.group(1)}
        query = clean_name(re.sub(r'\b(19\d{2}|20\d{2})\b', ' ', name))
        endpoint = 'search/movie' if kind == 'movie' else 'search/tv'
        found = api.get(endpoint, query=query, **flt)['results']
        if not found and flt:
            found = api.get(endpoint, query=query)['results']
        if not found and kind == 'tv':
            found = api.get('search/tv', query=clean_name(os.path.basename(subs[0])) if subs else name)['results']
        if not found:
            log(f'TMDB: nothing found for "{name}"')
            return 0
        tm = {'kind': kind, 'id': found[0]['id'], 'auto': True}
        info['tmdb'] = tm
        log(f"TMDB: {name} -> {found[0].get('name') or found[0].get('title')} (id {tm['id']}) "
            '[automatic match; check it in info.json]')
    path = 'movie' if tm['kind'] == 'movie' else 'tv'
    d = api.get(f"{path}/{tm['id']}")
    if not d.get('overview'):
        d['overview'] = api.get(f"{path}/{tm['id']}", language='en-US').get('overview', '')
    fields = () if info.get('tmdb_images_only') else (
        ('overview', d.get('overview')), ('year', year_of(d.get('first_air_date') or d.get('release_date'))),
        ('genres', ' · '.join(g['name'] for g in d.get('genres', [])[:3])))
    for field, value in fields:
        if value and not info.get(field):
            info[field] = value
    metadata.write_info(folder, info)
    n = _download(api, info, api.best_image(path, tm['id'], 'poster') or d.get('poster_path'), 'w500',
                  metadata.image_target(folder, 'poster'), redo)
    n += _download(api, info, api.best_image(path, tm['id'], 'fanart') or d.get('backdrop_path'), 'w1280',
                   metadata.image_target(folder, 'fanart'), redo)
    if n:
        metadata.write_info(folder, info)
    if path == 'tv':
        seasons = d.get('seasons', [])
        for target in (subs if subs else [folder]):
            n += _season(api, tm['id'], seasons, target, target == folder, redo, log)
    return n


def _season(api, tv_id, seasons, folder, single, redo, log):
    """`single`: the season lives in the title's own folder (series with one season)."""
    info = metadata.effective_info(folder) if not single else {}
    name = info.get('name', os.path.basename(folder))
    num = info.get('tmdb_season') if not single else 1
    if num is False:        # "tmdb_season": false = do not use TMDB in this folder
        return 0
    if num is None:
        target = clean_name(name).lower()
        found = next((s for s in seasons if s.get('name', '').lower() == target), None) or \
            next((s for s in seasons if target and (target in s.get('name', '').lower()
                                                    or s.get('name', '').lower() in target)
                  and s.get('season_number', 0) > 0), None)
        if not found:
            log(f'TMDB: season "{name}" matches none on TMDB; left without (set "tmdb_season" in info.json)')
            return 0
        num = found['season_number']
        info['tmdb_season'] = num
        log(f'TMDB:   {name} -> season {num} ({found.get("name")})')
    s = api.get(f'tv/{tv_id}/season/{num}')
    # A folder that is only a slice of the TMDB season, or lives in TMDB's "Specials" (season 0): the season's
    # poster/overview/year/titles on TMDB are not this folder's. Only episode images and overviews are used.
    first_tmdb = info.get('tmdb_first_episode')
    ep_map = info.get('tmdb_map') if isinstance(info.get('tmdb_map'), dict) else None
    partial = num == 0 or isinstance(first_tmdb, int)
    if not single and not partial:
        if s.get('overview') and not info.get('overview'):
            info['overview'] = s['overview']
        if s.get('air_date') and not info.get('year'):
            info['year'] = year_of(s['air_date'])
    episodes = {e['episode_number']: e for e in s.get('episodes', [])}
    if info.get('tmdb_poster_only'):     # different numbering: only the season's poster/overview/year
        episodes = {}
    if not info.get('episodes') and episodes and not partial and not ep_map:
        info['episodes'] = [episodes[i].get('name', '') for i in sorted(episodes)]
    overviews = info.get('episode_overviews') or {}
    n = 0
    if not single and not partial:
        n += _download(api, info, s.get('poster_path'), 'w500', metadata.image_target(folder, 'poster'), redo)
    videos = sorted((v for v in os.listdir(folder) if os.path.splitext(v)[1].lower() in VIDEO_EXTENSIONS),
                    key=natural)
    for i, v in enumerate(videos):
        ours = episode_number_in_folder(v, i + 1, info)
        if ep_map is not None:
            theirs = ep_map.get(str(ours))
        else:
            theirs = ours + first_tmdb - 1 if isinstance(first_tmdb, int) else ours
        e = episodes.get(theirs) if isinstance(theirs, int) else None
        if not e:
            continue
        if e.get('overview') and str(ours) not in overviews:
            overviews[str(ours)] = e['overview']
        n += _download(api, info, e.get('still_path'), 'w300', metadata.still_target(os.path.join(folder, v)), redo)
    if overviews:
        info['episode_overviews'] = overviews
    if single:
        title_info = metadata.read_info(folder)
        for k in ('episodes', 'episode_overviews'):
            if k in info and k not in title_info:
                title_info[k] = info[k]
        if info.get('tmdb_files'):
            title_info['tmdb_files'] = {**(title_info.get('tmdb_files') or {}), **info['tmdb_files']}
        metadata.write_info(folder, title_info)
    else:
        metadata.write_info(folder, info)
    return n
