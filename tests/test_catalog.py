"""The Library screen's back end: texts, pictures, .nfo files, the Recycle Bin and TMDB (a fake one, local)."""
import io
import json
import os
import shutil
import urllib.request

import pytest
from helpers import GOOD_KEY, by_name, jpeg, wait_for
from PIL import Image

from piptv import config, metadata, tmdb
from piptv.app.jobs import Jobs
from piptv.server import TOKEN_HEADER

# ---------------------------------------------------------------- .nfo files and pictures

def test_reading_nfo_files(tmp_path):
    (tmp_path / 'tvshow.nfo').write_text(
        '<?xml version="1.0"?><tvshow><title>The Show</title><premiered>2018-03-01</premiered><plot>A plot.</plot>'
        '<genre>Drama</genre><genre>Crime</genre><genre>Noir</genre><genre>Extra</genre>'
        '<uniqueid type="imdb">tt1</uniqueid><uniqueid type="tmdb">21</uniqueid></tvshow>', encoding='utf-8')
    assert metadata.read_nfo(str(tmp_path / 'tvshow.nfo')) == {
        'name': 'The Show', 'year': 2018, 'overview': 'A plot.', 'genres': 'Drama · Crime · Noir', 'kind': 'series',
        'tmdb': {'kind': 'tv', 'id': 21}}
    (tmp_path / 'ep.nfo').write_text('<episodedetails><title>Pilot</title><plot>It starts.</plot><season>1</season>'
                                     '</episodedetails>', encoding='utf-8')
    assert metadata.episode_nfo(str(tmp_path / 'ep.mkv')) == {'name': 'Pilot', 'overview': 'It starts.'}
    (tmp_path / 'broken.nfo').write_text('https://example.org/just-a-link', encoding='utf-8')
    assert metadata.read_nfo(str(tmp_path / 'broken.nfo')) == {} and metadata.read_nfo(str(tmp_path / 'none.nfo')) == {}
    (tmp_path / 'info.json').write_text('{"name": "Mine", "tmdb": false}', encoding='utf-8')
    info = metadata.effective_info(str(tmp_path))
    assert info['name'] == 'Mine' and info['tmdb'] is False and info['year'] == 2018      # info.json first, nfo fills
    assert metadata.read_info(str(tmp_path)) == {'name': 'Mine', 'tmdb': False}


def test_the_library_uses_nfo_and_kodi_pictures(lib, library_dir):
    program, catalog = lib
    show = library_dir / 'Show'
    (show / 'tvshow.nfo').write_text('<tvshow><title>Show</title><plot>Ignored.</plot><genre>NFO genre</genre>'
                                     '<year>1999</year><uniqueid type="tmdb">21</uniqueid></tvshow>', encoding='utf-8')
    (show / 'Second Part' / 'Show - 01 [TV].nfo').write_text(
        '<episodedetails><title>From the nfo</title><plot>Episode plot.</plot></episodedetails>', encoding='utf-8')
    (show / 'Season 3').mkdir()
    shutil.copy(show / 'First Part' / 'Show - 01 [TV].mp4', show / 'Season 3' / 'Show - 01 [TV].mp4')
    (show / 'season03-poster.jpg').write_bytes(jpeg())                              # where Kodi keeps season posters
    program.rescan_now()
    detail = by_name(catalog, 'Show')
    assert detail['overview'] == 'Sobre o show.' and detail['year'] == 2020         # info.json wins over the nfo
    assert detail['tmdb'] == {'state': 'matched', 'id': 21, 'kind': 'tv', 'auto': False}   # what only the nfo says
    second = next(s for s in detail['seasons'] if s['name'] == 'Part Two')
    assert (second['episodes'][0]['title'], second['episodes'][0]['overview']) == ('From the nfo', 'Episode plot.')
    assert second['episodes'][1]['title'] == 'The end'                              # info.json again
    season = next(s for s in program.library.titles[2]['seasons'] if s['name'] == 'Season 3')
    assert program.library.images[season['poster']][1].endswith('season03-poster.jpg')


