"""The catalogue and the server, on a small generated library."""
import json
import threading
import urllib.error
import urllib.request

import pytest
from PIL import Image

from piptv import __version__, client, config, paths, roku, server
from piptv.library import Library, episode_number, episode_number_in_folder


def make_library(library_dir, language='pt-BR'):
    lib = Library([str(library_dir)], ui_language=language, subtitle_languages=[language[:2]])
    return lib, lib.scan()


# ---------------------------------------------------------------- catalogue

def test_episode_numbers_from_file_names():
    assert episode_number('Show S01E07.mkv', 1) == 7
    assert episode_number('[Group] Show - 12 [1080p].mkv', 1) == 12
    assert episode_number('Show - 05v2 [x].mkv', 1) == 5
    assert episode_number('Episode 3.mp4', 9) == 3
    assert episode_number('03 - Name.mp4', 9) == 3
    assert episode_number('Name.mp4', 9) == 9
    assert episode_number_in_folder('Second Season - 06.mkv', 1, {'first_episode': 6}) == 1
    assert episode_number_in_folder('Second Season - 08.mkv', 1, {'first_episode': 6}) == 3


def test_scan_reads_folders_and_legacy_metadata(library_dir):
    lib, counts = make_library(library_dir)
    assert counts == (3, 5)
    home = lib.home()
    assert [r['id'] for r in home['rows']] == [f"title:{lib.titles[2]['id']}", 'movies']
    show = home['rows'][0]
    assert show['name'] == 'Show' and show['style'] == 'poster'
    assert [c['name'] for c in show['cards']] == ['Parte Um', 'Part Two']       # "ordem"/"order" from info.json
    first = show['cards'][0]
    assert first['series'] == 'Show' and first['kind'] == 'series' and first['year'] == 2020
    assert first['overview'] == 'Sobre o show.' and first['genres'] == 'Drama' and first['episode_count'] == 1
    assert first['up_next']['title'] == 'O começo' and first['up_next']['number'] == 1
    assert show['cards'][1]['up_next']['title'] == ''
    movies = home['rows'][1]
    assert movies['name'] == 'Filmes'
    assert [(c['name'], c['year'], c['kind']) for c in movies['cards']] == [('Loose', None, 'movie'),
                                                                           ('Movie', 2019, 'movie')]
    assert home['featured'] == first


def test_rows_are_named_in_the_interface_language(library_dir):
    lib, _ = make_library(library_dir, 'en-US')
    assert lib.home()['rows'][-1]['name'] == 'Movies'


def test_title_page_and_episode_fields(library_dir):
    lib, _ = make_library(library_dir)
    show = next(t for t in lib.titles if t['name'] == 'Show')
    page = lib.title(show['id'])
    assert page['kind'] == 'series' and [s['name'] for s in page['seasons']] == ['Parte Um', 'Part Two']
    second = page['seasons'][1]['episodes']
    assert [(e['number'], e['title']) for e in second] == [(1, ''), (2, 'The end')]
    ep = second[0]
    assert set(ep) == {'id', 'number', 'title', 'duration', 'chapters', 'overview', 'audio', 'container', 'subtitles',
                       'thumb', 'video', 'progress', 'position'}
    assert ep['container'] == 'mp4' and 2.5 < ep['duration'] < 3.5
    assert ep['audio'] == [{'language': 'und', 'name': '', 'is_default': True, 'channels': 1, 'preferred': False}]
    assert lib.title('nope') is None


def test_sidecar_subtitles_and_preferred_language(library_dir):
    lib, _ = make_library(library_dir)
    loose = next(t for t in lib.titles if t['name'] == 'Loose')
    subs = lib.title(loose['id'])['seasons'][0]['episodes'][0]['subtitles']
    assert subs == [
        {'url': subs[0]['url'], 'language': 'eng', 'name': 'Inglês (forçada)', 'forced': True, 'preferred': False},
        {'url': subs[1]['url'], 'language': 'por', 'name': 'Português', 'forced': False, 'preferred': True}]
    assert subs[1]['url'].startswith('subtitle/') and subs[1]['url'].endswith('/1.srt')


