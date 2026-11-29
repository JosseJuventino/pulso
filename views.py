"""Terminal views for Pulso. All charts use local dates and recorded token counts."""
import math
import os
import platform
import time
from datetime import date, datetime, timedelta

import psutil
from rich import box
from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

BLUE, GREEN, WHITE, DIM = "#58a6ff", "#57d19b", "#e3e8ed", "#97a2ad"
EDGE, SURFACE = "#414951", "#15191e"
WEEK = ("Lu", "Ma", "Mi", "Ju", "Vi", "Sá", "Do")
GIB = 1024 ** 3
PERIODS = {"1": 7, "2": 30, "3": 90, "4": 0}


def exact(n):
    return f"{n:,}".replace(",", " ")


def compact(n):
    for divisor, suffix in ((10**9, "G"), (10**6, "M"), (1000, "k")):
        if n >= divisor:
            return f"{n / divisor:.1f}{suffix}"
    return str(n)


def columns(items, count):
    grid = Table.grid(expand=True, padding=(0, 2))
    for _ in range(count):
        grid.add_column(ratio=1, overflow="crop")
    for start in range(0, len(items), count):
        grid.add_row(*items[start:start + count])
    return grid


def heading(title):
    return Text(title, style=f"bold {WHITE}")


def header(days):
    title = Text.assemble(("PULSO  ", f"bold {GREEN}"), ("Uso de OpenAI", "bold"),
                          ("   Codex local   ", DIM))
    for period in PERIODS.values():
        label = f"{period}d" if period else "Todo"
        title.append(f" {label} ", style=f"bold {WHITE} on #37414c" if days == period else DIM)
    return title


def delta_badge(value, baseline):
    if not baseline:
        return Text("")
    change = (value - baseline) / baseline * 100
    return Text(f" {change:+.0f}%", style=GREEN if change >= 0 else BLUE)


def first_day(data, days):
    today = date.today()
    return today - timedelta(days=days - 1) if days else min(data["input_daily"], default=today)


