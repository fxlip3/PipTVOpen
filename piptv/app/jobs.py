"""The list of videos being added to the library.

Each video is analysed (what it is, what has to be done for the TV to play it, how long it should take),
placed in a group (a movie, a season of a series...) that decides its folder in the library, and then
converted or copied, one at a time. The list survives closing the program.
"""
from __future__ import annotations

import os
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from .. import config, converter, encoders, errors, metadata, naming, paths
from .. import ffmpeg as ff

FINISHED = ('done', 'skipped', 'error')
KINDS = ('movie', 'series', 'other')
OPTION_CHOICES = {
    'quality': converter.QUALITIES,
    'resolution': ('1080', 'original'),
    'mode': ('auto', 'burn', 'separate'),
    'encoder': ('auto', *encoders.ORDER),
}
DEFAULT_OPTIONS = {'quality': 'standard', 'resolution': '1080', 'mode': 'auto', 'encoder': 'auto'}


class Group:
    """Videos that go to the same folder of the library: a movie, or a season of a series."""

    def __init__(self, kind, title, year=None, season=None):
        self.id = uuid.uuid4().hex[:10]
        self.kind, self.title, self.year, self.season = kind, title, year, season
        self.match = {'state': 'off'}       # what TMDB says this title is: off | searching | none | found
        self.no_tmdb = False                # the user does not want TMDB for this title
        self.search_id = 0

    def key(self):
        season = self.season if self.kind == 'series' and self.season not in (None, 1) else None
        return self.kind, self.title.casefold(), self.year if self.kind == 'movie' else None, season


class Job:
    """One video. States: analyzing, ready, waiting, running, paused, done, skipped, error."""

    def __init__(self, path, group):
        self.id = uuid.uuid4().hex[:10]
        self.path, self.group = path, group
        self.state = 'analyzing'
        self.item = None            # converter.MediaItem
        self.plan = None            # converter.Plan
        self.choice = None          # subtitle picked by the user (None = automatic)
        self.redo = False           # convert again even though the result is already in the library
        self.exists = False
        self.output = ''
        self.progress = 0.0
        self.speed = ''
        self.started = 0.0
        self.paused_for = 0.0
        self.took = 0.0
        self.size = 0
        self.error = None           # {'code', 'detail'}
        self.note = ''
        self.removed = False


