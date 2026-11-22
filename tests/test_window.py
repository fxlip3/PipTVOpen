"""What the window adds to the page, and what must hold when the program closes."""
import os
import subprocess
import sys

import pytest
from helpers import wait_for

from piptv.app import window
from piptv.app.jobs import Jobs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_paths_of_dropped_files():
    event = {'dataTransfer': {'files': [{'name': 'a.mkv', 'pywebviewFullPath': 'C:\\Videos\\a.mkv'},
                                        {'name': 'b.mkv'},                       # the window could not tell where it is
                                        {'name': 'c', 'pywebviewFullPath': 'C:\\Videos\\Show'}]}}
    assert window.dropped_paths(event) == ['C:\\Videos\\a.mkv', 'C:\\Videos\\Show']
    assert window.dropped_paths({}) == [] and window.dropped_paths({'dataTransfer': None}) == []


def test_window_texts_exist_in_both_languages():
    assert set(window.TEXT['pt']) == set(window.TEXT['en'])
    assert window.text('closing')


@pytest.mark.skipif(os.name != 'nt', reason='Windows only')
def test_only_one_program_per_data_folder(data_dir):
    code = ('import sys; from piptv.app import window; ok = window.only_instance(); print(ok, flush=True); '
            'sys.stdin.readline()')
    env = dict(os.environ, PYTHONPATH=ROOT)

    def launch():
        return subprocess.Popen([sys.executable, '-c', code], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                text=True, env=env, cwd=ROOT)

    first = launch()
    assert first.stdout.readline().strip() == 'True'
    second = launch()
    assert second.stdout.readline().strip() == 'False'                   # the first one is still open
    second.communicate('\n', timeout=10)
    first.communicate('\n', timeout=10)
    third = launch()
    assert third.stdout.readline().strip() == 'True'                     # free again once it closed
    third.communicate('\n', timeout=10)


def test_closing_in_the_middle_leaves_no_half_file(cpu_only, long_video, tmp_path):
    jobs = Jobs(str(tmp_path / 'library'), 'pt-BR', ['pt'], persist=False)
    jobs.add([str(long_video)])
    wait_for(lambda: jobs.jobs[0].state != 'analyzing', what='analysis')
    jobs.start()
    wait_for(lambda: jobs.jobs[0].progress > 0.02, what='the conversion to start')
    jobs.close()                                                         # what closing the window does
    folder = tmp_path / 'library' / 'Long Movie (2001)'
    assert not jobs.running
    assert not folder.exists() or not list(folder.iterdir())


def test_the_program_tells_the_window_when_a_batch_ends(program, inbox):
    told = []
    program.on_finished = lambda: told.append(True)
    program.jobs.add([str(inbox / 'Aniversario.mp4')])
    wait_for(lambda: program.jobs.jobs[0].state != 'analyzing', what='analysis')
    program.jobs.start()
    wait_for(lambda: told, what='the notification')
    program.on_finished = lambda: 1 / 0                                  # a broken notification breaks nothing
    program.jobs.set_item(program.jobs.jobs[0].id, redo=True)
    program.jobs.add([str(inbox / 'A.Film.2019.1080p.WEB-DL.mkv')])
    wait_for(lambda: all(j.state != 'analyzing' for j in program.jobs.jobs), what='analysis')
    program.jobs.start()
    wait_for(lambda: not program.jobs.running, what='the second batch')
    assert any('could not notify' in line for line in program.log_lines)