def test_metadata_next_to_the_original_comes_along(tmp_path):
    source = tmp_path / 'collection' / 'A Film (2019)'
    source.mkdir(parents=True)
    for name in ('A Film.mkv', 'A Film.nfo', 'movie.nfo', 'poster.jpg', 'fanart.jpg'):
        (source / name).write_bytes(b'x')
    out = tmp_path / 'library' / 'A Film (2019)'
    out.mkdir(parents=True)
    (out / 'fanart.jpg').write_bytes(b'already here')
    copied = metadata.carry_over(str(source / 'A Film.mkv'), str(out / 'A Film [TV].mp4'), 'movie', str(out))
    assert sorted(os.path.basename(c) for c in copied) == ['A Film [TV].nfo', 'movie.nfo', 'poster.jpg']
    assert (out / 'fanart.jpg').read_bytes() == b'already here'                     # nothing is replaced

    mixed = tmp_path / 'downloads'
    mixed.mkdir()
    for name in ('One.mkv', 'Two.mkv', 'poster.jpg', 'One-poster.jpg'):
        (mixed / name).write_bytes(name.encode())
    one = tmp_path / 'library' / 'One'
    one.mkdir()
    metadata.carry_over(str(mixed / 'One.mkv'), str(one / 'One [TV].mp4'), 'movie', str(one))
    assert (one / 'poster.jpg').read_bytes() == b'One-poster.jpg'                   # not the folder's stray poster.jpg

    series = tmp_path / 'collection' / 'Show'
    (series / 'Season 1').mkdir(parents=True)
    for name in ('tvshow.nfo', 'poster.jpg', 'Season 1/S01E01.mkv', 'Season 1/S01E01-thumb.jpg', 'Season 1/S01E01.nfo'):
        (series / name).write_bytes(b'x')
    title = tmp_path / 'library' / 'Show'
    title.mkdir()
    copied = metadata.carry_over(str(series / 'Season 1' / 'S01E01.mkv'), str(title / 'S01E01 [TV].mp4'), 'series',
                                 str(title))
    assert sorted(os.path.basename(c) for c in copied) == ['S01E01 [TV]-thumb.jpg', 'S01E01 [TV].nfo', 'poster.jpg',
                                                          'tvshow.nfo']


def test_saving_pictures(tmp_path):
    source = tmp_path / 'big.png'
    Image.new('RGBA', (3000, 2000), (255, 0, 0, 0)).save(source)
    metadata.save_image(str(source), str(tmp_path / 'out' / 'poster.jpg'), 'poster')
    with Image.open(tmp_path / 'out' / 'poster.jpg') as im:
        assert im.format == 'JPEG' and im.size == (1000, 667)
        assert im.getpixel((5, 5))[0] < 40                                          # transparent became dark, not white
    (tmp_path / 'text.jpg').write_text('not a picture')
    with pytest.raises(OSError):
        metadata.save_image(str(tmp_path / 'text.jpg'), str(tmp_path / 'x.jpg'), 'thumb')
    assert not (tmp_path / 'x.jpg').exists()


# ---------------------------------------------------------------- texts, order, watched

def test_listing_and_detail(lib):
    _, catalog = lib
    listed = {t['name']: t for t in catalog.listing()['titles']}
    assert set(listed) == {'Loose', 'Movie', 'Show'}
    assert (listed['Show']['kind'], listed['Show']['seasons'], listed['Show']['videos']) == ('series', 2, 3)
    assert listed['Movie']['year'] == 2019 and listed['Movie']['poster'].startswith('img/')
    show = by_name(catalog, 'Show')
    assert show['editable'] and show['tmdb']['state'] == 'none' and not show['custom_poster']
    assert [(s['name'], s['own'], len(s['episodes'])) for s in show['seasons']] == [('Parte Um', True, 1), ('Part Two', True, 2)]
    loose = by_name(catalog, 'Loose')
    assert not loose['editable'] and loose['seasons'][0]['own'] is False
    assert catalog.detail('nope') is None and catalog.detail(show['seasons'][0]['id']) is None


