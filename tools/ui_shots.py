"""Walk through the PipTV window in a headless browser, with sample videos, and save a picture of each screen.

  python tools/ui_shots.py <output folder> [--language pt-BR|en-US] [--showcase]

For working on the interface without clicking through it by hand. Needs ffmpeg, Playwright
(pip install playwright) and Microsoft Edge. Everything happens in a temporary folder: no setting and
no video of the person running it is touched. Nothing goes to the internet either: the screens that
use TMDB talk to a pretend one, on this computer (the same the tests use), and the TV is a pretend one too
(no TV of the house is looked for or touched).

--showcase makes pictures that can be published (the page in docs/, the READMEs). Nothing of the computer that
runs it shows: the addresses are example ones (192.168.0.10 for the computer, 192.168.0.20 for the pretend TV),
the port is "the usual one", the folders live in a neutral place (D:\\PipTV-demo, removed at the end), the free
disk space is a made-up number, and every title, poster and episode is made up and drawn here. The library
starts with a few titles and the sample names follow the language. The pictures are saved twice as sharp.
"""
import argparse
import io
import json
import math
import os
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(1, os.path.join(ROOT, 'tests'))             # for the pretend TMDB and the pretend TV of the tests

ASS = """[Script Info]
ScriptType: v4.00+
PlayResX: 320
PlayResY: 180

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,14,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,1,0,2,10,10,10,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.20,0:00:03.00,Default,,0,0,0,,Uma fala de exemplo.
"""
SRT = "1\n00:00:00,200 --> 00:00:02,500\nUma legenda simples.\n"

# The words of the sample videos, of the pretend TMDB and of the pretend TV.
WORDS = {
    'series': 'Minha Série', 'group': 'Grupo', 'movie': 'Um Filme', 'movie_file': 'Um.Filme.2019.1080p.WEB-DL',
    'sidecar': 'pt-BR', 'later': 'Um.Filme.2.2021.720p', 'personal': 'Aniversário da Ana',
    'line': 'Uma fala de exemplo.', 'plain_line': 'Uma legenda simples.', 'audio': ('jpn', 'por'),
    'subtitle': ('por', 'Completa'), 'plain_audio': 'eng',
    'tmdb_movie': {'title': 'Um Filme', 'original_title': 'A Movie', 'overview': 'Um resumo que veio do TMDB.',
                   'genres': [{'name': 'Drama'}, {'name': 'Mistério'}]},
    'tmdb_other': {'title': 'Um Filme 2', 'overview': 'A continuação.', 'genres': [{'name': 'Comédia'}]},
    'tmdb_show': {'name': 'Minha Série', 'original_name': 'My Series', 'overview': 'Sobre a série.',
                  'genres': [{'name': 'Animação'}], 'seasons': [{'season_number': 1, 'name': 'Temporada 1'}]},
    'tv_word': 'série', 'tv': 'TV da Sala', 'vpn': 'VPN do trabalho',
}

# ---------------------------------------------------------------- showcase: pictures that can be published

PC_ADDRESS, TV_ADDRESS = '192.168.0.10', '192.168.0.20'     # example addresses, shown instead of the real ones
MARK = 'made-by-ui_shots.txt'                               # says that the neutral folder is ours to remove
FONT = os.path.join(ROOT, 'roku-app', 'fonts', 'Sora-ExtraBold.ttf')

