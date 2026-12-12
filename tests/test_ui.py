"""The window's page, driven like a person would, in a headless Microsoft Edge (the same engine the real
window uses). Skipped where Playwright or Edge is missing."""
import os
import socket

import pytest
from helpers import TV_PASSWORD, free_port, wait_for

from piptv import config, network, roku

pytest.importorskip('playwright.sync_api')


def test_turning_on_and_off_from_the_home_screen(page, program):
    assert page.inner_text('.hero h2') == 'O PipTV está desligado'
    assert page.inner_text('.side-foot').strip() == 'Desligado'
    assert '#token' not in page.url                                   # the secret does not stay in the address
    page.click('#power')
    page.wait_for_selector('.hero.on')
    assert program.server is not None
    assert page.inner_text('.hero h2') == 'O PipTV está ligado'
    assert f"digite: {network.local_ip()}:{program.cfg['port']}" in page.inner_text('.hero .fine')
    page.wait_for_function("document.querySelector('.side-foot').textContent.trim() === 'Ligado'")
    page.click('#power')
    page.wait_for_selector('.hero.off')
    assert program.server is None


def test_adding_videos_from_start_to_finish(page, program, inbox, tmp_path):
    page.click('[data-view=add]')
    page.wait_for_selector('.dropzone')
    page.fill('#path-input', str(inbox))
    page.click('[data-action=add-path]')
    page.wait_for_selector('#start:not([disabled])', timeout=60000)
    assert page.locator('.group').count() == 3
    show = page.locator('.group', has=page.locator('input[value="Some Show"]'))
    assert 'O vídeo é de 10 bits, que a TV não toca.' in show.inner_text()
    assert 'Todos iguais' in show.inner_text() and show.locator('.job').count() == 2
    assert show.locator('select[data-change=subtitle]').count() == 2
    film = page.locator('.group', has=page.locator('input[value="A Film"]'))
    assert 'A TV já toca este vídeo: é só copiar.' in film.inner_text()
    assert film.locator('select[data-change=subtitle]').count() == 0     # nothing to choose: plain subtitles

    home = page.locator('.group', has=page.locator('input[value="Aniversario"]'))
    home.locator('select[data-change=group-kind]').select_option('other')
    page.wait_for_function("document.querySelectorAll('input[data-change=group-year]').length === 1")
    title = film.locator('input[data-change=group-title]')
    title.fill('Meu Filme')
    title.press('Enter')
    page.wait_for_function("document.body.innerText.includes('Meu Filme (2019)')")
    assert 'cerca de' in page.inner_text('#bar') and '5' not in page.inner_text('.nav-item.current .pill')

    page.click('#start')
    page.wait_for_selector('[data-action=clear]', timeout=120000)
    assert 'Pronto! 4 vídeos na biblioteca.' in page.inner_text('#bar')
    assert 'Ligue o PipTV' in page.inner_text('#bar')                   # the server is off in this test
    library = tmp_path / 'library'
    assert (library / 'Meu Filme (2019)' / 'A.Film.2019.1080p.WEB-DL [TV].mp4').exists()
    assert config.read_json(str(library / 'Aniversario' / 'info.json')) == {'tmdb': False}
    assert len(list((library / 'Some Show').glob('*[[]TV[]].mkv'))) == 2
    page.click('[data-action=clear]')
    page.wait_for_selector('.dropzone')
    page.click('[data-view=home]')
    page.wait_for_function("document.querySelector('#card-library .big').textContent.includes('3 títulos')", timeout=60000)


def test_typing_survives_the_page_refreshing_itself(page, inbox):
    page.click('[data-view=add]')
    page.fill('#path-input', os.path.join(str(inbox), 'Aniversario.mp4'))
    page.press('#path-input', 'Enter')
    page.wait_for_selector('#start:not([disabled])', timeout=60000)
    name = page.locator('input[data-change=group-title]')
    name.click()
    name.press('End')
    name.type(' da Ana', delay=350)                                      # slower than the page refreshes
    assert name.input_value() == 'Aniversario da Ana'
    name.press('Tab')
    page.wait_for_function("document.querySelector('.dest').textContent.includes('Aniversario da Ana')")