def test_editing_texts(lib, library_dir):
    _, catalog = lib
    show = by_name(catalog, 'Show')
    assert catalog.edit(show['id'], name='  The Show  ', year='2021', genres='Mystery', overview='New text.', kind='series')
    show = by_name(catalog, 'The Show')
    assert (show['year'], show['genres'], show['overview']) == (2021, 'Mystery', 'New text.')
    saved = config.read_json(str(library_dir / 'Show' / 'info.json'))
    assert saved == {'overview': 'New text.', 'genres': 'Mystery', 'year': 2021, 'name': 'The Show', 'kind': 'series'}
    assert catalog.edit(show['id'], name='', year='', overview='')                 # clearing: the automatic values return
    show = by_name(catalog, 'Show')
    assert show['year'] is None and show['overview'] == ''
    assert catalog.edit(show['id'], year='abc') and by_name(catalog, 'Show')['year'] is None

    first, second = show['seasons']
    assert catalog.edit(first['id'], name='Arc One', overview='The first arc.', genres='ignored for seasons')
    assert 'genres' not in config.read_json(str(library_dir / 'Show' / 'First Part' / 'info.json'))
    episode = first['episodes'][0]
    assert episode['title'] == 'O começo'
    assert catalog.edit(episode['id'], title='The beginning', overview='How it starts.')
    info = config.read_json(str(library_dir / 'Show' / 'First Part' / 'info.json'))
    assert info['episodes'] == {'1': 'The beginning'} and info['episode_overviews'] == {'1': 'How it starts.'}
    assert info['name'] == 'Arc One' and info['order'] == 1                        # the old Portuguese keys were migrated
    assert catalog.edit(second['episodes'][1]['id'], title='')
    assert 'episodes' not in config.read_json(str(library_dir / 'Show' / 'Second Part' / 'info.json'))
    loose = by_name(catalog, 'Loose')
    assert not catalog.edit(loose['id'], name='x') and not catalog.edit('nope', name='x')


def test_season_order_and_watched(lib):
    program, catalog = lib
    show = by_name(catalog, 'Show')
    first, second = show['seasons']
    assert not catalog.move(first['id'], -1) and not catalog.move(second['id'], 1)      # already at the ends
    assert catalog.move(second['id'], -1)
    assert [s['name'] for s in by_name(catalog, 'Show')['seasons']] == ['Part Two', 'Parte Um']
    assert catalog.move(second['id'], 1)
    assert [s['name'] for s in by_name(catalog, 'Show')['seasons']] == ['Parte Um', 'Part Two']
    assert not catalog.move(show['id'], 1)

    assert catalog.watched(second['id'], True)
    show = by_name(catalog, 'Show')
    assert [e['progress'] for e in show['seasons'][1]['episodes']] == [1.0, 1.0]
    assert next(t for t in catalog.listing()['titles'] if t['name'] == 'Show')['watched'] == 2
    assert catalog.watched(second['episodes'][0]['id'], False)
    assert [e['progress'] for e in by_name(catalog, 'Show')['seasons'][1]['episodes']] == [0.0, 1.0]
    assert catalog.watched(show['id'], False) and not program.library.progress
    assert not catalog.watched('nope')


# ---------------------------------------------------------------- pictures and removing

def test_pictures_from_files_and_from_the_video(lib, library_dir, tmp_path):
    program, catalog = lib
    picture = tmp_path / 'my poster.png'
    Image.new('RGB', (600, 900), (10, 200, 10)).save(picture)
    movie = by_name(catalog, 'Movie')
    assert catalog.set_image(movie['id'], 'poster', str(picture))
    assert (library_dir / 'Movie (2019)' / 'poster.jpg').exists()
    movie = by_name(catalog, 'Movie')
    assert movie['custom_poster'] and not movie['custom_backdrop']
    key = movie['poster'].split('/')[1]
    with Image.open(program.library.image(key, 'cover')) as im:
        assert im.size == (320, 480) and im.getpixel((160, 240))[1] > 150               # the green picture
    assert not catalog.set_image(movie['id'], 'poster', str(library_dir / 'Show' / 'info.json'))   # not a picture
    assert not catalog.set_image(movie['id'], 'banner', str(picture)) and not catalog.set_image('nope', 'poster', str(picture))

    episode = movie['seasons'][0]['episodes'][0]
    frame = catalog.frame(episode['id'], 1.0)
    assert frame[:2] == b'\xff\xd8' and Image.open(io.BytesIO(frame)).size[0] == 640
    assert catalog.frame('nope') is None and catalog.frame(episode['id'], 9999)[:2] == b'\xff\xd8'   # past the end: last frame
    assert catalog.use_frame(episode['id'], 1.0, episode['id'], 'thumb')
    assert (library_dir / 'Movie (2019)' / 'Movie [TV]-thumb.jpg').exists()
    assert catalog.use_frame(episode['id'], 1.5, movie['id'], 'fanart')
    movie = by_name(catalog, 'Movie')
    assert movie['custom_backdrop'] and movie['seasons'][0]['episodes'][0]['custom_thumb']