def test_progress_and_continue_watching(library_dir, data_dir):
    lib, _ = make_library(library_dir)
    show = next(t for t in lib.titles if t['name'] == 'Show')
    part_two = next(s for s in show['seasons'] if s['name'] == 'Part Two')
    ep1, ep2 = part_two['episodes']
    assert lib.record('nope', 1, 3) is False
    assert lib.record(ep1['id'], 1.0, ep1['duration'])
    home = lib.home()
    assert home['rows'][0]['id'] == 'continue' and home['rows'][0]['style'] == 'landscape'
    card = home['rows'][0]['cards'][0]
    assert card['up_next']['id'] == ep1['id'] and 0 < card['up_next']['progress'] < 1
    assert card['up_next']['position'] == 1.0 and 'landscape' in card
    assert home['featured'] == card
    lib.record(ep1['id'], ep1['duration'], ep1['duration'])                    # finished: next episode is up
    card = lib.home()['rows'][0]['cards'][0]
    assert card['up_next']['id'] == ep2['id'] and card['progress'] == 0.5
    saved = config.read_json(paths.progress_file())
    assert set(saved[ep1['id']]) == {'position', 'duration', 'when'}


def test_banner_features_the_last_thing_watched(library_dir, monkeypatch):
    """Found on a real TV: the banner showed the first title of the library with progress, not the latest."""
    from piptv import library
    lib, _ = make_library(library_dir)
    show = next(t for t in lib.titles if t['name'] == 'Show')
    movie = next(t for t in lib.titles if t['name'] == 'Movie')
    loose = next(t for t in lib.titles if t['name'] == 'Loose')
    clock = iter([100, 300, 200])
    monkeypatch.setattr(library.time, 'time', lambda: next(clock))
    for title in (loose, show, movie):                                         # Show was watched last
        lib.record(title['seasons'][0]['episodes'][0]['id'], 1.0, 3.0)
    home = lib.home()
    assert [c['name'] for c in home['rows'][0]['cards']] == ['Parte Um', 'Movie', 'Loose']
    assert home['featured'] == home['rows'][0]['cards'][0]
    assert home['featured']['name'] == 'Parte Um'


def test_legacy_progress_file_is_understood(library_dir, data_dir):
    lib, _ = make_library(library_dir)
    ep = next(iter(lib.episodes.values()))
    config.write_json(paths.progress_file(), {ep['id']: {'pos': 1.5, 'dur': 3.0, 'quando': 100}})
    lib2, _ = make_library(library_dir)
    assert lib2.progress[ep['id']] == {'position': 1.5, 'duration': 3.0, 'when': 100}
    assert 0 < lib2.fraction(lib2.episodes[ep['id']]) < 1


def test_images_come_from_files_or_from_the_video(library_dir):
    Image.new('RGB', (600, 900), (200, 30, 30)).save(library_dir / 'Movie (2019)' / 'capa.jpg')
    lib, _ = make_library(library_dir)
    movie = next(t for t in lib.titles if t['name'] == 'Movie')
    poster = lib.image(movie['poster'], 'poster')
    with Image.open(poster) as im:
        assert im.size == (160, 240)
        assert im.getpixel((80, 120))[0] > 150                                 # the red poster, not a video frame
    backdrop = lib.image(movie['backdrop'], 'backdrop')                         # no fanart: a frame of the video
    with Image.open(backdrop) as im:
        assert im.size == (1280, 720)
    assert poster.startswith(paths.image_cache_dir())
    assert lib.image(movie['poster'], 'huge') is None and lib.image('nope', 'poster') is None


# ---------------------------------------------------------------- server

@pytest.fixture
def running(library_dir):
    lib, _ = make_library(library_dir)
    srv = server.Server(lib, 0, use_tmdb=False)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    config.write_json(paths.server_state_file(), {'pid': 0, 'port': srv.port, 'token': srv.token})
    yield srv
    srv.shutdown()
    srv.server_close()
    thread.join(5)


def call(srv, route, data=None, headers=None, method=None, key=True):
    """Ask the server like the TV app does: with the TV password first in the address (key=False: without it,
    key='...': with another one)."""
    if key:
        route = f"k/{srv.key if key is True else key}/{route}"
    req = urllib.request.Request(f'http://127.0.0.1:{srv.port}/{route}', data=data, headers=headers or {},
                                 method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers), err.read()


