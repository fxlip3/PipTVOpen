"""The Library screen, driven like a person would, in a headless Microsoft Edge."""
import shutil

import pytest
from helpers import GOOD_KEY, wait_for
from PIL import Image

from piptv import config

pytest.importorskip('playwright.sync_api')

LOADED = "(() => { const i = document.querySelector('%s'); return !!i && i.complete && i.naturalWidth > 0; })()"
PICTURES = "Array.from(document.images).every((i) => i.complete && i.naturalWidth > 0)"     # all of the page


def open_title(page, name):
    page.click('.nav-item[data-view=library]')
    page.wait_for_selector('.tile')
    page.locator('.tile', has_text=name).first.click()
    page.wait_for_selector('.title-form')


def test_the_titles_and_the_first_choice(page, lib):
    page.click('.nav-item[data-view=library]')
    page.wait_for_selector('.tile')
    assert page.locator('.tile').count() == 3
    assert sorted(page.locator('.tile strong').all_inner_texts()) == ['Loose', 'Movie', 'Show']
    page.wait_for_function(LOADED % '.tile img')                                 # the posters really load
    assert 'Como você quer as capas e os resumos?' in page.inner_text('#covers')
    page.click('.way[data-choice=generic]')
    page.wait_for_selector('#covers', state='detached')                          # asked once
    assert config.load()['covers'] == 'generic'
    page.click('.nav-item[data-view=settings]')
    current = page.inner_text('.way.current')
    assert 'Deixar simples' in current and 'em uso' in current


def test_editing_a_series(page, lib, library_dir):
    program, _ = lib
    open_title(page, 'Show')
    info = lambda *parts: config.read_json(str(library_dir.joinpath('Show', *parts, 'info.json')))    # noqa: E731
    name = page.locator('.title-form input.name')
    name.fill('The Show')
    name.press('Tab')
    wait_for(lambda: info().get('name') == 'The Show', 10, 'the name to be saved')
    page.fill('.title-form textarea', 'A new overview.')
    page.press('.title-form textarea', 'Tab')
    wait_for(lambda: info().get('overview') == 'A new overview.', 10, 'the overview to be saved')
    page.locator('.title-form select').select_option('movie')
    wait_for(lambda: info().get('kind') == 'movie', 10, 'the kind to be saved')

    seasons = page.locator('.season')
    assert seasons.count() == 2
    first = seasons.nth(0)
    assert first.locator('.group-head input[data-field=name]').input_value() == 'Parte Um'
    episode = first.locator('.ep input[data-field=title]')
    assert episode.input_value() == 'O começo'
    episode.fill('The very beginning')
    episode.press('Enter')
    wait_for(lambda: info('First Part').get('episodes') == {'1': 'The very beginning'}, 10, 'the episode title')
    first.locator('.ep input[type=checkbox]').check()
    wait_for(lambda: len(program.library.progress) == 1, 10, 'the episode to be marked')
    first.locator('[data-action=move][data-direction="1"]').click()
    page.wait_for_function("document.querySelector('.season .group-head input[data-field=name]').value === 'Part Two'")
    page.locator('.season').nth(0).locator('[data-action=watched]').click()      # everything of "Part Two"
    wait_for(lambda: len(program.library.progress) == 3, 10, 'the season to be marked')
    page.wait_for_function("document.querySelectorAll('.ep input[type=checkbox]:checked').length === 3")
    page.click('.link.back')
    page.wait_for_selector('.tile')
    assert page.locator('.tile', has_text='The Show').locator('.bar').count() == 1


def test_pictures_from_a_file_and_from_the_video(page, lib, library_dir, tmp_path, bin_):
    picture = tmp_path / 'my poster.png'
    Image.new('RGB', (400, 600), (10, 200, 10)).save(picture)
    folder = library_dir / 'Movie (2019)'
    open_title(page, 'Movie')
    assert page.get_attribute('#poster', 'data-drop').endswith(':poster')        # pictures can be dropped on these
    assert page.get_attribute('#fanart', 'data-drop').endswith(':fanart')
    assert page.get_attribute('.ep .thumb', 'data-drop').endswith(':thumb')

    page.click('#poster [data-action=pic-choose]')
    page.fill('#pic-path', f'"{picture}"')
    page.press('#pic-path', 'Enter')
    wait_for(lambda: (folder / 'poster.jpg').exists(), 10, 'the poster to be saved')
    page.wait_for_selector('#poster [data-action=pic-auto]')

    page.click('#fanart [data-action=frame]')
    page.wait_for_function(LOADED % '#frame-img')
    page.evaluate("(() => { const r = document.querySelector('#frame-range'); r.value = 2;"
                  " r.dispatchEvent(new Event('input', { bubbles: true })); })()")
    page.wait_for_function("document.querySelector('#frame-img').src.includes('t=2&')")
    page.wait_for_function(LOADED % '#frame-img')
    page.click('[data-action=frame-use]')
    wait_for(lambda: (folder / 'fanart.jpg').exists(), 15, 'the fanart to be saved')
    page.click('.ep .thumb')
    page.wait_for_function(LOADED % '#frame-img')
    page.click('[data-action=frame-use]')
    wait_for(lambda: (folder / 'Movie [TV]-thumb.jpg').exists(), 15, 'the thumbnail to be saved')

    page.click('#poster [data-action=pic-auto]')
    wait_for(lambda: (bin_ / 'poster.jpg').exists(), 10, 'the poster to go to the bin')
    page.wait_for_selector('#poster [data-action=pic-auto]', state='detached')
    page.click('#poster [data-action=pic-choose]')
    page.fill('#pic-path', str(library_dir / 'Show' / 'info.json'))              # not a picture
    page.click('[data-action=pic-path-use]')
    page.wait_for_selector('.toast')
    assert 'Não consegui usar' in page.inner_text('.toast')