# (name, kind, year, videos, genres, overview, episode names): the titles the showcase library starts with
SHOWCASE = {
    'pt': dict(
        WORDS,
        tmdb_movie={'title': 'Um Filme', 'original_title': 'A Movie', 'genres': [{'name': 'Drama'}, {'name': 'Mistério'}],
                    'overview': 'Um filme de exemplo: uma carta sem remetente leva uma família de volta à casa do lago.'},
        tmdb_other={'title': 'Um Filme 2', 'genres': [{'name': 'Comédia'}],
                    'overview': 'A continuação de exemplo: a casa do lago vira pousada, e nada sai como o combinado.'},
        tmdb_show={'name': 'Minha Série', 'original_name': 'My Series', 'genres': [{'name': 'Animação'}],
                   'overview': 'Uma série de exemplo: três amigos, um barco velho e um verão inteiro para fazê-lo navegar.',
                   'seasons': [{'season_number': 1, 'name': 'Temporada 1'}]},
        episodes=[('O barco', 'Os três encontram o barco esquecido no fundo do galpão.'),
                  ('A tinta', 'Falta dinheiro para a tinta, mas sobra ideia.'),
                  ('A travessia', 'O grande dia: da praia até a ilha, sem motor.')],
        library=[('Férias na Praia', 'movie', 2023, 1, 'Família', 'Uma semana de sol, areia e castelos que o mar levou.', []),
                 ('Viagem à Serra', 'movie', 2022, 1, 'Viagem', 'Três dias de estrada, neblina e chocolate quente.', []),
                 ('Receitas de Domingo', 'series', 2024, 4, 'Culinária',
                  'As receitas da família, gravadas na cozinha de casa.',
                  ['Bolo de fubá', 'Pão caseiro', 'Feijão tropeiro', 'Pudim']),
                 ('Festa de Formatura', 'movie', 2021, 1, 'Família', 'A turma inteira, os discursos e a valsa.', []),
                 ('Curta da Faculdade', 'movie', 2020, 1, 'Curta-metragem',
                  'O trabalho final do curso: um dia na vida de um farol.', []),
                 ('Show da Banda', 'movie', 2024, 1, 'Música',
                  'A primeira apresentação da banda da garagem, do começo ao bis.', [])]),
    'en': dict(
        WORDS, series='My Show', group='Group', movie='Some Movie', movie_file='Some.Movie.2019.1080p.WEB-DL',
        sidecar='en', later='Some.Movie.2.2021.720p', personal="Ana's Birthday", line='A sample line.',
        plain_line='A plain subtitle.', audio=('jpn', 'eng'), subtitle=('eng', 'Full'), plain_audio='por',
        tmdb_movie={'title': 'Some Movie', 'original_title': 'Um Filme', 'genres': [{'name': 'Drama'}, {'name': 'Mystery'}],
                    'overview': 'A sample movie: a letter with no sender takes a family back to the house by the lake.'},
        tmdb_other={'title': 'Some Movie 2', 'genres': [{'name': 'Comedy'}],
                    'overview': 'The sample sequel: the lake house becomes an inn, and nothing goes as planned.'},
        tmdb_show={'name': 'My Show', 'original_name': 'Minha Série', 'genres': [{'name': 'Animation'}],
                   'overview': 'A sample show: three friends, an old boat and a whole summer to make it sail.',
                   'seasons': [{'season_number': 1, 'name': 'Season 1'}]},
        tv_word='show', tv='Living Room TV', vpn='Work VPN',
        episodes=[('The boat', 'The three find the boat forgotten at the back of the shed.'),
                  ('The paint', 'No money for paint, but plenty of ideas.'),
                  ('The crossing', 'The big day: from the beach to the island, no engine.')],
        library=[('Beach Holiday', 'movie', 2023, 1, 'Family', 'A week of sun, sand and castles the sea took away.', []),
                 ('Mountain Trip', 'movie', 2022, 1, 'Travel', 'Three days of road, fog and hot chocolate.', []),
                 ('Sunday Recipes', 'series', 2024, 4, 'Cooking', "The family's recipes, filmed in our own kitchen.",
                  ['Corn cake', 'Homemade bread', 'Bean stew', 'Caramel flan']),
                 ('Graduation Party', 'movie', 2021, 1, 'Family', 'The whole class, the speeches and the waltz.', []),
                 ('College Short Film', 'movie', 2020, 1, 'Short film',
                  'Our final project: a day in the life of a lighthouse.', []),
                 ("The Band's Gig", 'movie', 2024, 1, 'Music',
                  "The garage band's first gig, from the first song to the encore.", [])]),
}