def test_tv_routes(running):
    assert json.loads(call(running, 'api')[2])['piptv'] == 'ok'
    home = json.loads(call(running, 'api/home')[2])
    card = home['rows'][-1]['cards'][0]
    status, _, body = call(running, 'api/title/' + card['title_id'])
    assert status == 200 and json.loads(body)['seasons'][0]['episodes'][0]['id'] == card['up_next']['id']
    assert call(running, 'api/title/nope')[0] == 404
    assert call(running, 'api/inicio')[0] == 404                                # the old route is gone
    status, headers, body = call(running, card['poster'])
    assert status == 200 and headers['Content-Type'] == 'image/jpeg' and body[:2] == b'\xff\xd8'


def test_video_is_served_with_ranges(running):
    card = json.loads(call(running, 'api/home')[2])['rows'][-1]['cards'][0]
    video = card['up_next']['video']
    status, headers, body = call(running, video)
    assert status == 200 and headers['Content-Type'] == 'video/mp4' and headers['Accept-Ranges'] == 'bytes'
    size = len(body)
    status, headers, part = call(running, video, headers={'Range': 'bytes=10-19'})
    assert status == 206 and part == body[10:20] and headers['Content-Range'] == f'bytes 10-19/{size}'
    status, headers, part = call(running, video, headers={'Range': 'bytes=-5'})
    assert status == 206 and part == body[-5:]
    assert call(running, video, headers={'Range': f'bytes={size}-'})[0] == 416
    status, headers, part = call(running, video, method='HEAD')
    assert status == 200 and part == b'' and int(headers['Content-Length']) == size


def test_subtitles_are_cleaned_for_the_tv(running):
    lib = running.library
    loose = next(t for t in lib.titles if t['name'] == 'Loose')
    subs = lib.title(loose['id'])['seasons'][0]['episodes'][0]['subtitles']
    status, headers, body = call(running, subs[1]['url'])
    text = body.decode('utf-8')
    assert status == 200 and headers['Content-Type'].startswith('text/plain')
    assert 'font' not in text and '<i>' in text
    assert text.count('-->') == 3                                              # the two overlapping cues were split
    assert call(running, subs[1]['url'].replace('/1.srt', '/7.srt'))[0] == 404


def test_tv_saves_progress(running):
    ep = next(iter(running.library.episodes.values()))
    body = json.dumps({'episode': ep['id'], 'position': 1.2, 'duration': 3}).encode()
    assert call(running, 'api/progress', data=body)[0] == 200
    assert running.library.progress[ep['id']]['position'] == 1.2
    assert call(running, 'api/progress', data=b'{"ep": 1}')[0] == 400
    assert call(running, 'api/progress', data=b'{"episode": "nope", "position": 1}')[0] == 404


def test_a_broken_position_is_refused_and_never_breaks_the_answers(running, library_dir):
    """Found in the security review: one request with NaN made every answer to the TV invalid JSON, for good."""
    ep = next(iter(running.library.episodes.values()))
    for bad in (b'NaN', b'Infinity', b'-5', b'true', b'"x"'):
        body = b'{"episode": "%s", "position": %s}' % (ep['id'].encode(), bad)
        assert call(running, 'api/progress', data=body)[0] == 400, bad
    assert ep['id'] not in running.library.progress
    body = json.dumps({'episode': ep['id'], 'position': 99999, 'duration': 3}).encode()
    assert call(running, 'api/progress', data=body)[0] == 200
    assert running.library.progress[ep['id']]['position'] == 3.0          # never past the end
    status, _, home = call(running, 'api')
    assert status == 200
    json.loads(home, parse_constant=lambda name: pytest.fail(f'{name} in the answer'))
    # a file broken before this fix: the bad entry is left out, the good one stays
    other = [e for e in running.library.episodes if e != ep['id']][0]
    config.write_json(paths.progress_file(), {ep['id']: {'position': 1.0, 'duration': 3.0, 'when': 1}})
    raw = open(paths.progress_file(), encoding='utf-8').read()[:-1] + f', "{other}": {{"position": NaN}}}}'
    open(paths.progress_file(), 'w', encoding='utf-8').write(raw)
    lib2, _ = make_library(library_dir)
    assert list(lib2.progress) == [ep['id']]


