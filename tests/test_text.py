"""Subtitle text, languages, info.json and settings: everything that needs no ffmpeg."""
from piptv import config, langs, metadata, paths, srt

# ---------------------------------------------------------------- srt

def test_flatten_merges_overlapping_cues():
    text = ('1\n00:00:01,000 --> 00:00:03,000\nA\n\n'
            '2\n00:00:02,000 --> 00:00:04,000\nB\n')
    out = srt.flatten(text)
    assert out == ('1\n00:00:01,000 --> 00:00:02,000\nA\n\n'
                   '2\n00:00:02,000 --> 00:00:03,000\nA\nB\n\n'
                   '3\n00:00:03,000 --> 00:00:04,000\nB\n')


def test_flatten_leaves_clean_file_equivalent():
    text = '1\n00:00:01,000 --> 00:00:02,000\nA\n\n2\n00:00:02,500 --> 00:00:03,000\nB\n'
    assert srt.flatten(text) == text


def test_flatten_returns_text_without_cues_untouched():
    assert srt.flatten('not a subtitle') == 'not a subtitle'


def test_for_tv_removes_markup_and_fansub_notes():
    raw = ('1\r\n00:00:01,000 --> 00:00:02,000\r\n<font face="Arial" size="20">Olá</font> '
           '<i>mundo</i>{nota do fansub}{\\an8}\r\n').encode()
    out = srt.for_tv(raw)
    assert 'font' not in out and '{' not in out and '\r' not in out
    assert '<i>mundo</i>' in out and 'Olá' in out


def test_for_tv_reads_ansi_files():
    assert 'coração' in srt.for_tv('1\n00:00:01,000 --> 00:00:02,000\ncoração\n'.encode('cp1252'))


def test_clean_markup_keeps_notes_unless_asked():
    assert srt.clean_markup('{note}{\\b1}<b>x</b>') == '{note}x'
    assert srt.clean_markup('{note}{\\b1}<b>x</b>', all_braces=True) == 'x'


def test_ass_dialogue_only_drops_karaoke_effects_and_drawings():
    lines = ['Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,Uma fala normal',
             'Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,{\\k20}ka{\\k20}ra',
             'Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,fx,com efeito',
             'Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,{\\p1}m 0 0 l 10 10',
             'Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,Q']
    out = srt.ass_dialogue_only('\n'.join(lines))
    assert out == lines[0] + '\n'


def test_guess_language(tmp_path):
    pt = tmp_path / 'a.srt'
    pt.write_text('não você está isso então também muito aqui é eu ' * 3, encoding='utf-8')
    en = tmp_path / 'b.srt'
    en.write_text('the you and what this that is are ' * 3, encoding='utf-8')
    short = tmp_path / 'c.srt'
    short.write_text('the you', encoding='utf-8')
    assert srt.guess_language(str(pt)) == 'por'
    assert srt.guess_language(str(en)) == 'eng'
    assert srt.guess_language(str(short)) == 'und'
    assert srt.guess_language(str(tmp_path / 'missing.srt')) == 'und'


# ---------------------------------------------------------------- languages

def test_language_matching():
    assert langs.matches('pt', 'por')
    assert langs.matches('pt', '', 'Português (Brasil)')
    assert langs.matches('pt', '.pt-BR')
    assert not langs.matches('pt', 'eng', 'English')
    assert langs.matches('en', 'eng')
    assert not langs.matches('en', 'jpn', 'Signs & Songs')


def test_language_detection_in_file_suffixes():
    assert langs.detect('.pt-BR') == 'por'
    assert langs.detect('.en') == 'eng'
    assert langs.detect('.forced.es') == 'spa'
    assert langs.detect(' [English]') == 'eng'
    assert langs.detect('') == ''
    assert langs.detect('.sdh') == ''


def test_language_names_follow_the_interface_language():
    assert langs.name('por', 'pt-BR') == 'Português'
    assert langs.name('pt', 'en-US') == 'Portuguese'
    assert langs.name('und', 'pt') == 'Legenda'
    assert langs.name('xyz', 'en') == 'XYZ'


