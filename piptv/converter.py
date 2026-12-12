"""The PipTV converter.

Makes a file the Roku plays directly, with no conversion at watch time: H.264 8-bit video, compatible
audio tracks and chapters, in MP4 (or MKV when there is more than one audio track, because the Roku
only switches audio in MKV).

Subtitles go one of two ways:
  burn      drawn into the picture. For styled subtitles (ASS with signs/typesetting) and image
            subtitles (PGS/VobSub), which the Roku cannot render.
  separate  saved as .srt files next to the video; turned on and off on the TV. The video is copied
            untouched when the Roku can already play it.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass

from . import encoders, langs, metadata, srt
from . import ffmpeg as ff

VIDEO_EXTENSIONS = {'.mkv', '.mp4', '.m4v', '.avi', '.mov', '.webm', '.ts', '.m2ts', '.wmv'}
SUBTITLE_EXTENSIONS = {'.ass', '.ssa', '.srt', '.vtt'}
OUTPUT_SUFFIX = ' [TV]'
PARTIAL_SUFFIX = '.partial'

ASS_CODECS = {'ass', 'ssa'}
TEXT_CODECS = {'subrip', 'srt', 'mov_text', 'webvtt', 'text'}
IMAGE_CODECS = {'hdmv_pgs_subtitle', 'dvd_subtitle', 'dvb_subtitle', 'xsub'}
CODEC_NAMES = {'ass': 'ASS', 'ssa': 'SSA', 'subrip': 'SRT', 'srt': 'SRT', 'mov_text': 'MP4 text',
               'webvtt': 'VTT', 'text': 'text', 'hdmv_pgs_subtitle': 'PGS/image',
               'dvd_subtitle': 'VobSub/image', 'dvb_subtitle': 'DVB/image', 'xsub': 'XSUB/image'}

# Audio the Roku plays: copied without loss. Everything else becomes AAC.
AUDIO_COPY = {'aac', 'ac3', 'eac3', 'mp3'}

QUALITIES = tuple(encoders.QUALITY)

# Look of burned-in SRT/VTT subtitles (ASS subtitles keep their own style).
SRT_STYLE = ("FontName=Arial,Fontsize=16,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
             "BackColour=&H80000000,BorderStyle=1,Outline=1.2,Shadow=0.6,MarginV=18")

HDR_FILTERS = ['zscale=t=linear:npl=100', 'format=gbrpf32le', 'zscale=p=bt709',
               'tonemap=tonemap=hable:desat=0', 'zscale=t=bt709:m=bt709:r=tv']


# ---------------------------------------------------------------- data

@dataclass
class SubtitleOption:
    key: str                   # 'none' | 's:<stream index>' | 'ext:<path>'
    label: str
    kind: str = ''             # 'ass' | 'text' | 'image'
    index: int = -1            # absolute index of the stream in the file
    path: str = ''             # external subtitle file
    preferred: bool = False    # in one of the user's languages
    default: bool = False
    forced: bool = False
    language: str = ''
    title: str = ''            # the track's own name, when it has one
    codec: str = ''


@dataclass
class MediaItem:
    path: str
    duration: float
    video: dict
    audio: list
    subtitles: list
    attachments: list          # stream numbers of the attached files (fonts)
    choice: str = 'none'

    @property
    def name(self) -> str:
        return os.path.basename(self.path)

    def option(self, key: str | None = None) -> SubtitleOption | None:
        key = key or self.choice
        return next((o for o in self.subtitles if o.key == key), None)

    @property
    def hdr(self) -> bool:
        return self.video.get('color_transfer', '') in ('smpte2084', 'arib-std-b67')

    def video_summary(self) -> str:
        v = self.video
        bits = '10-bit ' if '10' in v.get('pix_fmt', '') or '12' in v.get('pix_fmt', '') else ''
        text = f"{v.get('width')}×{v.get('height')} {bits}{(v.get('codec_name') or '').upper()}"
        return text + (' HDR' if self.hdr else '')

    def audio_summary(self) -> str:
        parts = []
        for a in self.audio:
            codec = (a.get('codec_name') or '?')
            parts.append(codec.upper() if codec in AUDIO_COPY else f'{codec.upper()}→AAC')
        return ' + '.join(parts) or 'no audio'

    def duration_summary(self) -> str:
        s = int(self.duration)
        return f'{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}' if s >= 3600 else f'{s // 60}:{s % 60:02d}'


@dataclass
class Options:
    output_dir: str
    quality: str = 'standard'            # high | standard | compact
    encoder: str = 'auto'                # auto | nvenc | amf | qsv | cpu
    resolution: str = '1080'             # 1080 | original
    overwrite: bool = False
    test_duration: float | None = None   # convert only the first N seconds
    mode: str = 'auto'                   # auto | burn | separate


@dataclass
class Result:
    status: str                    # ok | skipped | error | cancelled
    message: str = ''
    seconds: float = 0.0


# ---------------------------------------------------------------- analysis

def list_videos(inputs) -> list[str]:
    """Expand folders (recursively) and keep the videos. Skips the ones already converted ([TV])."""
    found = []
    for entry in inputs:
        entry = os.path.abspath(entry)
        if os.path.isdir(entry):
            for root, _, files in os.walk(entry):
                found += [os.path.join(root, f) for f in sorted(files)]
        elif os.path.isfile(entry):
            found.append(entry)
    seen, result = set(), []
    for path in found:
        base, ext = os.path.splitext(path)
        if ext.lower() not in VIDEO_EXTENSIONS or base.endswith(OUTPUT_SUFFIX) or path in seen:
            continue
        seen.add(path)
        result.append(path)
    return result


def _external_subtitles(path: str, languages) -> list[SubtitleOption]:
    """Subtitle files in the same folder whose name starts with the video's name (Film.pt-BR.srt)."""
    folder, file = os.path.split(path)
    stem = os.path.splitext(file)[0].lower()
    wanted = {langs.iso3(c) for c in languages}
    result = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return result
    for n in names:
        base, ext = os.path.splitext(n)
        if ext.lower() not in SUBTITLE_EXTENSIONS or not base.lower().startswith(stem):
            continue
        full = os.path.join(folder, n)
        kind = 'ass' if ext.lower() in ('.ass', '.ssa') else 'text'
        if kind == 'ass' and ass_is_plain(_ass_text_of_file(full)):
            kind = 'text'                   # only dialogue: it can stay separate, on/off on the TV
        language = langs.detect(base[len(stem):], languages) or srt.guess_language(full)
        result.append(SubtitleOption('ext:' + full, f'File: {n}', kind, path=full,
                                     preferred=language in wanted, language=language))
    return result


