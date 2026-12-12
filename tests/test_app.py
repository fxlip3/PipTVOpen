"""The program behind the window: the list of videos being added, the program object and its local API."""
import json
import os
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest
from helpers import free_port, wait_for

from piptv import config, converter, network, paths, roku
from piptv.app.jobs import Jobs
from piptv.library import Library
from piptv.server import TOKEN_HEADER, Server


def states(jobs):
    return {j.path.replace('\\', '/').rsplit('/', 1)[-1]: j.state for j in jobs.jobs}


def analyzed(jobs):
    wait_for(lambda: jobs.jobs and all(j.state != 'analyzing' for j in jobs.jobs), what='analysis')


@pytest.fixture
def jobs(cpu_only, tmp_path):
    made = Jobs(str(tmp_path / 'library'), 'pt-BR', ['pt'], persist=False)
    yield made
    made.close()


# ---------------------------------------------------------------- the list

def test_adding_a_folder_groups_and_explains_every_video(jobs, inbox, tmp_path):
    assert jobs.add([str(inbox)]) == {'added': 4, 'found': 4}
    assert jobs.add([str(inbox)]) == {'added': 0, 'found': 4}                 # nothing is listed twice
    analyzed(jobs)
    view = jobs.snapshot()
    by_title = {g['title']: g for g in view['groups']}
    assert set(by_title) == {'Some Show', 'A Film', 'Aniversario'}
    show, film = by_title['Some Show'], by_title['A Film']
    assert (show['kind'], show['year'], len(show['jobs'])) == ('series', None, 2)
    assert (film['kind'], film['year']) == ('movie', 2019)
    library = str(tmp_path / 'library')
    assert show['folder'] == os.path.join(library, 'Some Show')
    assert film['folder'] == os.path.join(library, 'A Film (2019)')
    episode = show['jobs'][0]
    assert episode['state'] == 'ready' and episode['plan']['video'] == 'convert'
    assert [r['code'] for r in episode['plan']['reasons']] == ['video_bit_depth', 'sub_styled', 'audio_multi']
    assert [s['key'] for s in episode['subtitles']] == ['none', 's:3'] and episode['choice'] == 's:3'
    assert film['jobs'][0]['plan']['video'] == 'copy'
    assert view['count'] == 4 and view['pending'] == 4 and view['seconds'] > 0 and view['size'] > 0
    assert view['enough_space'] and view['free'] > 0 and view['encoder'] == 'cpu'


def test_the_user_can_change_where_things_go_and_which_subtitle(jobs, inbox, tmp_path):
    jobs.add([str(inbox / 'Aniversario.mp4'), str(inbox / '[Group] Some Show - 01 [1080p].mkv')])
    analyzed(jobs)
    home, show = jobs.groups
    assert jobs.set_group(home.id, kind='other', title='  Família  ', year='')
    assert jobs.set_group(show.id, season='2', title='Some Show: Again')
    library = str(tmp_path / 'library')
    assert jobs.folder(home) == os.path.join(library, 'Família')
    assert jobs.folder(show) == os.path.join(library, 'Some Show - Again', 'Temporada 2')
    assert not jobs.set_group('nope', title='x')
    assert jobs.set_group(show.id, season='abc', kind='cartoon') and (show.season, show.kind) == (2, 'series')
    episode = next(j for j in jobs.jobs if j.group is show)
    assert jobs.set_item(episode.id, subtitle='none')          # nothing burned in: the subtitle goes as a file
    assert episode.plan.subtitles == 'separate' and episode.plan.video == 'convert'      # still 10-bit
    assert [r['code'] for r in episode.plan.reasons] == ['video_bit_depth', 'sub_plain', 'audio_multi']
    jobs.set_item(episode.id, subtitle='s:99')                 # a subtitle that does not exist changes nothing
    assert episode.item.choice == 'none'
    jobs.set_options(quality='compact', mode='nonsense')
    assert jobs.options['quality'] == 'compact' and jobs.options['mode'] == 'auto'
    assert config.load()['convert']['quality'] == 'compact'                             # remembered