def test_going_back_to_automatic_pictures_and_removing(lib, library_dir, bin_, tmp_path):
    program, catalog = lib
    (library_dir / 'Movie (2019)' / 'capa.jpg').write_bytes(jpeg())                      # an old-name poster
    program.rescan_now()
    movie = by_name(catalog, 'Movie')
    assert movie['custom_poster'] and catalog.clear_image(movie['id'], 'poster')
    assert (bin_ / 'capa.jpg').exists() and not by_name(catalog, 'Movie')['custom_poster']
    assert not catalog.clear_image(movie['id'], 'poster')                               # nothing left to clear

    show = by_name(catalog, 'Show')
    second = show['seasons'][1]
    catalog.watched(second['id'], True)
    assert catalog.remove(second['episodes'][0]['id'])                                  # one episode of two
    assert (bin_ / 'Show - 01 [TV].mp4').exists() and (library_dir / 'Show' / 'Second Part' / 'Show - 02 [TV].mp4').exists()
    assert len(program.library.progress) == 1
    show = by_name(catalog, 'Show')
    assert catalog.remove(show['seasons'][1]['episodes'][0]['id'])                      # the last one: the season goes
    assert (bin_ / 'Second Part').is_dir() and len(by_name(catalog, 'Show')['seasons']) == 1

    loose = by_name(catalog, 'Loose')
    assert catalog.remove(loose['id'])                                                  # a loose file takes its subtitles along
    assert sorted(p.name for p in bin_.iterdir() if p.name.startswith('Loose')) == [
        'Loose [TV].eng.forcada.srt', 'Loose [TV].mp4', 'Loose [TV].por.srt']
    assert catalog.remove(by_name(catalog, 'Movie')['id']) and (bin_ / 'Movie (2019)').is_dir()
    assert [t['name'] for t in catalog.listing()['titles']] == ['Show']
    assert not catalog.remove('nope') and library_dir.is_dir()


def test_a_file_in_use_is_tried_again_and_then_reported(lib, monkeypatch):
    from piptv import trash
    program, catalog = lib
    attempts = []

    def busy_twice(paths):
        attempts.append(list(paths))
        if len(attempts) < 3:
            raise PermissionError('the file is in use')     # a thumbnail being made, for an instant

    monkeypatch.setattr(trash, 'send_to_trash', busy_twice)
    assert catalog._trash(['x'], seconds=5) and len(attempts) == 3

    def always_busy(paths):
        raise PermissionError('the file is in use')         # a TV is playing it

    monkeypatch.setattr(trash, 'send_to_trash', always_busy)
    movie = by_name(catalog, 'Movie')
    monkeypatch.setattr(catalog, '_trash', lambda paths, seconds=0.5: type(catalog)._trash(catalog, paths, 0.5))
    assert not catalog.remove(movie['id'])
    assert by_name(catalog, 'Movie') and any('could not remove' in line for line in program.log_lines)


def test_saying_no_to_deleting_for_good_is_asked_once(lib, monkeypatch):
    """No Recycle Bin there (a network folder): Windows asks; after a no, nothing is removed and nothing is asked again."""
    from piptv import trash
    program, catalog = lib
    asked = []

    def no(paths):
        asked.append(list(paths))
        raise trash.Cancelled('no')

    monkeypatch.setattr(trash, 'send_to_trash', no)
    assert not catalog.remove(by_name(catalog, 'Movie')['id'])
    assert len(asked) == 1 and by_name(catalog, 'Movie')


# ---------------------------------------------------------------- TMDB

def test_checking_a_key(fake_tmdb, monkeypatch):
    assert tmdb.check_key(GOOD_KEY) is True and tmdb.check_key('chave: ' + GOOD_KEY + ' (v3)') is True
    assert tmdb.check_key('eyJhbGciOi.good.key') is True
    assert tmdb.check_key('f' * 32) is False and tmdb.check_key('not a key') is False
    monkeypatch.setattr(tmdb, 'API', 'http://127.0.0.1:9/3/')                           # nobody there
    assert tmdb.check_key(GOOD_KEY) is None