# ---------------------------------------------------------------- ASS: styled or plain?

# Inside {...}, what a plain subtitle uses: italic, bold, underline, strike-out, line breaks, going back to the
# style, top/bottom placement. Anything else (positions, colours, fonts, fades, karaoke, drawings...) is styling.
_PLAIN_TAG = re.compile(r'\\(?:[ibus]\d*|[Nnh]|an?\d+|r[^\\}]*)')
ASS_SAMPLE_SECONDS = 600            # the first ten minutes tell: openings, signs and karaoke come early
PLAIN_ASS_MAX_STYLES = 3            # Default, an italic and a top one, say; typeset episodes use many


def ass_is_plain(text: str) -> bool:
    """Is this ASS subtitle only dialogue (it can go separate, as SRT, losing nothing that matters)?

    Not plain: an override tag other than italic/bold/underline/line breaks/top-bottom placement, a drawing,
    an Effect (karaoke, scrolling), or more than PLAIN_ASS_MAX_STYLES styles in use. No dialogue at all: not
    plain either (nothing to judge by; burning it is the safe choice).
    """
    styles, lines = set(), 0
    in_events, fields = False, []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith('['):
            in_events = line.lower() == '[events]'
            continue
        if not in_events:
            continue
        if line.lower().startswith('format:'):
            fields = [f.strip().lower() for f in line.split(':', 1)[1].split(',')]
            continue
        if not line.lower().startswith('dialogue:') or 'text' not in fields:
            continue
        values = line.split(':', 1)[1].split(',', len(fields) - 1)
        if len(values) < len(fields):
            continue
        event = dict(zip(fields, values, strict=False))
        lines += 1
        styles.add(event.get('style', '').strip().lower())
        if event.get('effect', '').strip():
            return False
        for block in re.findall(r'\{([^}]*)\}', event['text']):
            if '\\' in block and _PLAIN_TAG.sub('', block).count('\\'):
                return False
    return lines > 0 and len(styles) <= PLAIN_ASS_MAX_STYLES