def test_converting_the_whole_list(jobs, inbox, tmp_path):
    added, finished = [], []
    jobs.on_added, jobs.on_finished = added.append, finished.append
    jobs.add([str(inbox)])
    analyzed(jobs)
    jobs.set_group(next(g for g in jobs.groups if g.title == 'Aniversario').id, kind='other')
    assert jobs.start() and jobs.running
    wait_for(lambda: not jobs.running, what='the conversions')
    assert set(states(jobs).values()) == {'done'}
    library = tmp_path / 'library'
    assert sorted(p.name for p in (library / 'Some Show').iterdir() if p.suffix == '.mkv') == [
        '[Group] Some Show - 01 [1080p] [TV].mkv', '[Group] Some Show - 02 [1080p] [TV].mkv']
    assert (library / 'A Film (2019)' / 'A.Film.2019.1080p.WEB-DL [TV].mp4').exists()
    assert (library / 'A Film (2019)' / 'A.Film.2019.1080p.WEB-DL [TV].por.srt').exists()
    assert config.read_json(str(library / 'Aniversario' / 'info.json')) == {'tmdb': False}
    assert not (library / 'A Film (2019)' / 'info.json').exists()
    view = jobs.snapshot()
    assert view['finished'] and view['done'] == 4 and view['pending'] == 0
    assert len(added) == 4 and finished == [True]
    done = view['groups'][0]['jobs'][0]
    assert done['size'] > 0 and done['progress'] == 1.0 and os.path.exists(done['output'])

    jobs.add([str(inbox)])                                    # a new batch replaces the finished list
    analyzed(jobs)
    assert all(j.exists for j in jobs.jobs) and jobs.snapshot()['pending'] == 0
    redo = jobs.jobs[0]
    jobs.set_item(redo.id, redo=True)
    assert jobs.snapshot()['pending'] == 1
    jobs.start()
    wait_for(lambda: not jobs.running, what='the second run')
    counts = list(states(jobs).values())
    assert counts.count('skipped') == 3 and counts.count('done') == 1


def test_pause_freezes_and_stop_gives_up_without_leftovers(jobs, long_video, tmp_path):
    jobs.add([str(long_video)])
    analyzed(jobs)
    job = jobs.jobs[0]
    assert (job.group.kind, job.group.title, job.group.year) == ('movie', 'Long Movie', 2001)
    jobs.start()
    wait_for(lambda: job.progress > 0.02, what='the conversion to start')
    assert jobs.pause() and jobs.paused and not jobs.busy()
    assert job.state == 'paused'
    time.sleep(0.4)                                           # what ffmpeg had already written gets read
    frozen = job.progress
    time.sleep(1.2)
    assert job.progress == frozen < 1                         # really stopped, not just hidden
    assert jobs.resume() and job.state == 'running'
    wait_for(lambda: job.progress > frozen, what='the conversion to go on')
    assert jobs.pause()
    assert jobs.stop()                                        # stopping while paused
    wait_for(lambda: not jobs.running, what='the stop')
    assert job.state == 'ready' and job.progress == 0 and not jobs.snapshot()['finished']
    folder = tmp_path / 'library' / 'Long Movie (2001)'
    assert not folder.exists() or not list(folder.iterdir())  # no half file left behind
    jobs.start()                                              # and it can be started again, then taken off the list
    wait_for(lambda: job.progress > 0.02, what='the second start')
    assert jobs.remove(job.id)
    wait_for(lambda: not jobs.running, what='the removal')
    assert jobs.jobs == [] and jobs.groups == []


def test_a_file_that_is_not_a_video_gets_a_cause(jobs, tmp_path):
    broken = tmp_path / 'Broken Movie (2020).mkv'
    broken.write_text('this is not a video')
    jobs.add([str(broken)])
    analyzed(jobs)
    job = jobs.jobs[0]
    assert job.state == 'error' and job.error['code'] in ('input_corrupt', 'analysis_failed')
    assert not jobs.start()
    assert jobs.clear() and jobs.jobs == []


