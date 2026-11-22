"""info.json and the images that sit in the library folders.

Any folder of the library may have an info.json:

  {"name", "year", "overview", "genres", "kind": "series"|"movie",
   "episodes": ["title of episode 1", ...] or {"1": "title", ...},
   "episode_overviews": {"1": "...", ...},
   "order": N,                  position of a season among its siblings
   "first_episode": N,          the file numbered N is episode 1 of this folder
   "tmdb": {"kind": "tv"|"movie", "id": N} or false (never use TMDB for this title),
   "tmdb_season": N or false, "tmdb_first_episode": N, "tmdb_map": {"ours": tmdb},
   "tmdb_images_only": true, "tmdb_poster_only": true,
   "tmdb_files": {"poster.jpg": 12345}}   pictures PipTV downloaded from TMDB, with their sizes in bytes

Images: poster.jpg and fanart.jpg in the folder (the Kodi/Jellyfin names), <video>-thumb.jpg next to an episode.

Folders made by PipTV before it was published used Portuguese names (nome, resumo, capa.jpg, ...).
They are still read; a file is rewritten with the current names the next time PipTV has something to save in it.
"""
import os
import threading

from .config import read_json, write_json

LEGACY_KEYS = {
    'nome': 'name', 'ano': 'year', 'resumo': 'overview', 'generos': 'genres', 'tipo': 'kind',
    'episodios': 'episodes', 'resumos_episodios': 'episode_overviews', 'ordem': 'order',
    'ep_inicio': 'first_episode', 'tmdb_temporada': 'tmdb_season', 'tmdb_ep_inicio': 'tmdb_first_episode',
    'tmdb_mapa': 'tmdb_map', 'tmdb_so_imagens': 'tmdb_images_only', 'tmdb_so_capa': 'tmdb_poster_only',
}
LEGACY_KINDS = {'filme': 'movie', 'serie': 'series', 'série': 'series'}

IMAGE_NAMES = {
    'poster': ('poster.jpg', 'folder.jpg', 'cover.jpg', 'capa.jpg'),
    'fanart': ('fanart.jpg', 'backdrop.jpg', 'fundo.jpg'),
}
STILL_SUFFIXES = ('-thumb.jpg', '.still.jpg')      # official episode image next to the video
FRAME_SUFFIX = '.jpg'                              # clean frame (no subtitles) saved by the converter


def normalize(info: dict) -> dict:
    """Same info with the current key names (and values) instead of the legacy Portuguese ones."""
    if not isinstance(info, dict):
        return {}
    out = {}
    for key, value in info.items():
        new = LEGACY_KEYS.get(key, key)
        if new != key and new in info:
            continue                                # both spellings present: the current one wins
        out[new] = value
    if isinstance(out.get('kind'), str):
        out['kind'] = LEGACY_KINDS.get(out['kind'].lower(), out['kind'])
    tm = out.get('tmdb')
    if isinstance(tm, dict) and 'tipo' in tm:
        tm = dict(tm)
        tm.setdefault('kind', LEGACY_KINDS.get(tm['tipo'], tm['tipo']))
        del tm['tipo']
        out['tmdb'] = tm
    return out


def read_info(folder: str) -> dict:
    return normalize(read_json(os.path.join(folder, 'info.json')))


def write_info(folder: str, info: dict) -> None:
    write_json(os.path.join(folder, 'info.json'), normalize(info))


_locks: dict[str, threading.RLock] = {}
_locks_guard = threading.Lock()


def lock(folder: str) -> threading.RLock:
    """One lock per title folder. Whoever reads an info.json of the title to write it back (the Library
    screen, TMDB filling things in) holds it meanwhile, so one does not undo what the other just saved."""
    key = os.path.normcase(os.path.abspath(folder))
    with _locks_guard:
        return _locks.setdefault(key, threading.RLock())


def find_image(folder: str, which: str) -> str:
    """Path of the folder's poster or fanart, or ''."""
    if folder:
        for name in IMAGE_NAMES[which]:
            path = os.path.join(folder, name)
            if os.path.exists(path):
                return path
    return ''


def image_target(folder: str, which: str) -> str:
    """Where to save a downloaded poster/fanart: over the one that is there, or under the current name."""
    return find_image(folder, which) or os.path.join(folder, IMAGE_NAMES[which][0])


def find_still(video: str) -> str:
    base = os.path.splitext(video)[0]
    return next((base + s for s in STILL_SUFFIXES if os.path.exists(base + s)), '')


def still_target(video: str) -> str:
    return find_still(video) or os.path.splitext(video)[0] + STILL_SUFFIXES[0]


def clean_frame(video: str) -> str:
    return os.path.splitext(video)[0] + FRAME_SUFFIX


# ---------------------------------------------------------------- pictures chosen by the user

IMAGE_LIMITS = {'poster': (1000, 1500), 'fanart': (1920, 1080), 'thumb': (640, 360)}


def save_image(source, target: str, which: str) -> None:
    """Store a picture as JPEG, no larger than the TV can use. `source`: a path or an open file.
    Raises OSError when it is not a picture."""
    from PIL import Image, ImageOps
    with Image.open(source) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode in ('RGBA', 'LA', 'P'):                  # transparency over the app's dark background
            im = im.convert('RGBA')
            im = Image.alpha_composite(Image.new('RGBA', im.size, (10, 16, 18, 255)), im)
        im = im.convert('RGB')
        im.thumbnail(IMAGE_LIMITS[which], Image.LANCZOS)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        tmp = target + '.tmp'
        im.save(tmp, 'JPEG', quality=90, optimize=True)
    os.replace(tmp, target)