def _ass_text_of_file(path: str) -> str:
    try:
        with open(path, 'rb') as f:
            raw = f.read()
    except OSError:
        return ''
    try:
        return raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        return raw.decode('cp1252', errors='replace')


def _ass_text_of_stream(path: str, index: int, ffmpeg: str | None) -> str:
    """The first ASS_SAMPLE_SECONDS of an ASS track of the video, as text ('' if it cannot be read)."""
    if not ffmpeg:
        return ''
    r = ff.run([ffmpeg, '-v', 'error', '-t', str(ASS_SAMPLE_SECONDS), '-i', path, '-map', f'0:{int(index)}',
                '-c:s', 'copy', '-f', 'ass', '-'])
    return r.stdout if r.returncode == 0 else ''


def _ffmpeg_beside(ffprobe: str) -> str | None:
    """ffmpeg sits next to ffprobe (the bundled one, winget, Chocolatey, Scoop...)."""
    folder, name = os.path.split(ffprobe)
    candidate = os.path.join(folder, name.lower().replace('ffprobe', 'ffmpeg'))
    if folder and os.path.exists(candidate):
        return candidate
    try:
        return ff.find()[0]
    except FileNotFoundError:
        return None                         # the track then counts as styled: burned, as before


def choose_default(options: list[SubtitleOption]) -> str:
    """Priority: external file in the user's language > track in the user's language > external file >
    default track > first track."""
    real = [o for o in options if o.key != 'none']
    groups = ([o for o in real if o.preferred and o.key.startswith('ext:')],
              [o for o in real if o.preferred],
              [o for o in real if o.key.startswith('ext:')],
              [o for o in real if o.default],
              real)
    for group in groups:
        if group:
            return sorted(group, key=lambda o: (o.forced, not o.default))[0].key
    return 'none'


def probe(path: str, ffprobe: str, languages=('pt',)) -> MediaItem:
    """Read a video's streams. `languages` are the user's subtitle languages, most wanted first."""
    r = ff.run([ffprobe, '-v', 'error', '-print_format', 'json', '-show_streams', '-show_format', path])
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or 'ffprobe failed')
    data = json.loads(r.stdout)
    streams = data.get('streams', [])
    video = next((s for s in streams if s.get('codec_type') == 'video'
                  and not s.get('disposition', {}).get('attached_pic')), None)
    if video is None:
        raise RuntimeError('the file has no video stream')
    subtitles = [SubtitleOption('none', 'No subtitles')]
    ffmpeg = None                           # looked for only when there is an ASS track to read
    for s in streams:
        if s.get('codec_type') != 'subtitle':
            continue
        codec = s.get('codec_name', '')
        kind = 'ass' if codec in ASS_CODECS else 'text' if codec in TEXT_CODECS else 'image' if codec in IMAGE_CODECS else ''
        if not kind:
            continue
        if kind == 'ass':
            if ffmpeg is None:
                ffmpeg = _ffmpeg_beside(ffprobe)
            if ass_is_plain(_ass_text_of_stream(path, s['index'], ffmpeg)):
                kind = 'text'               # only dialogue: it can stay separate, on/off on the TV
        tags, disp = s.get('tags', {}), s.get('disposition', {})
        lang, title = tags.get('language', ''), tags.get('title', '')
        label = f"Track {s['index']}: {lang or '?'}" + (f' · {title}' if title else '') \
            + f' ({CODEC_NAMES.get(codec, codec)})'
        if disp.get('default'):
            label += ' [default]'
        if disp.get('forced'):
            label += ' [forced]'
        subtitles.append(SubtitleOption(
            f"s:{s['index']}", label, kind, s['index'],
            preferred=any(langs.matches(c, lang, title) for c in languages),
            default=bool(disp.get('default')),
            forced=bool(disp.get('forced')) or bool(re.search(r'(?i)forc|forç', title)),
            language=(lang if lang and lang != 'und' else (langs.detect(title, languages) or 'und')),
            title=title, codec=CODEC_NAMES.get(codec, codec)))
    subtitles += _external_subtitles(path, languages)
    duration = float(data.get('format', {}).get('duration') or video.get('duration') or 0)
    audio = [s for s in streams if s.get('codec_type') == 'audio']
    # Commentary tracks are left out; if there is nothing but commentary, everything stays.
    no_commentary = [s for s in audio if not re.search(r'(?i)comment|coment', s.get('tags', {}).get('title', ''))]
    item = MediaItem(path, duration, video, no_commentary or audio, subtitles,
                     [s['index'] for s in streams if s.get('codec_type') == 'attachment'])
    item.choice = choose_default(subtitles)
    return item


