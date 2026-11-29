"""Draw changed terminal rows in one write, without advancing the scrollback."""
import ctypes
import io
import msvcrt
import os
from contextlib import contextmanager
from ctypes import wintypes

from rich.console import Console


class Screen:
    def __init__(self, stream):
        self.stream = stream
        self.size = None
        self.rows = ()

    def resize(self, columns, lines):
        size = max(1, columns - 3), max(1, lines)
        if size != self.size:
            self.size = size
            self.rows = ()
            self.canvas = Console(file=io.StringIO(), width=size[0], height=size[1],
                                  force_terminal=True, color_system="truecolor",
                                  legacy_windows=False, highlight=False)

    def paint(self, view):
        with self.canvas.capture() as capture:
            self.canvas.print(view, crop=True)
        height = self.size[1]
        visible = capture.get().splitlines()[:height]
        rows = visible + [""] * (height - len(visible))
        # Absolute cursor positions avoid the implicit scroll caused by a final LF.
        parts = [f"\x1b[{i + 1};1H  {line}\x1b[K" for i, line in enumerate(rows)
                 if not self.rows or line != self.rows[i]]
        if parts:
            self.write("".join(parts))
        self.rows = rows

    def write(self, data):
        self.stream.write(data)
        self.stream.flush()


@contextmanager
def terminal_screen(stream):
    kernel = ctypes.windll.kernel32
    handle = wintypes.HANDLE(msvcrt.get_osfhandle(stream.fileno()))
    original = wintypes.DWORD()
    if not kernel.GetConsoleMode(handle, ctypes.byref(original)):
        raise ctypes.WinError()
    if not kernel.SetConsoleMode(handle, original.value | 0x0004 | 0x0001):
        raise ctypes.WinError()
    screen = Screen(stream)
    try:
        screen.write("\x1b[?1049h\x1b[?25l")
        yield screen
    finally:
        try:
            screen.write("\x1b[0m\x1b[?25h\x1b[?1049l")
        finally:
            kernel.SetConsoleMode(handle, original.value)


def viewport(stream):
    return os.get_terminal_size(stream.fileno())