def test_no_videos_found_and_pause(page, tmp_path, long_video):
    page.click('[data-view=add]')
    page.fill('#path-input', str(tmp_path))                              # a folder with no videos
    page.click('[data-action=add-path]')
    page.wait_for_selector('.toast')
    assert 'Não encontrei vídeos' in page.inner_text('.toast')
    page.fill('#path-input', f'"{long_video}"')                          # pasted with quotes, as Windows copies it
    page.click('[data-action=add-path]')
    page.wait_for_selector('#start:not([disabled])', timeout=60000)
    assert page.locator('input[data-change=group-year]').input_value() == '2001'
    page.click('#start')
    page.wait_for_selector('.job.running .bar i')
    page.click('[data-action=pause]')
    page.wait_for_selector('.job.paused')
    assert 'Em pausa' in page.inner_text('#bar')
    page.click('[data-action=stop]')
    page.wait_for_selector('#start:not([disabled])')
    assert page.locator('.job.ready').count() == 1


def test_changing_the_language(page):
    page.click('[data-view=settings]')
    page.locator('select[data-id=language]').select_option('en-US')
    page.wait_for_function("document.querySelector('.nav-item').textContent.trim() === 'Home'")
    assert page.inner_text('h1') == 'Settings'
    assert config.load()['language'] == 'en-US'


def test_another_program_on_the_port(page, program):
    with socket.socket() as other:
        other.bind(('0.0.0.0', program.cfg['port']))
        other.listen()
        page.click('#power')
        page.wait_for_selector('.hero.on', timeout=20000)
        assert f"a porta {program.cfg['port']} estava ocupada" in page.inner_text('#port-moved').lower()
        assert f':{program.server.port}' in page.inner_text('.hero .fine')


# ---------------------------------------------------------------- the TV

def test_connecting_a_tv_from_start_to_finish(page, program, found_tv):
    page.click('#card-tv [data-action=tv-modal]')
    page.wait_for_selector('.wizard.step-1')
    assert page.locator('.keys .key').count() == 7 and 'Preparar a TV' in page.inner_text('.wiz-steps li.current')
    assert 'Enable installer and restart' in page.inner_text('.tv-mock')
    page.click('.wizard [data-action=wiz-go]')
    page.wait_for_selector('.found-tv')
    assert 'TV da Sala' in page.inner_text('.found-tv') and 'Modo desenvolvedor ativo' in page.inner_text('.found-tv')
    page.click('.found-tv')
    page.wait_for_selector('.wizard.step-3')
    page.fill('#tv-password', 'not this one')
    page.click('.wizard .btn.primary')
    page.wait_for_selector('#wiz-status.alert')
    assert 'não aceitou esta senha' in page.inner_text('#wiz-status') and 'password' not in config.load()['roku']
    page.check('[data-change=wiz-show]')                                 # the password can be looked at while typing
    page.wait_for_selector('#tv-password[type=text]')
    page.fill('#tv-password', TV_PASSWORD)
    page.press('#tv-password', 'Enter')
    page.wait_for_selector('.wizard.step-4')
    assert config.load()['roku']['password'] == TV_PASSWORD and program.server is None
    page.click('.wizard [data-action=wiz-install]')
    page.wait_for_selector('#wiz-done', timeout=30000)
    assert 'O PipTV abriu na TV' in page.inner_text('#wiz-done')
    assert program.server is not None and found_tv.dev_app == ('PipTV', roku.app_version())
    assert found_tv.config == {'server': f'http://127.0.0.1:{program.server.port}/', 'key': config.tv_key()}
    page.click('.wizard .btn.primary')
    page.wait_for_function("document.querySelector('#card-tv').textContent.includes('O app PipTV está aberto na TV')", timeout=20000)
    assert 'TV da Sala: ligada' in page.inner_text('#card-tv') and page.locator('#tv-update').count() == 0
    assert page.locator('.modal').count() == 0 and page.locator('.hero.on').count() == 1

    # again right away, with the saved password: the "installed" of a moment ago is not taken for the new one
    def installs():
        return len([path for path, _ in found_tv.uploads if path == '/plugin_install'])

    page.click('#card-tv [data-action=tv-modal]')
    page.wait_for_selector('.wizard.step-2 .found-tv')
    assert 'TV atual' in page.inner_text('.found-tv')
    page.click('.found-tv')
    page.wait_for_selector('.wizard.step-3 [data-saved]')
    page.click('.wizard [data-saved]')
    page.wait_for_selector('.wizard.step-4')
    assert installs() == 1
    page.click('.wizard [data-action=wiz-install]')
    page.wait_for_selector('#wiz-done', timeout=30000)
    assert installs() == 2