# sky (top, bottom), sun or moon, three rows of hills (far to near)
LOOKS = [
    ('#123a4a', '#f2a65a', '#ffe9b0', '#b56576', '#6d597a', '#2b2d42'),
    ('#3a7ca5', '#d9f0ff', '#ffffff', '#81c3a0', '#3f8f6f', '#1f4f43'),
    ('#0b1026', '#31457f', '#f4f1de', '#24356b', '#18224f', '#0c1230'),
    ('#4a2377', '#ff8c69', '#ffd9a0', '#c44569', '#7b2d5f', '#35183f'),
    ('#e39a3b', '#fbe9c9', '#f2705f', '#d98a47', '#b0602f', '#6b3519'),
    ('#06397a', '#8fdcec', '#fff3b0', '#1493c4', '#0b6aa6', '#04205a'),
    ('#0a2b2e', '#19b5a8', '#c9f5ee', '#12867d', '#0c5a55', '#062f2d'),
    ('#2b1b3d', '#e0607e', '#ffe2b8', '#8c3b6b', '#5a2a5c', '#28142f'),
    ('#1d2a44', '#7f8fb8', '#fdf6e3', '#4c5d8a', '#33426b', '#161f38'),
    ('#56306b', '#f6c177', '#fff4d6', '#d17a5b', '#9a4f55', '#4a2742'),
]
SERIES_LOOK, MOVIE_LOOK, OTHER_LOOK, PERSONAL_LOOK = 6, 7, 8, 9     # the first six are the library's titles


def scene(size, look, title='', shuffle=0):
    """A made-up picture for the showcase: a sky in bands, a sun and hills, with the title written on a poster."""
    from PIL import Image, ImageColor, ImageDraw, ImageFont

    rnd = random.Random(look * 100 + shuffle)
    w, h = size[0] * 2, size[1] * 2                             # drawn twice as big and reduced: smooth edges
    top, low, disc, *hills = (ImageColor.getrgb(c) for c in LOOKS[look % len(LOOKS)])
    image = Image.new('RGB', (w, h))
    draw = ImageDraw.Draw(image)
    bands = 8                                                   # flat colours only: the pictures stay small as PNG
    for i in range(bands):
        colour = tuple(round(a + (b - a) * i / (bands - 1)) for a, b in zip(top, low, strict=True))
        draw.rectangle([0, h * .6 * i / bands, w, h], fill=colour)
    r, cx, cy = min(w, h) * rnd.uniform(.13, .2), w * rnd.uniform(.25, .75), h * rnd.uniform(.22, .38)
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=disc)
    for i, color in enumerate(hills):
        base, tall = h * (.55 + .13 * i), h * rnd.uniform(.03, .07)
        wave, start = rnd.uniform(1.2, 3.2) * math.pi / w, rnd.uniform(0, 6.28)
        ridge = [(x, base + tall * math.sin(x * wave + start) + tall * .4 * math.sin(x * wave * 2.7 + start * 2))
                 for x in range(0, w + 16, 16)]
        draw.polygon(ridge + [(w, h), (0, h)], fill=color)
    if title:
        font = ImageFont.truetype(FONT, round(w * .105))
        lines = ['']
        for word in title.split():
            longer = f'{lines[-1]} {word}'.strip()
            if lines[-1] and draw.textlength(longer, font=font) > w * .84:
                lines.append(word)
            else:
                lines[-1] = longer
        y = h * .94 - len(lines) * font.size * 1.14
        for line in lines:
            draw.text((w * .08, y), line, font=font, fill='#ffffff')
            y += font.size * 1.14
    return image.resize(size, Image.LANCZOS)


def jpeg(image) -> bytes:
    out = io.BytesIO()
    image.save(out, 'JPEG', quality=90)
    return out.getvalue()


def tmdb_art(words):
    """What the pretend TMDB shows in showcase mode: drawn posters, backgrounds and episode pictures."""
    made = {}

    def art(name):
        if name not in made:
            look, title = {'movie': (MOVIE_LOOK, words['tmdb_movie']['title']),
                           'other': (OTHER_LOOK, words['tmdb_other']['title'])}.get(
                               name.split('-')[0], (SERIES_LOOK, words['tmdb_show']['name']))
            if name.endswith('-back.jpg'):
                made[name] = jpeg(scene((1280, 720), look))
            elif name[:1] == 's' and name[1:2].isdigit():                   # s1.jpg: the picture of an episode
                made[name] = jpeg(scene((640, 360), look, shuffle=int(name[1:2])))
            else:
                made[name] = jpeg(scene((500, 750), look, title))
        return made[name]

    return art


