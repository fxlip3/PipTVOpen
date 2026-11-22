"""What the installed program runs (PipTV.exe and piptv-cli.exe, made by tools/build_installer.py).

  PipTV.exe                        the program window (what the shortcuts open)
  PipTV.exe app --self-test        open the real window, check it and close it: exit code 0 means it works
  piptv-cli.exe <command> ...      the command line, the same as `python -m piptv <command> ...`
  <either> --frozen-check [file]   what the installed program finds (ffmpeg, the TV app, the window's page),
                                   as JSON on the screen or in the file; exit code 0 means nothing is missing

PipTV.exe has no terminal, so it cannot print: an error while opening is shown in a small window and kept in
the logs folder. piptv-cli.exe is the same program for a terminal.
"""
import json
import os
import sys
import traceback

# While the program runs it holds this name. The installer and the uninstaller look for it (AppMutex in
# piptv.iss) and ask the person to close PipTV first, instead of failing to replace files that are in use.
RUNNING = 'PipTV.Running'
WINDOWED = not os.path.basename(sys.executable).lower().endswith('-cli.exe')

_held = None


def hold_running_name() -> None:
    global _held
    if os.name == 'nt':
        import ctypes
        _held = ctypes.windll.kernel32.CreateMutexW(None, False, RUNNING)     # kept for the life of the process


def quiet_streams() -> None:
    """A program without a terminal has no stdout/stderr at all: give it ones that swallow what is written."""
    for name in ('stdout', 'stderr'):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, 'w', encoding='utf-8'))  # noqa: SIM115 - lives as long as the program


def frozen_check(argv: list[str]) -> int:
    """Does the installed program have everything it needs next to it? Opens no window and turns nothing on."""
    import io

    from PIL import Image

    from piptv import __version__, paths, roku
    from piptv import ffmpeg as ff
    from piptv.app import control

    def inside_program(path: str) -> bool:
        program = os.path.normcase(os.path.abspath(paths.app_dir()))
        return os.path.normcase(os.path.abspath(path)).startswith(program + os.sep)

    seen = {'version': __version__, 'frozen': bool(getattr(sys, 'frozen', False)), 'program': paths.app_dir(),
            'data': paths.data_dir()}
    try:
        ffmpeg, ffprobe = ff.find()
        seen['ffmpeg'], seen['ffprobe'] = ffmpeg, ffprobe
        seen['ffmpeg_bundled'] = inside_program(ffmpeg) and inside_program(ffprobe)
        seen['ffmpeg_version'] = (ff.run([ffmpeg, '-version']).stdout.splitlines() or [''])[0]
        seen['ffprobe_version'] = (ff.run([ffprobe, '-version']).stdout.splitlines() or [''])[0]
    except OSError as exc:
        seen['ffmpeg_error'] = f'{exc.__class__.__name__}: {exc}'
    seen['roku_app'] = paths.roku_app_dir()
    seen['roku_app_version'] = roku.app_version()
    try:
        seen['roku_package_bytes'] = len(roku.build_package(paths.roku_app_dir(), {}))
    except OSError as exc:
        seen['roku_app_error'] = f'{exc.__class__.__name__}: {exc}'
    seen['ui'] = sorted(os.listdir(control.UI)) if os.path.isdir(control.UI) else []
    try:
        for kind in ('JPEG', 'PNG', 'WEBP'):
            Image.new('RGB', (8, 8)).save(io.BytesIO(), kind)
        seen['images'] = True
    except Exception as exc:  # noqa: BLE001 - whatever goes wrong is the result of the check
        seen['images'] = False
        seen['images_error'] = f'{exc.__class__.__name__}: {exc}'
    seen['ok'] = bool(seen.get('ffmpeg_bundled') and seen.get('ffmpeg_version', '').startswith('ffmpeg version')
                      and seen.get('ffprobe_version', '').startswith('ffprobe version')
                      and seen['roku_app_version'] and seen.get('roku_package_bytes', 0) > 10000
                      and inside_program(seen['roku_app']) and 'index.html' in seen['ui'] and seen['images'])
    text = json.dumps(seen, ensure_ascii=False, indent=2)
    if argv:
        with open(argv[0], 'w', encoding='utf-8') as f:
            f.write(text)
    else:
        print(text)
    return 0 if seen['ok'] else 1


def say(text: str) -> None:
    import ctypes
    ctypes.windll.user32.MessageBoxW(None, text, 'PipTV', 0x10)


def main() -> int:
    quiet_streams()
    hold_running_name()
    argv = sys.argv[1:]
    try:
        if argv[:1] == ['--frozen-check']:
            return frozen_check(argv[1:])
        from piptv.cli import main as piptv
        return piptv(argv) or 0
    except Exception:  # noqa: BLE001 - with no terminal, an error would otherwise vanish without a trace
        if not WINDOWED:
            raise
        details = traceback.format_exc()
        try:
            from piptv import paths
            os.makedirs(paths.log_dir(), exist_ok=True)
            with open(os.path.join(paths.log_dir(), 'startup-error.txt'), 'w', encoding='utf-8') as f:
                f.write(details)
        except Exception:  # noqa: BLE001
            pass
        if not argv:                    # a person opened the program: tell them. A check or a command just fails.
            say(details[-1500:])
        return 1


if __name__ == '__main__':
    sys.exit(main())
