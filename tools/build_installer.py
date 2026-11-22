"""Make the Windows installer: dist/PipTV-Setup-<version>.exe, with Python, ffmpeg and the TV app inside.

  python tools/build_installer.py                 everything, from nothing
  python tools/build_installer.py --test-window   also open the real window of the result for a few seconds
  python tools/build_installer.py --no-installer  stop at the folder dist/PipTV (no Inno Setup needed)

What it does, in order (any step that cannot be done stops the build with a message):
  1. ffmpeg: downloads the build named in FFMPEG below (once: it is kept in build/downloads), checks its
     SHA-256 and takes ffmpeg.exe, ffprobe.exe, the licence and the readme out of it.
  2. PyInstaller turns the program into the folder dist/PipTV (installer/piptv.spec).
  3. The TV app (roku-app), ffmpeg and the licence texts of everything that went inside are put next to PipTV.exe.
  4. The result is asked what it finds (--frozen-check), with its own empty data folder: no window is opened,
     nothing is turned on and no TV is looked for.
  5. Inno Setup makes the installer (installer/piptv.iss).

Needs, on Windows: the Python of pyproject.toml with the "build" extra (`python -m pip install -e .[build]`)
and Inno Setup (https://jrsoftware.org/isinfo.php, made with version 7.1; `winget install JRSoftware.InnoSetup`).
"""
import argparse
import ast
import hashlib
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, 'build')
DOWNLOADS = os.path.join(BUILD, 'downloads')
WORK = os.path.join(BUILD, 'pyinstaller')
FFMPEG_DIR = os.path.join(BUILD, 'ffmpeg')
DIST = os.path.join(ROOT, 'dist')
APP = os.path.join(DIST, 'PipTV')
NO_WINDOW = 0x08000000

# The ffmpeg that goes inside. It is a GPL build: THIRD_PARTY.md names this exact build and its source, and
# its licence and readme are installed with the program. To change it, change everything here and there.
FFMPEG = {
    'version': '9.1',
    'archive': 'ffmpeg-9.1-essentials_build.zip',
    'folder': 'ffmpeg-9.1-essentials_build',
    'sha256': 'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd',
    'urls': ['https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip',
             'https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip'],
    'source': 'https://github.com/FFmpeg/FFmpeg/commit/74e4393595',
    'needs': ['--enable-gpl', '--enable-libx264', '--enable-libass', '--enable-libzimg'],
}


class Stop(Exception):
    """The build cannot go on."""


def step(text: str) -> None:
    print(f'\n== {text}', flush=True)


def sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace',
                          creationflags=NO_WINDOW, **kw)


def version() -> tuple[str, str]:
    """('0.3.0.dev0', '0.3.0.0'): the program's version and the four numbers Windows wants."""
    sys.path.insert(0, ROOT)
    import piptv
    numbers = [part if part.isdigit() else '0' for part in (piptv.__version__.split('.') + ['0'] * 4)[:4]]
    return piptv.__version__, '.'.join(numbers)


# ---------------------------------------------------------------- 0. is everything here?

def check_before() -> None:
    step('Checking what the build needs')
    if os.name != 'nt':
        raise Stop('The installer is made on Windows.')
    missing = []
    for module in ('PyInstaller', 'PIL', 'webview', 'clr'):
        if run([sys.executable, '-c', f'import {module}']).returncode != 0:
            missing.append(module)
    if missing:
        raise Stop(f"This Python ({sys.executable}) cannot import: {', '.join(missing)}.\n"
                   '   Install what is missing:  python -m pip install -e .[build]')
    for needed in ('LICENSE', 'THIRD_PARTY.md', 'assets/piptv.ico', 'roku-app/manifest', 'piptv/app/ui/index.html',
                   'installer/launcher.py', 'installer/piptv.spec', 'installer/piptv.iss',
                   'installer/notices/Microsoft-WebView2-SDK.txt'):
        if not os.path.isfile(os.path.join(ROOT, needed)):
            raise Stop(f'{needed} is missing.')
    print('   Python', sys.version.split()[0], 'with PyInstaller', importlib.metadata.version('pyinstaller'))


# ---------------------------------------------------------------- 1. ffmpeg

