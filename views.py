"""Terminal views for Pulso. All charts use local dates and recorded token counts."""
import math
import os
import platform
import subprocess
import time
from datetime import date, datetime, timedelta
from functools import lru_cache
from itertools import groupby
from pathlib import Path

import psutil
from rich.console import Group
from rich.style import Style
from rich.text import Text

TEXT, DIM, EDGE, INK = "#c0caf5", "#737aa2", "#3b4261", "#15161e"
BLUE, CYAN, GREEN, YELLOW, ORANGE, PINK, PURPLE = ("#7aa2f7", "#7dcfff", "#9ece6a", "#e0af68", "#ff9e64",
                                                   "#f7768e", "#bb9af7")
BAND = "#1f2335"  # chart background and inactive tab
RISE = (PURPLE, PINK, ORANGE, "#f6e58d")
FALL = (BLUE, CYAN)
LOAD = (GREEN, YELLOW, PINK)
COOL = (BLUE, PURPLE, PINK)
SERIES = (BLUE, PINK, GREEN, PURPLE, CYAN, YELLOW, ORANGE)
# Brand colour for each agent.
AGENTS = {"Claude Code": ("#d97757",), "Codex": ("#5fd4b1",)}
DAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MONTHS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
KEYS = (("1-4", "período"), ("p", "pc"), ("q", "salir"))
BLOCKS = " ▁▂▃▄▅▆▇█"
PIXELS = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
WORDMARK = ("█▀█ █ █ █   █▀▀ █▀█", "█▀▀ █▄█ █▄▄ ▄▄█ █▄█")
# Five pixel rows per glyph, kept for compact numeric rendering helpers.
DIGITS = {"0": "111101101101111", "1": "010110010010111", "2": "111001111100111", "3": "111001111001111",
          "4": "101101111001001", "5": "111100111001111", "6": "111100111101111", "7": "111001001001001",
          "8": "111101111101111", "9": "111101111001111", ".": "00001", " ": "00000"}
GIB = 1024 ** 3
GUTTER = 9
SECTION_GAP = 5
PERIODS = {"1": 7, "2": 30, "3": 90, "4": 0}


def exact(n):
    return f"{n:,}".replace(",", " ")


def compact(n):
    for divisor, suffix in ((10**9, "G"), (10**6, "M"), (1000, "k")):
        if n >= divisor:
            return f"{n / divisor:.1f}{suffix}"
    return str(n)


def duration(seconds):
    if seconds < 3600:
        return f"{seconds / 60:.0f} min"
    return f"{seconds / 3600:.0f} h" if seconds >= 36000 else f"{seconds / 3600:.1f} h"


def channels(color):
    return [int(color[i:i + 2], 16) for i in (1, 3, 5)]


def ramp(stops, t):
    t = min(1, max(0, t)) * (len(stops) - 1)
    i = min(int(t), len(stops) - 2)
    pairs = zip(channels(stops[i]), channels(stops[i + 1]))
    return "#%02x%02x%02x" % tuple(round(a + (b - a) * (t - i)) for a, b in pairs)


def load(percent):
    return GREEN if percent < 60 else YELLOW if percent < 85 else PINK


def tint(agent):
    return AGENTS.get(agent, (TEXT,))[0]


class Grid:
    """Character cells with separate ink and background, so charts can be drawn cell by cell."""

    def __init__(self, width, height, bg=None):
        self.width, self.height = width, height
        self.cells = [[(" ", None, bg)] * width for _ in range(height)]

    def inside(self, x, y):
        return 0 <= x < self.width and 0 <= y < self.height

    def put(self, x, y, text, fg=None):
        for x, char in enumerate(text, x):
            if self.inside(x, y):
                self.cells[y][x] = char, fg, self.cells[y][x][2]

    def shade(self, x, y, bg):
        if self.inside(x, y):
            self.cells[y][x] = *self.cells[y][x][:2], bg

    def rows(self):
        result = []
        for row in self.cells:
            text = line()
            for (fg, bg), run in groupby(row, key=lambda cell: cell[1:]):
                text.append("".join(cell[0] for cell in run), style=f"{fg or 'default'} on {bg or 'default'}")
            result.append(text)
        return result