def neutral_folder():
    """Where the showcase keeps its files: a folder whose name says nothing about who is running this."""
    base = 'D:\\' if os.path.isdir('D:\\') else os.path.abspath(os.sep)
    folder = os.path.join(base, 'PipTV-demo')
    if os.path.exists(folder):
        if not os.path.isfile(os.path.join(folder, MARK)):
            raise SystemExit(f'{folder} exists and was not made by this tool: move it away first')
        shutil.rmtree(folder)                                   # left behind by a run that was interrupted
    os.makedirs(folder)
    with open(os.path.join(folder, MARK), 'w', encoding='utf-8') as f:
        f.write('Made by tools/ui_shots.py --showcase. It is removed when the tool finishes.\n')
    return folder


def furnish(library, ffmpeg, titles):
    """A library that already has a few titles, each in its folder with a poster, a background and info.json."""
    for look, (name, kind, year, videos, genres, overview, episodes) in enumerate(titles):
        folder = os.path.join(library, f'{name} ({year})' if kind == 'movie' else name)
        os.makedirs(folder)
        scene((600, 900), look, name).save(os.path.join(folder, 'poster.jpg'), quality=90)
        scene((1280, 720), look).save(os.path.join(folder, 'fanart.jpg'), quality=90)
        with open(os.path.join(folder, 'info.json'), 'w', encoding='utf-8') as f:
            json.dump({'name': name, 'kind': kind, 'year': year, 'genres': genres, 'overview': overview,
                       'episodes': episodes, 'tmdb': False}, f, ensure_ascii=False)
        for n in range(1, videos + 1):
            still = os.path.join(folder, 'still.png')
            scene((640, 360), look, shuffle=n).save(still)
            video = f'{name} [TV].mp4' if videos == 1 else f'{name} - {n:02d} [TV].mp4'
            r = subprocess.run([ffmpeg, '-hide_banner', '-v', 'error', '-y', '-loop', '1', '-framerate', '24', '-t', '6',
                                '-i', still, '-f', 'lavfi', '-i', 'sine=f=440:d=6', '-c:v', 'libx264', '-preset', 'ultrafast',
                                '-pix_fmt', 'yuv420p', '-c:a', 'aac', os.path.join(folder, video)],
                               capture_output=True, text=True)
            os.remove(still)
            if r.returncode:
                raise SystemExit(r.stderr)


def example_addresses(port):
    """Showcase: this computer says it lives at an example address, on the usual port, with a made-up disk."""
    import piptv.app.program as window_program
    from piptv import network, roku, server

    for module in (network, server, window_program):
        module.local_ip = lambda: PC_ADDRESS
    network.local_addresses = lambda: [PC_ADDRESS]
    roku.Roku.pc_address = lambda self: PC_ADDRESS
    window_program.DISCOVERY_PORT = port                        # "the usual port": Home shows the address alone
    usage = type(shutil.disk_usage(ROOT))
    shutil.disk_usage = lambda path: usage(512 * 2 ** 30, 192 * 2 ** 30, 320 * 2 ** 30)
    # whatever is asked to an address must not be handed to a proxy that this computer may have configured
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))


def pretend_tv_at_example_address(tv):
    """Showcase: the pretend TV is shown at TV_ADDRESS. Nothing is ever sent there: every connection the program
    opens to that address lands on the pretend TV of this computer (its installer is "port 80")."""
    connect = socket.create_connection

    def create_connection(address, *args, **kwargs):
        if address[0] == TV_ADDRESS:
            address = ('127.0.0.1', tv.server_port if address[1] == 80 else address[1])
        return connect(address, *args, **kwargs)

    socket.create_connection = create_connection


