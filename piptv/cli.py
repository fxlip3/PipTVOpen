"""PipTV on the command line.

  python -m piptv                                        open the program (its window)
  python -m piptv convert <files or folders> [options]   convert videos for the TV
  python -m piptv serve                                  turn the server on (Ctrl+C turns it off)
  python -m piptv stop | status                          turn it off / is it on?
  python -m piptv tmdb [--redo]                          fetch posters and overviews (needs your TMDB key)
  python -m piptv roku find|install|screenshot|key|press|launch|log|info
  python -m piptv encoders [--refresh]                   which video encoders work on this computer
  python -m piptv info                                   where PipTV keeps its files

Examples:
  python -m piptv convert "D:\\Videos\\Show" --list
  python -m piptv convert movie.mkv --subtitle 2 --quality high
  python -m piptv convert ep01.mkv --duration 60           (quick test: one minute only)
"""
import argparse
import os
import sys
import time

from . import __version__, client, config, converter, encoders, paths
from . import ffmpeg as ff


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    if not argv or argv[0] == 'app':            # no command: the program itself, with its window
        from .app.window import main as open_window
        return open_window(argv[1:])
    p = argparse.ArgumentParser(prog='piptv', description='PipTV: your videos on the TV.')
    p.add_argument('--version', action='version', version=__version__)
    sub = p.add_subparsers(dest='command', required=True)

    c = sub.add_parser('convert', help='convert videos for the TV')
    c.add_argument('inputs', nargs='+')
    c.add_argument('--list', action='store_true', help='only show the tracks, do not convert')
    c.add_argument('--subtitle', help="number of the option shown by --list, 'none' or 'ext' (first external file)")
    c.add_argument('--quality', choices=converter.QUALITIES, default='standard')
    c.add_argument('--encoder', choices=['auto', *encoders.ORDER], default='auto')
    c.add_argument('--resolution', choices=['1080', 'original'], default='1080')
    c.add_argument('--output', default=None, help='folder for the result (default: the first library)')
    c.add_argument('--overwrite', action='store_true')
    c.add_argument('--duration', type=float, default=None, help='convert only the first N seconds (test)')
    c.add_argument('--mode', choices=['auto', 'burn', 'separate'], default='auto',
                   help='auto: burn in only styled/image subtitles; plain SRT stays separate (on/off on the TV)')
    c.add_argument('--languages', default=None, help='preferred subtitle languages, e.g. "pt,en"')
    c.add_argument('--frames-only', action='store_true',
                   help='do not convert: only make the clean frame of the ones already converted')
    c.add_argument('--subtitles-only', action='store_true',
                   help='do not convert: only redo the separate .srt of the ones already converted')
    c.set_defaults(run=cmd_convert)

    s = sub.add_parser('serve', help='turn the server on')
    s.add_argument('--port', type=int, default=None)
    s.add_argument('--library', nargs='+', default=None)
    s.set_defaults(run=cmd_serve)

    sub.add_parser('stop', help='turn the server off').set_defaults(run=cmd_stop)
    sub.add_parser('status', help='is the server on?').set_defaults(run=cmd_status)

    t = sub.add_parser('tmdb', help='fetch posters and overviews from TMDB')
    t.add_argument('--redo', action='store_true', help='download the images again')
    t.set_defaults(run=cmd_tmdb)

    r = sub.add_parser('roku', help='tools for a Roku TV in developer mode')
    r.add_argument('action', choices=['find', 'install', 'screenshot', 'key', 'press', 'launch', 'log', 'info'])
    r.add_argument('args', nargs='*')
    r.add_argument('--video', help='(install) open this file from the library right away, for tests')
    r.set_defaults(run=cmd_roku)

    e = sub.add_parser('encoders', help='which video encoders work on this computer')
    e.add_argument('--refresh', action='store_true', help='test again')
    e.set_defaults(run=cmd_encoders)

    sub.add_parser('info', help='where PipTV keeps its files').set_defaults(run=cmd_info)

    args = p.parse_args(argv)
    return args.run(args) or 0


# ---------------------------------------------------------------- convert