# ---------------------------------------------------------------- info.json

def test_legacy_info_is_read_with_current_names():
    old = {'nome': 'Show', 'ano': 2020, 'resumo': 'r', 'generos': 'g', 'tipo': 'filme', 'episodios': ['a'],
           'resumos_episodios': {'1': 'x'}, 'ordem': 3, 'ep_inicio': 6, 'tmdb': {'tipo': 'filme', 'id': 7},
           'tmdb_temporada': False, 'tmdb_ep_inicio': 2, 'tmdb_mapa': {'1': 2}, 'tmdb_so_imagens': True,
           'tmdb_so_capa': True}
    assert metadata.normalize(old) == {
        'name': 'Show', 'year': 2020, 'overview': 'r', 'genres': 'g', 'kind': 'movie', 'episodes': ['a'],
        'episode_overviews': {'1': 'x'}, 'order': 3, 'first_episode': 6, 'tmdb': {'kind': 'movie', 'id': 7},
        'tmdb_season': False, 'tmdb_first_episode': 2, 'tmdb_map': {'1': 2}, 'tmdb_images_only': True,
        'tmdb_poster_only': True}


def test_current_names_win_over_legacy_ones():
    assert metadata.normalize({'nome': 'old', 'name': 'new', 'tmdb': False}) == {'name': 'new', 'tmdb': False}
    assert metadata.normalize({'tipo': 'serie'}) == {'kind': 'series'}
    assert metadata.normalize({'tmdb': {'tipo': 'tv', 'id': 1}}) == {'tmdb': {'kind': 'tv', 'id': 1}}


def test_write_info_migrates_the_file(tmp_path):
    (tmp_path / 'info.json').write_text('{"nome": "Antigo", "resumo": "r"}', encoding='utf-8')
    info = metadata.read_info(str(tmp_path))
    info['year'] = 1999
    metadata.write_info(str(tmp_path), info)
    assert config.read_json(str(tmp_path / 'info.json')) == {'name': 'Antigo', 'overview': 'r', 'year': 1999}


def test_images_are_found_under_current_and_legacy_names(tmp_path):
    folder = str(tmp_path)
    assert metadata.find_image(folder, 'poster') == ''
    assert metadata.image_target(folder, 'poster').endswith('poster.jpg')
    (tmp_path / 'capa.jpg').write_bytes(b'x')
    (tmp_path / 'fundo.jpg').write_bytes(b'x')
    assert metadata.find_image(folder, 'poster').endswith('capa.jpg')
    assert metadata.image_target(folder, 'fanart').endswith('fundo.jpg')      # keeps a single file per image
    (tmp_path / 'poster.jpg').write_bytes(b'x')
    assert metadata.find_image(folder, 'poster').endswith('poster.jpg')
    video = str(tmp_path / 'ep [TV].mp4')
    assert metadata.still_target(video).endswith('ep [TV]-thumb.jpg')
    (tmp_path / 'ep [TV].still.jpg').write_bytes(b'x')
    assert metadata.find_still(video).endswith('.still.jpg')


# ---------------------------------------------------------------- settings

def test_data_folder_is_separate_from_the_program(data_dir):
    assert paths.data_dir() == str(data_dir)
    assert not paths.data_dir().startswith(paths.app_dir())
    assert paths.config_file().startswith(str(data_dir))


def test_settings_defaults_and_updates():
    cfg = config.load()
    assert cfg['port'] == 8090 and cfg['tmdb_key'] == ''
    assert config.libraries(cfg) == [paths.default_library()]
    config.update(language='en-US', libraries=['X:\\lib'])
    cfg = config.load()
    assert config.language(cfg) == 'en-US'
    assert config.subtitle_languages(cfg) == ['en']
    config.update(subtitle_languages=['pt', 'EN'])
    assert config.subtitle_languages() == ['pt', 'en']


def test_system_language_looks_like_a_tag():
    tag = config.system_language()
    assert len(tag) >= 2 and tag[:2].isalpha()