def cards(data, width, days):
    incoming, outgoing, cached = data["totals"]
    turns = data["turns"]
    active = len(data["input_daily"])
    specs = [
        ("Entrada", incoming, f"{compact(cached)} en caché", "input_daily"),
        ("Salida", outgoing, f"{compact(round(outgoing / turns))} por turno" if turns else "Sin turnos", "output_daily"),
        ("Sesiones", data["sessions"], f"Días activos: {active}", "session_daily"),
        ("Turnos", turns, f"Modelos: {len(data['model_io'])}", "turn_daily"),
    ]
    result = []
    count = 4 if width >= 76 else 2
    first = first_day(data, days)
    span = (date.today() - first).days + 1
    for i, (title, value, note, series) in enumerate(specs):
        baseline = data["previous"][i] if data["previous"] else None
        line = Text.assemble((compact(value), f"bold {WHITE}"), delta_badge(value, baseline))
        values, _ = buckets(data[series], first, span, max(1, width // count - 6))
        spark = plot_rows(values, 1, BLUE if i == 1 else DIM)[0]
        result.append(Panel(Group(Text(title, style=DIM), line, Text(note, style=DIM), spark),
                            box=box.ROUNDED, border_style=EDGE, style=f"on {SURFACE}"))
    return columns(result, count)


def buckets(series, first, span, count):
    step = math.ceil(span / count)
    values = [0] * math.ceil(span / step)
    for day, amount in series.items():
        values[(day - first).days // step] += amount
    return values, step


def plot_rows(values, height, color, invert=False):
    peak = max(values) or 1
    levels = [math.ceil(value * height * 4 / peak) for value in values]
    rows = []
    for row in reversed(range(height)):
        line = "".join(" ▂▄▆█"[max(0, min(4, v - row * 4))] for v in levels)
        if invert:
            line = line.translate(str.maketrans("▂▄▆", "▔▀▀"))
        rows.append(Text(line, style=color))
    return rows[::-1] if invert else rows


def bar_widths(values, width):
    """Give each time bucket its proportional share of the horizontal axis."""
    n = len(values)
    return [value for i, value in enumerate(values)
            for _ in range((i + 1) * width // n - i * width // n)]


def timeline(data, days, width, height=9):
    today = date.today()
    first = first_day(data, days)
    span = (today - first).days + 1
    count = max(1, width - 3)
    incoming, step = buckets(data["input_daily"], first, span, count)
    outgoing, _ = buckets(data["output_daily"], first, span, count)
    incoming, outgoing = bar_widths(incoming, count), bar_widths(outgoing, count)
    graph_rows = max(2, height - 4)
    above = (graph_rows + 1) // 2
    return Group(heading("Tokens por día"), Text.assemble(("Entrada ", WHITE), (compact(max(incoming)), DIM),
                 ("   Salida ", BLUE), (compact(max(outgoing)), DIM), ("   · picos", DIM)),
                 *plot_rows(incoming, above, WHITE), Text("─" * len(incoming), style=EDGE),
                 *plot_rows(outgoing, graph_rows - above, BLUE, invert=True),
                 Text(f"{first:%d/%m} — {today:%d/%m}  ·  {step} d/barra", style=DIM))


def heatmap(hours, width, height=9):
    grid_width = max(24, width - 5)
    edges = [h * grid_width // 24 for h in range(25)]
    peak = max(hours.values(), default=1)
    rows = [heading("Actividad por hora")]
    shades = ("#29323d", "#586c81", "#7694b5", "#9dc7ec", "#e3f0fc")
    for d, label in enumerate(WEEK):
        cells = Text()
        for h in range(24):
            n = hours[d, h]
            level = math.ceil(4 * n / peak)
            cell = edges[h + 1] - edges[h]
            ink = max(1, cell - 1)
            cells.append(("█" * ink).ljust(cell), style=shades[level])
        usable = max(7, height - 2)
        row_height = (d + 1) * usable // 7 - d * usable // 7
        for r in range(row_height):
            prefix = label if r == row_height // 2 else "  "
            rows.append(Text.assemble((prefix + "  ", DIM), cells))
    scale = "".join(str(h).ljust(edges[h + 6] - edges[h]) for h in (0, 6, 12, 18)).rstrip()
    return Group(*rows, Text("    " + scale, style=DIM))


def models(data, limit):
    table = Table.grid(expand=True, padding=(0, 1))
    table.add_column(ratio=2)
    for _ in range(3):
        table.add_column(justify="right", ratio=1)
    table.add_row(heading("Modelos"), Text("Entrada", style=DIM), Text("Salida", style=BLUE),
                  Text("Uso", style=DIM))
    total = sum(data["totals"][:2])
    ranked = sorted(data["model_io"].items(), key=lambda pair: -sum(pair[1]))
    for name, (incoming, outgoing) in ranked[:limit]:
        table.add_row(Text(name), compact(incoming), compact(outgoing),
                      f"{(incoming + outgoing) / total:.0%}")
    if not ranked:
        table.add_row("Sin actividad")
    return table


def quota_line(quota):
    if not quota:
        return Text("Sin reporte local de cuota", style=DIM)
    stamp, limits = quota
    parts = []
    for name in ("primary", "secondary"):
        window = limits.get(name) or {}
        minutes, used = window.get("window_minutes"), window.get("used_percent")
        if not minutes or used is None:
            continue
        parts.append(quota_window(minutes, used, window.get("resets_at") or 0))
    return Text(f"Cuota {' / '.join(parts) or 'sin datos'}  ·  {datetime.fromtimestamp(stamp):%d/%m %H:%M}", style=DIM)


def quota_window(minutes, used, reset):
    duration = f"{minutes/1440:g}d" if minutes % 1440 == 0 else f"{minutes/60:g}h"
    return f"{duration} vencida" if 0 < reset <= time.time() else f"{duration} {used:g}%"


def budget(data, goal):
    month = data["monthly"]
    label = f"{exact(month)} / {exact(goal)}  ({month / goal:.0%})" if goal else f"{exact(month)} tokens · sin meta"
    return Group(heading("Meta mensual"), Text(label), quota_line(data["quota"]))


def pc_snapshot():
    ram = psutil.virtual_memory()
    drive = os.environ.get("SystemDrive", "C:") + "\\"
    return psutil.cpu_percent(), ram, psutil.disk_usage(drive)


def footer():
    return Text("1–4 Período   P PC   H Horas   M Meta   Q Salir", style=DIM)


def activity_page(data, days, width, height=24):
    hours = data["hours"]
    peak = "Sin actividad en este período"
    if hours:
        day, hour = max(hours, key=hours.get)
        peak = f"Hora pico: {WEEK[day]} {hour:02}:00  ·  {exact(hours[day, hour])} tokens"
    return Group(header(days), footer(), heatmap(hours, width, max(9, height - 5)),
                 Text(peak, style=GREEN), Text("Intensidad por tokens, hora local.", style=DIM))


def compact_dashboard(data, days, goal, strip, width, height):
    incoming, outgoing, cached = data["totals"]
    content = [header(days), footer(), strip,
               Text(f"Entrada {compact(incoming)}   Salida {compact(outgoing)}", style=WHITE),
               Text(f"Caché {compact(cached)}   Sesiones {data['sessions']}   Turnos {data['turns']}"),
               budget(data, goal)]
    if height >= 12:
        content.append(models(data, 1))
    if height >= 22:
        content.append(timeline(data, days, width))
    if data["errors"]:
        content.append(Text("Lectura parcial del historial", style="yellow"))
    return Group(*content)


def dashboard(data, days, goal, console, interactive):
    w = console.width
    wide = w >= 84
    chart_width = w // 2 - 1 if wide else w
    cpu, ram, disk = pc_snapshot()
    strip = Text(f"PC   CPU {cpu:.0f}%   RAM {ram.percent:.0f}%   Disco {disk.percent:.0f}%", style=GREEN)
    if interactive and console.height < (23 if wide else 33):
        return compact_dashboard(data, days, goal, strip, w, console.height)
    sections = [header(days)]
    if interactive:
        sections.append(footer())
    sections.append(cards(data, w, days))
    bottom = [columns([models(data, 3), budget(data, goal)], 2 if wide else 1)]
    if data["errors"]:
        bottom.append(Text(f"{data['errors']} archivos inaccesibles · totales parciales", style="yellow"))
    bottom.append(strip)
    chart_height = 9
    if wide and interactive:
        fixed = len(console.render_lines(Group(*sections, *bottom), pad=False))
        chart_height = max(9, console.height - fixed)
    charts = [timeline(data, days, chart_width, chart_height), heatmap(data["hours"], chart_width, chart_height)]
    return Group(*sections, columns(charts, 2 if wide else 1), *bottom)


def top_memory():
    ranked = []
    for process in psutil.process_iter(["pid", "name", "memory_info"], ad_value=None):
        info = process.info
        if info["memory_info"]:
            ranked.append((info["memory_info"].rss, info["name"] or "?", info["pid"]))
    return sorted(ranked, reverse=True)[:5]


def pc_page(processes, interactive, height=30):
    cpu, ram, disk = pc_snapshot()
    uptime = timedelta(seconds=int(time.time() - psutil.boot_time()))
    table = Table(box=None, expand=True, header_style=BLUE)
    table.add_column("Proceso")
    table.add_column("PID", justify="right")
    table.add_column("RAM (MiB)", justify="right")
    limit = max(0, height - 9) if interactive else len(processes)
    for memory, name, pid in processes[:limit]:
        table.add_row(Text(name), str(pid), f"{memory / 1024**2:.0f}")
    sections = [heading(f"PULSO   /   PC   /   {platform.node()}"), Text(f"Encendida desde hace {uptime}"),
                Text(f"CPU  {cpu:.0f}%   ·   {psutil.cpu_count()} procesadores lógicos"),
                Text(f"RAM  {ram.percent:.0f}%   ·   {ram.available / GIB:.1f} GiB disponibles de {ram.total/GIB:.1f}"),
                Text(f"Disco  {disk.percent:.0f}%   ·   {disk.free/GIB:.1f} GiB libres de {disk.total/GIB:.1f}"),
                heading("Procesos con más RAM"), table]
    if interactive:
        sections.insert(1, footer())
    return Group(*sections)