def test_search_and_filling_the_library(fake_tmdb, lib, library_dir):
    program, catalog = lib
    # the user renamed the seasons; this one says which TMDB season it is, the other one cannot be matched
    (library_dir / 'Show' / 'Second Part' / 'info.json').write_text(
        '{"name": "Part Two", "order": 2, "episodes": {"2": "The end"}, "tmdb_season": 2}', encoding='utf-8')
    assert program.tmdb_search('movie')['error'] == 'off'                               # no key yet
    assert program.tmdb_save('wrong')['valid'] is False and not config.load()['tmdb_key']
    assert program.tmdb_save(f'  minha chave: {GOOD_KEY}  ') == {'valid': True}
    cfg = config.load()
    assert (cfg['tmdb_key'], cfg['tmdb_enabled'], cfg['covers']) == (GOOD_KEY, True, 'tmdb')
    found = program.tmdb_search('movie', 'movie')['results']
    assert [(r['id'], r['name'], r['year']) for r in found] == [(11, 'Movie', 2019), (12, 'Movie Two', 2021)]
    assert found[0]['poster'].endswith('/t/p/w154/movie-poster.jpg') and found[0]['original'] == 'Le Movie'
    assert program.tmdb_search('show')['results'][0]['kind'] == 'tv'

    wait_for(lambda: not program.scanning and not program.fetching, 60, 'TMDB to fill the library')
    movie = by_name(catalog, 'Movie')
    assert movie['tmdb'] == {'state': 'matched', 'id': 11, 'kind': 'movie', 'auto': True}
    assert movie['overview'] == 'About the movie.' and movie['genres'] == 'Drama · Crime'
    folder = library_dir / 'Movie (2019)'
    assert (folder / 'poster.jpg').exists() and (folder / 'fanart.jpg').exists()
    assert not movie['custom_poster'] and not movie['custom_backdrop']               # TMDB's are the automatic ones
    assert set(config.read_json(str(folder / 'info.json'))['tmdb_files']) == {'poster.jpg', 'fanart.jpg'}
    show = by_name(catalog, 'Show')
    assert show['overview'] == 'Sobre o show.' and show['genres'] == 'Drama'           # what was there is not replaced
    assert show['tmdb']['id'] == 21
    first, second = show['seasons']
    assert second['overview'] == 'Season 2.' and not second['custom_poster']
    assert (library_dir / 'Show' / 'Second Part' / 'poster.jpg').exists()
    assert second['episodes'][0]['overview'] == 'It begins.' and not second['episodes'][0]['custom_thumb']
    assert [e['title'] for e in second['episodes']] == ['', 'The end']                 # the user's titles are left alone
    assert (library_dir / 'Show' / 'Second Part' / 'Show - 01 [TV]-thumb.jpg').exists()
    assert first['overview'] == '' and not first['custom_poster']                      # "Parte Um" matches no TMDB season
    assert any('matches none on TMDB' in line for line in program.log_lines)


def test_a_search_with_a_year_brings_that_year_first_and_then_the_others(fake_tmdb):
    api = tmdb.client(key=GOOD_KEY)
    assert [r['id'] for r in tmdb.search(api, 'Movie', 'movie', year=2021)] == [12, 11]
    assert [r['id'] for r in tmdb.search(api, 'Movie', 'movie', year=2019)] == [11, 12]
    assert [r['id'] for r in tmdb.search(api, 'Movie', 'movie')] == [11, 12]
    assert tmdb.search(api, 'Show', 'tv', year=1999)[0]['id'] == 21                    # a wrong year in the file name


