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


# Package managers such as Chocolatey and Scoop put a small launcher ("shim") on the PATH that starts the real
# ffmpeg as its child. Freezing or ending only the process PipTV started would leave the real ffmpeg running:
# so pausing, resuming and stopping act on the whole family of processes, children first.

def _descendants(pid: int) -> list[int]:
    """Ids of every process started by `pid`, and by those, on Windows. Children before their parents' parents."""
    if os.name != 'nt':
        return []
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD),
                    ('th32DefaultHeapID', ctypes.c_void_p), ('th32ModuleID', wintypes.DWORD),
                    ('cntThreads', wintypes.DWORD), ('th32ParentProcessID', wintypes.DWORD),
                    ('pcPriClassBase', ctypes.c_long), ('dwFlags', wintypes.DWORD), ('szExeFile', ctypes.c_wchar * 260)]

    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snapshot = kernel32.CreateToolhelp32Snapshot(0x2, 0)          # TH32CS_SNAPPROCESS
    if not snapshot or snapshot == wintypes.HANDLE(-1).value:
        return []
    children = {}
    try:
        entry = Entry()
        entry.dwSize = ctypes.sizeof(Entry)
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            children.setdefault(entry.th32ParentProcessID, []).append(entry.th32ProcessID)
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    found, todo = [], [pid]
    while todo:
        for child in children.get(todo.pop(), []):
            if child not in found and child != pid:
                found.append(child)
                todo.append(child)
    return list(reversed(found))


def _each_process(pid: int, action) -> bool:
    """Call action(handle) on every descendant of pid (opened with the rights to suspend and end it)."""
    import ctypes
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.restype = ctypes.c_void_p
    done = True
    for child in _descendants(pid):
        handle = kernel32.OpenProcess(0x0800 | 0x0001, False, child)      # SUSPEND_RESUME | TERMINATE
        if not handle:
            continue                                                       # it ended meanwhile
        try:
            done = action(handle) and done
        finally:
            kernel32.CloseHandle(ctypes.c_void_p(handle))
    return done


def _set_suspended(proc: subprocess.Popen, suspended: bool) -> bool:
    """Freeze or thaw a running process and the ones it started (a paused conversion keeps what it has done)."""
    if proc.poll() is not None:
        return False
    try:
        if os.name == 'nt':
            import ctypes
            ntdll = ctypes.windll.ntdll
            call = ntdll.NtSuspendProcess if suspended else ntdll.NtResumeProcess
            call.argtypes = [ctypes.c_void_p]
            ok = call(int(proc._handle)) == 0
            return _each_process(proc.pid, lambda handle: call(handle) == 0) and ok
        import signal
        proc.send_signal(signal.SIGSTOP if suspended else signal.SIGCONT)
        return True
    except (OSError, AttributeError, ValueError):
        return False


def suspend(proc: subprocess.Popen) -> bool:
    return _set_suspended(proc, True)


def resume(proc: subprocess.Popen) -> bool:
    return _set_suspended(proc, False)


def kill(proc: subprocess.Popen) -> None:
    """End a process and every process it started (works on frozen ones too)."""
    if proc.poll() is not None:
        return
    if os.name == 'nt':
        import ctypes
        terminate = ctypes.windll.kernel32.TerminateProcess
        terminate.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        try:
            _each_process(proc.pid, lambda handle: bool(terminate(handle, 1)))
        except (OSError, AttributeError, ValueError):
            pass
    try:
        proc.kill()
    except OSError:
        pass