def output_container(item: MediaItem) -> str:
    # The Roku only switches audio in MKV (in MP4 it plays the first track only): more than one audio -> MKV.
    return 'mkv' if len(item.audio) > 1 else 'mp4'


def container_args(item: MediaItem) -> list[str]:
    if output_container(item) == 'mkv':
        return ['-cues_to_front', '1', '-f', 'matroska']    # index up front: starts fast and seeks over the network
    return ['-movflags', '+faststart', '-f', 'mp4']


def output_path(item: MediaItem, output_dir: str) -> str:
    # absolute: ffmpeg runs inside the temporary folder
    return os.path.join(os.path.abspath(output_dir),
                        os.path.splitext(item.name)[0] + OUTPUT_SUFFIX + '.' + output_container(item))


# ---------------------------------------------------------------- conversion

def _prepare_subtitle(item: MediaItem, option: SubtitleOption, tmp: str, ffmpeg: str) -> str | None:
    """Put the subtitle (and the fonts attached to the MKV) in the temporary folder. Returns the file name."""
    fonts = os.path.join(tmp, 'fonts')
    os.makedirs(fonts, exist_ok=True)
    if item.attachments:
        # Each one under a name of ours, never the name written inside the file (it could point outside the
        # folder). libass finds the fonts by what is inside them, so the names do not matter.
        # ffmpeg complains about the missing output, but extracts the attachments all the same.
        dump = []
        for index in item.attachments:
            dump += [f'-dump_attachment:{int(index)}', f'font{int(index)}.ttf']
        ff.run([ffmpeg, '-hide_banner', '-y', *dump, '-i', item.path, '-t', '0', '-f', 'null', '-'], cwd=fonts)
    if option.kind == 'image':
        return None
    if option.path:                                  # external file
        ext = os.path.splitext(option.path)[1].lower()
        if ext == '.vtt':
            name = 'sub.srt'
            r = ff.run([ffmpeg, '-hide_banner', '-y', '-i', option.path, name], cwd=tmp)
        else:
            name = 'sub' + ext
            with open(option.path, 'rb') as f:
                raw = f.read()
            try:
                text = raw.decode('utf-8-sig')
            except UnicodeDecodeError:
                text = raw.decode('cp1252', errors='replace')
            with open(os.path.join(tmp, name), 'w', encoding='utf-8', newline='') as f:
                f.write(text)
            return name
    else:                                            # stream of the file
        name = 'sub.ass' if option.kind == 'ass' else 'sub.srt'
        r = ff.run([ffmpeg, '-hide_banner', '-y', '-i', item.path, '-map', f'0:{option.index}',
                    '-c:s', 'copy' if option.kind == 'ass' else 'srt', name], cwd=tmp)
    if not os.path.exists(os.path.join(tmp, name)):
        raise RuntimeError('could not extract the subtitle: ' + r.stderr.strip()[-400:])
    return name


def _fps(v: dict) -> float:
    for key in ('avg_frame_rate', 'r_frame_rate'):
        num, _, den = (v.get(key) or '0/0').partition('/')
        try:
            if float(den or 1):
                return float(num) / float(den or 1)
        except ValueError:
            pass
    return 24.0


