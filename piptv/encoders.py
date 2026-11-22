"""H.264 encoders: NVIDIA (NVENC), AMD (AMF), Intel (Quick Sync) and the CPU (x264).

Which ones work is found out by really encoding a fraction of a second with each: the name of the
graphics card says little (old drivers, laptops with two cards). The result is remembered in config.json.

Quality levels were measured with VMAF only for NVENC and x264 (see docs/quality.md). The AMF and
Quick Sync numbers are sensible starting points that still need the same measurement on real hardware.
"""
from . import config
from . import ffmpeg as ff

ORDER = ('nvenc', 'amf', 'qsv', 'cpu')          # preference when the choice is 'auto'
CODEC = {'nvenc': 'h264_nvenc', 'amf': 'h264_amf', 'qsv': 'h264_qsv', 'cpu': 'libx264'}
NAMES = {'nvenc': 'NVIDIA (NVENC)', 'amf': 'AMD (AMF)', 'qsv': 'Intel (Quick Sync)', 'cpu': 'CPU (x264)'}
CALIBRATED = {'nvenc', 'cpu'}

# quality -> the quality number of each encoder (lower = better and bigger)
QUALITY = {
    'high':     {'nvenc': 23, 'cpu': 16, 'amf': 20, 'qsv': 20},
    'standard': {'nvenc': 26, 'cpu': 18, 'amf': 23, 'qsv': 23},
    'compact':  {'nvenc': 29, 'cpu': 21, 'amf': 26, 'qsv': 26},
}


def video_args(encoder: str, quality: str = 'standard') -> list[str]:
    """ffmpeg arguments for the video encoder (codec, speed and quality; profile and level are added later)."""
    q = QUALITY[quality][encoder]
    if encoder == 'nvenc':
        return ['-c:v', 'h264_nvenc', '-preset', 'p7', '-tune', 'hq', '-rc', 'vbr', '-cq', str(q), '-b:v', '0',
                '-maxrate', '40M', '-bufsize', '60M', '-spatial-aq', '1', '-temporal-aq', '1',
                '-rc-lookahead', '32', '-bf', '3']
    if encoder == 'amf':
        # constant quantizer: the mode every AMD driver supports
        return ['-c:v', 'h264_amf', '-usage', 'transcoding', '-quality', 'quality', '-rc', 'cqp',
                '-qp_i', str(q - 2), '-qp_p', str(q), '-qp_b', str(q + 2)]
    if encoder == 'qsv':
        return ['-c:v', 'h264_qsv', '-preset', 'slow', '-global_quality', str(q), '-look_ahead', '1']
    if encoder == 'cpu':
        return ['-c:v', 'libx264', '-preset', 'medium', '-crf', str(q), '-maxrate', '40M', '-bufsize', '60M']
    raise ValueError(f'unknown encoder: {encoder}')


def hwaccel_args(encoder: str, source_codec: str) -> list[str]:
    """Let the graphics card decode the heavy film formats (ffmpeg falls back to the CPU when it cannot)."""
    if source_codec not in ('hevc', 'av1', 'vp9'):
        return []
    if encoder == 'nvenc':
        return ['-hwaccel', 'cuda']
    if encoder in ('amf', 'qsv'):
        return ['-hwaccel', 'd3d11va']
    return []


def works(encoder: str, ffmpeg: str) -> bool:
    """Really encode a few frames with the same arguments a conversion uses."""
    cmd = [ffmpeg, '-hide_banner', '-v', 'error', '-nostdin', '-f', 'lavfi', '-i', 'color=c=gray:s=1280x720:r=24',
           '-frames:v', '12', '-pix_fmt', 'yuv420p', *video_args(encoder), '-profile:v', 'high', '-level:v', '4.1',
           '-f', 'null', '-']
    try:
        return ff.run(cmd, timeout=60).returncode == 0
    except (OSError, ff.subprocess.TimeoutExpired):
        return False


def detect(ffmpeg: str, refresh: bool = False) -> list[str]:
    """Encoders that work on this computer, best first. Tested once and then remembered."""
    cfg = config.load()
    saved = cfg.get('encoders') or {}
    if not refresh and saved.get('ffmpeg') == ffmpeg and isinstance(saved.get('available'), list):
        return [e for e in ORDER if e in saved['available']]
    available = [e for e in ORDER if works(e, ffmpeg)]
    config.update(encoders={'ffmpeg': ffmpeg, 'available': available})
    return available


def resolve(choice: str, ffmpeg: str, available: list[str] | None = None) -> str:
    """Turn 'auto' (or 'gpu') into a real encoder; fall back to the CPU if the chosen one does not work here."""
    if choice == 'cpu':
        return 'cpu'
    available = detect(ffmpeg) if available is None else available
    if choice in ('auto', 'gpu'):
        return next((e for e in ORDER if e in available and (choice == 'auto' or e != 'cpu')), 'cpu')
    if choice not in CODEC:
        raise ValueError(f'unknown encoder: {choice}')
    return choice if choice in available else 'cpu'