def test_my_picture_over_the_one_from_tmdb_and_back(fake_tmdb, lib, library_dir, tmp_path, bin_):
    program, catalog = lib
    program.tmdb_save(GOOD_KEY)
    wait_for(lambda: not program.scanning and not program.fetching, 60, 'TMDB to fill the library')
    folder = library_dir / 'Movie (2019)'
    movie = by_name(catalog, 'Movie')
    theirs = (folder / 'poster.jpg').read_bytes()
    assert not movie['custom_poster']
    mine = tmp_path / 'mine.png'
    Image.new('RGB', (600, 900), (10, 200, 10)).save(mine)
    assert catalog.set_image(movie['id'], 'poster', str(mine))
    assert by_name(catalog, 'Movie')['custom_poster'] and (folder / 'poster.jpg').read_bytes() != theirs
    assert catalog.clear_image(movie['id'], 'poster')                                  # mine goes to the bin...
    wait_for(lambda: (folder / 'poster.jpg').exists() and not program.fetching, 30, 'the poster of TMDB to come back')
    assert (folder / 'poster.jpg').read_bytes() == theirs and (bin_ / 'poster.jpg').exists()
    assert not by_name(catalog, 'Movie')['custom_poster']                              # ...and TMDB's is back
    assert program.set_covers('manual')            # without TMDB, any picture there is the user's to take away
    assert by_name(catalog, 'Movie')['custom_poster']


def test_one_lock_per_title_folder(tmp_path):
    one = metadata.lock(str(tmp_path / 'A'))
    assert metadata.lock(str(tmp_path / 'a' / '..' / 'A')) is one and metadata.lock(str(tmp_path / 'B')) is not one
    with one, one:                                  # the same thread may take it again (TMDB inside a new match)
        pass


def test_choosing_another_match_or_none(fake_tmdb, lib, library_dir):
    program, catalog = lib
    program.tmdb_save(GOOD_KEY)
    wait_for(lambda: not program.scanning and not program.fetching, 60, 'TMDB to fill the library')
    movie = by_name(catalog, 'Movie')
    assert not program.title_match(movie['id'], {'kind': 'movie'}) and not program.title_match('nope', None)
    assert program.title_match(movie['id'], {'kind': 'movie', 'id': 12}, replace=True)
    movie = by_name(catalog, 'Movie')
    assert movie['tmdb'] == {'state': 'matched', 'id': 12, 'kind': 'movie', 'auto': False}
    assert movie['overview'] == 'The other one.' and movie['genres'] == 'Comedy'

    assert program.title_match(movie['id'], False)                                     # never use TMDB for this one
    assert config.read_json(str(library_dir / 'Movie (2019)' / 'info.json'))['tmdb'] is False
    before = len(fake_tmdb.requests)
    program.rescan()
    wait_for(lambda: not program.scanning and not program.fetching, 60, 'the scan')
    assert not [r for r in fake_tmdb.requests[before:] if 'movie' in r]                # and it is really left alone
    assert by_name(catalog, 'Movie')['tmdb']['state'] == 'off'
    assert program.title_match(movie['id'], None, replace=False)                       # look for it again
    assert by_name(catalog, 'Movie')['tmdb'] == {'state': 'matched', 'id': 11, 'kind': 'movie', 'auto': True}
    assert by_name(catalog, 'Movie')['overview'] == 'The other one.'                   # replace=False keeps the texts

    assert program.set_covers('generic') and not config.load()['tmdb_enabled']
    assert program.tmdb_search('movie')['error'] == 'off' and not program.set_covers('magic')
    assert program.tmdb_forget() and config.load()['tmdb_key'] == ''


# ---------------------------------------------------------------- "is it this one?" while adding

def test_adding_asks_tmdb_which_title_it_is(cpu_only, inbox, tmp_path):
    asked = []

    def matcher(kind, title, year):
        asked.append((kind, title, year))
        if title == 'A Film':
            return [{'kind': 'movie', 'id': 11, 'name': 'A Film', 'year': 2019}, {'kind': 'movie', 'id': 12, 'name': 'A Film 2', 'year': 2021}]
        return [] if kind == 'series' else None

    jobs = Jobs(str(tmp_path / 'library'), 'pt-BR', ['pt'], persist=False)
    jobs.matcher = matcher
    try:
        jobs.add([str(inbox)])
        wait_for(lambda: all(j.state != 'analyzing' for j in jobs.jobs) and
                 all(g.match['state'] != 'searching' for g in jobs.groups), what='analysis and TMDB')
        groups = {g['title']: g for g in jobs.snapshot()['groups']}
        film = groups['A Film']
        assert film['match']['state'] == 'found' and film['match']['pick']['id'] == 11 and not film['match']['confirmed']
        assert groups['Some Show']['match']['state'] == 'none'
        assert ('movie', 'A Film', 2019) in asked and ('series', 'Some Show', None) in asked

        assert jobs.set_group(film['id'], match=12)                                    # "no, it is the other one"
        film = next(g for g in jobs.snapshot()['groups'] if g['title'] == 'A Film')
        assert film['match']['pick']['id'] == 12 and film['match']['confirmed'] and film['match']['others'][0]['id'] == 11
        home = groups['Aniversario']
        assert jobs.set_group(home['id'], tmdb=False)                                  # "do not look this one up"
        assert next(g for g in jobs.snapshot()['groups'] if g['title'] == 'Aniversario')['match'] == {'state': 'off', 'no_tmdb': True}
        jobs.set_group(groups['Some Show']['id'], kind='other')                        # other videos are never looked up
        assert next(g for g in jobs.snapshot()['groups'] if g['title'] == 'Some Show')['match']['state'] == 'off'

        jobs.start()
        wait_for(lambda: not jobs.running, what='the conversions')
        library = tmp_path / 'library'
        assert config.read_json(str(library / 'A Film (2019)' / 'info.json')) == {'tmdb': {'kind': 'movie', 'id': 12}}
        assert config.read_json(str(library / 'Aniversario' / 'info.json')) == {'tmdb': False}
        assert config.read_json(str(library / 'Some Show' / 'info.json')) == {'tmdb': False}
    finally:
        jobs.close()