def output_size(item: MediaItem, options: Options) -> tuple[int, int, bool]:
    """(width, height, shrunk?) of the converted video: 4K is reduced to 1080p unless the user keeps the original."""
    w, h = int(item.video.get('width') or 0), int(item.video.get('height') or 0)
    if options.resolution == '1080' and (w > 1920 or h > 1080):
        r = min(1920 / w, 1080 / h)
        return int(w * r) // 2 * 2, int(h * r) // 2 * 2, True
    return w, h, False


def build_command(item: MediaItem, option: SubtitleOption | None, sub_name: str | None, options: Options,
                  ffmpeg: str, output: str, encoder: str | None = None) -> list[str]:
    """The ffmpeg command that re-encodes the video (burning `option` in, when there is one)."""
    encoder = encoder or encoders.resolve(options.encoder, ffmpeg)
    v = item.video
    out_w, out_h, shrink = output_size(item, options)
    # Shrink BEFORE fixing HDR: 4x fewer pixels to tone-map (2.5x faster when measured).
    chain = ([f'scale={out_w}:{out_h}:flags=lanczos'] if shrink else []) \
        + (HDR_FILTERS if item.hdr else []) + ['format=yuv420p']
    source = f"[0:{v['index']}]"

    if option is None or option.key == 'none':
        fc = source + ','.join(chain) + '[v]'
    elif option.kind == 'image':
        # Image subtitles (PGS/VobSub) go on top after the colour fix, so they do not come out washed out.
        sub = f"[0:{option.index}]" + (f'scale={out_w}:{out_h}[sub];' if shrink else 'null[sub];')
        fc = f"{sub}{source}{','.join(chain)}[base];[base][sub]overlay=eof_action=pass,format=yuv420p[v]"
    else:
        flt = f'subtitles={sub_name}:fontsdir=fonts'
        if option.kind == 'text':
            flt += f":force_style='{SRT_STYLE}'"
        fc = source + ','.join(chain + [flt]) + '[v]'

    level = '5.1' if (out_w > 1920 or out_h > 1088) else ('4.2' if _fps(v) > 31 else '4.1')
    venc = encoders.video_args(encoder, options.quality) + ['-profile:v', 'high', '-level:v', level]
    if item.hdr:
        venc += ['-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709']

    cmd = [ffmpeg, '-hide_banner', '-nostdin', '-y', *encoders.hwaccel_args(encoder, v.get('codec_name')),
           '-i', item.path, '-filter_complex', fc, '-map', '[v]', *_audio_args(item), '-map_chapters', '0',
           *venc, '-fps_mode', 'passthrough', '-sn', '-dn']
    if options.test_duration:
        cmd += ['-t', str(options.test_duration)]
    return cmd + ['-progress', 'pipe:1', '-nostats', *container_args(item), output]


def _audio_args(item: MediaItem) -> list[str]:
    """Every audio track: copy what the Roku plays, convert the rest to AAC."""
    args = []
    for k, a in enumerate(item.audio):
        args += ['-map', f"0:{a['index']}"]
        if a.get('codec_name') in AUDIO_COPY:
            args += [f'-c:a:{k}', 'copy']
        else:
            ch = min(int(a.get('channels') or 2), 6)
            args += [f'-c:a:{k}', 'aac', f'-b:a:{k}', '192k' if ch <= 2 else '384k', f'-ac:a:{k}', str(ch)]
        title = a.get('tags', {}).get('title')
        if title:   # in MP4 the track name lives in handler_name
            args += [f'-metadata:s:a:{k}', f'title={title}', f'-metadata:s:a:{k}', f'handler_name={title}']
    return args


# ---------------------------------------------------------------- "separate subtitles" mode

def effective_mode(item: MediaItem, options: Options) -> str:
    """'burn' (subtitle drawn into the video) or 'separate' (.srt next to it, on/off on the TV)."""
    option = item.option()
    if option is None or option.key == 'none':
        return 'separate'         # nothing to burn in: the video is copied when the TV can play it
    if options.mode in ('burn', 'separate'):
        return options.mode
    if option.kind in ('ass', 'image'):
        return 'burn'             # signs/styling (anime) or image subtitles: only by drawing into the video
    return 'separate'             # plain SRT: fast, no re-encoding


