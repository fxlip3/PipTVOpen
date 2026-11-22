"""The PipTV window.

  python -m piptv                 open the program
  python -m piptv app --browser   show it in the default browser instead (for working on the interface)

The window is a small browser pointed at the program's own local page (control.py). What a web page
cannot do by itself is done here: the system's "choose files" window, the real path of files dropped on
the page, asking before closing in the middle of a conversion. Closing the window turns everything off.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import threading
import time

from .. import config, paths
from .control import Control
from .program import Program

TITLE = 'PipTV'
VIDEO_PATTERNS = '*.mkv;*.mp4;*.m4v;*.avi;*.mov;*.webm;*.ts;*.m2ts;*.wmv'
TEXT = {
    'pt': {'videos': 'Vídeos', 'images': 'Imagens', 'all': 'Todos os arquivos', 'already': 'O PipTV já está aberto.',
           'closing': 'O PipTV está trabalhando (uma conversão em andamento ou uma TV assistindo).\n\n'
                      'Fechar agora interrompe isso. Fechar mesmo assim?',
           'browser': 'O PipTV abriu no navegador. Feche esta janela preta (ou aperte Ctrl+C) para desligar tudo.'},
    'en': {'videos': 'Videos', 'images': 'Pictures', 'all': 'All files', 'already': 'PipTV is already open.',
           'closing': 'PipTV is working (a conversion is running or a TV is watching).\n\n'
                      'Closing now interrupts it. Close anyway?',
           'browser': 'PipTV opened in the browser. Close this window (or press Ctrl+C) to turn everything off.'},
}


def text(key: str) -> str:
    return TEXT.get(config.language()[:2].lower(), TEXT['en'])[key]


class Dialogs:
    """The system's own windows for choosing files and folders."""

    def __init__(self, window):
        self.window = window

    def choose_files(self) -> list[str]:
        import webview
        kinds = (f"{text('videos')} ({VIDEO_PATTERNS})", f"{text('all')} (*.*)")
        return list(self.window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=kinds) or [])

    def choose_folder(self) -> list[str]:
        import webview
        return list(self.window.create_file_dialog(webview.FileDialog.FOLDER) or [])

    def choose_image(self) -> list[str]:
        import webview
        kinds = (f"{text('images')} (*.jpg;*.jpeg;*.png;*.webp;*.bmp)", f"{text('all')} (*.*)")
        return list(self.window.create_file_dialog(webview.FileDialog.OPEN, file_types=kinds) or [])


def dropped_paths(event: dict) -> list[str]:
    """Full paths of the files dropped on the page (the window adds them to what the page knows)."""
    files = ((event or {}).get('dataTransfer') or {}).get('files') or []
    return [f['pywebviewFullPath'] for f in files if isinstance(f, dict) and f.get('pywebviewFullPath')]


_lock = None


def only_instance() -> bool:
    """One PipTV at a time (per data folder). True when this is it. The lock goes away by itself if the
    program dies."""
    global _lock
    if os.name != 'nt':
        return True
    import ctypes
    name = 'PipTV-' + hashlib.sha1(paths.data_dir().lower().encode('utf-8')).hexdigest()[:16]
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    handle = kernel32.CreateMutexW(None, False, name)
    if ctypes.get_last_error() == 183:                                    # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(handle)
        return False
    _lock = handle                                                        # kept for the life of the process
    return True


def show_the_other_one() -> None:
    """PipTV is already open: bring its window to the front (or say so)."""
    import ctypes
    user32 = ctypes.windll.user32
    other = user32.FindWindowW(None, TITLE)
    if other:
        user32.ShowWindow(other, 9)                                       # SW_RESTORE
        user32.SetForegroundWindow(other)
    else:
        user32.MessageBoxW(None, text('already'), TITLE, 0x40)


def announce_the_end() -> None:
    """A batch of conversions ended: a sound, and the taskbar button blinks if the window is not in front."""
    if os.name != 'nt':
        return
    import ctypes
    import winsound
    user32 = ctypes.windll.user32
    window = user32.FindWindowW(None, TITLE)
    if window and user32.GetForegroundWindow() != window:
        user32.FlashWindow(window, True)
    winsound.MessageBeep(winsound.MB_ICONASTERISK)