def line(*parts):
    return Text.assemble(*parts, no_wrap=True, overflow="crop")


def spread(left, right, width):
    """Left and right text on one row; the right side yields when both do not fit."""
    gap = width - left.cell_len - right.cell_len
    return line(left, " " * gap, right) if gap >= 2 else line(left)


def flow(items, width):
    lines = [line()]
    for item in items:
        if lines[-1].cell_len and lines[-1].cell_len + 2 + item.cell_len > width:
            lines.append(line())
        if lines[-1].cell_len:
            lines[-1].append("  ")
        lines[-1].append_text(item)
    return lines


def beside(left, width, right, gap=3):
    """Two blocks of rows next to each other; the left block is `width` cells wide."""
    rows = []
    for i in range(max(len(left), len(right))):
        a = left[i].copy() if i < len(left) else line()
        a.truncate(width)
        rows.append(line(a, " " * (width - a.cell_len + gap), right[i] if i < len(right) else ""))
    return rows


def rule(title, note, width):
    """A section title, a hairline and a note on the right when it fits."""
    head = line((title, f"bold {TEXT}"))
    tail = note if isinstance(note, Text) else Text(note, style=DIM)
    dashes = width - head.cell_len - tail.cell_len - 2
    if not tail.cell_len or dashes < 3:
        return line(head, " ", ("─" * max(0, width - head.cell_len - 1), EDGE))
    return line(head, " ", ("─" * dashes, EDGE), " ", tail)


def bar(width, fraction, stops):
    """A thin line whose coloured part is as long as the fraction it stands for."""
    grid = Grid(width, 1)
    filled = min(width, math.ceil(max(0, fraction) * width))
    for x in range(width):
        grid.put(x, 0, "━" if x < filled else "─", ramp(stops, x / max(1, width - 1)) if x < filled else EDGE)
    return grid.rows()[0]


def split(grid, x, y, width, shares):
    """One thin line divided among agents in proportion to their amounts."""
    total = sum(amount for _, amount in shares)
    grid.put(x, y, "─" * width, EDGE)
    used = start = 0
    for color, amount in shares if total else ():
        used += amount
        end = round(used / total * width)
        grid.put(x + start, y, "━" * (end - start), color)
        start = end