def incompatibilities(item: MediaItem, options: Options) -> list[dict]:
    """Why the Roku cannot play this video as it is, as codes for the interface. Empty = it can."""
    v = item.video
    codec, pix = v.get('codec_name') or '', v.get('pix_fmt') or ''
    w, h = int(v.get('width') or 0), int(v.get('height') or 0)
    found = []
    if codec != 'h264':
        found.append({'code': 'video_codec', 'codec': codec.upper() or '?'})
    elif pix not in ('yuv420p', 'yuvj420p'):
        bits = 12 if '12' in pix else 10 if '10' in pix else 0
        found.append({'code': 'video_bit_depth', 'bits': bits} if bits else {'code': 'video_format', 'format': pix})
    if item.hdr:
        found.append({'code': 'video_hdr'})
    if options.resolution == '1080' and (w > 1920 or h > 1088):
        found.append({'code': 'video_too_big', 'height': h})
    elif not found:
        level = int(v.get('level') or 0)
        if level > (51 if h > 1088 else 42):
            found.append({'code': 'video_level', 'level': f'{level / 10:.1f}'})
    return found


def video_compatible(item: MediaItem, options: Options) -> bool:
    """Does the Roku play this video as it is? (H.264 8-bit, no HDR, up to 1080p or a compatible level)."""
    return not incompatibilities(item, options)


# ---------------------------------------------------------------- what will be done, and why

# How many times faster than real time a conversion runs (1080p). Measured for NVENC and x264 (docs/quality.md);
# the others are starting points. The program replaces them with what it measures on the user's computer.
SPEEDS = {'nvenc': 10.0, 'amf': 8.0, 'qsv': 8.0, 'cpu': 3.5}
SPEED_BY_CLASS = {'sd': 2.5, 'hd': 1.0, 'uhd': 0.45, 'hdr': 0.3}
COPY_SPEED = 150.0
VIDEO_MBPS = {'high': 6.0, 'standard': 4.0, 'compact': 2.8}        # typical result at 1080p


@dataclass
class Plan:
    """What will be done with one video and why. The interface turns the reason codes into plain sentences."""
    video: str                 # 'copy' | 'convert'
    subtitles: str             # 'none' | 'burn' | 'separate'
    container: str             # 'mp4' | 'mkv'
    reasons: list              # [{'code': ..., ...}] in the order to show them
    seconds: float             # estimated time
    size: int                  # estimated size of the result, in bytes
    speed_key: str = ''        # where the measured speed of this kind of conversion is kept


def speed_class(item: MediaItem) -> str:
    h = int(item.video.get('height') or 0)
    return 'hdr' if item.hdr else 'uhd' if h > 1088 else 'sd' if 0 < h <= 576 else 'hd'