def test_a_tv_that_is_not_ready_and_a_tv_that_is_not_there(page, program, found_tv, monkeypatch):
    found_tv.developer = False
    page.click('#card-tv [data-action=tv-modal]')
    page.click('.wizard [data-action=wiz-go]')
    page.wait_for_selector('.found-tv')
    assert 'Modo desenvolvedor desligado' in page.inner_text('.found-tv')
    page.click('.found-tv')
    page.wait_for_selector('#wiz-nodev')                                 # nothing can be installed on it yet
    assert page.locator('.wizard.step-2').count() == 1
    page.click('#wiz-nodev [data-action=wiz-go]')
    page.wait_for_selector('.wizard.step-1')

    # the TV is not listed: its address typed by hand, and nobody answers there
    monkeypatch.setattr(roku, 'discover', lambda: [])
    monkeypatch.setattr(roku.Roku, 'ECP_PORT', free_port())
    nobody = f'127.0.0.1:{free_port()}'
    page.click('.wizard [data-action=wiz-go]')
    page.wait_for_selector('#wiz-none')
    page.click('[data-action=wiz-manual]')
    page.fill('#tv-ip', f'http://{nobody}/')                             # pasted from a browser, as some people will
    page.press('#tv-ip', 'Enter')
    page.wait_for_selector('.wizard.step-3')
    assert config.load()['roku']['ip'] == nobody
    page.fill('#tv-password', 'secret')
    page.click('.wizard .btn.primary')
    page.wait_for_selector('#wiz-status.alert', timeout=30000)
    assert 'Não consegui falar com o instalador' in page.inner_text('#wiz-status')
    page.keyboard.press('Escape')
    page.wait_for_function("document.querySelector('#card-tv').textContent.includes('não respondeu')", timeout=20000)
    page.click('#card-tv [data-action=tv-modal]')
    page.wait_for_selector('.wizard.step-2')                             # a TV is already set: straight to "find it"
    page.click('[data-action=tv-forget]')
    page.wait_for_function("document.querySelector('#card-tv').textContent.includes('Nenhuma TV')")
    wait_for(lambda: config.load()['roku'] == {}, 5, 'the TV to be forgotten')


def test_a_new_version_of_the_tv_app_is_offered(page, program, fake_tv):
    fake_tv.dev_app = ('PipTV', '0.0.1')
    config.update(roku={'ip': fake_tv.address, 'password': TV_PASSWORD})
    program.cfg = config.load()
    program.tv_refresh()
    page.wait_for_selector('#tv-update')
    assert roku.app_version() in page.inner_text('#tv-update')
    assert page.inner_text('#card-tv .btn.primary') == 'Atualizar o app na TV'
    page.click('#card-tv .btn.primary')
    wait_for(lambda: fake_tv.dev_app == ('PipTV', roku.app_version()), 30, 'the new app to arrive')
    page.wait_for_selector('#tv-update', state='detached', timeout=20000)
    assert page.inner_text('#card-tv .btn.primary') == 'Abrir na TV'


def test_a_tv_that_does_not_let_the_computer_open_the_app(page, program, fake_tv):
    fake_tv.dev_app, fake_tv.mode = ('PipTV', roku.app_version()), 'limited'
    config.update(roku={'ip': fake_tv.address, 'password': TV_PASSWORD})
    program.cfg = config.load()
    program.tv_refresh()
    page.wait_for_selector('#card-tv [data-action=tv-open]')
    page.click('#card-tv [data-action=tv-open]')
    page.wait_for_selector('#card-tv [data-action=ecp-open]')
    assert 'não deixa o computador abrir o app' in page.inner_text('#card-tv .message')
    page.click('#card-tv [data-action=ecp-open]')
    assert 'Controle por aplicativos móveis' in page.inner_text('.modal')
    page.click('[data-action=ecp-test]')
    page.wait_for_selector('#ecp-status', timeout=20000)
    assert 'continua não deixando' in page.inner_text('#ecp-status')
    fake_tv.mode = 'enabled'                                             # the person changed the setting on the TV
    page.click('[data-action=ecp-test]')
    page.wait_for_selector('#ecp-status.good', timeout=20000)
    assert 'Liberado' in page.inner_text('#ecp-status')


