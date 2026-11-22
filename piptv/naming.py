"""Reading a video's file name to guess what it is (movie or series, title, season, episode) and
choosing the library folder it should go to. Everything guessed here is shown to the user, who can change it.

  Show.Name.S01E02.1080p.WEB-DL.mkv        series "Show Name", season 1, episode 2
  [Group] Show Name - 12 [1080p].mkv       series "Show Name", episode 12
  Movie.Name.2019.1080p.BluRay.mkv         movie "Movie Name" (2019)
"""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass

VIDEO_EXTENSIONS = {'.mkv', '.mp4', '.m4v', '.avi', '.mov', '.webm', '.ts', '.m2ts', '.wmv'}

# Words that describe the release, not the work. The title ends where the first of them begins.
_TAGS = re.compile(
    r'(?i)(?<![a-z0-9])(2160p|1080[pi]|720p|576p|480p|4k|uhd|hdr10\+?|hdr|dolby[ .]?vision|blu-?ray|b[dr]rip|bdremux|'
    r'remux|web[ .-]?dl|web[ .-]?rip|hdtv|dvdrip|hdrip|x26[45]|h[ .]?26[45]|hevc|avc|av1|10[ .-]?bits?|8[ .-]?bits?|'
    r'aac(?:\d\.\d)?|e?ac3|ddp?\d\.\d|dts(?:-hd)?|truehd|atmos|flac|opus|amzn|dsnp|hmax|dual[ .-]?audio|dual|'
    r'dublado|legendado|multi-?subs?|msubs|proper|repack|extended|unrated|imax|complete|completa)(?![a-z0-9])')
_YEAR = re.compile(r'(?<!\d)(19\d{2}|20\d{2})(?!\d)')

SEASON_WORD = {'pt': 'Temporada', 'en': 'Season', 'es': 'Temporada'}
SPECIALS_WORD = {'pt': 'Especiais', 'en': 'Specials', 'es': 'Especiales'}


@dataclass
class Guess:
    kind: str                    # 'movie' | 'series'
    title: str
    year: int | None = None
    season: int | None = None
    episode: int | None = None


def _flatten(stem: str) -> str:
    """The name without release-group brackets and with real spaces."""
    text = re.sub(r'\s*\[TV\]$', '', stem)
    text = re.sub(r'\[[^\]]*\]|\{[^}]*\}', ' ', text).replace('_', ' ')
    if ' ' not in text.strip():                      # scene style: Words.Separated.By.Dots
        text = text.replace('.', ' ')
    return re.sub(r'\s+', ' ', text).strip()


def _split_year(text: str) -> tuple[str, int | None]:
    """("Movie Name", 2019) from "Movie Name (2019) ...". The year is the last plausible one that is not the
    whole title ("2031 (2009)", "Garden Walker 2077 (2017)")."""
    limit = time.localtime().tm_year + 1
    found = [m for m in _YEAR.finditer(text) if int(m.group(1)) <= limit and text[:m.start()].strip(' (.-')]
    if not found:
        return text, None
    m = found[-1]
    return text[:m.start()], int(m.group(1))


def clean_title(text: str) -> str:
    text = _TAGS.split(text, maxsplit=1)[0]
    text = re.sub(r'\([^)]*\)?', ' ', text)          # leftovers like "(BD" or "(Dual Audio)"
    text = re.sub(r'\s+', ' ', text)
    return text.strip(' .-_([')


def _siblings(path: str) -> list[str]:
    folder, name = os.path.split(path)
    try:
        return [_flatten(os.path.splitext(n)[0]) for n in os.listdir(folder)[:2000]
                if n != name and os.path.splitext(n)[1].lower() in VIDEO_EXTENSIONS]
    except OSError:
        return []


