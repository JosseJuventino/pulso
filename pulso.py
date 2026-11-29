"""Pulso · monitor de Windows y del uso local de OpenAI Codex."""
import argparse
import json
import math
import msvcrt
import os
import platform
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import psutil
from rich import box
from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from usage import Usage


ACCENT, MINT, MUTED = "#bd93f9", "#50faad", "#a3adc2"
CONFIG = Path(os.environ["LOCALAPPDATA"]) / "Pulso" / "config.json"
PERIODS = {"1": 7, "2": 30, "3": 90, "4": 0}


def number(n):
    return f"{n:,}".replace(",", " ")


def compact(n):
    for divisor, suffix in ((1e9, "G"), (1e6, "M"), (1e3, "k")):
        if n >= divisor:
            return f"{n / divisor:.1f}{suffix}"
    return str(n)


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


def meter(percent, width=12):
    filled = min(width, max(0, round(percent * width / 100)))
    return Text.assemble(("━" * filled, MINT if percent < 85 else "#ffb86c"),
                         ("─" * (width - filled), "#59647a"))


def hardware():
    ram = psutil.virtual_memory()
    drive = os.environ.get("SystemDrive", "C:") + "\\"
    disk = psutil.disk_usage(drive)
    rows = Table.grid(padding=(0, 1))
    rows.add_column(style="bold")
    rows.add_column()
    rows.add_column(justify="right")
    rows.add_column(style=MUTED)
    gib = 1024 ** 3
    for name, percent, detail in (
        ("CPU", psutil.cpu_percent(), f"{psutil.cpu_count()} procesadores lógicos"),
        ("RAM", ram.percent, f"{(ram.total - ram.available)/gib:.1f} / {ram.total/gib:.1f} GiB"),
        (f"Disco {drive[:2]}", disk.percent, f"{disk.free/gib:.1f} GiB libres"),
    ):
        rows.add_row(name, meter(percent), f"{percent:.0f}%", detail)
    return Panel(rows, title=Text("PC  ·  " + platform.node(), style="bold"),
                 title_align="left", border_style=ACCENT, box=box.ROUNDED)


def history(daily, days, width):
    today = date.today()
    first = today - timedelta(days=days - 1) if days else min(daily, default=today)
    span = (today - first).days + 1
    size = max(1, math.ceil(span / max(10, min(width - 8, 72))))
    bins = [0] * math.ceil(span / size)
    for day, total in daily.items():
        bins[(day - first).days // size] += total
    peak = max(bins) or 1
    bars = "".join("▁▂▃▄▅▆▇█"[max(0, math.ceil(8*x/peak)-1)] if x else "·" for x in bins)
    return Group(Text(bars, style=MINT), Text(
        f"{first:%d/%m/%y} — {today:%d/%m/%y}   ·   {size} día(s) por barra", style=MUTED))


def dashboard(summary, days, goal, console, interactive):
    incoming, outgoing, cached = summary["totals"]
    ratio = f"{100 * cached/incoming:.0f}%" if incoming else "—"
    period = f"{days} días" if days else "todo el historial"
    metrics = Table.grid(padding=(0, 2), expand=True)
    for _ in range(3):
        metrics.add_column(ratio=1)
    metrics.add_row(*(Text(t, style=MUTED) for t in ["Entrada", "Salida", "En caché¹"]))
    metrics.add_row(*(Text(number(n), style="bold") for n in (incoming, outgoing, cached)))
    usage_view = [metrics, Text(f"¹ {ratio} de la entrada   ·   {summary['sessions']} sesiones   ·   "
                                f"{summary['turns']} turnos", style=MUTED)]
    if summary["daily"]:
        usage_view.append(history(summary["daily"], days, console.width))
        ranks = "   ·   ".join(f"{m}  {compact(n)}" for m, n in summary["models"].most_common(3))
        usage_view.append(Text("Modelos  " + ranks))
    else:
        usage_view.append(Text("Sin actividad registrada en este período.", style=MUTED))
    if summary["errors"]:
        usage_view.append(Text(f"{summary['errors']} archivos inaccesibles. Totales parciales.", style="yellow"))
    month = summary["monthly"]
    if goal:
        percent = 100 * month / goal
        monthly_line = Text.assemble(meter(percent), f"  {percent:.0f}%  ·  {number(month)} / {number(goal)}")
    else:
        monthly_line = Text(f"{number(month)} tokens este mes  ·  sin meta definida")
    details = [monthly_line]
    if summary["quota"]:
        stamp, limits = summary["quota"]
        windows = []
        for name in ("primary", "secondary"):
            window = limits.get(name) or {}
            used, minutes = window.get("used_percent"), window.get("window_minutes")
            if used is None or not minutes:
                continue
            duration = f"{minutes // 1440} d" if minutes % 1440 == 0 else f"{minutes / 60:g} h"
            reset = window.get("resets_at")
            label = "ventana vencida" if reset and reset <= time.time() else f"{used:g}% usado"
            windows.append(f"{duration}: {label}")
        if windows:
            details.append(Text("Cuota Codex  ·  " + "   /   ".join(windows), style=MUTED))
            details.append(Text(f"Último reporte local: {datetime.fromtimestamp(stamp):%d/%m %H:%M}", style=MUTED))
    title = Text.assemble(("PULSO", f"bold {ACCENT}"), ("   PC + OpenAI", "bold"),
                          (datetime.now().strftime("   %H:%M:%S"), MUTED))
    panels = [title, hardware(),
              Panel(Group(*usage_view), title=f"OpenAI · Codex local  /  {period}", title_align="left",
                    border_style="#6aa9ff", box=box.ROUNDED),
              Panel(Group(*details), title="Meta mensual de tokens", title_align="left",
                    border_style=MINT, box=box.ROUNDED)]
    if interactive:
        panels.append(Text("1 7d   2 30d   3 90d   4 Todo   M Meta   Q Salir", style="bold"))
    return Group(*panels)


def run(console, days, once):
    usage = Usage()
    goal = get_goal()
    psutil.cpu_percent()
    time.sleep(0.2)
    usage.refresh()
    if once:
        console.print(dashboard(usage.summary(days), days, goal, console, False))
        return
    while True:
        with Live(console=console, screen=True, auto_refresh=False) as live:
            scan_at = 0
            while True:
                if time.monotonic() >= scan_at:
                    usage.refresh()
                    scan_at = time.monotonic() + 5
                live.update(dashboard(usage.summary(days), days, goal, console, True), refresh=True)
                deadline = time.monotonic() + 1
                while not msvcrt.kbhit() and time.monotonic() < deadline:
                    time.sleep(0.05)
                if not msvcrt.kbhit():
                    continue
                key = msvcrt.getwch().lower()
                if key in ("q", "\x1b"):
                    return
                if key == "m":
                    break
                days = PERIODS.get(key, days)
        raw = console.input("Meta mensual en tokens (0 quita la meta, Enter cancela): ").strip()
        if raw:
            try:
                value = int(raw)
                put_goal(value)
                goal = value
            except ValueError:
                console.input("Escribe un entero positivo o cero. Pulsa Enter para volver.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dias", type=int, choices=(7, 30, 90, 0), default=30,
                        help="período en días (0 = todo)")
    parser.add_argument("--resumen", action="store_true", help="imprime una captura y sale")
    parser.add_argument("--meta", type=int, help="guarda la meta mensual de tokens (0 la desactiva)")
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
        run(console, args.dias, args.resumen or not (sys.stdin.isatty() and sys.stdout.isatty()))
    except (KeyboardInterrupt, EOFError):
        pass


if __name__ == "__main__":
    main()