def test_a_connection_that_asks_nothing_is_closed(running, monkeypatch):
    import socket
    monkeypatch.setattr(server.Handler, 'IDLE_SECONDS', 0.5)
    with socket.create_connection(('127.0.0.1', running.port), timeout=5) as quiet:
        quiet.settimeout(5)
        assert quiet.recv(1) == b''                        # the server hung up instead of waiting for ever


def test_without_the_tv_password_nothing_is_shown(running):
    """Any device of the house can find the PipTV, but only the TV app installed by it sees the library."""
    status, _, body = call(running, 'api', key=False)
    assert status == 200 and json.loads(body) == {'piptv': 'ok', 'version': __version__, 'api': server.API_LEVEL,
                                                   'key': False}
    assert json.loads(call(running, 'api')[2])['key'] is True
    ep = next(iter(running.library.episodes.values()))
    home = json.loads(call(running, 'api/home')[2])
    picture = home['rows'][-1]['cards'][0]['poster']
    progress = json.dumps({'episode': ep['id'], 'position': 1}).encode()
    for key in (False, 'wrong-password-of-another-computer'):
        for route, data in (('api/home', None), ('video/' + ep['id'], None), (picture, None), ('api/progress', progress),
                            ('api/title/' + ep['id'], None)):
            status, _, body = call(running, route.lstrip('/'), data=data, key=key)
            assert status == 403 and json.loads(body) == {'piptv': 'ok', 'error': 'key'}, (key, route)
    status, _, body = call(running, 'api', key='wrong')
    assert status == 403 and json.loads(body)['error'] == 'key'
    assert ep['id'] not in running.library.progress


def test_the_tv_password_is_made_once_and_kept(data_dir):
    first = config.tv_key()
    assert len(first) >= 20 and first == config.tv_key() == config.load()['tv_key']
    assert set(first) <= set('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_')


def test_the_tv_password_never_reaches_the_log(library_dir):
    from piptv import report
    lib, _ = make_library(library_dir)
    said = []
    srv = server.Server(lib, 0, use_tmdb=False, log=said.append)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        call(srv, 'api/home')
        call(srv, 'nothing/here')
    finally:
        srv.shutdown()
        srv.server_close()
    assert said and not any(srv.key in line for line in said)
    assert srv.key not in report.scrub(f'GET http://192.168.0.10:8090/k/{srv.key}/api/home')


def test_changes_need_the_token_of_this_computer(running, library_dir):
    assert call(running, 'api/reload', data=b'{}')[0] == 403
    assert call(running, 'api/shutdown', data=b'{}')[0] == 403
    assert call(running, 'api/reload', data=b'{}', headers={server.TOKEN_HEADER: 'wrong'})[0] == 403
    assert call(running, 'api/reload')[0] == 404                                # GET changes nothing
    (library_dir / 'Loose [TV].mp4').unlink()
    status, _, body = call(running, 'api/reload', data=b'{}', headers={server.TOKEN_HEADER: running.token})
    assert status == 200 and json.loads(body) == {'titles': 2, 'episodes': 4}


def test_client_talks_to_the_running_server(running):
    assert client.is_running()
    assert client.reload()
    assert client.shutdown()
    assert not client.state()
    assert not client.is_running()


def test_only_the_home_network_is_served():
    for address in ('127.0.0.1', '192.168.1.20', '10.0.0.7', '172.16.5.4', '169.254.1.1', '::1', '::ffff:192.168.1.5'):
        assert server.is_home_network(address), address
    for address in ('8.8.8.8', '200.147.3.1', '2001:4860:4860::8888', 'not an address'):
        assert not server.is_home_network(address), address
    assert server.is_this_computer('127.0.0.1') and not server.is_this_computer('192.168.1.20')


# ---------------------------------------------------------------- Roku package

def test_roku_package_carries_the_server_address():
    import io
    import zipfile
    package = roku.build_package(paths.roku_app_dir(), {'server': 'http://192.168.0.10:8090/'})
    with zipfile.ZipFile(io.BytesIO(package)) as z:
        names = z.namelist()
        assert 'manifest' in names and 'source/main.brs' in names and 'components/MainScene.brs' in names
        assert json.loads(z.read('config.json')) == {'server': 'http://192.168.0.10:8090/'}
        assert names.count('config.json') == 1