def test_removing_a_title(page, lib, bin_):
    open_title(page, 'Movie')
    page.wait_for_function(PICTURES)             # like a person, who sees the page before doing something on it
    page.click('.page-head [data-action=ask-delete]')
    assert 'Lixeira' in page.inner_text('.modal') and 'Movie' in page.inner_text('.modal')
    page.click('.modal [data-action=modal-close]')                               # changed my mind
    page.wait_for_selector('.modal', state='detached')
    assert not (bin_ / 'Movie (2019)').exists()
    page.click('.page-head [data-action=ask-delete]')
    page.click('[data-action=delete-yes]')
    page.wait_for_function("document.querySelectorAll('.tile').length === 2")
    assert (bin_ / 'Movie (2019)').is_dir()
    open_title(page, 'Loose')                                                    # a loose file cannot be edited...
    page.wait_for_function(PICTURES)
    assert page.locator('.title-form input.name').is_disabled() and 'solto' in page.inner_text('.alert')
    page.click('.ep [data-action=ask-delete]')                                   # ...but can be removed
    page.click('[data-action=delete-yes]')
    page.wait_for_function("document.querySelectorAll('.tile').length === 1")


def test_tmdb_key_and_choosing_the_right_title(page, lib, fake_tmdb):
    program, _ = lib
    page.click('.nav-item[data-view=library]')
    page.wait_for_selector('#covers')
    page.click('.way[data-choice=tmdb]')
    assert 'não é endossado' in page.inner_text('.modal')                        # the notice TMDB asks for
    page.fill('#key-input', 'not a key')
    page.click('[data-action=key-save]')
    page.wait_for_function("(document.querySelector('#key-status') || {textContent: ''}).textContent.includes('não aceitou')")
    assert not config.load()['tmdb_key']
    page.fill('#key-input', f'chave: {GOOD_KEY}')
    page.press('#key-input', 'Enter')
    page.wait_for_selector('.modal', state='detached', timeout=15000)
    assert config.load()['tmdb_key'] == GOOD_KEY
    wait_for(lambda: not program.scanning and not program.fetching, 60, 'TMDB to fill the library')

    page.wait_for_selector('#covers', state='detached')
    page.locator('.tile', has_text='Movie').click()
    page.wait_for_function("(document.querySelector('.title-form textarea') || {}).value === 'About the movie.'")
    assert 'palpite' in page.inner_text('.title-form')                           # a guess: asks to be checked
    page.click('[data-action=tmdb-search]')
    page.wait_for_selector('.result')
    assert page.locator('.result').count() == 2
    page.locator('.result', has_text='Movie Two').click()
    page.wait_for_function("document.querySelector('.title-form textarea').value === 'The other one.'")
    assert 'palpite' not in page.inner_text('.title-form')
    page.click('[data-action=tmdb-match][data-match=false]')
    page.wait_for_function("document.querySelector('.title-form').textContent.includes('não é usado')")


def test_is_it_this_one_while_adding(page, program, media, fake_tmdb, tmp_path):
    assert program.tmdb_save(GOOD_KEY) == {'valid': True}
    source = tmp_path / 'Movie.2019.1080p.WEB-DL.mp4'
    shutil.copy(media / 'plain.mp4', source)
    page.click('.nav-item[data-view=add]')
    page.fill('#path-input', str(source))
    page.press('#path-input', 'Enter')
    page.wait_for_selector('.match [data-action=match-yes]', timeout=60000)
    assert 'É este?' in page.inner_text('.match') and 'Movie (2019)' in page.inner_text('.match')
    page.locator('.match select').select_option(label='Movie Two (2021)')        # "no, it is the other one"
    page.wait_for_function("document.querySelector('.match').textContent.includes('Movie Two (2021)')"
                           " && !document.querySelector('[data-action=match-yes]')")
    page.wait_for_selector('#start:not([disabled])', timeout=60000)
    page.click('#start')
    page.wait_for_selector('[data-action=clear]', timeout=120000)
    info = config.read_json(str(tmp_path / 'library' / 'Movie (2019)' / 'info.json'))
    assert info['tmdb'] == {'kind': 'movie', 'id': 12}
    wait_for(lambda: not program.scanning and not program.fetching, 60, 'TMDB to fill the new title')
    assert config.read_json(str(tmp_path / 'library' / 'Movie (2019)' / 'info.json'))['overview'] == 'The other one.'