def test_checking_the_connection_from_the_window(page, program, monkeypatch):
    public = {'current': network.PUBLIC, 'rules': [],
              'profiles': [{'bit': network.PUBLIC, 'enabled': True, 'block_all': False, 'default_block': True}]}
    monkeypatch.setattr(network, 'facts', lambda: {'interfaces': [], 'firewall': public})
    monkeypatch.setattr(network, 'local_addresses', lambda: ['192.168.0.10'])
    opened = []
    monkeypatch.setattr(network, 'open_system', lambda name: opened.append(name) or True)
    page.click('#card-tv [data-action=diag-open]')
    page.wait_for_selector('#diag-summary')
    assert page.inner_text('#diag-summary') == 'Encontrei 2 pontos para conferir.'
    assert 'O PipTV está desligado' in page.inner_text('#finding-power_off')
    blocked = page.locator('#finding-firewall_no_rule')
    assert 'não está deixando a TV falar' in blocked.inner_text() and '"Particular"' in blocked.inner_text()
    assert 'marque a caixa "Pública"' not in blocked.inner_text()            # never "allow it on every network"
    assert blocked.locator('[data-name=firewall]').count() == 0
    blocked.locator('[data-name=network]').click()
    wait_for(lambda: opened == ['network'], 5, 'the settings page to be asked for')
    page.click('#finding-power_off [data-action=diag-power]')            # fixed from the list itself
    page.wait_for_selector('#finding-power_on')
    assert program.server is not None and page.inner_text('#diag-summary') == 'Encontrei 1 ponto para conferir.'
    assert page.locator('#finding-tv_none [data-action=tv-modal]').count() == 1
    public['profiles'][0]['enabled'] = False                             # (as if the person had fixed the firewall)
    page.click('[data-action=diag-run]')
    page.wait_for_selector('#finding-firewall_off')
    assert page.inner_text('#diag-summary') == 'Não encontrei nenhum problema.'


def test_the_page_keeps_its_own_rules(browser, control):
    """The window's Content-Security-Policy is on: going through every screen breaks none of its rules."""
    context = browser.new_context(viewport={'width': 1164, 'height': 741})
    tab = context.new_page()
    problems = []
    tab.on('console', lambda m: problems.append(m.text) if m.type == 'error' else None)
    tab.on('pageerror', lambda e: problems.append(str(e)))
    tab.goto(control.url)
    tab.wait_for_selector('#power')
    names = sorted({tab.locator('#side [data-action=view]').nth(i).get_attribute('data-view')
                    for i in range(tab.locator('#side [data-action=view]').count())})
    assert len(names) >= 3
    for name in names:
        tab.click(f'#side [data-action=view][data-view="{name}"]')
        tab.wait_for_timeout(400)
    assert problems == []
    context.close()


def test_a_page_without_the_secret_gets_nothing(browser, control):
    context = browser.new_context()
    tab = context.new_page()
    answers = []
    tab.on('response', lambda r: answers.append(r.status) if '/api/state' in r.url else None)
    tab.goto(control.url.split('#')[0])
    tab.wait_for_timeout(2500)
    assert answers and set(answers) == {403}
    assert tab.locator('#power').count() == 0
    context.close()


def test_every_sentence_exists_in_both_languages(page):
    import re

    from piptv.app.control import UI
    pt, en = page.evaluate('[Object.keys(window.I18N.pt), Object.keys(window.I18N.en)]')
    assert sorted(set(pt) ^ set(en)) == []                              # nothing in one language only
    asked = set()
    for name in ('app.js', 'library.js', 'tv.js'):
        with open(os.path.join(UI, name), encoding='utf-8') as f:
            asked |= set(re.findall(r"\bt\('([a-z0-9_]+)'", f.read()))
    # tv.js also hands sentence names around in variables: every quoted name with its prefixes counts
    # (not what is sent to the program, nor the codes the program's answers are compared with)
    with open(os.path.join(UI, 'tv.js'), encoding='utf-8') as f:
        asked |= set(re.findall(r"(?<!api\()(?<!=== )'((?:tv|wiz|diag|ecp)_[a-z0-9_]+)'", f.read()))
    built = {key for key in asked if key.endswith('_')}                 # t('kind_' + x): the endings come at run time
    assert sorted(asked - built - set(en)) == []                        # the page asks for nothing that is not there
    assert all(any(key.startswith(start) for key in en) for start in built)


def test_copying_the_problem_report(page, program):
    page.context.grant_permissions(['clipboard-read', 'clipboard-write'])
    page.click('[data-view=settings]')
    page.click('#card-report [data-action=report]')
    page.wait_for_selector('.toast')
    assert 'Relatório copiado' in page.inner_text('.toast')
    assert page.evaluate('navigator.clipboard.readText()').startswith('PipTV ')
    # where the clipboard is not available the text is shown, to be copied by hand
    page.evaluate("(() => { navigator.clipboard.writeText = () => Promise.reject(new Error('no clipboard')); })()")
    page.click('#card-report [data-action=report]')
    page.wait_for_selector('#report-text')
    assert page.input_value('#report-text').startswith('PipTV ') and 'Library: not read yet' in page.input_value('#report-text')
