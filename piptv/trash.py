"""Removing things from the library the safe way: to the system's Recycle Bin, where they can be brought back."""
import os


class Cancelled(OSError):
    """The person said no when Windows warned that the item would be deleted for good (no Recycle Bin there)."""


def send_to_trash(paths) -> None:
    """Move files and folders to the Recycle Bin. Raises OSError if the system refuses.

    Where there is no Recycle Bin (a network folder, many USB drives) or the item is too big for it, Windows
    would delete it for good: then it asks first, and saying no raises Cancelled.
    """
    paths = [os.path.abspath(p) for p in paths if os.path.exists(p)]
    if not paths:
        return
    if os.name != 'nt':
        raise OSError('sending to the trash is only implemented on Windows')
    import ctypes
    from ctypes import wintypes

    class Operation(ctypes.Structure):          # SHFILEOPSTRUCTW
        _fields_ = [('hwnd', wintypes.HWND), ('wFunc', wintypes.UINT), ('pFrom', wintypes.LPCWSTR),
                    ('pTo', wintypes.LPCWSTR), ('fFlags', wintypes.WORD), ('fAnyOperationsAborted', wintypes.BOOL),
                    ('hNameMappings', wintypes.LPVOID), ('lpszProgressTitle', wintypes.LPCWSTR)]

    # the list of paths ends with two null characters (create_unicode_buffer adds the second one)
    names = ctypes.create_unicode_buffer(chr(0).join(paths) + chr(0))
    delete, allow_undo, no_confirmation, silent, no_error_ui = 3, 0x40, 0x10, 0x04, 0x400
    want_nuke_warning = 0x4000      # still ask before deleting for good, despite no_confirmation
    ctypes.windll.user32.GetForegroundWindow.restype = wintypes.HWND
    owner = ctypes.windll.user32.GetForegroundWindow()     # the PipTV window: the question shows over it
    op = Operation(owner, delete, ctypes.cast(names, wintypes.LPCWSTR), None,
                   allow_undo | no_confirmation | silent | no_error_ui | want_nuke_warning, False, None, None)
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if not code and op.fAnyOperationsAborted:
        raise Cancelled('the person chose not to delete it for good')
    if code or op.fAnyOperationsAborted:
        raise OSError(f'could not move to the Recycle Bin (code {code})')
