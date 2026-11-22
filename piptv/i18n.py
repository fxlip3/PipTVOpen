"""The few texts the server itself sends to the TV. (The program window and the Roku app have their own.)"""

TEXTS = {
    'en': {'row_continue': 'Continue watching', 'row_series': 'Series', 'row_movies': 'Movies',
           'forced': 'forced'},
    'pt': {'row_continue': 'Continuar assistindo', 'row_series': 'Séries', 'row_movies': 'Filmes',
           'forced': 'forçada'},
}


def t(key: str, language: str = 'en') -> str:
    table = TEXTS.get((language or 'en')[:2].lower(), TEXTS['en'])
    return table.get(key, TEXTS['en'].get(key, key))
