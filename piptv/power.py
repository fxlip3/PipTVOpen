"""Keeping the computer awake while PipTV is working.

If the PC goes to sleep in the middle of a film, the TV loses the video; in the middle of a conversion, the
conversion stops. PipTV asks the system to stay awake only while a TV is watching or a conversion runs. The
screen may still turn off, and nothing is changed in the user's power settings.
"""
import os
import queue
import threading

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def _windows_call(awake: bool) -> bool:
    import ctypes
    flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if awake else 0)
    return bool(ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(flags)))


class KeepAwake:
    """`set(True)` keeps the system awake until `set(False)` or `close()`.

    Windows ties the request to the thread that made it, so one thread of our own makes every call and
    lives as long as this object.
    """

    def __init__(self, call=None):
        self._call = call or (_windows_call if os.name == 'nt' else None)
        self.awake = False
        self._orders = queue.Queue()
        self._thread = None
        if self._call:
            self._thread = threading.Thread(target=self._run, name='piptv-keep-awake', daemon=True)
            self._thread.start()

    def _run(self):
        while True:
            order = self._orders.get()
            if order is None:
                break
            try:
                self._call(order)
            except (OSError, AttributeError):
                pass
        try:
            self._call(False)
        except (OSError, AttributeError):
            pass

    def set(self, awake: bool) -> None:
        awake = bool(awake)
        if awake != self.awake:
            self.awake = awake
            if self._thread:
                self._orders.put(awake)

    def close(self) -> None:
        self.awake = False
        if self._thread:
            self._orders.put(None)
            self._thread.join(2)
            self._thread = None