def from_tmdb(path: str) -> bool:
    """Whether a picture is still the one PipTV downloaded from TMDB (and not one the user put there since)."""
    folder, name = os.path.split(path)
    known = read_info(folder).get('tmdb_files')
    try:
        return isinstance(known, dict) and known.get(name) == os.path.getsize(path)
    except OSError:
        return False


def custom_images(folder: str, which: str) -> list[str]:
    """Every poster (or fanart) file in the folder, under any of the accepted names."""
    return [os.path.join(folder, n) for n in IMAGE_NAMES[which] if os.path.exists(os.path.join(folder, n))]


def stills(video: str) -> list[str]:
    base = os.path.splitext(video)[0]
    return [base + s for s in STILL_SUFFIXES if os.path.exists(base + s)]


# ---------------------------------------------------------------- Kodi / Jellyfin .nfo files

VIDEO_SUFFIXES = ('.mkv', '.mp4', '.m4v', '.avi', '.mov', '.webm', '.ts', '.m2ts', '.wmv')


def read_nfo(path: str) -> dict:
    """What a .nfo says, with our names: name, year, overview, genres, kind, tmdb. {} if absent or unreadable."""
    from xml.etree import ElementTree
    try:
        if os.path.getsize(path) > 2_000_000:
            return {}
        root = ElementTree.parse(path).getroot()
    except (OSError, ElementTree.ParseError):
        return {}

    def text(tag):
        element = root.find(tag)
        return (element.text or '').strip() if element is not None else ''

    out = {}
    if text('title'):
        out['name'] = text('title')
    year = text('year') or text('premiered') or text('aired') or text('releasedate')
    if year[:4].isdigit():
        out['year'] = int(year[:4])
    if text('plot'):
        out['overview'] = text('plot')
    genres = [g.text.strip() for g in root.findall('genre') if g.text and g.text.strip()]
    if genres:
        out['genres'] = ' · '.join(genres[:3])
    if root.tag in ('tvshow', 'movie'):
        out['kind'] = 'series' if root.tag == 'tvshow' else 'movie'
        ident = next((u.text for u in root.findall('uniqueid')
                      if (u.get('type') or '').lower() == 'tmdb' and u.text), '') or text('tmdbid')
        if ident.strip().isdigit():
            out['tmdb'] = {'kind': 'tv' if root.tag == 'tvshow' else 'movie', 'id': int(ident)}
    return out


def folder_nfo(folder: str) -> dict:
    """tvshow.nfo, movie.nfo or season.nfo of a folder (or the single <video>.nfo of a movie folder)."""
    for name in ('tvshow.nfo', 'movie.nfo', 'season.nfo'):
        found = read_nfo(os.path.join(folder, name))
        if found:
            return found
    try:
        others = [n for n in os.listdir(folder) if n.lower().endswith('.nfo')]
    except OSError:
        return {}
    if len(others) == 1:
        found = read_nfo(os.path.join(folder, others[0]))
        if found.get('kind') == 'movie':
            return found
    return {}


def effective_info(folder: str) -> dict:
    """What the library shows for a folder: info.json first, and a .nfo for whatever it does not say."""
    info = read_info(folder)
    for key, value in folder_nfo(folder).items():
        info.setdefault(key, value)
    return info


def episode_nfo(video: str) -> dict:
    found = read_nfo(os.path.splitext(video)[0] + '.nfo')
    return {k: found[k] for k in ('name', 'overview') if k in found}


def carry_over(source: str, output: str, kind: str, title_folder: str) -> list[str]:
    """Bring along what a Kodi/Jellyfin collection keeps next to a video: .nfo files, poster, fanart, episode
    image. Nothing already in the library is replaced. Returns what was copied."""
    import shutil
    copied = []

    def bring(src, dst):
        if os.path.isfile(src) and not os.path.exists(dst):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            copied.append(dst)

    def bring_pictures(place, target, stem=''):
        for which in ('poster', 'fanart'):
            if find_image(target, which):
                continue
            names = ([f'{stem}-{which}.jpg'] if stem else []) + list(IMAGE_NAMES[which][:-1])
            found = next((os.path.join(place, n) for n in names if os.path.isfile(os.path.join(place, n))), '')
            if found:
                bring(found, os.path.join(target, IMAGE_NAMES[which][0]))

    src_folder, src_base = os.path.dirname(source), os.path.splitext(source)[0]
    out_folder, out_base = os.path.dirname(output), os.path.splitext(output)[0]
    bring(src_base + '.nfo', out_base + '.nfo')
    bring(src_base + '-thumb.jpg', out_base + '-thumb.jpg')
    if kind == 'movie':
        try:
            videos = sum(1 for n in os.listdir(src_folder) if n.lower().endswith(VIDEO_SUFFIXES))
        except OSError:
            videos = 0
        if videos == 1 or os.path.isfile(os.path.join(src_folder, 'movie.nfo')):
            # a folder of this movie only: its pictures are the movie's
            bring(os.path.join(src_folder, 'movie.nfo'), os.path.join(out_folder, 'movie.nfo'))
            bring_pictures(src_folder, out_folder, os.path.basename(src_base))
        else:                                               # several movies together: only what is named after this one
            for which in ('poster', 'fanart'):
                if not find_image(out_folder, which):
                    bring(f'{src_base}-{which}.jpg', os.path.join(out_folder, IMAGE_NAMES[which][0]))
    elif kind == 'series':
        for place in (src_folder, os.path.dirname(src_folder)):
            if os.path.isfile(os.path.join(place, 'tvshow.nfo')):
                bring(os.path.join(place, 'tvshow.nfo'), os.path.join(title_folder, 'tvshow.nfo'))
                bring_pictures(place, title_folder)
                break
    return copied