class Jobs:
    def __init__(self, root, language='en', subtitle_languages=('en',), on_added=None, on_finished=None,
                 persist=True):
        self.root = root
        self.language = language
        self.subtitle_languages = list(subtitle_languages)
        self.on_added, self.on_finished = on_added, on_finished
        self.matcher = None                 # (kind, title, year) -> TMDB candidates, or None when not in use
        self.persist = persist
        self.lock = threading.RLock()
        self.jobs, self.groups = [], []
        cfg = config.load()
        self.options = dict(DEFAULT_OPTIONS)
        self.options.update({k: v for k, v in (cfg.get('convert') or {}).items()
                             if k in OPTION_CHOICES and v in OPTION_CHOICES[k]})
        self.speeds = dict(cfg.get('speeds') or {})
        self.running = self.paused = False
        self.finished = False               # the last run reached the end (for the "all done" message)
        self.tools = None                   # (ffmpeg, ffprobe)
        self.tools_error = False
        self.available = None               # encoders that work on this computer
        self.encoder = None                 # the one in use
        self.revision = 0
        self._stopping = False
        self._proc = self._current = self._worker = None
        self._paused_at = 0.0
        self._cancel = threading.Event()
        self._gate = threading.Event()
        self._gate.set()
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix='piptv-analysis')
        self._prepare = self._pool.submit(self._find_tools)
        if persist:
            self._restore()

    # ------------------------------------------------------------ tools
    def _find_tools(self):
        try:
            self.tools = ff.find()
        except FileNotFoundError:
            self.tools_error = True
            return
        self.available = encoders.detect(self.tools[0])
        self.encoder = encoders.resolve(self.options['encoder'], self.tools[0], self.available)
        self._changed()

    def _tools_ready(self):
        self._prepare.result()
        if self.tools is None:
            raise FileNotFoundError('ffmpeg')
        return self.tools

    # ------------------------------------------------------------ bookkeeping
    def _changed(self, save=False):
        with self.lock:
            self.revision += 1
            if save and self.persist:
                pending = [{'path': j.path, 'choice': j.choice, 'redo': j.redo,
                            'group': {'kind': j.group.kind, 'title': j.group.title, 'year': j.group.year,
                                      'season': j.group.season}}
                           for j in self.jobs if j.state not in FINISHED]
                config.write_json(self._file(), {'jobs': pending})

    @staticmethod
    def _file():
        return os.path.join(paths.data_dir(), 'queue.json')

    def _restore(self):
        saved = config.read_json(self._file()).get('jobs') or []
        for entry in saved:
            path, g = entry.get('path') or '', entry.get('group') or {}
            if not os.path.isfile(path) or g.get('kind') not in KINDS or not g.get('title'):
                continue
            job = self._new_job(path, Group(g['kind'], g['title'], g.get('year'), g.get('season')))
            job.choice, job.redo = entry.get('choice'), bool(entry.get('redo'))
        self._changed()

    def folder(self, group: Group) -> str:
        return naming.destination(self.root, group.kind, group.title, group.year, group.season, self.language)

    def _job(self, job_id) -> Job | None:
        return next((j for j in self.jobs if j.id == job_id), None)

    def _group_like(self, wanted: Group) -> Group:
        """The group already on the list that goes to the same folder, or the new one."""
        active = {j.group.id for j in self.jobs if j.state not in FINISHED}
        for g in self.groups:
            if g.id in active and g.key() == wanted.key():
                return g
        self.groups.append(wanted)
        self._look_up(wanted)
        return wanted

    # ------------------------------------------------------------ "is it this one?"
    def _look_up(self, group: Group):
        """Ask TMDB which title this is. The answer shows in the group for the user to confirm or correct."""
        group.search_id += 1
        if self.matcher is None or group.kind == 'other' or group.no_tmdb:
            group.match = {'state': 'off'}
            return
        group.match = {'state': 'searching'}
        self._pool.submit(self._search, group, group.search_id)

    def _search(self, group: Group, search_id: int):
        try:
            found = self.matcher(group.kind, group.title, group.year)
        except Exception:  # noqa: BLE001 - whatever went wrong, the video can still be added
            found = None
        with self.lock:
            if group.search_id != search_id:        # the name changed meanwhile
                return
            if found is None:
                group.match = {'state': 'off'}
            elif not found:
                group.match = {'state': 'none'}
            else:
                group.match = {'state': 'found', 'pick': found[0], 'others': found[1:6], 'confirmed': False}
            self._changed()

    def refresh_matches(self):
        """TMDB was turned on or off: look the groups up again (what the user confirmed stays)."""
        with self.lock:
            for group in self.groups:
                if not group.match.get('confirmed'):
                    self._look_up(group)
            self._changed()

    def _new_job(self, path, group) -> Job:
        job = Job(path, self._group_like(group))
        self.jobs.append(job)
        self._pool.submit(self._analyze, job)
        return job

    def _drop_empty_groups(self):
        used = {j.group.id for j in self.jobs}
        self.groups = [g for g in self.groups if g.id in used]

    # ------------------------------------------------------------ adding and analysing
    def add(self, paths) -> dict:
        """Add files and folders. Videos already on the list (and the [TV] results themselves) are left out."""
        files = converter.list_videos(paths or [])
        with self.lock:
            if self.jobs and all(j.state in FINISHED for j in self.jobs):
                self.jobs, self.groups, self.finished = [], [], False        # a new batch starts clean
            listed = {os.path.normcase(j.path) for j in self.jobs if j.state not in FINISHED}
            added = 0
            for path in files:
                if os.path.normcase(path) in listed:
                    continue
                g = naming.guess(path)
                self._new_job(path, Group(g.kind, g.title, g.year, g.season))
                added += 1
            self._changed(save=True)
        return {'added': added, 'found': len(files)}

    def _analyze(self, job: Job):
        try:
            _, ffprobe = self._tools_ready()
            item = converter.probe(job.path, ffprobe, self.subtitle_languages)
        except FileNotFoundError:
            failure = {'code': 'ffmpeg_missing', 'detail': ''}
        except Exception as exc:  # noqa: BLE001 - whatever ffprobe says goes to the user as a cause
            failure = errors.explain(str(exc))
            if failure['code'] == 'unknown':
                failure['code'] = 'analysis_failed'
        else:
            failure = None
        with self.lock:
            if failure:
                job.state, job.error = 'error', failure
            else:
                job.item = item
                if job.choice and item.option(job.choice):
                    item.choice = job.choice
                self._replan(job)
                if job.state == 'analyzing':
                    job.state = 'ready'
            self._changed()

    def _options(self, job: Job) -> converter.Options:
        o = self.options
        return converter.Options(self.folder(job.group), o['quality'], self.encoder or 'cpu', o['resolution'],
                                 overwrite=True, mode=o['mode'])

    def _replan(self, job: Job):
        if job.item is None:
            return
        options = self._options(job)
        job.plan = converter.plan(job.item, options, self.encoder or 'cpu', self.speeds)
        if job.state not in ('done', 'running', 'paused'):
            job.output = converter.output_path(job.item, options.output_dir)
            base = os.path.splitext(job.output)[0]
            job.exists = any(os.path.exists(base + ext) for ext in ('.mp4', '.mkv'))

    # ------------------------------------------------------------ what the user changes
    def set_item(self, id, subtitle=None, redo=None) -> bool:  # noqa: A002 - "id" is the name the interface uses
        with self.lock:
            job = self._job(id)
            if job is None or job.item is None or job.state not in ('ready', 'waiting'):
                return False
            if subtitle is not None and job.item.option(subtitle):
                job.choice = job.item.choice = subtitle
            if redo is not None:
                job.redo = bool(redo)
            self._replan(job)
            self._changed(save=True)
        return True

    def set_group(self, id, kind=None, title=None, year=None, season=None, match=None, tmdb=None) -> bool:  # noqa: A002
        """Change where a group goes. `year` and `season`: a number, or '' to clear.
        `match`: id of the TMDB entry the user says it is. `tmdb`: False = do not look this title up."""
        with self.lock:
            group = next((g for g in self.groups if g.id == id), None)
            if group is None:
                return False
            before = (group.kind, group.title, group.year)
            if kind in KINDS:
                group.kind = kind
            if title is not None and str(title).strip():
                group.title = str(title).strip()
            for name, value, top in (('year', year, 2200), ('season', season, 99)):
                if value is None:
                    continue
                text = str(value).strip()
                if text == '':
                    setattr(group, name, None)
                elif text.isdigit() and int(text) <= top:
                    setattr(group, name, int(text))
            if tmdb is not None:
                group.no_tmdb = not tmdb
            if (group.kind, group.title, group.year) != before or tmdb is not None:
                self._look_up(group)
            if match is not None and group.match.get('state') == 'found':
                options = [group.match['pick'], *group.match.get('others', [])]
                pick = next((o for o in options if str(o['id']) == str(match)), None)
                if pick:
                    group.match = {'state': 'found', 'pick': pick, 'confirmed': True,
                                   'others': [o for o in options if o is not pick]}
            for job in self.jobs:
                if job.group is group:
                    self._replan(job)
            self._changed(save=True)
        return True

    def set_options(self, **changes) -> bool:
        with self.lock:
            for key, value in changes.items():
                if key in OPTION_CHOICES and value in OPTION_CHOICES[key]:
                    self.options[key] = value
            config.update(convert=dict(self.options))
            if self.tools and not self.running:
                self.encoder = encoders.resolve(self.options['encoder'], self.tools[0], self.available)
            for job in self.jobs:
                if job.state in ('ready', 'waiting'):
                    self._replan(job)
            self._changed()
        return True

    def set_root(self, root, language=None, subtitle_languages=None):
        with self.lock:
            self.root = root
            self.language = language or self.language
            if subtitle_languages:
                self.subtitle_languages = list(subtitle_languages)
            for job in self.jobs:
                self._replan(job)
            self._changed()

    def remove(self, id) -> bool:  # noqa: A002
        with self.lock:
            job = self._job(id)
            if job is None:
                return False
            if job is self._current:
                job.removed = True
                self._kill_current()
            else:
                self.jobs.remove(job)
            self._drop_empty_groups()
            self._changed(save=True)
        return True

    def clear(self, all=False) -> bool:  # noqa: A002
        """Take the finished videos off the list (`all`: everything that is not being converted right now)."""
        with self.lock:
            keep = ('running', 'paused') if all else ('analyzing', 'ready', 'waiting', 'running', 'paused')
            if all and self.running:
                for job in self.jobs:
                    if job.state == 'waiting':
                        job.state = 'ready'
            self.jobs = [j for j in self.jobs if j.state in keep]
            self.finished = False
            self._drop_empty_groups()
            self._changed(save=True)
        return True

    # ------------------------------------------------------------ running
    def start(self) -> bool:
        with self.lock:
            for job in self.jobs:
                if job.state == 'ready':
                    job.state = 'skipped' if (job.exists and not job.redo) else 'waiting'
            if self.running or not any(j.state == 'waiting' for j in self.jobs):
                self._changed()
                return False
            self.running, self.paused, self.finished, self._stopping = True, False, False, False
            self._gate.set()
            self._worker = threading.Thread(target=self._work, name='piptv-convert', daemon=True)
            self._worker.start()
            self._changed()
        return True

    def pause(self) -> bool:
        with self.lock:
            if not self.running or self.paused:
                return False
            self.paused = True
            self._paused_at = time.time()
            self._gate.clear()
            if self._proc is not None and self._current is not None and ff.suspend(self._proc):
                self._current.state = 'paused'
            self._changed()
        return True

    def resume(self) -> bool:
        with self.lock:
            if not self.paused:
                return False
            self.paused = False
            if self._current is not None:
                self._current.paused_for += time.time() - self._paused_at
                if self._proc is not None:
                    ff.resume(self._proc)
                if self._current.state == 'paused':
                    self._current.state = 'running'
            self._gate.set()
            self._changed()
        return True

    def stop(self) -> bool:
        """Stop now. The video being converted starts over next time; nothing else is lost."""
        with self.lock:
            if not self.running:
                return False
            self._stopping = True
            for job in self.jobs:
                if job.state == 'waiting':
                    job.state = 'ready'
            self._kill_current()
            self.paused = False
            self._gate.set()
            self._changed()
        return True

    def _kill_current(self):
        self._cancel.set()
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()                 # works on a paused (frozen) process too
            except OSError:
                pass

    def _work(self):
        try:
            while True:
                self._gate.wait()
                with self.lock:
                    job = None if self._stopping else next((j for j in self.jobs if j.state == 'waiting'), None)
                    if job is None:
                        break
                    job.state, job.progress, job.speed, job.note = 'running', 0.0, '', ''
                    job.started, job.paused_for = time.time(), 0.0
                    self._current, self._cancel = job, threading.Event()
                    self._changed()
                self._run(job)
        finally:
            with self.lock:
                reached_end = not self._stopping and any(j.state == 'done' for j in self.jobs)
                self.running = self.paused = self._stopping = False
                self._current = self._proc = None
                self.finished = reached_end and all(j.state in FINISHED for j in self.jobs)
                self._changed(save=True)
            if self.on_finished:
                self.on_finished(self.finished)

    def _on_start(self, proc):
        with self.lock:
            self._proc = proc
            if self._cancel.is_set():       # stopped while ffmpeg was starting
                self._kill_current()
            elif self.paused and self._current is not None and ff.suspend(proc):
                self._current.state = 'paused'      # paused while ffmpeg was starting

    def _run(self, job: Job):
        ffmpeg = self.tools[0]
        options = self._options(job)
        plan = job.plan

        def progress(fraction, speed):
            job.progress, job.speed = fraction, speed
            self.revision += 1

        result = converter.convert(job.item, options, ffmpeg, progress, self._cancel, self._on_start)
        if result.status == 'error' and options.encoder != 'cpu' and plan.video == 'convert' \
                and errors.explain(result.message)['code'] == 'encoder_failed':
            # The graphics card refused this one: do it with the processor, and keep doing so in this run.
            with self.lock:
                self.encoder, job.note, job.progress, self._proc = 'cpu', 'cpu_fallback', 0.0, None
                options = self._options(job)
                plan = converter.plan(job.item, options, 'cpu', self.speeds)
                self._changed()
            result = converter.convert(job.item, options, ffmpeg, progress, self._cancel, self._on_start)
        with self.lock:
            self._proc = None
            if job.removed:
                if job in self.jobs:
                    self.jobs.remove(job)
                self._drop_empty_groups()
            elif result.status == 'ok':
                job.state, job.progress, job.output = 'done', 1.0, result.message
                job.took = max(result.seconds - job.paused_for, 0.0)
                try:
                    job.size = os.path.getsize(result.message)
                except OSError:
                    job.size = 0
                self._learn(job, plan)
            elif result.status == 'cancelled':
                job.state, job.progress = 'ready', 0.0
            elif result.status == 'skipped':
                job.state = 'skipped'
            else:
                job.state, job.error = 'error', errors.explain(result.message)
            self._changed(save=True)
        if job.state == 'done':
            self._after(job)        # outside the lock: it copies files and may wait for TMDB to let go of the folder
            if self.on_added:
                self.on_added(job.output)

    def _learn(self, job: Job, plan):
        """Remember how fast this kind of conversion really is here, for better estimates."""
        if job.took < 3 or not job.item.duration or not plan.speed_key:
            return
        actual = job.item.duration / job.took
        old = self.speeds.get(plan.speed_key)
        self.speeds[plan.speed_key] = round(old * 0.6 + actual * 0.4 if old else actual, 2)
        if plan.video == 'convert' and plan.size and job.size:
            key = f"size:{self.options['quality']}"
            old = self.speeds.get(key)
            ratio = min(max(job.size / (plan.size / (old or 1.0)), 0.2), 3.0)
            self.speeds[key] = round(old * 0.6 + ratio * 0.4 if old else ratio, 3)
        config.update(speeds=dict(self.speeds))

    def _after(self, job: Job):
        """A video reached the library: note in its title's folder what was decided about TMDB, and bring
        along the .nfo files and pictures a Kodi/Jellyfin collection keeps next to the original."""
        group = job.group
        title_folder = naming.destination(self.root, group.kind, group.title, group.year, None, self.language)
        try:
            with metadata.lock(title_folder):
                info = metadata.read_info(title_folder)
                pick = group.match.get('pick') if group.match.get('state') == 'found' else None
                confirmed = bool(group.match.get('confirmed'))
                if group.kind == 'other' or group.no_tmdb:      # not looked up on TMDB: say so, once
                    if 'tmdb' not in info:
                        info['tmdb'] = False
                        metadata.write_info(title_folder, info)
                elif pick and (confirmed or not info.get('tmdb')):
                    wanted = {'kind': pick['kind'], 'id': pick['id']}
                    if not confirmed:
                        wanted['auto'] = True                   # a guess the user did not look at
                    if info.get('tmdb') != wanted:
                        info['tmdb'] = wanted
                        metadata.write_info(title_folder, info)
            metadata.carry_over(job.path, job.output, group.kind, title_folder)
        except OSError:
            pass                                            # the video is there; the extras are a bonus

    def close(self):
        """Stop everything and wait for the half-made file to be cleaned up."""
        with self.lock:
            self._stopping = True
            self._kill_current()
            self._gate.set()
            worker = self._worker
        if worker is not None and worker is not threading.current_thread():
            worker.join(10)
        self._pool.shutdown(wait=False, cancel_futures=True)

    # ------------------------------------------------------------ for the window
    def busy(self) -> bool:
        return self.running and not self.paused

    def _free_space(self):
        folder = self.root
        while folder and not os.path.isdir(folder):
            parent = os.path.dirname(folder)
            if parent == folder:
                return None
            folder = parent
        try:
            return shutil.disk_usage(folder).free
        except OSError:
            return None

    def snapshot(self) -> dict:
        with self.lock:
            groups, seconds, size, pending = [], 0.0, 0, 0
            for group in self.groups:
                jobs = [self._job_view(j) for j in self.jobs if j.group is group]
                if jobs:
                    groups.append({'id': group.id, 'kind': group.kind, 'title': group.title, 'year': group.year,
                                   'season': group.season, 'folder': self.folder(group), 'jobs': jobs,
                                   'match': dict(group.match, no_tmdb=group.no_tmdb)})
            for job in self.jobs:
                will_run = job.state in ('waiting', 'running', 'paused') or \
                    (job.state == 'ready' and not (job.exists and not job.redo))
                if will_run and job.plan:
                    left = 1 - job.progress if job.state in ('running', 'paused') else 1
                    seconds += job.plan.seconds * left
                    size += int(job.plan.size * left)
                    pending += 1
            free = self._free_space()
            states = [j.state for j in self.jobs]
            return {
                'revision': self.revision, 'running': self.running, 'paused': self.paused,
                'finished': self.finished, 'options': dict(self.options), 'groups': groups,
                'count': len(self.jobs), 'pending': pending, 'analyzing': states.count('analyzing'),
                'done': states.count('done'), 'failed': states.count('error'), 'skipped': states.count('skipped'),
                'seconds': round(seconds), 'size': size, 'free': free,
                'enough_space': free is None or size * 1.05 < free,
                'ffmpeg_missing': self.tools_error,
                'encoder': self.encoder, 'encoders': list(self.available or []),
            }

    def _job_view(self, job: Job) -> dict:
        view = {'id': job.id, 'name': os.path.basename(job.path), 'path': job.path, 'state': job.state,
                'progress': round(job.progress, 4), 'speed': job.speed, 'note': job.note,
                'exists': job.exists, 'redo': job.redo, 'output': job.output, 'error': job.error,
                'took': round(job.took), 'size': job.size}
        if job.state in ('running', 'paused') and job.progress > 0.02:
            spent = time.time() - job.started - job.paused_for - (time.time() - self._paused_at if self.paused else 0)
            view['left'] = round(max(spent, 0) / job.progress * (1 - job.progress))
        if job.item is not None:
            item = job.item
            view.update(video=item.video_summary(), duration=round(item.duration), audio=item.audio_summary(),
                        choice=item.choice,
                        subtitles=[{'key': o.key, 'kind': o.kind, 'language': o.language, 'title': o.title,
                                    'codec': o.codec, 'default': o.default, 'forced': o.forced,
                                    'file': os.path.basename(o.path) if o.path else ''}
                                   for o in item.subtitles])
        if job.plan is not None:
            p = job.plan
            view['plan'] = {'video': p.video, 'subtitles': p.subtitles, 'container': p.container,
                            'reasons': p.reasons, 'seconds': round(p.seconds), 'size': p.size}
        return view