def download(urls: list[str], target: str) -> None:
    errors = []
    for url in urls:
        print('   downloading', url, flush=True)
        try:
            request = urllib.request.Request(url, headers={'User-Agent': 'piptv-build'})
            with urllib.request.urlopen(request, timeout=60) as resp, open(target + '.part', 'wb') as out:
                shutil.copyfileobj(resp, out, 1 << 20)
            os.replace(target + '.part', target)
            return
        except OSError as exc:
            errors.append(f'{url}: {exc}')
    raise Stop('Could not download ffmpeg:\n   ' + '\n   '.join(errors))


def fetch_ffmpeg() -> None:
    step(f"ffmpeg {FFMPEG['version']}")
    os.makedirs(DOWNLOADS, exist_ok=True)
    archive = os.path.join(DOWNLOADS, FFMPEG['archive'])
    if not os.path.isfile(archive):
        download(FFMPEG['urls'], archive)
    found = sha256(archive)
    if found != FFMPEG['sha256']:
        os.replace(archive, archive + '.wrong')
        raise Stop(f"{FFMPEG['archive']} is not the file expected (SHA-256 {found}, expected {FFMPEG['sha256']}).\n"
                   '   It was set aside as .wrong; run again to download it once more.')
    print('   SHA-256 is right:', found)
    stamp = os.path.join(FFMPEG_DIR, 'from.txt')
    wanted = ('ffmpeg.exe', 'ffprobe.exe', 'LICENSE.txt', 'README.txt')
    fresh = os.path.isfile(stamp) and open(stamp, encoding='utf-8').read() == found \
        and all(os.path.isfile(os.path.join(FFMPEG_DIR, name)) for name in wanted)
    if not fresh:
        shutil.rmtree(FFMPEG_DIR, ignore_errors=True)
        os.makedirs(FFMPEG_DIR)
        inside = {'bin/ffmpeg.exe': 'ffmpeg.exe', 'bin/ffprobe.exe': 'ffprobe.exe', 'LICENSE': 'LICENSE.txt',
                  'README.txt': 'README.txt'}
        with zipfile.ZipFile(archive) as z:             # only these four, each to a name chosen here
            for member, name in inside.items():
                try:
                    source = z.open(f"{FFMPEG['folder']}/{member}")
                except KeyError:
                    raise Stop(f"{FFMPEG['archive']} has no {member}.") from None
                with source, open(os.path.join(FFMPEG_DIR, name), 'wb') as out:
                    shutil.copyfileobj(source, out, 1 << 20)
        with open(stamp, 'w', encoding='utf-8') as f:
            f.write(found)
    for exe in ('ffmpeg.exe', 'ffprobe.exe'):
        told = run([os.path.join(FFMPEG_DIR, exe), '-hide_banner', '-version']).stdout
        first = (told.splitlines() or [''])[0]
        if not first.startswith(f"{exe[:-4]} version {FFMPEG['version']}-"):
            raise Stop(f'{exe} does not run or is not version {FFMPEG["version"]}: {first!r}')
        absent = [flag for flag in FFMPEG['needs'] if flag not in told]
        if absent:
            raise Stop(f"{exe} was built without {', '.join(absent)}: PipTV needs them.")
    print('   ffmpeg.exe and ffprobe.exe run; GPL build with libx264, libass and zimg')


# ---------------------------------------------------------------- 2. the program as a folder

def freeze() -> None:
    step('PyInstaller: the program as a folder (dist/PipTV)')
    for old in (WORK, APP):
        shutil.rmtree(old, ignore_errors=True)
        if os.path.exists(old):
            raise Stop(f'Could not clear {os.path.relpath(old, ROOT)}: is the PipTV made by an earlier build open?')
    cmd = [sys.executable, '-m', 'PyInstaller', os.path.join(ROOT, 'installer', 'piptv.spec'), '--noconfirm',
           '--distpath', DIST, '--workpath', WORK, '--log-level', 'WARN']
    done = subprocess.run(cmd, cwd=ROOT)
    if done.returncode != 0:
        raise Stop(f'PyInstaller failed (exit code {done.returncode}).')
    for exe in ('PipTV.exe', 'piptv-cli.exe'):
        if not os.path.isfile(os.path.join(APP, exe)):
            raise Stop(f'PyInstaller did not make {exe}.')