def cmd_convert(a):
    cfg = config.load()
    ffmpeg, ffprobe = ff.find()
    languages = [x.strip().lower()[:2] for x in a.languages.split(',') if x.strip()] if a.languages \
        else config.subtitle_languages(cfg)
    options = converter.Options(a.output or config.libraries(cfg)[0], a.quality, a.encoder, a.resolution,
                                a.overwrite, a.duration, a.mode)
    files = converter.list_videos(a.inputs)
    if not files:
        sys.exit('No video found.')
    encoder = None
    failures = 0
    for n, path in enumerate(files, 1):
        print(f'\n[{n}/{len(files)}] {os.path.basename(path)}')
        try:
            item = converter.probe(path, ffprobe, languages)
        except Exception as exc:  # noqa: BLE001
            print('  ERROR while analysing:', exc)
            failures += 1
            continue
        print(f'  video: {item.video_summary()} · {item.duration_summary()} · audio: {item.audio_summary()}')
        if a.subtitle:
            if a.subtitle == 'none':
                item.choice = 'none'
            elif a.subtitle == 'ext':
                item.choice = next((o.key for o in item.subtitles if o.path), item.choice)
            elif a.subtitle.isdigit() and int(a.subtitle) < len(item.subtitles):
                item.choice = item.subtitles[int(a.subtitle)].key
            else:
                print('  --subtitle is not valid for this file; using the automatic choice')
        for i, o in enumerate(item.subtitles):
            print(f"  {'>' if o.key == item.choice else ' '} {i}: {o.label}")
        if converter.effective_mode(item, options) == 'separate':
            copied = converter.video_compatible(item, options)
            print('  mode: SEPARATE subtitles (.srt, on/off on the TV) · '
                  + ('video copied without re-encoding' if copied else 'video re-encoded'))
        else:
            copied = False
            print('  mode: subtitle BURNED into the video')
        if a.list:
            continue
        base = os.path.splitext(converter.output_path(item, options.output_dir))[0]
        existing = next((base + e for e in ('.mkv', '.mp4') if os.path.exists(base + e)), '')
        if a.subtitles_only:
            if existing:
                folder = os.path.dirname(base)
                for old in os.listdir(folder):      # delete this video's old .srt files before redoing them
                    if old.startswith(os.path.basename(base) + '.') and old.lower().endswith('.srt'):
                        os.remove(os.path.join(folder, old))
                done = converter.extract_subtitles(item, ffmpeg, base)
                print('  subtitles:', ', '.join(os.path.basename(f)[len(os.path.basename(base)) + 1:] for f in done) or 'none')
            else:
                print('  no converted video in the output folder; skipped')
            continue
        if a.frames_only:
            if existing:
                ok = converter.clean_frame(item, ffmpeg, os.path.splitext(existing)[0] + '.jpg')
                print('  clean frame:', 'ok' if ok else 'FAILED')
            else:
                print('  no converted video in the output folder; skipped')
            continue
        if not copied and encoder is None:
            encoder = encoders.resolve(options.encoder, ffmpeg)
            print(f'  encoder: {encoders.NAMES[encoder]}'
                  + ('' if encoder in encoders.CALIBRATED else '  (beta: quality not measured yet)'))

        t0 = time.time()

        def progress(frac, speed, t0=t0):
            spent = time.time() - t0
            left = spent / frac * (1 - frac) if frac > 0.01 else 0
            print(f'\r  {frac * 100:5.1f}%  {speed:>7}  {int(left) // 60}:{int(left) % 60:02d} left   ',
                  end='', flush=True)

        res = converter.convert(item, options, ffmpeg, progress)
        print()
        if res.status == 'ok':
            mb = os.path.getsize(res.message) / 1024 ** 2
            print(f'  OK in {res.seconds / 60:.1f} min · {mb:.0f} MB -> {res.message}')
        elif res.status == 'skipped':
            print('  skipped (' + res.message + ')  use --overwrite to redo it')
        else:
            failures += 1
            print('  ERROR:\n' + res.message)
    if not a.list and client.reload():
        print('\nPipTV updated: just open the app on the TV.')
    return 1 if failures else 0


# ---------------------------------------------------------------- server

def cmd_serve(a):
    from . import server
    if client.is_running():
        print('PipTV is already on.')
        return 0
    server.serve(a.port, a.library, log=lambda s: print(s, flush=True))
    return 0


def cmd_stop(_a):
    if not client.state():
        print('PipTV was already off.')
        return 0
    ok = client.shutdown()
    print('PipTV is off.' if ok else 'Could not turn PipTV off.')
    return 0 if ok else 1


def cmd_status(_a):
    st = client.state()
    print(f"PipTV is ON (port {st.get('port')})." if client.is_running() else 'PipTV is off.')
    return 0