def half_blocks(grid, x0, y0, pixels):
    """Draw rows of pixel colours two per cell: the upper pixel is the ink, the lower one the background."""
    for y in range(len(pixels) // 2):
        for x, (top, bottom) in enumerate(zip(pixels[2 * y], pixels[2 * y + 1])):
            if top:
                grid.put(x0 + x, y0 + y, "▀", top)
                if bottom:
                    grid.shade(x0 + x, y0 + y, bottom)
            elif bottom:
                grid.put(x0 + x, y0 + y, "▄", bottom)


def sprite_rows(sprite):
    colors, rows = sprite["palette"], sprite["rows"]
    if len(rows) % 2:
        rows = ["." * len(rows[0]), *rows]
    grid = Grid(len(rows[0]), len(rows) // 2)
    half_blocks(grid, 0, 0, [[None if char == "." else colors[PIXELS.index(char)] for char in row] for row in rows])
    return grid.rows()


def big(text):
    """Digits five pixels tall at two pixels per cell, as three rows of block characters."""
    rows = ["", "", ""]
    for char in text:
        bits = DIGITS[char]
        wide = len(bits) // 5
        for r in range(3):
            for x in range(wide):
                top = bits[2 * r * wide + x] == "1"
                bottom = r < 2 and bits[(2 * r + 1) * wide + x] == "1"
                rows[r] += "█" if top and bottom else "▀" if top else "▄" if bottom else " "
            rows[r] += " "
    return [row[:-1] for row in rows]


def tabs(days):
    row = line()
    for period in PERIODS.values():
        label = f"{period}d" if period else "Todo"
        row.append(f" {label} ", style=f"bold {INK} on {BLUE}" if days == period else f"{DIM} on {BAND}")
    return row


def clock():
    now = datetime.now()
    return Text(f"{DAYS[now.weekday()]} {now:%H:%M}", style=DIM)


def top_bar(width, days=None, subtitle="Uso de agentes de IA"):
    left = line(("PULSO", f"bold {GREEN}"), (f"  {subtitle}", DIM))
    return spread(left, tabs(days) if days is not None else clock(), width)


def title(width, days, first, pet=None):
    """The wordmark and date, with period filters on their own row."""
    mark = Grid(len(WORDMARK[0]), 2)
    for y, row in enumerate(WORDMARK):
        for x, char in enumerate(row):
            mark.put(x, y, char, ramp((GREEN, CYAN, BLUE, PURPLE), x / (len(row) - 1)))
    top, bottom = mark.rows()
    period = line(bottom, "  ", (f"{first.day} {MONTHS[first.month - 1]} – hoy", DIM))
    if pet:
        period.append_text(line(("  ·  ", EDGE), (pet.capitalize(), GREEN)))
    return [spread(line(top, "  ", ("Uso de agentes de IA", f"bold {TEXT}")), clock(), width),
            period,
            spread(line(("PERÍODO", DIM)), tabs(days), width)]


def keys():
    hints = line(*[part for key, label in KEYS for part in ((key, TEXT), (f" {label}   ", DIM))])
    hints.rstrip()
    return hints


def pc_snapshot():
    ram = psutil.virtual_memory()
    drive = os.environ.get("SystemDrive", "C:") + "\\"
    return psutil.cpu_percent(), ram, psutil.disk_usage(drive)


def nvidia_percent():
    """Current utilization of the first NVIDIA GPU, or None when unavailable."""
    try:
        result = subprocess.run(
            ["nvidia-smi.exe", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=1, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode:
            return None
        return float(result.stdout.splitlines()[0].strip())
    except (FileNotFoundError, OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


@lru_cache(maxsize=1)
def cpu_name():
    """A compact CPU model from Windows' hardware registry."""
    name = platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER", "")
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            name = winreg.QueryValueEx(key, "ProcessorNameString")[0]
    except (ImportError, OSError):
        pass
    name = name.replace("(R)", "").replace("(TM)", "").replace(" CPU", "")
    words = name.split()
    intel = next((word for word in words if word.lower().startswith(("i3-", "i5-", "i7-", "i9-"))), "")
    if intel:
        return intel
    return " ".join(word for word in words if word not in ("Processor",) and not word.endswith("-Core"))


@lru_cache(maxsize=1)
def memory_name():
    """Installed RAM capacity and SMBIOS generation, when Windows exposes it."""
    total = f"{round(psutil.virtual_memory().total / GIB):g} GiB"
    command = "(Get-CimInstance Win32_PhysicalMemory | Select-Object -First 1 -ExpandProperty SMBIOSMemoryType)"
    try:
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                                capture_output=True, text=True, timeout=2, check=False,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        code = int(result.stdout.strip()) if not result.returncode else 0
    except (FileNotFoundError, OSError, subprocess.SubprocessError, ValueError):
        code = 0
    kind = {20: "DDR", 21: "DDR2", 24: "DDR3", 26: "DDR4", 34: "DDR5"}.get(code, "")
    return f"{total} {kind}".rstrip()


@lru_cache(maxsize=1)
def nvidia_name():
    """A compact model name for the first NVIDIA GPU."""
    try:
        result = subprocess.run(["nvidia-smi.exe", "--query-gpu=name", "--format=csv,noheader"],
                                capture_output=True, text=True, timeout=1, check=False,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        name = result.stdout.splitlines()[0].strip() if not result.returncode else ""
    except (FileNotFoundError, OSError, subprocess.SubprocessError, IndexError):
        name = ""
    return name.replace("NVIDIA GeForce ", "").replace("NVIDIA ", "")


def disk_meter(width, percent):
    """System-drive capacity as a static used/total bar, not a time series."""
    drive = os.environ.get("SystemDrive", "C:") + "\\"
    disk = psutil.disk_usage(drive)
    header = line(("DISCO", DIM), " ", (f"{percent:.0f}%", f"bold {load(percent)}"))
    detail = line((f"{disk.used / GIB:.0f}/{disk.total / GIB:.0f} GiB", TEXT))
    free = line((f"{disk.free / GIB:.0f} GiB libres", DIM))
    return [header, detail, line(), bar(width, disk.used / disk.total, (YELLOW, ORANGE, PINK)), line(), free]


def resource_timeline(label, detail, values, width, stops, rows=4):
    """A fixed 0–100% history graph, newest sample at the right edge."""
    current = values[-1] if values else None
    grid = Grid(width, rows + 2)
    grid.put(0, 0, label, DIM)
    value = f"{current:.0f}%" if current is not None else "—"
    grid.put(len(label) + 1, 0, value, f"bold {load(current)}" if current is not None else DIM)
    grid.put(0, 1, detail, TEXT)
    plot = values[-width:]
    offset = width - len(plot)
    for x, value in enumerate(plot, offset):
        if value is None:
            continue
        level = math.ceil(max(0, min(100, value)) * rows * 8 / 100)
        for row in range(rows):
            fill = max(0, min(8, level - row * 8))
            if fill:
                grid.put(x, rows + 1 - row, BLOCKS[fill], ramp(stops, value / 100))
            else:
                grid.put(x, rows + 1 - row, "·", EDGE)
    return grid.rows()


def metric_columns(blocks, width, gap=3):
    """Equally weighted resource graphs across the available terminal width."""
    count = len(blocks)
    available = max(count, width - (count - 1) * gap)
    widths = [(i + 1) * available // count - i * available // count for i in range(count)]
    rows = []
    for y in range(max(map(len, blocks))):
        row = line()
        for i, (block, column) in enumerate(zip(blocks, widths)):
            content = block[y].copy() if y < len(block) else line()
            content.truncate(column)
            row.append_text(content)
            row.append(" " * (column - content.cell_len + (gap if i < count - 1 else 0)))
        rows.append(row)
    return rows


def status(width, interactive, errors=0, samples=None):
    if samples:
        latest = samples[-1]
        cpu, ram, disk = latest[:3]
        gpu = latest[3] if len(latest) > 3 else None
        cpus = [sample[0] for sample in samples]
        rams = [sample[1] for sample in samples]
        gpus = [sample[3] if len(sample) > 3 else None for sample in samples]
    else:
        cpu, memory, drive = pc_snapshot()
        ram, disk = memory.percent, drive.percent
        gpu = nvidia_percent()
        cpus, rams, gpus = [cpu], [ram], [gpu]
    column = max(1, (width - 9) // 4)
    graphs = metric_columns([
        resource_timeline("CPU", cpu_name(), cpus, column, (BLUE, CYAN, GREEN)),
        resource_timeline("RAM", memory_name(), rams, column, (PURPLE, PINK, ORANGE)),
        resource_timeline("GPU", nvidia_name(), gpus, column, (GREEN, YELLOW, PINK)),
        disk_meter(column, disk),
    ], width)
    info = line(("Historial CPU/RAM/GPU · 60 s", DIM))
    if errors:
        info.append(f"   {errors} archivos inaccesibles · totales parciales", style=YELLOW)
    if interactive:
        hints = keys()
        if info.cell_len + hints.cell_len + 2 <= width:
            return [*graphs, spread(info, hints, width)]
        return [*graphs, hints, info]
    return [*graphs, info]


def first_day(data, days):
    today = date.today()
    return today - timedelta(days=days - 1) if days else min(data["input_daily"], default=today)


def daily(series, first, span, count):
    """Sum a per-day series into `count` equal slices of the period."""
    values = [0] * count
    for day, amount in series.items():
        offset = (day - first).days
        if 0 <= offset < span:
            values[offset * count // span] += amount
    return values


def columns(count, width):
    """Where each of `count` bars sits; bars two or more cells wide leave a gap after them."""
    for i in range(count):
        start, end = i * width // count, (i + 1) * width // count
        yield start, end - (end - start >= 2)


def growth(value, baseline):
    return (value - baseline) / baseline * 100 if baseline else None


def ranked_agents(data):
    return sorted(data["agents"], key=lambda name: -sum(data["agents"][name][:2]))


def metrics(data):
    """The four headline figures: label, value, note, change, daily series and colour."""
    incoming, outgoing, cached = data["totals"]
    turns = data["turns"]
    before = data["previous"] or (None,) * 5
    return [
        ("ENTRADA", compact(incoming), f"{cached / incoming:.0%} desde caché" if incoming else "sin consumo",
         growth(incoming, before[0]), data["input_daily"], YELLOW),
        ("SALIDA", compact(outgoing), f"{compact(round(outgoing / turns))} por turno" if turns else "sin turnos",
         growth(outgoing, before[1]), data["output_daily"], BLUE),
        ("TAREAS", exact(data["sessions"]), f"{exact(turns)} turnos",
         growth(data["sessions"], before[2]), data["session_daily"], GREEN),
        ("TIEMPO DE AGENTE", duration(data["seconds"]), f"hasta {data['peak_agents']} a la vez",
         growth(data["seconds"], before[4]), data["time_daily"], PURPLE),
    ]


def figure(value):
    """Split a compact figure into numeric digits and its unit."""
    cut = next((i for i, char in enumerate(value) if char not in DIGITS), len(value))
    return value[:cut].rstrip(), value[cut:].strip()


def metric_lines(metric, shares, width):
    """A headline metric as two unboxed rows, matching the ranked tables below."""
    label, value, note, change, _, color = metric
    grid = Grid(width, 2)
    grid.put(0, 0, label, DIM)
    value_at = min(len(label) + 2, max(0, width - len(value)))
    grid.put(value_at, 0, value, f"bold {color}")
    if change is not None:
        delta = f"{'▲' if change >= 0 else '▼'} {min(999, abs(change)):.0f}%"
        start = width - len(delta)
        if start > value_at + len(value) + 1:
            grid.put(start, 0, delta, GREEN if change >= 0 else PINK)
    note = note[:max(0, width // 2 - 1)]
    grid.put(0, 1, note, DIM)
    track = min(width - len(note) - 2, width // 2)
    if track > 2:
        split(grid, width - track, 1, track, shares)
    return grid.rows()


def summary(data, width, across=2):
    """The four main figures in a compact, borderless summary table."""
    each = (width - 3 * (across - 1)) // across
    specs = metrics(data)
    agents = ranked_agents(data)
    lines = []
    for start in range(0, len(specs), across):
        block = []
        for i, metric in enumerate(specs[start:start + across]):
            index = start + i
            shares = [(tint(name), data["agents"][name][index]) for name in agents]
            item = metric_lines(metric, shares, each)
            block = beside(block, i * (each + 3) - 3, item, 3) if i else item
        lines += block
    return lines


def chips(data):
    return [line((f"{label.capitalize()} ", DIM), (value, color), (f"  {note}", DIM))
            for label, value, note, _, _, color in metrics(data)]


def tokens_note(data, days):
    span = (date.today() - first_day(data, days)).days + 1
    average = compact(round(sum(data["totals"][:2]) / span))
    return f"{len(data['input_daily'])} de {span} días con agentes · {average}/día"


def tokens_chart(data, days, width, rows):
    """Input bars rise from a shared baseline and output bars hang from it, each on its own scale."""
    today = date.today()
    first = first_day(data, days)
    span = (today - first).days + 1
    plot = max(1, width - GUTTER)
    slots = min(span, plot)
    incoming = daily(data["input_daily"], first, span, slots)
    outgoing = daily(data["output_daily"], first, span, slots)
    body = rows - 1
    up = max(1, round(body * 2 / 3))
    down = body - up
    grid = Grid(width, rows)
    for y in range(body):
        for x in range(plot):
            grid.shade(GUTTER + x, y, BAND)
    high, low = max(incoming) or 1, max(outgoing) or 1
    for (start, end), above, below in zip(columns(slots, plot), incoming, outgoing):
        rise, fall = math.ceil(above * up * 8 / high), math.ceil(below * down * 8 / low)
        for x in range(GUTTER + start, GUTTER + end):
            if not rise:
                grid.put(x, up - 1, "▁", EDGE)
            for r in range(up):
                if rise > r * 8:
                    grid.put(x, up - 1 - r, BLOCKS[min(8, rise - r * 8)], ramp(RISE, r / max(1, up - 1)))
            for r in range(down):
                fill = min(8, fall - r * 8)
                if fill > 0:
                    # A lower block in the background colour leaves the top of the cell filled.
                    grid.put(x, up + r, BLOCKS[8 - fill], BAND)
                    grid.shade(x, up + r, ramp(FALL, r / max(1, down - 1)))
    grid.put(0, 0, compact(max(incoming)), f"bold {TEXT}")
    if up > 1:
        grid.put(0, 1, "entrada", ORANGE)
    grid.put(0, up, compact(max(outgoing)), f"bold {TEXT}")
    if down > 1:
        grid.put(0, up + 1, "salida", BLUE)

    def stamp(day):
        return f"{day.day} {MONTHS[day.month - 1]}"

    if span > 1:
        grid.put(GUTTER, body, stamp(first), DIM)
        middle = stamp(first + timedelta(span // 2))
        if plot >= 40:
            grid.put(GUTTER + (plot - len(middle)) // 2, body, middle, DIM)
    grid.put(width - 3, body, "hoy", DIM)
    return grid.rows()


def ranking(items, total, width, limit):
    """A table of (marks, label, input, output, tasks, colour) rows, each with a bar for its share."""
    if not items:
        return [Text("Sin actividad en este período", style=DIM)]
    shown = items if len(items) <= limit else items[:max(1, limit - 1)]
    def label_width(label):
        return label.cell_len if isinstance(label, Text) else len(label)

    name = min(max(label_width(item[1]) for item in shown) + 1, max(8, width // 3))
    track = max(0, width - name - 27)
    lines = [line(" " * (width - 23), (f"{'entrada':>8}", DIM), (f"{'salida':>8}", BLUE), (f"{'tareas':>7}", DIM))]

    def row(marks, label, incoming, outgoing, tasks, color, ink=TEXT):
        length = max(1, round((incoming + outgoing) / (total or 1) * track))
        if isinstance(label, Text):
            label = label.copy()
            label.truncate(name)
            label.append(" " * (name - label.cell_len))
        else:
            label = Text(f"{label[:name]:<{name}}", style=ink)
        return line(marks, label, (f"{'━' * length:<{track}} "[:track + 1], color),
                    (f"{compact(incoming):>8}", ink), (f"{compact(outgoing):>8}", BLUE if ink == TEXT else DIM),
                    (f"{exact(tasks):>7}", DIM))

    lines += [row(*item) for item in shown]
    rest = items[len(shown):]
    if rest and limit > 1:
        lines.append(row(line("   "), f"{len(rest)} más", sum(item[2] for item in rest),
                         sum(item[3] for item in rest), sum(item[4] for item in rest), EDGE, DIM))
    return lines


def dots(agents):
    """One dot per agent in its brand colour, padded to three cells."""
    return line(*[("●", tint(name)) for name in agents[:2]], " " * (3 - min(2, len(agents))))


def model_items(data):
    order = sorted(data["model_io"].items(), key=lambda pair: -sum(pair[1]))
    return [(dots([data["model_agent"].get(model, "")]), model, incoming, outgoing,
             data["model_tasks"].get(model, 0), SERIES[i % len(SERIES)])
            for i, (model, (incoming, outgoing)) in enumerate(order)]


@lru_cache(maxsize=512)
def project_link_style(uri):
    """Keep one complete link style per local project folder."""
    return Style(color=TEXT, underline=True, link=uri)


def project_label(name, paths):
    """A project name linked to its unique local folder for terminal Ctrl+click."""
    if len(paths) != 1:
        return Text(name, style=TEXT)
    try:
        # Keep the trailing slash: terminals such as Warp can then distinguish
        # the OSC 8 target as a directory instead of treating it like a file.
        uri = Path(paths[0]).resolve().as_uri().rstrip("/") + "/"
    except (OSError, ValueError):
        return Text(name, style=TEXT)
    return Text(name, style=project_link_style(uri))


def project_items(data):
    order = sorted(data["projects"].items(), key=lambda pair: -sum(pair[1][:2]))
    paths = data.get("project_paths", {})
    return [(dots(agents), project_label(name, paths.get(name, [])), incoming, outgoing, tasks,
             SERIES[i % len(SERIES)])
            for i, (name, (incoming, outgoing, tasks, agents)) in enumerate(order)]


def agent_items(data):
    return [(dots([name]), name, *data["agents"][name][:3], tint(name)) for name in ranked_agents(data)]


def quota_window(minutes, used, reset):
    span = f"{minutes/1440:g}d" if minutes % 1440 == 0 else f"{minutes/60:g}h"
    return f"{span} vencida" if 0 < reset <= time.time() else f"{span} {used:g}%"


def quota_line(quota):
    """Codex's own report of how much of each rate-limit window is used."""
    if not quota:
        return ""
    parts = []
    for name in ("primary", "secondary"):
        window = quota[1].get(name) or {}
        minutes, used = window.get("window_minutes"), window.get("used_percent")
        if minutes and used is not None:
            parts.append(quota_window(minutes, used, window.get("resets_at") or 0))
    return f"cuota {' · '.join(parts)}" if parts else ""


def agent_lines(data, width, rows):
    """Agents use the same light ranked-table treatment as projects and models."""
    total = sum(data["totals"][:2]) or 1
    return ranking(agent_items(data), total, width, max(1, rows - 1))


def agents_note(data):
    note = count(data["agents"], "agente")
    quota = quota_line(data["quota"])
    return f"{note} · {quota}" if quota else note


def projects_note(data):
    note = count(data["projects"], "proyecto")
    return f"{note} · Ctrl+clic abre" if data["projects"] else note


def count(items, noun):
    return f"{len(items)} {noun}{'s' * (len(items) != 1)}"


def compact_dashboard(data, days, width, height, foot):
    lines = [line(), top_bar(width, days), *flow(chips(data), width)]
    spare = height - len(lines) - len(foot)
    if spare >= 6:
        lines += tokens_chart(data, days, width, spare)
    return Group(*lines, *foot)


def dashboard(data, days, console, interactive, sprite=None, system=None):
    w, h = console.width, console.height
    foot = status(w, interactive, data["errors"], system)
    first = first_day(data, days)
    total = sum(data["totals"][:2])
    if w < 84:
        chart = min(8, max(6, h // 6 + 1)) if interactive else 8
        listed = min(8, (h - 22 - chart - len(foot)) // 2) if interactive else 4
        if listed < 2:
            return compact_dashboard(data, days, w, h, foot)
        lines = [line(), *title(w, days, first), line(), rule("RESUMEN", "", w),
                     *summary(data, w),
                     rule("TOKENS POR DÍA", tokens_note(data, days), w), *tokens_chart(data, days, w, chart),
                     line(),
                     rule("AGENTES", agents_note(data), w), *ranking(agent_items(data), total, w, 2),
                     line(),
                     rule("PROYECTOS", projects_note(data), w),
                     *ranking(project_items(data), total, w, listed),
                     line(),
                     rule("MODELOS", count(data["model_io"], "modelo"), w),
                     *ranking(model_items(data), total, w, listed)]
        if interactive:
            lines += [line()] * max(0, h - len(lines) - len(foot))
        return Group(*lines, *foot)

    art = [line(), *sprite_rows(sprite[1])] if sprite else []
    for art, band in ([(art, max(11, len(art)))] if art else []) + [([], 11)]:
        available = h - band - len(foot)
        if interactive:
            gaps = 2 if available >= 22 else 0
            chart = min(11, max(8, available // 3))
            table_height = available - gaps - chart - 1
        else:
            gaps, chart, table_height = 2, 10, 8
        if table_height >= 6:
            break
    else:
        return compact_dashboard(data, days, w, h, foot)
    gap = [line()] if gaps else []
    listed = min(12, max(3, table_height - 2))
    side = max(row.cell_len for row in art) + 2 if art else 0
    head = [line(), *title(w - side, days, first, sprite[0] if art else None),
            line(), line(),
            rule("RESUMEN", "", w - side),
            *summary(data, w - side)]
    head += [line()] * (band - len(head))
    if art:
        head = beside([line()] * (band - len(art)) + art, side - 2, head, 2)
    left = (w - SECTION_GAP) // 2
    right = w - SECTION_GAP - left
    charts = beside([rule("TOKENS POR DÍA", tokens_note(data, days), left), *tokens_chart(data, days, left, chart)],
                    left, [rule("AGENTES", agents_note(data), right),
                           *agent_lines(data, right, chart)], SECTION_GAP)
    tables = beside([rule("PROYECTOS", projects_note(data), left),
                     *ranking(project_items(data), total, left, listed)], left,
                    [rule("MODELOS", count(data["model_io"], "modelo"), right),
                     *ranking(model_items(data), total, right, listed)], SECTION_GAP)
    tables = tables[:table_height]
    tables += [line()] * (table_height - len(tables))
    return Group(*head, *gap, *charts[:chart + 1], *gap, *tables, *foot)


def top_memory():
    ranked = []
    for process in psutil.process_iter(["pid", "name", "memory_info"], ad_value=None):
        info = process.info
        if info["memory_info"]:
            ranked.append((info["memory_info"].rss, info["name"] or "?", info["pid"]))
    return sorted(ranked, reverse=True)[:12]


def pc_page(processes, interactive, height=30, width=80):
    cpu, ram, disk = pc_snapshot()
    minutes = int(time.time() - psutil.boot_time()) // 60
    uptime = f"encendida hace {minutes // 1440}d {minutes // 60 % 24}h {minutes % 60}m"
    track = max(4, min(48, width - 44))
    lines = [line(),
             spread(line(("PULSO", f"bold {GREEN}"), (f"  PC · {platform.node()}", DIM)), clock(), width),
             rule("SISTEMA", uptime, width)]
    for label, used, note in (
            ("CPU", cpu, f"{psutil.cpu_count()} procesadores lógicos"),
            ("RAM", ram.percent, f"{ram.available / GIB:.1f} GiB disponibles de {ram.total / GIB:.1f}"),
            ("Disco", disk.percent, f"{disk.free / GIB:.1f} GiB libres de {disk.total / GIB:.1f}")):
        lines.append(line((f"{label:<7}", DIM), bar(track, used / 100, LOAD),
                          (f" {used:>3.0f}%  ", load(used)), (note, DIM)))

    foot = [keys()] if interactive else []
    track = max(0, min(36, width - 33))
    name = width - track - 21
    lines += [line(), rule("PROCESOS CON MÁS RAM", "PID  RAM (MiB)", width)]
    shown = processes[:max(0, height - len(lines) - len(foot))] if interactive else processes
    for memory, label, pid in shown:
        lines.append(line((f"{label[:name]:<{name}}", TEXT), " ", bar(track, memory / shown[0][0], COOL), " ",
                          (f"{pid:>8}", DIM), (f"{memory / 1024**2:>11.0f}", TEXT)))
    if interactive:
        lines += [line()] * (height - len(lines) - len(foot))
    return Group(*lines, *foot)