def test_when_the_graphics_card_fails_the_processor_takes_over(jobs, inbox, monkeypatch):
    jobs.add([str(inbox / '[Group] Some Show - 01 [1080p].mkv')])
    analyzed(jobs)
    jobs.encoder = 'nvenc'
    tried = []
    real = converter.convert

    def convert(item, options, *args, **kwargs):
        tried.append(options.encoder)
        if options.encoder != 'cpu':
            return converter.Result('error', '[h264_nvenc @ 01] OpenEncodeSessionEx failed: out of memory (10)')
        return real(item, options, *args, **kwargs)

    monkeypatch.setattr(converter, 'convert', convert)
    jobs.start()
    wait_for(lambda: not jobs.running, what='the conversion')
    job = jobs.jobs[0]
    assert tried == ['nvenc', 'cpu'] and job.state == 'done' and job.note == 'cpu_fallback'
    assert jobs.encoder == 'cpu'                              # and stays there for the rest of the run


def test_the_list_survives_closing_the_program(cpu_only, inbox, tmp_path):
    first = Jobs(str(tmp_path / 'library'), 'pt-BR', ['pt'])
    first.add([str(inbox / 'A.Film.2019.1080p.WEB-DL.mkv'), str(inbox / 'Aniversario.mp4')])
    analyzed(first)
    film = next(j for j in first.jobs if 'Film' in j.path)
    first.set_group(film.group.id, title='Um Filme', year='2020')
    first.set_item(film.id, subtitle='none')
    first.close()
    os.remove(inbox / 'Aniversario.mp4')                      # a file that is gone is not brought back
    second = Jobs(str(tmp_path / 'library'), 'pt-BR', ['pt'])
    try:
        analyzed(second)
        assert len(second.jobs) == 1
        again = second.jobs[0]
        assert (again.group.title, again.group.year, again.item.choice) == ('Um Filme', 2020, 'none')
        second.start()
        wait_for(lambda: not second.running, what='the conversion')
        assert config.read_json(os.path.join(paths.data_dir(), 'queue.json')) == {'jobs': []}
    finally:
        second.close()


# ---------------------------------------------------------------- the program

def test_turning_piptv_on_and_off(program):
    view = program.snapshot()
    assert view['server'] == {'on': False, 'error': '', 'port': program.cfg['port'], 'wanted': program.cfg['port'],
                              'address': '', 'short': '', 'watching': False, 'seen': []}
    assert program.turn_on() and program.turn_on()
    view = program.snapshot()
    assert view['server']['on'] and view['server']['address'].endswith(f":{program.cfg['port']}/")
    assert view['server']['short'] == f"{network.local_ip()}:{program.cfg['port']}"       # what is typed on the TV
    with urllib.request.urlopen(f"http://127.0.0.1:{program.cfg['port']}/api", timeout=5) as resp:
        assert json.load(resp)['piptv'] == 'ok'
    assert config.read_json(paths.server_state_file())['port'] == program.cfg['port']
    assert program.turn_off() and not program.snapshot()['server']['on']
    assert not os.path.exists(paths.server_state_file())
    with pytest.raises(OSError):
        urllib.request.urlopen(f"http://127.0.0.1:{program.cfg['port']}/api", timeout=2)


def test_a_busy_port_moves_to_the_next_one(program):
    """Another program has the usual port: PipTV takes the next free one (the TV app finds it by itself)."""
    wanted = program.cfg['port']
    with socket.socket() as other:
        other.bind(('0.0.0.0', wanted))
        other.listen()
        assert program.turn_on()
        view = program.snapshot()['server']
        assert view['on'] and view['error'] == '' and view['wanted'] == wanted and wanted < view['port'] <= wanted + 9
        assert view['address'].endswith(f":{view['port']}/")
        with urllib.request.urlopen(f"http://127.0.0.1:{view['port']}/api", timeout=5) as resp:
            assert json.load(resp)['piptv'] == 'ok'
    assert program.turn_off()
    assert program.turn_on() and program.snapshot()['server']['port'] == wanted     # free again: back to the usual


def test_another_piptv_on_the_port_is_said_and_not_worked_around(program, tmp_path):
    with Server(Library([str(tmp_path)]), program.cfg['port']) as other:
        thread = threading.Thread(target=other.serve_forever, daemon=True)
        thread.start()
        try:
            assert not program.turn_on()
            assert program.snapshot()['server'] == {**program.snapshot()['server'], 'on': False, 'error': 'already_on'}
        finally:
            other.shutdown()
            thread.join(5)
    assert program.turn_on() and program.snapshot()['server']['error'] == ''