def guess(path: str, siblings: list[str] | None = None) -> Guess:
    """Best guess from the file name. `siblings`: flattened names of the other videos in the same folder
    (read from the disk when not given); they tell "Show 01, Show 02..." from "Movie 2"."""
    text = _flatten(os.path.splitext(os.path.basename(path))[0])
    parent = clean_title(_flatten(os.path.basename(os.path.dirname(path))))

    def series(title, season, episode):
        title, year = _split_year(title)
        return Guess('series', clean_title(title) or parent or clean_title(text), year,
                     int(season) if season is not None else None, int(episode))

    m = re.search(r'^(?P<t>.*?)[\s._-]*(?<![A-Za-z0-9])[Ss](?P<s>\d{1,2})[\s._-]?[Ee](?P<e>\d{1,3})(?!\d)', text)
    if m:
        return series(m.group('t'), m.group('s'), m.group('e'))
    m = re.search(r'^(?P<t>.*?)[\s._-]+(?P<s>\d{1,2})x(?P<e>\d{2,3})(?!\d)', text)
    if m:
        return series(m.group('t'), m.group('s'), m.group('e'))
    m = re.search(r'^(?P<t>.+?)\s+[Ss](?P<s>\d{1,2})\s+-\s+(?P<e>\d{1,4})(?:v\d+)?(?=\s|$)', text)
    if m:
        return series(m.group('t'), m.group('s'), m.group('e'))
    m = re.search(r'^(?P<t>.+?)\s+-\s+(?P<e>\d{1,4})(?:v\d+)?(?=\s|$)', text)
    if m:
        return series(m.group('t'), None, m.group('e'))
    m = re.search(r'(?i)^(?P<t>.*?)[\s._-]*(?<![a-z])(?:ep|eps|episode|epis[oó]dio|cap[ií]tulo)[\s._-]*(?P<e>\d{1,4})(?!\d)',
                  text)
    if m:
        return series(m.group('t'), None, m.group('e'))

    # "Show 01", "Show 02"... or "01 - Name", "02 - Name"...: only a series if the folder has more like it
    bare = clean_title(text)
    others = _siblings(path) if siblings is None else siblings
    m = re.search(r'^(?P<t>.+?)[\s._-]+(?P<e>\d{1,3})$', bare)
    if m:
        stem = m.group('t').casefold()
        if any(re.fullmatch(re.escape(stem) + r'[\s._-]+\d{1,3}', clean_title(o).casefold()) for o in others):
            return series(m.group('t'), None, m.group('e'))
    m = re.search(r'^(?P<e>\d{1,3})(?:[\s._-]+(?P<t>.*))?$', bare)
    if m and parent and any(re.match(r'^\d{1,3}(?:[\s._-]|$)', clean_title(o)) for o in others):
        return Guess('series', parent, None, None, int(m.group('e')))

    title, year = _split_year(text)
    return Guess('movie', clean_title(title) or clean_title(text) or parent, year)


def safe_folder_name(name: str) -> str:
    """A name Windows accepts as a folder."""
    name = re.sub(r'\s*:\s*', ' - ', name)
    name = re.sub(r'[<>"/\\|?*\x00-\x1f]', ' ', name)
    name = re.sub(r'\s+', ' ', name).strip(' .')[:120].rstrip(' .')
    if re.fullmatch(r'(?i)(con|prn|aux|nul|com\d|lpt\d)', name):
        name += '_'
    return name or 'PipTV'


def destination(root: str, kind: str, title: str, year: int | None = None, season: int | None = None,
                language: str = 'en') -> str:
    """Library folder for a title.

      movie    <root>\\<Title (year)>\\
      series   <root>\\<Title>\\                 first (or only) season
               <root>\\<Title>\\<Season N>\\      from the second season on
      other    <root>\\<Title>\\                 personal videos and anything else
    """
    lang = (language or 'en')[:2].lower()
    title = safe_folder_name(title)
    if kind == 'movie':
        return os.path.join(root, f'{title} ({year})' if year else title)
    if kind == 'series' and season is not None and season != 1:
        word = SPECIALS_WORD.get(lang, SPECIALS_WORD['en']) if season == 0 else \
            f"{SEASON_WORD.get(lang, SEASON_WORD['en'])} {season}"
        return os.path.join(root, title, word)
    return os.path.join(root, title)
