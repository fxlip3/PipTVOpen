"""Double-click to open PipTV from the source code (the installer, built by tools/build_installer.py, does not use this). Needs Python with the packages of pyproject.toml.

A computer may have more than one Python, and the one Windows uses for a double-click may not be the one where
PipTV's packages were installed: when that is the case, this looks for the right one and opens PipTV with it.
"""
import os
import subprocess
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
NEEDED = 'import PIL, webview'
NO_WINDOW = 0x08000000


def other_python():
    """Another Python of this computer that has PipTV's packages (its windowless program), or None."""
    try:
        listed = subprocess.run(['py', '-0p'], capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in listed.splitlines():
        python = line.strip().rpartition('  ')[2].strip()
        if not python.lower().endswith('python.exe') or os.path.normcase(os.path.dirname(python)) == \
                os.path.normcase(os.path.dirname(sys.executable)):
            continue
        try:
            fine = subprocess.run([python, '-c', NEEDED], capture_output=True, timeout=30, creationflags=NO_WINDOW).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            fine = False
        windowless = os.path.join(os.path.dirname(python), 'pythonw.exe')
        if fine:
            return windowless if os.path.exists(windowless) else python
    return None


def say(text):
    if os.name == 'nt':
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, 'PipTV', 0x10)
    else:
        print(text, file=sys.stderr)


def main():
    sys.path.insert(0, HERE)
    try:
        from piptv.app.window import main as open_window
    except ModuleNotFoundError as missing:
        python = other_python() if os.name == 'nt' and not os.environ.get('PIPTV_SECOND_TRY') else None
        if python:
            subprocess.Popen([python, os.path.abspath(__file__)], cwd=HERE, env=dict(os.environ, PIPTV_SECOND_TRY='1'))
            return 0
        say(f'PipTV: falta instalar uma parte ({missing.name}) neste Python.\n'
            f'PipTV: a part ({missing.name}) is not installed in this Python.\n\n'
            f'{sys.executable}\n\n'
            'Abra um terminal nesta pasta e rode / Open a terminal in this folder and run:\n\n'
            '    python -m pip install -e .')
        return 1
    try:
        return open_window([])
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001 - with no console, an error would otherwise vanish without a trace
        details = traceback.format_exc()
        try:
            from piptv import paths
            os.makedirs(paths.log_dir(), exist_ok=True)
            with open(os.path.join(paths.log_dir(), 'startup-error.txt'), 'w', encoding='utf-8') as f:
                f.write(details)
        except Exception:  # noqa: BLE001
            pass
        say(details[-1500:])
        return 1


if __name__ == '__main__':
    sys.exit(main())
