"""Finding and running ffmpeg/ffprobe."""
import glob
import os
import shutil
import subprocess

from . import paths

NO_WINDOW = 0x08000000 if os.name == 'nt' else 0
_EXE = '.exe' if os.name == 'nt' else ''


def find() -> tuple[str, str]:
    """Return (ffmpeg, ffprobe). Looks at PIPTV_FFMPEG_DIR, the bundled copy, the PATH and winget."""
    folders = [os.environ.get('PIPTV_FFMPEG_DIR') or '', paths.bundled_ffmpeg_dir(),
               os.path.join(paths.bundled_ffmpeg_dir(), 'bin')]
    for folder in folders:
        if folder:
            ff, fp = os.path.join(folder, 'ffmpeg' + _EXE), os.path.join(folder, 'ffprobe' + _EXE)
            if os.path.exists(ff) and os.path.exists(fp):
                return ff, fp
    ff, fp = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if ff and fp:
        return ff, fp
    local = os.environ.get('LOCALAPPDATA', '')
    candidates = [os.path.join(local, 'Microsoft', 'WinGet', 'Links', 'ffmpeg.exe')]
    candidates += glob.glob(os.path.join(local, 'Microsoft', 'WinGet', 'Packages', 'Gyan.FFmpeg*', '*', 'bin',
                                         'ffmpeg.exe'))
    for exe in candidates:
        probe = os.path.join(os.path.dirname(exe), 'ffprobe.exe')
        if os.path.exists(exe) and os.path.exists(probe):
            return exe, probe
    raise FileNotFoundError('ffmpeg not found. Install it with:  winget install Gyan.FFmpeg')


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace',
                          creationflags=NO_WINDOW, **kw)


def _set_suspended(proc: subprocess.Popen, suspended: bool) -> bool:
    """Freeze or thaw a running process (a paused conversion keeps what it has done so far)."""
    if proc.poll() is not None:
        return False
    try:
        if os.name == 'nt':
            import ctypes
            ntdll = ctypes.windll.ntdll
            call = ntdll.NtSuspendProcess if suspended else ntdll.NtResumeProcess
            call.argtypes = [ctypes.c_void_p]
            return call(int(proc._handle)) == 0
        import signal
        proc.send_signal(signal.SIGSTOP if suspended else signal.SIGCONT)
        return True
    except (OSError, AttributeError, ValueError):
        return False


def suspend(proc: subprocess.Popen) -> bool:
    return _set_suspended(proc, True)


def resume(proc: subprocess.Popen) -> bool:
    return _set_suspended(proc, False)