# ---------------------------------------------------------------- 3. what goes next to PipTV.exe

def collected_files() -> list[str]:
    """Every file PyInstaller took from this computer into the result (its own build records)."""
    files = set()

    def walk(thing) -> None:
        if isinstance(thing, str):
            if os.path.isabs(thing) and os.path.isfile(thing):
                files.add(os.path.normcase(os.path.abspath(thing)))
        elif isinstance(thing, (list, tuple, set)):
            for part in thing:
                walk(part)
        elif isinstance(thing, dict):
            walk(list(thing.values()))

    records = os.path.join(WORK, 'piptv')
    for name in ('PYZ-00.toc', 'COLLECT-00.toc', 'PKG-00.toc'):
        try:
            with open(os.path.join(records, name), encoding='utf-8') as f:
                walk(ast.literal_eval(f.read()))
        except (OSError, SyntaxError, ValueError) as exc:
            raise Stop(f'Could not read what PyInstaller collected (build/pyinstaller/piptv/{name}): {exc}') from None
    return sorted(files)


def bundled_distributions() -> list[importlib.metadata.Distribution]:
    """The installed packages that have at least one file inside the result."""
    owner = {}
    for dist in importlib.metadata.distributions():
        for file in dist.files or []:
            owner[os.path.normcase(os.path.abspath(str(dist.locate_file(file))))] = dist
    found = {}
    for file in collected_files():
        dist = owner.get(file)
        if dist is not None:
            found[normal(dist.metadata['Name'])] = dist
    return [found[name] for name in sorted(found)]


def normal(name: str) -> str:
    return re.sub(r'[-_.]+', '-', name).lower()


def licence_of(dist: importlib.metadata.Distribution) -> str:
    meta = dist.metadata
    kinds = [c.rpartition(' :: ')[2] for c in meta.get_all('Classifier') or [] if c.startswith('License ::')]
    first_line = ((meta.get('License') or '').strip().splitlines() or [''])[0][:80]
    return meta.get('License-Expression') or ', '.join(kinds) or first_line or 'see its licence file'


