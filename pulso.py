"""Pulso · monitor de Windows y del uso local de agentes de IA (Codex y Claude Code)."""
import argparse
import json
import msvcrt
import random
import sys
import time
from collections import deque
from pathlib import Path

import psutil
from rich.console import Console
from screen import terminal_screen, viewport

from usage import Usage
from views import PERIODS, dashboard, nvidia_percent, pc_page, pc_snapshot, top_memory


def random_sprite():
    """One of the bundled sprites, as its name and pixel rows."""
    with Path(__file__).with_name("pokemon.json").open(encoding="utf-8") as f:
        return random.choice(list(json.load(f).items()))


def read_key():
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        if msvcrt.kbhit():
            return msvcrt.getwch().lower()
        time.sleep(0.05)
    return ""


class Monitor:
    def __init__(self, console, days, pc):
        self.console = console
        self.days = days
        self.page = "pc" if pc else "ia"
        self.usage = Usage()
        self.scan_at = 0
        self.system_at = 0
        self.system = deque(maxlen=60)
        self.sprite = random_sprite()

    def render(self, interactive, canvas=None):
        canvas = canvas or self.console
        now = time.monotonic()
        if now >= self.system_at:
            cpu, ram, disk = pc_snapshot()
            self.system.append((cpu, ram.percent, disk.percent, nvidia_percent()))
            self.system_at = now + 1
        if now >= self.scan_at:
            if self.page == "pc":
                self.processes = top_memory()
            else:
                self.usage.refresh()
                self.report = self.usage.summary(self.days)
            self.scan_at = now + 5
        if self.page == "pc":
            return pc_page(self.processes, interactive, canvas.height, canvas.width)
        return dashboard(self.report, self.days, canvas, interactive, self.sprite, self.system)

    def navigate(self, key):
        if key in PERIODS:
            self.days = PERIODS[key]
        elif key == "p":
            self.page = "ia" if self.page == "pc" else "pc"
        else:
            return
        self.scan_at = 0

    def watch(self):
        with terminal_screen(self.console.file) as screen:
            while True:
                screen.resize(*viewport(self.console.file))
                screen.paint(self.render(True, screen.canvas))
                key = read_key()
                if key in ("q", "\x1b"):
                    return
                self.navigate(key)


def run(console, days, once, pc=False):
    monitor = Monitor(console, days, pc)
    psutil.cpu_percent()
    time.sleep(0.2)
    if once:
        console.print(monitor.render(False))
    else:
        monitor.watch()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dias", type=int, choices=(7, 30, 90, 0), default=30,
                        help="período en días (0 = todo)")
    parser.add_argument("--resumen", action="store_true", help="imprime una captura y sale")
    parser.add_argument("--pc", action="store_true", help="abre la vista de hardware y procesos")
    args = parser.parse_args()
    # Windows pipes often default to a legacy encoding that cannot represent the chart.
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    console = Console(highlight=False)
    try:
        run(console, args.dias, args.resumen or not (sys.stdin.isatty() and sys.stdout.isatty()), args.pc)
    except (KeyboardInterrupt, EOFError):
        pass


if __name__ == "__main__":
    main()