def plan(item: MediaItem, options: Options, encoder: str = 'cpu', speeds: dict | None = None) -> Plan:
    """Decide what happens to a video (the same decisions `convert` makes) and estimate time and size."""
    option = item.option()
    burn = effective_mode(item, options) == 'burn'
    problems = incompatibilities(item, options)
    reasons = list(problems)
    if burn:
        video, subtitles = 'convert', 'burn'
        code = {'ass': 'sub_styled', 'image': 'sub_image'}.get(option.kind, 'sub_burn_plain')
        reasons.append({'code': code, 'language': option.language})
    else:
        video = 'convert' if problems else 'copy'
        if not problems:
            reasons.append({'code': 'video_ready'})
        text = [o for o in item.subtitles if o.key != 'none' and o.kind != 'image']
        images = [o for o in item.subtitles if o.kind == 'image']
        chosen_styled = option is not None and option.kind == 'ass'
        if text:
            subtitles = 'separate'
            reasons.append({'code': 'sub_separate_styled' if chosen_styled else 'sub_plain', 'count': len(text)})
        else:
            subtitles = 'none'
            reasons.append({'code': 'sub_image_left_out' if images else 'sub_none'})
    converted = sorted({(a.get('codec_name') or '?').upper() for a in item.audio
                        if a.get('codec_name') not in AUDIO_COPY})
    if converted:
        reasons.append({'code': 'audio_convert', 'codecs': ', '.join(converted)})
    if len(item.audio) > 1:
        reasons.append({'code': 'audio_multi', 'count': len(item.audio)})

    duration = min(item.duration, options.test_duration) if options.test_duration else item.duration
    if video == 'copy':
        key = 'copy'
        seconds = max(2.0, duration / (speeds or {}).get(key, COPY_SPEED))
        try:
            size = int(os.path.getsize(item.path) * (duration / item.duration if item.duration else 1))
        except OSError:
            size = 0
    else:
        cls = speed_class(item)
        key = f'{encoder}:{cls}'
        speed = (speeds or {}).get(key) or SPEEDS.get(encoder, SPEEDS['cpu']) * SPEED_BY_CLASS[cls]
        seconds = duration / max(speed, 0.05)
        out_w, out_h, _ = output_size(item, options)
        scale = ((out_w * out_h) / (1920 * 1080)) ** 0.75 if out_w and out_h else 1.0
        bits = VIDEO_MBPS[options.quality] * 1e6 * scale
        for a in item.audio:
            channels = min(int(a.get('channels') or 2), 6)
            default = 192_000 if channels <= 2 else 384_000
            copied = a.get('codec_name') in AUDIO_COPY
            bits += (int(a.get('bit_rate') or 0) or default) if copied else default
        # corrected by how big the results really came out on this computer (anime is smaller, film is bigger)
        size = int(duration * bits / 8 * (speeds or {}).get(f'size:{options.quality}', 1.0))
    return Plan(video, subtitles, output_container(item), reasons, seconds, size, key)


def build_separate_command(item: MediaItem, options: Options, ffmpeg: str, output: str,
                           encoder: str | None = None) -> list[str]:
    if not video_compatible(item, options):     # re-encode, but without burning a subtitle in
        return build_command(item, None, None, options, ffmpeg, output, encoder)
    cmd = [ffmpeg, '-hide_banner', '-nostdin', '-y', '-i', item.path,
           '-map', f"0:{item.video['index']}", '-c:v', 'copy', *_audio_args(item), '-map_chapters', '0',
           '-sn', '-dn']
    if options.test_duration:
        cmd += ['-t', str(options.test_duration)]
    return cmd + ['-progress', 'pipe:1', '-nostats', *container_args(item), output]


def extract_subtitles(item: MediaItem, ffmpeg: str, final_base: str) -> list[str]:
    """Save the text subtitles as <base>.<language>[.forced][.N].srt (UTF-8), next to the video."""
    done, used = [], set()
    for option in item.subtitles:
        if option.key == 'none' or option.kind == 'image':
            continue
        name = (option.language or 'und') + ('.forced' if option.forced else '')
        suffix, n = name, 2
        while suffix in used:
            suffix, n = f'{name}.{n}', n + 1
        used.add(suffix)
        target = f'{final_base}.{suffix}.srt'
        if option.path and option.path.lower().endswith('.srt'):
            with open(option.path, 'rb') as f:
                raw = f.read()
            try:
                text = raw.decode('utf-8-sig')
            except UnicodeDecodeError:
                text = raw.decode('cp1252', errors='replace')
            with open(target, 'w', encoding='utf-8', newline='') as f:
                f.write(text)
        elif option.kind == 'ass':
            # ASS: drop karaoke/effects before it becomes SRT (otherwise they end up as loose letters on screen)
            with tempfile.TemporaryDirectory(prefix='piptv_sub_') as tmp:
                raw_ass = os.path.join(tmp, 'raw.ass')
                if option.path:
                    text = srt.read_text(option.path)
                else:
                    ff.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', '-i', item.path,
                            '-map', f'0:{option.index}', '-c:s', 'copy', raw_ass])
                    text = srt.read_text(raw_ass) if os.path.exists(raw_ass) else ''
                if text:
                    filtered = os.path.join(tmp, 'dialogue.ass')
                    with open(filtered, 'w', encoding='utf-8') as f:
                        f.write(srt.ass_dialogue_only(text))
                    ff.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', '-i', filtered, '-c:s', 'srt', target])
        else:
            source = ['-i', option.path] if option.path else ['-i', item.path, '-map', f'0:{option.index}']
            ff.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', *source, '-c:s', 'srt', target])
        if os.path.exists(target):
            srt.clean_file(target)
            if suffix.startswith('und'):        # track with no language set: find out from the text
                language = srt.guess_language(target)
                new = f'{final_base}.{language}{suffix[3:]}.srt'
                if language != 'und' and not os.path.exists(new):
                    os.replace(target, new)
                    target = new
            done.append(target)
    return done