def add_licences() -> list[str]:
    """licenses/: the licence text of Python and of every package inside. Returns the packages' names."""
    target = os.path.join(APP, 'licenses')
    os.makedirs(target)
    python_licence = os.path.join(sys.base_prefix, 'LICENSE.txt')
    if not os.path.isfile(python_licence):
        raise Stop(f'The licence of Python was not found ({python_licence}).')
    shutil.copyfile(python_licence, os.path.join(target, 'Python-LICENSE.txt'))
    lines = ['Software inside PipTV, with the licence of each. See also THIRD_PARTY.md and LICENSE.txt (PipTV itself)',
             'in the folder above, and the folder ffmpeg (FFmpeg has its own licence and readme there).', '',
             f'Python {sys.version.split()[0]} - PSF License - Python-LICENSE.txt (it also covers the libraries',
             '  that come with Python: OpenSSL, SQLite, zlib, bzip2, xz, libffi, expat, mpdecimal)']
    names = []
    for dist in bundled_distributions():
        name, number = dist.metadata['Name'], dist.version
        names.append(name)
        texts = [f for f in dist.files or []
                 if re.search(r'licen[cs]e|copying|notice|authors', f.name, re.I) and '.dist-info' in str(f)]
        folder = f'{name}-{number}'
        os.makedirs(os.path.join(target, folder))
        for file in texts:
            shutil.copyfile(str(dist.locate_file(file)), os.path.join(target, folder, file.name))
        page = dist.metadata.get('Home-page') or next(
            (u.partition(', ')[2] for u in dist.metadata.get_all('Project-URL') or []), '')
        if not texts:                       # the package ships no licence text: say what it says of itself
            with open(os.path.join(target, folder, 'NOTICE.txt'), 'w', encoding='utf-8') as f:
                f.write(f"{name} {number}\nAuthor: {dist.metadata.get('Author') or 'see its page'}\n"
                        f'License: {licence_of(dist)}\n{page}\n\n'
                        'The package comes without a licence text; this is what its own description says.\n')
        lines.append(f'{name} {number} - {licence_of(dist)} - {folder}/ {page}'.rstrip())
        if normal(name) == 'pyinstaller':
            lines.append('  (only its bootloader and start-up code are inside: PipTV.exe and piptv-cli.exe. Its licence')
            lines.append('  has an exception that lets the programs it builds be distributed under their own licence.)')
    notices = os.path.join(ROOT, 'installer', 'notices')
    for name in sorted(os.listdir(notices)):            # licences of pieces that come inside those packages
        shutil.copyfile(os.path.join(notices, name), os.path.join(target, name))
        lines.append(f'{os.path.splitext(name)[0]} - {name}')
    with open(os.path.join(target, 'README.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    return names


def add_files() -> None:
    step('Adding the TV app, ffmpeg and the licences')
    shutil.copytree(os.path.join(ROOT, 'roku-app'), os.path.join(APP, 'roku-app'),
                    ignore=shutil.ignore_patterns('.*', 'config.json', '__pycache__', 'Thumbs.db'))
    os.makedirs(os.path.join(APP, 'ffmpeg'))
    for name in ('ffmpeg.exe', 'ffprobe.exe', 'LICENSE.txt', 'README.txt'):
        shutil.copyfile(os.path.join(FFMPEG_DIR, name), os.path.join(APP, 'ffmpeg', name))
    with open(os.path.join(APP, 'ffmpeg', 'SOURCE.txt'), 'w', encoding='utf-8') as f:
        f.write(f"FFmpeg {FFMPEG['version']}, unmodified, from the build {FFMPEG['archive']}\n"
                f"  {FFMPEG['urls'][0]}\n  SHA-256 {FFMPEG['sha256']}\n\n"
                f"Licence: GNU General Public License version 3 (LICENSE.txt in this folder).\n"
                f"Source code of this exact build: {FFMPEG['source']}\n"
                'The libraries built into it and their versions are listed at the end of README.txt.\n')
    shutil.copyfile(os.path.join(ROOT, 'LICENSE'), os.path.join(APP, 'LICENSE.txt'))
    shutil.copyfile(os.path.join(ROOT, 'THIRD_PARTY.md'), os.path.join(APP, 'THIRD_PARTY.md'))
    names = add_licences()
    print('   packages inside:', ', '.join(names))
    with open(os.path.join(ROOT, 'THIRD_PARTY.md'), encoding='utf-8') as f:
        third_party = normal(f.read())
    unnamed = [name for name in names if normal(name) not in third_party]
    if unnamed:
        raise Stop(f"Inside the installer but not named in THIRD_PARTY.md: {', '.join(unnamed)}. Add them there.")
    for told in (FFMPEG['archive'].removesuffix('.zip'), FFMPEG['source'], FFMPEG['sha256']):
        if normal(told) not in third_party:
            raise Stop(f'THIRD_PARTY.md does not name the ffmpeg that goes inside ({told}).')


# ---------------------------------------------------------------- 4. does the result find its things?

def clean_environment(data: str) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith('PIPTV_')}
    env['PIPTV_DATA'] = data                # its own empty settings: never the ones of this computer's PipTV
    return env


def check_result(test_window: bool) -> None:
    step('Asking the result what it finds')
    wanted_version, _ = version()
    with open(os.path.join(ROOT, 'roku-app', 'manifest'), encoding='utf-8') as f:
        manifest = dict(line.strip().partition('=')[::2] for line in f if '=' in line)
    tv_app = '.'.join(manifest.get(key, '0') for key in ('major_version', 'minor_version', 'build_version'))
    with tempfile.TemporaryDirectory(prefix='piptv-build-') as tmp:
        env = clean_environment(os.path.join(tmp, 'data'))
        answers = os.path.join(tmp, 'check.json')
        for exe in ('piptv-cli.exe', 'PipTV.exe'):
            if os.path.exists(answers):
                os.remove(answers)
            done = run([os.path.join(APP, exe), '--frozen-check', answers], env=env, cwd=tmp, timeout=180)
            try:
                with open(answers, encoding='utf-8') as f:
                    seen = json.load(f)
            except (OSError, ValueError):
                raise Stop(f'{exe} --frozen-check gave no answer (exit code {done.returncode}).\n'
                           f'{done.stdout}{done.stderr}') from None
            if done.returncode != 0 or not seen.get('ok'):
                raise Stop(f'{exe} does not find everything (exit code {done.returncode}):\n'
                           + json.dumps(seen, indent=2, ensure_ascii=False))
            if seen['version'] != wanted_version or seen['roku_app_version'] != tv_app:
                raise Stop(f"{exe} is PipTV {seen['version']} with the TV app {seen['roku_app_version']}; "
                           f'expected {wanted_version} and {tv_app}.')
            print(f"   {exe}: PipTV {seen['version']}, TV app {seen['roku_app_version']}, "
                  f"{seen['ffmpeg_version'][:40]}, {len(seen['ui'])} files of the window's page")
        if test_window:
            print('   opening the real window for a few seconds (app --self-test)', flush=True)
            done = run([os.path.join(APP, 'PipTV.exe'), 'app', '--self-test'], env=env, cwd=tmp, timeout=300)
            if done.returncode != 0:
                raise Stop(f'The window of the result does not work (app --self-test: exit code {done.returncode}).\n'
                           f'{done.stdout}{done.stderr}')
            print('   the window works:', done.stdout.strip()[:300])


# ---------------------------------------------------------------- 5. the installer

def inno_setup() -> str:
    places = [os.environ.get('ISCC') or '', shutil.which('iscc') or '']
    for base in (os.environ.get('LOCALAPPDATA', '') and os.path.join(os.environ['LOCALAPPDATA'], 'Programs'),
                 os.environ.get('ProgramFiles(x86)', ''), os.environ.get('ProgramFiles', '')):
        for name in ('Inno Setup 7', 'Inno Setup 6'):
            if base:
                places.append(os.path.join(base, name, 'ISCC.exe'))
    for place in places:
        if place and os.path.isfile(place):
            return place
    raise Stop('Inno Setup was not found (ISCC.exe). Install it (https://jrsoftware.org/isdl.php or\n'
               '   `winget install JRSoftware.InnoSetup`), or say where ISCC.exe is in the ISCC environment variable.\n'
               '   The program itself is ready in dist/PipTV; only the installer is missing.')


def make_installer() -> str:
    step('Inno Setup: the installer')
    compiler = inno_setup()
    wanted_version, numbers = version()
    result = os.path.join(DIST, f'PipTV-Setup-{wanted_version}.exe')
    for old in (result, result + '.sha256'):
        if os.path.exists(old):
            os.remove(old)
    env = dict(os.environ, PIPTV_VERSION=wanted_version, PIPTV_VERSION_NUMBERS=numbers)
    done = run([compiler, os.path.join(ROOT, 'installer', 'piptv.iss')], env=env, cwd=ROOT)
    if done.returncode != 0 or not os.path.isfile(result):
        raise Stop(f'Inno Setup failed (exit code {done.returncode}):\n' + (done.stdout + done.stderr)[-3000:])
    for line in done.stdout.splitlines():
        if line.startswith('Warning'):
            print('  ', line)
    digest = sha256(result)
    with open(result + '.sha256', 'w', encoding='utf-8') as f:
        f.write(f'{digest}  {os.path.basename(result)}\n')
    print(f'   {os.path.relpath(result, ROOT)}, {os.path.getsize(result) / 1024 ** 2:.1f} MB, SHA-256 {digest}')
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Make the PipTV installer for Windows.')
    parser.add_argument('--test-window', action='store_true',
                        help='also open the real window of the result for a few seconds, to check it works')
    parser.add_argument('--no-installer', action='store_true', help='stop at the folder dist/PipTV')
    args = parser.parse_args(argv)
    started = time.time()
    try:
        check_before()
        if not args.no_installer:
            inno_setup()                    # better to know now than after everything else
        fetch_ffmpeg()
        freeze()
        add_files()
        check_result(args.test_window)
        if not args.no_installer:
            make_installer()
    except Stop as stop:
        print(f'\nBUILD FAILED: {stop}', file=sys.stderr, flush=True)
        return 1
    print(f'\nDone in {time.time() - started:.0f} s.', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