def test_the_pc_stays_awake_only_while_needed(program, monkeypatch):
    assert not program.awake.awake
    program.turn_on()
    program.server.note_client('192.168.1.20', '/video/abc')
    wait_for(lambda: program.awake.awake, 8, 'the PC to be kept awake')
    assert program.snapshot()['server']['watching'] and program.busy()
    program.server.last_playback = 0
    wait_for(lambda: not program.awake.awake, 8, 'the PC to be released')
    program.server.note_client('127.0.0.1', '/video/abc')                     # this computer is not a TV
    assert not program.server.watching()


def test_changing_the_library_folder(program, inbox, tmp_path):
    other = tmp_path / 'outra biblioteca'
    assert program.set_settings(library=str(other), language='en-US', subtitle_language='en')
    view = program.snapshot()
    assert view['library']['folder'] == str(other) and other.is_dir()
    assert view['language'] == 'en-US' and view['settings']['subtitle_language'] == 'en'
    program.jobs.add([str(inbox / 'A.Film.2019.1080p.WEB-DL.mkv')])
    analyzed(program.jobs)
    assert program.jobs.snapshot()['groups'][0]['folder'] == os.path.join(str(other), 'A Film (2019)')
    wait_for(lambda: not program.scanning and program.counts is not None, what='the library scan')
    assert program.snapshot()['library']['titles'] == 0
    assert program.set_settings(language='klingon') and program.snapshot()['language'] == 'en-US'


