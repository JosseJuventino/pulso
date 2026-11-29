"""Pulso · monitor de Windows y del uso local de OpenAI Codex."""
import argparse
import json
import msvcrt
import os
import sys
import tempfile
import time
from pathlib import Path

import psutil
from rich.console import Console
from screen import terminal_screen, viewport

from usage import Usage
from views import PERIODS, activity_page, dashboard, pc_page, top_memory


CONFIG = Path(os.environ["LOCALAPPDATA"]) / "Pulso" / "config.json"


def put_goal(value):
    if value < 0:
        raise ValueError("La meta debe ser cero o positiva.")
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=CONFIG.parent, delete=False, encoding="utf-8") as f:
        json.dump({"meta_mensual": value}, f)
    os.replace(f.name, CONFIG)


def get_goal():
    if not CONFIG.exists():
        return 0
    with CONFIG.open(encoding="utf-8") as f:
        value = json.load(f)["meta_mensual"]
    if type(value) is not int or value < 0:
        raise ValueError("Meta mensual inválida en config.json")
    return value


def read_key():
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        if msvcrt.kbhit():
            return msvcrt.getwch().lower()
        time.sleep(0.05)
    return ""


def edit_goal(console, goal):
    raw = console.input("Meta mensual en tokens (0 quita la meta, Enter cancela): ").strip()
    if not raw:
        return goal
    try:
        value = int(raw)
        put_goal(value)
        return value
    except ValueError:
        console.input("Escribe un entero positivo o cero. Pulsa Enter para volver.")
        return goal


class Monitor:
    def __init__(self, console, days, pc):
        self.console = console
        self.days = days
        self.page = "pc" if pc else "ia"
        self.goal = get_goal()
        self.usage = Usage()
        self.scan_at = 0

    def render(self, interactive, canvas=None):
        canvas = canvas or self.console
        if time.monotonic() >= self.scan_at:
            if self.page == "pc":
                self.processes = top_memory()
            else:
                self.usage.refresh()
                self.report = self.usage.summary(self.days)
            self.scan_at = time.monotonic() + 5
        if self.page == "pc":
            return pc_page(self.processes, interactive, canvas.height)
        if self.page == "hours":
            return activity_page(self.report, self.days, canvas.width, canvas.height)
        return dashboard(self.report, self.days, self.goal, canvas, interactive)

    def navigate(self, key):
        if key in PERIODS:
            self.days = PERIODS[key]
        elif key in ("p", "h"):
            target = {"p": "pc", "h": "hours"}[key]
            self.page = "ia" if self.page == target else target
        else:
            return
        self.scan_at = 0

    def watch(self):
        with terminal_screen(self.console.file) as screen:
            while True:
                screen.resize(*viewport(self.console.file))
                screen.paint(self.render(True, screen.canvas))
                key = read_key()
                if key in ("m", "q", "\x1b"):
                    return key
                self.navigate(key)


def run(console, days, once, pc=False):
    monitor = Monitor(console, days, pc)
    psutil.cpu_percent()
    time.sleep(0.2)
    if once:
        console.print(monitor.render(False))
        return
    while monitor.watch() == "m":
        monitor.goal = edit_goal(console, monitor.goal)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dias", type=int, choices=(7, 30, 90, 0), default=30,
                        help="período en días (0 = todo)")
    parser.add_argument("--resumen", action="store_true", help="imprime una captura y sale")
    parser.add_argument("--meta", type=int, help="guarda la meta mensual de tokens (0 la desactiva)")
    parser.add_argument("--pc", action="store_true", help="abre la vista de hardware y procesos")
    args = parser.parse_args()
    if args.meta is not None:
        if args.meta < 0:
            parser.error("--meta requiere un entero positivo o cero")
        put_goal(args.meta)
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