def clean_frame(item: MediaItem, ffmpeg: str, target: str, frac: float = 0.42) -> bool:
    """A frame of the ORIGINAL video (no subtitles) for covers and thumbnails. Saved next to the [TV] file."""
    chain = (HDR_FILTERS if item.hdr else []) + ['format=yuv420p', 'thumbnail=48', 'scale=1280:-2']
    ff.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', '-ss', f'{item.duration * frac:.1f}', '-i', item.path,
            '-map', f"0:{item.video['index']}", '-vf', ','.join(chain), '-frames:v', '1', '-q:v', '3', target])
    return os.path.exists(target)


def convert(item: MediaItem, options: Options, ffmpeg: str, on_progress=None,
            cancel: threading.Event | None = None, on_start=None) -> Result:
    """Convert one item. on_progress(fraction 0..1, speed 'N.Nx'); on_start(process) when ffmpeg starts
    (to pause it with ffmpeg.suspend or stop it at once)."""
    cancel = cancel or threading.Event()
    final = output_path(item, options.output_dir)
    if os.path.exists(final) and not options.overwrite:
        return Result('skipped', 'already exists: ' + final)
    os.makedirs(options.output_dir, exist_ok=True)
    partial = final + PARTIAL_SUFFIX
    tmp = tempfile.mkdtemp(prefix='piptv_')
    t0 = time.time()
    try:
        option = item.option()
        if effective_mode(item, options) == 'separate':
            cmd = build_separate_command(item, options, ffmpeg, partial)
            separate = True
        else:
            sub_name = _prepare_subtitle(item, option, tmp, ffmpeg) if option and option.key != 'none' else None
            cmd = build_command(item, option, sub_name, options, ffmpeg, partial)
            separate = False
        duration = min(item.duration, options.test_duration) if options.test_duration else item.duration
        log_path = os.path.join(tmp, 'ffmpeg.log')
        with open(log_path, 'w', encoding='utf-8', errors='replace') as log:
            proc = subprocess.Popen(cmd, cwd=tmp, stdout=subprocess.PIPE, stderr=log, text=True,
                                    encoding='utf-8', errors='replace', creationflags=ff.NO_WINDOW)
            if on_start:
                on_start(proc)
            speed = ''
            for line in proc.stdout:
                if cancel.is_set():
                    ff.kill(proc)
                    break
                key, _, value = line.strip().partition('=')
                if key == 'speed':
                    speed = value.strip()
                elif key == 'out_time_us' and value.strip().isdigit() and duration and on_progress:
                    on_progress(min(int(value) / 1e6 / duration, 1.0), speed)
            proc.wait()
        if cancel.is_set():
            return Result('cancelled', '', time.time() - t0)
        if proc.returncode != 0:
            with open(log_path, encoding='utf-8', errors='replace') as f:
                lines = f.read().strip().splitlines()
            return Result('error', '\n'.join(lines[-12:]), time.time() - t0)
        os.replace(partial, final)
        clean_frame(item, ffmpeg, metadata.clean_frame(final))
        if separate:
            extract_subtitles(item, ffmpeg, os.path.splitext(final)[0])
        if on_progress:
            on_progress(1.0, speed)
        return Result('ok', final, time.time() - t0)
    except Exception as exc:  # noqa: BLE001 - the message goes to the window/terminal
        return Result('error', str(exc), time.time() - t0)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        if os.path.exists(partial):
            try:
                os.remove(partial)
            except OSError:
                pass
