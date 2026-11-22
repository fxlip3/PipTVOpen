"""The installed program (PipTV.exe, made by tools/build_installer.py): where it looks for its things, and the
promises the installer keeps. Nothing here builds or installs anything."""
import importlib.util
import os
import re
import sys

from piptv import ffmpeg, paths

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(relative: str, name: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, relative))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read(relative: str) -> str:
    with open(os.path.join(ROOT, relative), encoding='utf-8') as f:
        return f.read()


def installed(monkeypatch, tmp_path):
    """Pretend to be PipTV.exe inside its installation folder."""
    folder = tmp_path / 'Programs' / 'PipTV'
    folder.mkdir(parents=True)
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', str(folder / 'PipTV.exe'))
    return folder


def test_from_source_the_program_folder_is_the_repository():
    assert not getattr(sys, 'frozen', False)
    assert paths.app_dir() == ROOT
    assert os.path.isfile(os.path.join(paths.roku_app_dir(), 'manifest'))
    assert paths.bundled_ffmpeg_dir() == os.path.join(ROOT, 'ffmpeg')


def test_installed_the_tv_app_and_ffmpeg_are_next_to_the_program(monkeypatch, tmp_path):
    folder = installed(monkeypatch, tmp_path)
    assert paths.app_dir() == str(folder)
    assert paths.roku_app_dir() == str(folder / 'roku-app')
    assert paths.bundled_ffmpeg_dir() == str(folder / 'ffmpeg')


def test_installed_the_data_folder_is_still_not_next_to_the_program(monkeypatch, tmp_path):
    folder = installed(monkeypatch, tmp_path)
    monkeypatch.delenv('PIPTV_DATA', raising=False)
    assert not paths.data_dir().startswith(str(folder))
    assert not paths.default_library().startswith(str(folder))


def test_installed_the_ffmpeg_that_came_with_it_wins_over_the_computers(monkeypatch, tmp_path):
    folder = installed(monkeypatch, tmp_path)
    monkeypatch.delenv('PIPTV_FFMPEG_DIR', raising=False)
    (folder / 'ffmpeg').mkdir()
    names = ['ffmpeg' + ffmpeg._EXE, 'ffprobe' + ffmpeg._EXE]
    for name in names:
        (folder / 'ffmpeg' / name).write_bytes(b'')
    assert ffmpeg.find() == tuple(str(folder / 'ffmpeg' / name) for name in names)


def test_the_build_puts_things_where_the_program_looks():
    """paths.py and control.py decide the places; the build recipe has to agree with them."""
    spec, build = read('installer/piptv.spec'), read('tools/build_installer.py')
    assert "'piptv/app/ui'" in spec                                 # control.UI: next to control.py
    assert "os.path.join(APP, 'roku-app')" in build                 # paths.roku_app_dir()
    assert "os.path.join(APP, 'ffmpeg')" in build                   # paths.bundled_ffmpeg_dir()
    assert os.path.basename(paths.roku_app_dir()) == 'roku-app'
    assert os.path.basename(paths.bundled_ffmpeg_dir()) == 'ffmpeg'


def test_setup_knows_the_name_the_running_program_holds():
    launcher = load('installer/launcher.py', 'piptv_launcher')
    assert re.search(rf'^AppMutex={re.escape(launcher.RUNNING)}$', read('installer/piptv.iss'), re.M)


def test_a_program_without_a_terminal_can_still_print(monkeypatch):
    launcher = load('installer/launcher.py', 'piptv_launcher')
    monkeypatch.setattr(sys, 'stdout', None)
    monkeypatch.setattr(sys, 'stderr', None)
    launcher.quiet_streams()
    print('nobody reads this')
    sys.stderr.write('nor this')


def test_installer_keeps_the_rules_of_the_house():
    script = read('installer/piptv.iss')
    lowered = script.lower()
    assert re.search(r'^PrivilegesRequired=lowest$', script, re.M)               # no administrator rights
    assert re.search(r'^DefaultDirName=\{localappdata\}\\Programs\\PipTV$', script, re.M)
    # nothing starts with Windows: no startup entry, no service, no scheduled task, nothing in the registry
    for forbidden in ('[registry]', 'startup}', 'currentversion\\run', 'schtasks', 'sc.exe', 'new-service',
                      'register-scheduledtask'):
        assert forbidden not in lowered, forbidden
    # the only thing Setup may start is the program itself, when a person asks for it at the end
    runs = re.search(r'\[Run\]\n(.*?)\n\[', script, re.S).group(1)
    entries = [line for line in runs.splitlines() if line.strip() and not line.startswith(';')]
    assert len(entries) == 1 and 'postinstall' in entries[0] and 'skipifsilent' in entries[0]
    assert '[uninstallrun]' not in lowered and '[uninstalldelete]' not in lowered


def test_uninstaller_only_removes_what_piptv_itself_wrote():
    script = read('installer/piptv.iss')
    removal = re.search(r'procedure RemoveSettings.*?end;', script, re.S).group(0)
    for path in (paths.config_file(), paths.progress_file(), paths.server_state_file(), paths.cache_dir(),
                 paths.log_dir()):
        assert f"'\\{os.path.basename(path)}'" in removal, path
    # by name, never the whole settings folder (a folder is only removed when it is empty)
    assert 'DelTree(Folder,' not in removal and 'RemoveDir(Folder)' in removal
    # asked with "No" as the default, and never asked (so never removed) in a silent uninstall
    assert 'MB_DEFBUTTON2, IDNO' in script and 'or UninstallSilent' in script
    # the library (the user's videos) is not known to the uninstaller at all
    assert 'videos}' not in script.lower() and 'default_library' not in script


def test_the_ffmpeg_that_goes_inside_is_named_with_its_source():
    """GPL: THIRD_PARTY.md names the exact build, its checksum and where its source is."""
    build = load('tools/build_installer.py', 'piptv_build_installer')
    third_party = read('THIRD_PARTY.md')
    assert build.FFMPEG['archive'].removesuffix('.zip') in third_party
    assert build.FFMPEG['sha256'] in third_party and build.FFMPEG['source'] in third_party
    assert all(url.startswith('https://') and url.endswith(build.FFMPEG['archive']) for url in build.FFMPEG['urls'])
    for flag in ('--enable-gpl', '--enable-libx264', '--enable-libass', '--enable-libzimg'):
        assert flag in build.FFMPEG['needs']