def cmd_tmdb(a):
    from . import tmdb
    total = tmdb.complete(config.libraries(), redo=a.redo)
    print(f'TMDB: {total} image(s) downloaded.')
    return 0


# ---------------------------------------------------------------- roku

def cmd_roku(a):
    from . import roku as roku_mod
    if a.action == 'find':                      # the Roku devices on this network (nothing is changed on them)
        found = roku_mod.discover()
        for d in found:
            print(f"  {d['ip']:<16} {d['name']} ({d['model']}) · developer mode {'on' if d['developer'] else 'off'}")
        if not found:
            print('No Roku found on this network.')
        return 0
    cfg = config.load()
    tv = cfg.get('roku') or {}
    if not tv.get('ip'):
        sys.exit(f'Set the TV in {paths.config_file()}:  "roku": {{"ip": "...", "password": "..."}}')
    roku = roku_mod.Roku(tv['ip'], tv.get('user', 'rokudev'), tv.get('password', ''))
    if a.action == 'install':
        st = client.state()
        app_config = {'server': roku_mod.server_url(roku, st.get('port') or cfg.get('port', 8090)),
                      'key': config.tv_key()}
        if a.video:
            app_config['video'] = roku_mod.quote_video(a.video)
        print(f"Server address in the app: {app_config['server']} (and the TV password)")
        try:
            messages = roku.install(app_config)
        except PermissionError:
            print('  The TV did not accept the developer password. Check "roku" in', paths.config_file())
            return 2
        except OSError as exc:
            print(f'  Could not install ({exc.__class__.__name__}: {exc}). Is the TV on, in developer mode'
                  ' and on the same network? If a video is playing in the PipTV app, leave it and try again.')
            return 2
        for msg in messages or ['(no message)']:
            print(' ', msg)
    elif a.action == 'screenshot':
        out = a.args[0] if a.args else os.path.join(paths.data_dir(), 'tv_screenshot.png')
        data = roku.screenshot()
        if not data:
            print('No screenshot (the developer app has to be open).')
            return 1
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        with open(out, 'wb') as f:
            f.write(data)
        print('Screenshot saved to', out)
    elif a.action == 'key':
        import urllib.error
        for key in a.args:                      # e.g. Home Down Select wait=2 Back
            if key.startswith('wait='):
                time.sleep(float(key.split('=')[1]))
                continue
            try:
                roku.keypress(key)
            except urllib.error.HTTPError as err:
                if err.code != 403:
                    raise
                print('  The TV does not accept remote keys over the network ("Control by mobile apps" is'
                      ' restricted). Use "roku press" instead: it goes through the developer shell.')
                return 2
            time.sleep(0.35)
    elif a.action == 'press':                   # e.g. Down Right*3 Select wait=5 Back
        roku.dev_press(a.args)
    elif a.action == 'launch':
        roku.launch()
    elif a.action == 'log':
        print(roku.console(float(a.args[0]) if a.args else 8))
    elif a.action == 'info':
        for k, v in roku.info().items():
            print(f'{k}: {v}')
    return 0


# ---------------------------------------------------------------- information

def cmd_encoders(a):
    ffmpeg, _ = ff.find()
    available = encoders.detect(ffmpeg, refresh=a.refresh)
    for e in encoders.ORDER:
        note = '' if e in encoders.CALIBRATED else '  (beta: quality not measured yet)'
        print(f"  {'works ' if e in available else 'no    '} {encoders.NAMES[e]}{note if e in available else ''}")
    print('Automatic choice:', encoders.NAMES[encoders.resolve('auto', ffmpeg, available)])
    return 0


def cmd_info(_a):
    cfg = config.load()
    print('PipTV', __version__)
    print('Program:  ', paths.app_dir())
    print('Data:     ', paths.data_dir())
    print('Settings: ', paths.config_file())
    print('Libraries:', ', '.join(config.libraries(cfg)))
    print('Language: ', config.language(cfg), '· subtitles:', ', '.join(config.subtitle_languages(cfg)))
    print('TMDB key: ', 'set' if cfg.get('tmdb_key') else 'not set (TMDB is not used)')
    try:
        print('ffmpeg:   ', ff.find()[0])
    except FileNotFoundError as exc:
        print('ffmpeg:   ', exc)
    return 0


if __name__ == '__main__':
    sys.exit(main())
