"""Languages: recognising them in track tags, titles and file names, and naming them for people."""
import re

# 2-letter code -> (ISO 639-2 code used in file names, exact tags, words found in titles and file names)
_LANGS = {
    'pt': ('por', {'pt', 'por', 'pob', 'ptbr', 'pt-br', 'pt_br', 'pt-pt'},
           r'pt|por|pob|ptbr|pt[-_ ]br|portugu\w*|brasil\w*|brazil\w*'),
    'en': ('eng', {'en', 'eng', 'en-us', 'en-gb', 'en_us', 'en_gb'}, r'eng|english|ingl[eê]s'),
    'es': ('spa', {'es', 'spa', 'esp', 'es-es', 'es-mx', 'es-419', 'es_es', 'es_mx'},
           r'spa|spanish|espa[nñ]ol\w*|castellano|latino'),
    'fr': ('fre', {'fr', 'fre', 'fra', 'fr-fr', 'fr-ca'}, r'fre|fra|french|fran[cç]ais\w*|franc[eê]s'),
    'de': ('ger', {'de', 'ger', 'deu', 'de-de'}, r'ger|deu|german|deutsch|alem[aã]o'),
    'it': ('ita', {'it', 'ita', 'it-it'}, r'ita|italian\w*'),
    'ja': ('jpn', {'ja', 'jp', 'jpn', 'ja-jp'}, r'jpn|japanese|japon[eê]s'),
}
_RE = {k: re.compile(r'(?<![a-z])(' + v[2] + r')(?![a-z])', re.I) for k, v in _LANGS.items()}
_TAGS = {tag: v[0] for v in _LANGS.values() for tag in v[1]}

NAMES = {
    'pt': {'por': 'Português', 'eng': 'Inglês', 'spa': 'Espanhol', 'jpn': 'Japonês', 'fre': 'Francês',
           'ita': 'Italiano', 'ger': 'Alemão', 'und': 'Legenda'},
    'en': {'por': 'Portuguese', 'eng': 'English', 'spa': 'Spanish', 'jpn': 'Japanese', 'fre': 'French',
           'ita': 'Italian', 'ger': 'German', 'und': 'Subtitles'},
}


def iso3(code: str) -> str:
    """'pt' -> 'por'. Unknown codes come back unchanged."""
    return _LANGS[code][0] if code in _LANGS else code


def from_tag(tag: str) -> str:
    """ISO 639-2 code for a language tag ('pt-BR', 'por', 'EN'...), or '' when it is not a known tag."""
    return _TAGS.get((tag or '').strip().lower(), '')


def matches(code: str, *texts) -> bool:
    """Does any of the texts (a track's language tag, its title, a file name suffix) say this language?"""
    if code not in _LANGS:
        return any(t and t.strip().lower() == code for t in texts)
    return any(t and (from_tag(t) == _LANGS[code][0] or _RE[code].search(t)) for t in texts)


def detect(text: str, first=()) -> str:
    """ISO 639-2 code of the language named in a title or file name suffix, or ''.

    `first` lists the 2-letter codes to try before the others (the user's languages).
    """
    if not text:
        return ''
    order = [c for c in first if c in _LANGS] + [c for c in _LANGS if c not in first]
    for code in order:
        if _RE[code].search(text):
            return _LANGS[code][0]
    for separators in (r'[\s.\[\](){}]+', r'[\s.\[\](){}_-]+'):      # 'en-us' as one tag, then 'en' alone
        for token in re.split(separators, text.lower()):
            if token in _TAGS:
                return _TAGS[token]
    return ''


def name(code: str, ui_language: str = 'en') -> str:
    """Name of a language for people, in the interface language."""
    table = NAMES.get((ui_language or 'en')[:2].lower(), NAMES['en'])
    code3 = from_tag(code) or (code or 'und').lower()
    return table.get(code3, code3.upper())