def make_samples(folder, ffmpeg, words=WORDS, drawn=False):
    def run(*args):
        r = subprocess.run([ffmpeg, '-hide_banner', '-v', 'error', '-y', *args], capture_output=True, text=True, cwd=folder)
        if r.returncode:
            raise SystemExit(r.stderr)

    stills = []

    def picture(size, seconds, look=0, shuffle=0):
        if not drawn:
            return ['-f', 'lavfi', '-i', f'testsrc2=s={size}:r=24:d={seconds}']
        stills.append(os.path.join(folder, f'still{len(stills)}.png'))
        scene(tuple(int(n) for n in size.split('x')), look, shuffle=shuffle).save(stills[-1])
        return ['-loop', '1', '-framerate', '24', '-t', str(seconds), '-i', stills[-1]]

    with open(os.path.join(folder, 's.ass'), 'w', encoding='utf-8') as f:
        f.write(ASS.replace(WORDS['line'], words['line']))
    tone = lambda seconds: ['-f', 'lavfi', '-i', f'sine=f=440:d={seconds}']                              # noqa: E731
    fast = ['-c:v', 'libx264', '-preset', 'ultrafast']
    series = os.path.join(folder, words['series'])
    episode = os.path.join(series, f"[{words['group']}] {words['series']} - 0%d [1080p].mkv")
    os.makedirs(series)
    for n in (1, 2, 3):
        if n > 1 and not drawn:
            shutil.copy(episode % 1, episode % n)
            continue
        run(*picture('1920x1080', 20, SERIES_LOOK, n), *tone(20), *tone(20), '-i', 's.ass', '-map', '0:v', '-map', '1:a',
            '-map', '2:a', '-map', '3:s', *fast, '-pix_fmt', 'yuv420p10le', '-c:a', 'aac', '-c:s', 'ass',
            '-metadata:s:a:0', f"language={words['audio'][0]}", '-metadata:s:a:1', f"language={words['audio'][1]}",
            '-metadata:s:s:0', f"language={words['subtitle'][0]}", '-metadata:s:s:0', f"title={words['subtitle'][1]}",
            episode % n)
    run(*picture('1280x720', 30, MOVIE_LOOK), *tone(30), *fast, '-pix_fmt', 'yuv420p', '-c:a', 'aac',
        '-metadata:s:a:0', f"language={words['plain_audio']}", f"{words['movie_file']}.mkv")
    with open(os.path.join(folder, f"{words['movie_file']}.{words['sidecar']}.srt"), 'w', encoding='utf-8') as f:
        f.write(SRT.replace(WORDS['plain_line'], words['plain_line']))
    run(*picture('640x360', 8, PERSONAL_LOOK), *tone(8), *fast, '-pix_fmt', 'yuv420p', '-c:a', 'aac',
        f"{words['personal']}.mp4")
    for leftover in ['s.ass', *stills]:
        os.remove(os.path.join(folder, leftover))