def test_only_library_folders_can_be_opened(program, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(os, 'startfile', opened.append, raising=False)
    library = tmp_path / 'library'
    (library / 'Show').mkdir(parents=True)
    assert program.open_folder() and program.open_folder(str(library / 'Show' / 'not there yet'))
    assert not program.open_folder(str(tmp_path)) and not program.open_folder('C:\\Windows')
    assert opened == [str(library), str(library / 'Show')]


def test_tv_that_does_not_answer(program, monkeypatch):
    assert program.snapshot()['tv'] == {'state': 'none'}
    nobody = f'127.0.0.1:{free_port()}'
    monkeypatch.setattr(roku.Roku, 'ECP_PORT', free_port())
    program.tv_save(nobody, 'secret')
    assert program.tv == {'state': 'checking', 'ip': nobody}
    wait_for(lambda: program.tv.get('state') == 'unreachable', 15, 'the TV check')
    assert config.load()['roku'] == {'ip': nobody, 'password': 'secret'}
    assert program.tv_password('other') == {'accepted': None}                 # nobody there to say yes or no
    assert config.load()['roku']['password'] == 'secret'
    assert not program.tv_open() and program.tv_message == {'code': 'open_failed'}
    assert program.tv_install()
    wait_for(lambda: program.tv_message['code'] == 'install_failed', 30, 'the installation to give up')
    program.tv_save('')
    assert program.tv == {'state': 'none'} and config.load()['roku'] == {}
    assert not program.tv_install() and program.tv_password('x') == {'accepted': None}


def test_looking_for_the_tvs_of_the_house(program, monkeypatch):
    found = [{'ip': '192.168.0.50', 'name': 'Living room', 'model': 'Roku TV', 'developer': True,
              'power': 'PowerOn', 'ecp': 'enabled'}]
    asked = []
    monkeypatch.setattr(roku, 'discover', lambda: asked.append(1) or found)
    assert program.snapshot()['tv_scan'] == {'state': 'idle', 'found': []}
    assert program.tv_scan()
    wait_for(lambda: program.scan['state'] == 'done', 10, 'the search')
    assert program.snapshot()['tv_scan'] == {'state': 'done', 'found': found} and asked == [1]

    def broken():
        raise OSError('no network')

    monkeypatch.setattr(roku, 'discover', broken)
    assert program.tv_scan()
    wait_for(lambda: program.scan['state'] == 'done', 10, 'the search')
    assert program.scan['found'] == []


def test_setting_up_a_tv_from_password_to_installed_app(program, fake_tv):
    from helpers import TV_PASSWORD
    program.tv_save(fake_tv.address)
    wait_for(lambda: program.tv.get('state') == 'ok', 15, 'the TV check')
    assert program.tv['name'] == 'TV da Sala' and program.tv['app'] is False and not program.tv['update']
    assert program.tv_password('wrong') == {'accepted': False}
    assert 'password' not in config.load()['roku'] and program.tv['password_ok'] is False
    assert program.tv_password(TV_PASSWORD) == {'accepted': True}
    assert config.load()['roku']['password'] == TV_PASSWORD and program.tv['password_ok'] is True
    assert program.tv_password() == {'accepted': True}                          # the one already saved

    assert program.server is None and program.tv_install()
    wait_for(lambda: program.tv_message['code'] != 'installing', 30, 'the installation')
    assert program.tv_message['code'] == 'installed', program.tv_message
    assert program.server is not None                                            # the app is going to look for it
    assert fake_tv.config == {'server': f'http://127.0.0.1:{program.server.port}/', 'key': config.tv_key()}
    assert fake_tv.dev_app == ('PipTV', roku.app_version())
    wait_for(lambda: program.tv.get('app') is True, 10, 'the TV to show the app')
    assert program.tv['open'] and program.tv['app_version'] == roku.app_version() and not program.tv['update']
    assert program.tv_open() and program.tv_message == {'code': 'opened'} and '/launch/dev' in fake_tv.asked


def test_an_older_app_on_the_tv_is_noticed(program, fake_tv, monkeypatch):
    fake_tv.dev_app = ('PipTV', '0.0.1')
    program.tv_save(fake_tv.address)
    wait_for(lambda: program.tv.get('state') == 'ok', 15, 'the TV check')
    assert program.tv['update'] and program.tv['bundled'] == roku.app_version() and program.tv['app_version'] == '0.0.1'
    fake_tv.dev_app = ('Another App', '0.0.1')          # not ours: nothing to update, something to replace
    assert not program.tv_refresh()['update'] and program.tv['other_app'] == 'Another App'
    # a TV with "Control by mobile apps" restricted: the developer shell still says what is installed
    fake_tv.dev_app, fake_tv.mode = ('PipTV', '0.0.1'), 'limited'
    assert program.tv_refresh()['update'] and program.tv['ecp'] == 'limited'
    assert not program.tv_open() and program.tv_message == {'code': 'ecp_restricted'}
    # a TV that says nothing at all about what is installed: the app itself told its version to the server
    monkeypatch.setattr(roku.Roku, 'dev_app', lambda self: (_ for _ in ()).throw(OSError('closed')))
    program.turn_on()
    status = program.tv_refresh()
    assert status['app'] is None and not status['update']
    program.server.note_client('127.0.0.1', '/api/home', '0.0.1')              # (this computer is never noted as a TV)
    program.server.apps['127.0.0.1'] = '0.0.1'
    assert program.tv_refresh()['update']
    program.server.apps['127.0.0.1'] = roku.app_version()
    assert not program.tv_refresh()['update']


def test_checking_the_connection(program, monkeypatch):
    monkeypatch.setattr(network, 'facts', lambda: {'interfaces': [], 'firewall': None})
    monkeypatch.setattr(network, 'local_addresses', lambda: ['192.168.0.10'])
    assert program.snapshot()['diagnosis'] == {'state': 'idle', 'findings': []}
    assert program.diagnose()
    wait_for(lambda: program.diagnosis['state'] == 'done', 20, 'the check')
    found = {f['code']: f['level'] for f in program.snapshot()['diagnosis']['findings']}
    assert found == {'power_off': 'bad', 'network_ok': 'ok', 'firewall_unknown': 'info', 'tv_none': 'info'}
    program.turn_on()
    program.server.note_client('192.168.0.50', '/api/home', '0.3.0')             # some TV talked to us just now
    assert program.diagnose()
    wait_for(lambda: program.diagnosis['state'] == 'done', 20, 'the check')
    found = {f['code']: f['level'] for f in program.diagnosis['findings']}
    assert found == {'power_on': 'ok', 'network_ok': 'ok', 'firewall_ok': 'ok', 'tv_none': 'info'}

    def broken():
        raise RuntimeError('boom')

    monkeypatch.setattr(network, 'facts', broken)
    assert program.diagnose()
    wait_for(lambda: program.diagnosis['state'] == 'done', 20, 'the check')
    assert program.diagnosis['findings'] == [{'code': 'failed', 'level': 'info'}]


# ---------------------------------------------------------------- the local API

def call(control, route, body=None, token=True, method=None):
    headers = {TOKEN_HEADER: control.token} if token else {}
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f'http://127.0.0.1:{control.server_address[1]}{route}', data=data, headers=headers,
                                 method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.headers.get('Content-Type', ''), resp.read()
    except urllib.error.HTTPError as err:
        return err.code, err.headers.get('Content-Type', ''), err.read()


def test_the_window_needs_its_secret(control):
    assert control.url.startswith('http://127.0.0.1:') and '#token=' + control.token in control.url
    assert call(control, '/api/state', token=False)[0] == 403
    assert call(control, '/api/power', {'on': True}, token=False)[0] == 403
    status, kind, body = call(control, '/api/state')
    assert status == 200 and kind.startswith('application/json')
    assert set(json.loads(body)) >= {'version', 'language', 'server', 'library', 'tv', 'jobs', 'settings', 'encoders'}


def test_the_page_and_its_files_are_served(control):
    for route, kind in (('/', 'text/html'), ('/app.js', 'text/javascript'), ('/style.css', 'text/css'),
                        ('/i18n.js', 'text/javascript'), ('/fonts/Sora-ExtraBold.ttf', 'font/ttf'),
                        ('/logo.png', 'image/png')):
        status, content_type, body = call(control, route, token=False)
        assert status == 200 and content_type.startswith(kind) and len(body) > 100, route
    for route in ('/..%2f..%2fpyproject.toml', '/fonts/..%5c..%5cmanifest', '/program.py', '/api/nothing'):
        assert call(control, route, token=False)[0] in (403, 404), route


def test_actions_through_the_api(control, program, inbox):
    assert json.loads(call(control, '/api/power', {'on': True})[2])['ok']
    assert json.loads(call(control, '/api/state')[2])['server']['on']
    added = json.loads(call(control, '/api/add', {'paths': [str(inbox / 'Aniversario.mp4')]})[2])
    assert added == {'ok': True, 'result': {'added': 1, 'found': 1}}
    analyzed(program.jobs)
    view = json.loads(call(control, '/api/state')[2])['jobs']
    group, job = view['groups'][0], view['groups'][0]['jobs'][0]
    assert json.loads(call(control, '/api/group', {'id': group['id'], 'kind': 'other', 'title': 'Festa'})[2])['ok']
    assert json.loads(call(control, '/api/options', {'quality': 'high'})[2])['ok']
    assert json.loads(call(control, '/api/start', {})[2])['ok']
    wait_for(lambda: not program.jobs.running, what='the conversion')
    view = json.loads(call(control, '/api/state')[2])
    assert view['jobs']['finished'] and view['jobs']['groups'][0]['title'] == 'Festa'
    wait_for(lambda: program.counts == (1, 1), what='the library to notice the new video')
    assert json.loads(call(control, '/api/remove', {'id': job['id']})[2])['ok']
    assert json.loads(call(control, '/api/choose', {'kind': 'files'})[2])['result']['no_dialog']
    assert call(control, '/api/add', {'nonsense': 1})[0] == 400
    assert call(control, '/api/unknown', {})[0] == 404
    assert call(control, '/api/add', [1, 2])[0] == 400
    assert json.loads(call(control, '/api/power', {'on': False})[2])['ok']


def test_the_problem_report_carries_nothing_personal(lib, fake_tv, monkeypatch):
    from piptv import report
    program, _ = lib
    home = os.path.basename(os.path.expanduser('~'))
    program.tv_save(fake_tv.address, 'the-password')
    wait_for(lambda: program.tv.get('state') == 'ok', 15, 'the TV check')
    program.turn_on()
    program.log('[192.168.0.50] "GET /api/home HTTP/1.1" 200 -')
    program.log('TMDB: Show -> Show (id 21)')                                   # names a title: stays out
    program.log(f'could not read the library: [Errno 13] C:\\Users\\{home}\\Videos\\Secret Show\\ep.mkv')
    program.log(f'could not notify: {home} is away')
    monkeypatch.setattr(network, 'facts', lambda: {})
    program.diagnose()
    wait_for(lambda: program.diagnosis['state'] == 'done', 20, 'the check')
    text = program.report()['text']
    for private in ('Show', 'Movie', 'the-password', '192.168', '127.0.0.1', fake_tv.name, str(program.library.roots[0]),
                    home, 'TMDB:'):
        assert private not in text, private
    assert text.startswith('PipTV ') and '3 title(s), 5 video(s)' in text and 'Server: on' in text
    assert 'TV: answers | model Pretend 4K' in text and 'password saved: True' in text
    assert 'Connection check: power_on=ok' in text and 'firewall_unknown=info' in text
    assert '[<address>] "GET /api/home HTTP/1.1" 200 -' in text and 'could not read the library: [Errno 13] <path>' in text
    assert 'could not notify: <user> is away' in text
    assert report.scrub('at \\\\nas\\films and D:/x/y') == 'at <path>'


def test_off_means_off_for_a_tv_that_already_had_a_connection_open(program, library_dir):
    """Seen on a real TV: after "turn off" the app went on being answered through the connection it kept open,
    so it never noticed, and only what needed a new connection (the video) failed."""
    import http.client
    program.rescan_now()
    program.turn_on()
    port = program.server.port
    tv = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
    tv.request('GET', f'/k/{program.server.key}/api/home')
    home = json.loads(tv.getresponse().read())
    video = http.client.HTTPConnection('127.0.0.1', port, timeout=5)        # and a video in the middle of being sent
    video.request('GET', f'/k/{program.server.key}/' + home['featured']['up_next']['video'])
    playing = video.getresponse()
    assert playing.status == 200 and playing.read(1000)
    assert program.turn_off()
    with pytest.raises((http.client.HTTPException, OSError)):
        tv.request('GET', '/api')
        tv.getresponse().read()
    with pytest.raises(OSError):
        http.client.HTTPConnection('127.0.0.1', port, timeout=2).request('GET', '/api')
    assert program.turn_on()                                                # and on again it answers as before
    again = http.client.HTTPConnection('127.0.0.1', program.server.port, timeout=5)
    again.request('GET', '/api')
    assert json.loads(again.getresponse().read())['piptv'] == 'ok'
    assert not any('Traceback' in line or 'Exception' in line for line in program.log_lines)


def test_the_problem_report_masks_a_folder_with_an_apostrophe():
    from piptv import report
    line = 'could not read the library: [Errno 13] Permission denied: "D:' + chr(92) + "Videos" + chr(92) +         "It's Secret (2020)" + chr(92) + 'info.json"'
    assert report.scrub(line) == 'could not read the library: [Errno 13] Permission denied: "<path>'


def test_the_window_answers_only_its_own_address(control):
    import http.client
    for host, wanted in ((f'127.0.0.1:{control.server_address[1]}', 200), ('attacker.example', 403)):
        c = http.client.HTTPConnection('127.0.0.1', control.server_address[1], timeout=5)
        c.putrequest('GET', '/api/state', skip_host=True)
        c.putheader('Host', host)
        c.putheader(TOKEN_HEADER, control.token)
        c.endheaders()
        assert c.getresponse().status == wanted, host


def test_the_window_server_checks_the_token_before_reading(control):
    import http.client
    port = control.server_address[1]
    for token, length, wanted in ((None, '10', 403), (control.token, 'many', 413), (control.token, str(1 << 30), 413),
                                  (control.token, '-1', 413)):
        c = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
        c.putrequest('POST', '/api/state')
        if token:
            c.putheader(TOKEN_HEADER, token)
        c.putheader('Content-Length', length)
        c.endheaders()                                     # the body is never sent: the answer must not wait for it
        assert c.getresponse().status == wanted, (token is not None, length)


def test_the_password_of_one_tv_is_not_offered_to_another(program):
    program.tv_save('192.168.0.50', 'secret')
    assert config.load()['roku'] == {'ip': '192.168.0.50', 'password': 'secret'}
    program.tv_save('192.168.0.50')                                  # the same TV: the password stays
    assert config.load()['roku']['password'] == 'secret'
    program.tv_save('192.168.0.77')                                  # another device: it goes
    assert config.load()['roku'] == {'ip': '192.168.0.77'}
    program.tv_save('')
