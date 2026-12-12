"""The "problem report": what someone helping needs to know, as text the user copies into a request for help.

It is meant to be pasted in public, so it carries no names of videos, no addresses, no passwords, no keys and
no folder of the user: counts, versions, states and codes only. Log lines that may name a title are left out;
the others have addresses and folders masked.
"""
import os
import platform
import re
import sys

from . import __version__, config
from . import ffmpeg as ff

# log lines that never name a video: requests of the TV, and the program's own short notices
SAFE_LINES = re.compile(r'^\d\d:\d\d:\d\d (\[|PipTV is|could not|TMDB not available|the TV app will not|not a usable)')


def scrub(text: str) -> str:
    """The same text without addresses and without folders."""
    text = re.sub(r'/k/[^/\s"]+', '/k/***', text)                            # the TV password, if any
    text = re.sub(r'(?:[A-Za-z]:[\\/]|\\\\)[^\n]*', '<path>', text)          # a Windows path: the rest of the line
                                                                              # (a name may have quotes: "Ana's Birthday")
    text = re.sub(r'\b\d{1,3}(?:\.\d{1,3}){3}\b', '<address>', text)
    name = os.path.basename(os.path.expanduser('~'))
    return text.replace(name, '<user>') if len(name) > 2 else text


def build(program) -> str:
    """The report of this program, right now."""
    cfg = program.cfg
    view = program.snapshot()
    server, library, tv, jobs = view['server'], view['library'], view['tv'], view['jobs']
    try:
        ffmpeg = 'found' if ff.find()[0] else 'missing'
    except FileNotFoundError:
        ffmpeg = 'missing'
    lines = [
        f'PipTV {__version__} - problem report',
        f'System: {platform.platform()} | Python {sys.version.split()[0]} | language {config.language(cfg)}',
        f"ffmpeg: {ffmpeg} | converts with: {', '.join(view['encoders']['available']) or 'nothing'}"
        f" (chosen: {view['encoders']['chosen'] or '-'})",
        f"Server: {'on' if server['on'] else 'off'} | port {server['port']} (usual {server['wanted']})"
        + (f" | error: {scrub(str(server['error']))}" if server['error'] else '')
        + (' | a TV is watching' if server['watching'] else '') + f" | devices heard lately: {len(server['seen'])}",
        ('Library: not read yet' if library['titles'] is None else
         f"Library: {library['titles']} title(s), {library['videos']} video(s)") + f" | covers: {cfg.get('covers') or 'not chosen'}"
        f" | TMDB key: {'yes' if cfg.get('tmdb_key') else 'no'}",
    ]
    if tv.get('state') == 'ok':
        lines.append(f"TV: answers | model {tv.get('model') or '?'} | {tv.get('power') or '?'} | control by apps: "
                     f"{tv.get('ecp') or '?'} | developer mode: {tv.get('developer')} | PipTV app: {tv.get('app')} "
                     f"{tv.get('app_version') or ''} (this program brings {tv.get('bundled') or '?'}) | "
                     f"password saved: {bool(tv.get('has_password'))}"
                     + (' | another developer app is installed' if tv.get('other_app') else ''))
    else:
        lines.append(f"TV: {tv.get('state', 'none')}")
    if view['tv_message']:
        lines.append(f"Last thing asked to the TV: {view['tv_message'].get('code')}")
    found = view['diagnosis'].get('findings') or []
    if found:
        lines.append('Connection check: ' + ', '.join(
            f"{f['code']}={f['level']}" + ('(public network)' if f.get('public') else '') for f in found))
    else:
        lines.append('Connection check: not run')
    failed = sorted({(job.get('error') or {}).get('code', 'unknown') for group in jobs['groups'] for job in group['jobs']
                     if job['state'] == 'error'})
    lines.append(f"Videos being added: {jobs['count']} | done {jobs['done']} | failed {jobs['failed']}"
                 + (f" ({', '.join(failed)})" if failed else ''))
    recent = [scrub(line) for line in list(program.log_lines)[-60:] if SAFE_LINES.match(line)][-25:]
    lines.append('Last notices:' if recent else 'Last notices: none')
    lines += ['  ' + line for line in recent]
    return '\n'.join(lines)