def test_dropped_files_go_where_the_page_says(lib, inbox, tmp_path):
    program, catalog = lib
    assert program.dropped('add')['no_paths']                                          # nothing was dropped
    program.note_drop([str(inbox / 'Aniversario.mp4')])
    assert program.dropped('add') == {'added': 1, 'found': 1}
    picture = tmp_path / 'p.jpg'
    picture.write_bytes(jpeg())
    movie = by_name(catalog, 'Movie')
    program.note_drop([str(picture)])
    assert program.dropped(f"image:{movie['id']}:fanart") == {'image': True}
    assert by_name(catalog, 'Movie')['custom_backdrop']
    assert not program.choose_image(movie['id'], 'poster')                             # no window: no "choose" dialog


# ---------------------------------------------------------------- through the local API

def test_library_routes(lib, control):
    program, catalog = lib
    base = f'http://127.0.0.1:{control.server_address[1]}'

    def get(route, token=True):
        req = urllib.request.Request(base + route, headers={TOKEN_HEADER: control.token} if token else {})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, resp.headers.get('Content-Type'), resp.read()
        except urllib.error.HTTPError as err:
            return err.code, '', b''

    assert get('/api/library', token=False)[0] == 403
    listed = json.loads(get('/api/library')[2])['titles']
    movie = next(t for t in listed if t['name'] == 'Movie')
    detail = json.loads(get('/api/title/' + movie['id'])[2])
    assert detail['name'] == 'Movie' and json.loads(get('/api/title/nope')[2]) == {'gone': True}
    status, kind, body = get('/' + detail['poster'], token=False)                      # <img> sends no secret
    assert status == 200 and kind == 'image/jpeg' and body[:2] == b'\xff\xd8'
    assert get('/img/0123456789ab/cover', token=False)[0] == 404
    episode = detail['seasons'][0]['episodes'][0]['id']
    assert get(f'/frame/{episode}?t=1', token=False)[0] == 403
    status, kind, body = get(f'/frame/{episode}?t=1&k={control.token}', token=False)
    assert status == 200 and kind == 'image/jpeg' and body[:2] == b'\xff\xd8'
    snapshot = json.loads(get('/api/state')[2])
    assert snapshot['library']['revision'] >= 1 and snapshot['settings']['covers'] == ''
    assert snapshot['settings']['tmdb'] == {'has_key': False, 'enabled': False}


def test_removing_a_video_leaves_another_whose_name_starts_the_same(lib, library_dir, bin_):
    import shutil
    _, catalog = lib
    folder = library_dir / 'Movie (2019)'
    shutil.copy(folder / 'Movie [TV].mp4', folder / 'Movie [TV].Extended.mp4')
    (folder / 'Movie [TV].Extended.por.srt').write_text('1', encoding='utf-8')
    (folder / 'Movie [TV].por.srt').write_text('1', encoding='utf-8')
    files = sorted(os.path.basename(p) for p in catalog._files_of(str(folder / 'Movie [TV].mp4')))
    assert files == ['Movie [TV].mp4', 'Movie [TV].por.srt']