def pretend_tmdb(words=WORDS, art=None):
    """A TMDB on this computer that knows the sample videos. Returns the key it accepts."""
    import http.server

    from helpers import GOOD_KEY, FakeTMDB

    from piptv import tmdb

    class Samples(FakeTMDB):
        MOVIE = dict(FakeTMDB.MOVIE, **words['tmdb_movie'])
        OTHER = dict(FakeTMDB.OTHER, **words['tmdb_other'])
        SHOW = dict(FakeTMDB.SHOW, **words['tmdb_show'])
        TV_WORD = words['tv_word']

        def do_GET(self):
            path = urllib.parse.urlsplit(self.path).path
            if art and path.startswith('/t/p/'):                # showcase: drawn pictures, not a plain colour
                self.server.requests.append(path)
                return self._send(art(path.rsplit('/', 1)[1]), 'image/jpeg')
            if art and path.startswith('/3/tv/21/season/'):     # showcase: the episodes in the language of the picture
                self.server.requests.append(path)
                listed = [{'episode_number': n, 'name': name, 'overview': overview, 'still_path': f'/s{n}.jpg'}
                          for n, (name, overview) in enumerate(words['episodes'], 1)]
                return self._send(json.dumps({'overview': '', 'air_date': '2020-02-02', 'poster_path': '/season1.jpg',
                                              'episodes': listed}).encode(), 'application/json')
            return super().do_GET()

    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Samples)
    server.requests = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    tmdb.API = f'http://127.0.0.1:{server.server_port}/3/'
    tmdb.IMAGE_BASE = f'http://127.0.0.1:{server.server_port}/t/p/'
    return GOOD_KEY


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('output')
    parser.add_argument('--language', default='pt-BR')
    parser.add_argument('--showcase', action='store_true',
                        help='pictures that can be published: example addresses, neutral folders, made-up titles')
    args = parser.parse_args()
    out = os.path.abspath(args.output)
    os.makedirs(out, exist_ok=True)
    showcase = args.showcase
    words = SHOWCASE['pt' if args.language.lower().startswith('pt') else 'en'] if showcase else WORDS

    work = neutral_folder() if showcase else tempfile.mkdtemp(prefix='piptv_ui_')
    os.environ['PIPTV_DATA'] = os.path.join(work, 'data')
    from helpers import TV_PASSWORD, start_fake_roku
    from playwright.sync_api import sync_playwright

    from piptv import config, network, roku, server
    from piptv import ffmpeg as ff
    from piptv.app.control import Control
    from piptv.app.program import Program

    server.DISCOVERY_PORT = 0                                   # a real TV in the house must not find this one
    roku.discover = lambda: []                                  # and no TV of the house is looked for
    samples = os.path.join(work, 'Downloads')
    os.makedirs(samples)
    make_samples(samples, ff.find()[0], words, drawn=showcase)
    later = os.path.join(work, 'Later')                         # added at the end, when TMDB is in use
    os.makedirs(later)
    shutil.copy(os.path.join(samples, f"{words['personal']}.mp4"), os.path.join(later, f"{words['later']}.mp4"))
    key = pretend_tmdb(words, tmdb_art(words) if showcase else None)
    port = free_port()
    config.update(libraries=[os.path.join(work, 'Videos', 'PipTV')], port=port, language=args.language,
                  convert={'encoder': 'cpu'})
    if showcase:
        furnish(os.path.join(work, 'Videos', 'PipTV'), ff.find()[0], words['library'])
        example_addresses(port)
    program = Program(watch_tv=False, persist=False)
    control = Control(program)
    threading.Thread(target=control.serve_forever, daemon=True).start()
    count = 0

    with sync_playwright() as p:
        browser = p.chromium.launch(channel='msedge', headless=True)
        page = browser.new_page(viewport={'width': 1164, 'height': 741}, device_scale_factor=2 if showcase else 1,
                                bypass_csp=True)     # waits below run text as code, which the page forbids
        problems = []
        page.on('console', lambda m: problems.append(m.text) if m.type == 'error' else None)
        page.on('pageerror', lambda e: problems.append(str(e)))

        def shot(name):
            nonlocal count
            count += 1
            page.wait_for_timeout(350)
            page.screenshot(path=os.path.join(out, f'{count:02d}-{name}.png'))

        page.goto(control.url)
        page.wait_for_selector('#power')
        page.wait_for_function("!document.querySelector('#card-library .big').textContent.includes('…')")
        shot('home-off')
        page.click('#power')
        page.wait_for_selector('.hero.on')
        shot('home-on')
        page.click('[data-view=add]')
        page.wait_for_selector('.dropzone')
        shot('add-empty')
        page.fill('#path-input', samples)
        page.click('[data-action=add-path]')
        page.wait_for_selector('#start:not([disabled])', timeout=60000)
        if showcase:
            page.wait_for_selector('.toast', state='detached', timeout=8000)
        shot('add-ready')
        page.evaluate("document.getElementById('main').scrollTop = 99999")
        shot('add-series')
        if showcase:                    # both answers in one picture: "only copy" and "needs converting"
            page.evaluate("""(name) => {
                const group = [...document.querySelectorAll('.group')].find(
                    (g) => g.querySelector('[data-change=group-title]').value === name);
                document.getElementById('main').scrollTop += group.getBoundingClientRect().top - 26; }""", words['movie'])
            shot('add-explained')
        page.evaluate("document.getElementById('main').scrollTop = 0")
        page.click('[data-action=more]')
        page.wait_for_selector('.options')
        shot('add-options')
        page.click('#start')
        page.wait_for_selector('.job.running .bar', timeout=60000)
        page.wait_for_timeout(1500)
        shot('add-running')
        page.click('[data-action=pause]')
        page.wait_for_selector('[data-action=resume]')
        shot('add-paused')
        page.click('[data-view=home]')
        page.wait_for_selector('.activity')
        shot('home-busy')
        page.click('[data-view=add]')
        page.click('[data-action=resume]')
        page.wait_for_selector('[data-action=clear]', timeout=180000)
        shot('add-finished')
        page.click('[data-view=home]')
        page.wait_for_function("document.querySelector('#card-library .big').textContent.match(/[1-9]/)", timeout=60000)
        shot('home-library')
        loaded = "(() => { const i = document.querySelector('%s'); return !!i && i.complete && i.naturalWidth > 0; })()"
        every = "(() => { const all = [...document.querySelectorAll('%s')]; " \
                "return all.length > 0 && all.every((i) => i.complete && i.naturalWidth > 0); })()"
        page.click('.nav-item[data-view=library]')
        page.wait_for_selector('.tile')
        page.wait_for_function(loaded % '.tile img')
        shot('library-first-time')
        page.click('.way[data-choice=tmdb]')
        page.wait_for_selector('#key-input')
        shot('tmdb-key')
        page.keyboard.press('Escape')
        page.click('.way[data-choice=generic]')
        page.wait_for_selector('#covers', state='detached')
        page.locator('.tile').last.click()
        page.wait_for_selector('.title-form')
        page.wait_for_function(loaded % '#poster img')
        page.wait_for_function(loaded % '#fanart img')
        shot('title')
        page.evaluate("document.getElementById('main').scrollTop = 99999")
        page.wait_for_function(loaded % '.ep .thumb img')
        shot('title-episodes')
        page.click('.ep .thumb')
        page.wait_for_function(loaded % '#frame-img')
        shot('frame')
        page.keyboard.press('Escape')

        def settled():                          # the library read again and TMDB asked about every title
            end = time.time() + 90
            page.wait_for_timeout(400)
            while (program.scanning or program.fetching) and time.time() < end:
                page.wait_for_timeout(200)

        page.click('.nav-item[data-view=settings]')
        page.click('.way[data-choice=tmdb]')
        page.fill('#key-input', key)
        page.click('[data-action=key-save]')
        page.wait_for_selector('#key-status.good')
        shot('tmdb-key-accepted')
        page.wait_for_selector('.modal', state='detached')
        settled()
        page.click('.nav-item[data-view=library]')
        page.wait_for_selector('.tile')
        page.wait_for_function(loaded % '.tile img')
        if showcase:
            page.wait_for_function(every % '.tile img')
        shot('library-tmdb')
        page.locator('.tile', has_text=words['series']).click()
        page.wait_for_selector('.season')
        page.wait_for_function(loaded % '#poster img')
        if showcase:
            page.wait_for_function(every % '#poster img, #fanart img')
        shot('title-series')
        page.evaluate("document.getElementById('main').scrollTop = 99999")
        page.wait_for_function(loaded % '.ep .thumb img')
        if showcase:
            page.wait_for_function(every % '.ep .thumb img')
        shot('title-series-episodes')
        page.click('.link.back')
        page.locator('.tile', has_text=words['movie']).click()
        page.wait_for_selector('[data-action=tmdb-search]')
        page.click('[data-action=tmdb-search]')
        page.wait_for_selector('.result')
        page.wait_for_function(loaded % '.result img')
        shot('tmdb-search')
        page.keyboard.press('Escape')
        page.click('.nav-item[data-view=add]')
        page.click('[data-action=clear]')
        page.fill('#path-input', later)
        page.click('[data-action=add-path]')
        page.wait_for_selector('.match [data-action=match-yes]', timeout=60000)
        page.wait_for_function(loaded % '.match img')
        page.wait_for_selector('.toast', state='detached', timeout=8000)
        shot('add-is-it-this-one')
        if showcase:                    # "yes, it is this one": it goes to the library and nothing is left waiting
            page.click('.match [data-action=match-yes]')
            page.click('#start:not([disabled])')
            page.wait_for_selector('[data-action=clear]', timeout=60000)
            page.click('[data-action=clear]')
            settled()
            page.click('.nav-item[data-view=library]')
            page.wait_for_function(f"document.querySelectorAll('.tile').length === {len(words['library']) + 4}")
            page.wait_for_function(every % '.tile img')
            shot('library-full')
        # ---- the TV: a pretend one, from "not found" to "installed", then the notices and the connection check
        page.click('.nav-item[data-view=home]')
        page.click('#card-tv [data-action=tv-modal]')
        page.wait_for_selector('.wizard.step-1')
        shot('tv-1-prepare')
        page.click('.wizard [data-action=wiz-go]')
        page.wait_for_selector('#wiz-none')
        page.click('[data-action=wiz-manual]')
        shot('tv-2-not-found')
        tv = start_fake_roku(name=words['tv'])
        tv.address = f'127.0.0.1:{tv.server_port}'
        if showcase:
            tv.address = TV_ADDRESS
            pretend_tv_at_example_address(tv)
        roku.Roku.ECP_PORT, roku.Roku.SHELL_PORT = tv.server_port, tv.shell_port
        roku.discover = lambda: [{'ip': tv.address, 'name': tv.name, 'model': 'Roku TV', 'developer': True,
                                  'power': 'PowerOn', 'ecp': 'enabled'}]
        page.click('[data-action=wiz-scan]')
        page.wait_for_selector('.found-tv')
        shot('tv-2-found')
        page.click('.found-tv')
        page.wait_for_selector('.wizard.step-3')
        page.fill('#tv-password', 'errada')
        page.click('.wizard .btn.primary')
        page.wait_for_selector('#wiz-status.alert')
        shot('tv-3-password')
        page.fill('#tv-password', TV_PASSWORD)
        page.click('.wizard .btn.primary')
        page.wait_for_selector('.wizard.step-4')
        shot('tv-4-install')
        page.click('.wizard [data-action=wiz-install]')
        page.wait_for_selector('#wiz-done', timeout=30000)
        shot('tv-5-done')
        page.click('.wizard .btn.primary')
        page.wait_for_function("document.querySelector('#card-tv [data-action=tv-open]')", timeout=20000)
        shot('home-tv-connected')
        tv.dev_app = ('PipTV', '0.1.0')                         # an older app on the TV
        program.tv_refresh()
        page.wait_for_selector('#tv-update')
        shot('home-tv-update')
        tv.dev_app, tv.mode = ('PipTV', roku.app_version()), 'limited'      # a TV that does not let itself be opened
        program.tv_refresh()
        page.wait_for_selector('#tv-update', state='detached')
        page.click('#card-tv [data-action=tv-open]')
        page.wait_for_selector('#card-tv [data-action=ecp-open]')
        page.click('#card-tv [data-action=ecp-open]')
        page.wait_for_selector('.modal')
        shot('tv-open-guide')
        page.keyboard.press('Escape')
        network.facts = lambda: {                               # a firewall in the way and a VPN, to show the advice
            'interfaces': [{'name': words['vpn'], 'description': 'WireGuard Tunnel', 'kind': 'Ethernet', 'up': True,
                            'addresses': [{'ip': '10.8.0.2', 'prefix': 24}]}],
            'firewall': {'current': network.PUBLIC, 'rules': [],
                         'profiles': [{'bit': network.PUBLIC, 'enabled': True, 'block_all': False, 'default_block': True}]}}
        page.click('#card-tv [data-action=diag-open]')
        page.wait_for_selector('#diag-summary')
        shot('connection-check')
        page.keyboard.press('Escape')
        tv.stop()
        page.click('[data-view=settings]')
        page.wait_for_selector('.setting')
        shot('settings')
        page.evaluate("document.getElementById('main').scrollTop = 99999")
        shot('settings-end')
        browser.close()

    program.close()
    control.shutdown()
    time.sleep(0.3)
    shutil.rmtree(work, ignore_errors=True)
    print(f'{count} pictures in {out}')
    if problems:
        print('PROBLEMS REPORTED BY THE PAGE:')
        for line in problems:
            print('  ', line)
        sys.exit(1)


if __name__ == '__main__':
    main()