def run_in_browser(program: Program, control: Control) -> int:
    import webbrowser
    webbrowser.open(control.url)
    print(text('browser'), flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    program.close()
    control.shutdown()
    return 0


def self_test(window, outcome: dict) -> None:
    """Open the real window, look at what it shows, and close it. Used to check an installation."""
    try:
        if not window.events.loaded.wait(30):
            outcome['error'] = 'the page did not load'
            return
        deadline = time.time() + 15
        seen = {}
        while time.time() < deadline:
            raw = window.evaluate_js(
                "JSON.stringify({power: !!document.querySelector('#power'),"
                " nav: document.querySelectorAll('.nav-item').length,"
                " title: (document.querySelector('.hero h2') || {}).textContent || ''})")
            seen = json.loads(raw or '{}')
            if seen.get('power'):
                break
            time.sleep(0.3)
        window.evaluate_js("document.querySelector('[data-view=add]').click()")
        time.sleep(0.8)
        seen['choose_buttons'] = json.loads(window.evaluate_js(
            "JSON.stringify(document.querySelectorAll('.dropzone [data-action=choose]').length)") or '0')
        from webview.dom import _dnd_state
        seen['drop_ready'] = _dnd_state['num_listeners'] > 0
        window.evaluate_js("document.querySelector('.nav-item[data-view=library]').click()")
        time.sleep(0.8)
        seen['library'] = json.loads(window.evaluate_js(
            "JSON.stringify(!!document.querySelector('#covers .way, .tiles, .dropzone'))") or 'false')
        window.evaluate_js("document.querySelector('.nav-item[data-view=home]').click()")
        time.sleep(0.8)                 # the TV's pieces are there (looked at only: no TV is searched for or touched)
        seen['tv'] = json.loads(window.evaluate_js(
            "JSON.stringify(typeof tvModalHtml === 'function' && !!document.querySelector('#card-tv [data-action=tv-modal]'))")
            or 'false')
        outcome.update(seen)
    except Exception as exc:  # noqa: BLE001 - whatever goes wrong is the result of the test
        outcome['error'] = f'{exc.__class__.__name__}: {exc}'
    finally:
        window.destroy()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='piptv app', description='Open the PipTV program.')
    parser.add_argument('--browser', action='store_true', help='show the program in the default browser')
    parser.add_argument('--self-test', action='store_true', help='open the window, check it works and close it')
    args = parser.parse_args(argv)

    if not args.self_test and not only_instance():
        show_the_other_one()
        return 0
    program = Program(persist=not args.self_test, watch_tv=not args.self_test)
    control = Control(program)
    threading.Thread(target=control.serve_forever, name='piptv-control', daemon=True).start()
    try:
        import webview
        from webview.dom import DOMEventHandler
    except ImportError:
        webview = None
    if args.browser or webview is None:
        return run_in_browser(program, control)

    window = webview.create_window(TITLE, control.url, width=1180, height=800, min_size=(980, 660),
                                   background_color='#0a1012')
    program.dialogs = Dialogs(window)
    program.on_finished = announce_the_end

    def on_drop(event):
        picked = dropped_paths(event)
        if picked:
            program.note_drop(picked)       # the page then says where they landed (/api/dropped)

    def on_loaded():
        window.dom.document.events.drop += DOMEventHandler(on_drop, True, False)

    def on_closing():
        return not program.busy() or window.create_confirmation_dialog(TITLE, text('closing'))

    window.events.loaded += on_loaded
    window.events.closing += on_closing
    outcome = {}
    try:
        if args.self_test:
            webview.start(self_test, (window, outcome))
        else:
            webview.start()
    finally:
        program.close()
        control.shutdown()
    if args.self_test:
        ok = all((outcome.get('power'), outcome.get('nav') == 4, outcome.get('choose_buttons') == 2,
                  outcome.get('drop_ready'), outcome.get('library'), outcome.get('tv')))
        print(json.dumps(outcome, ensure_ascii=False))
        return 0 if ok else 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
