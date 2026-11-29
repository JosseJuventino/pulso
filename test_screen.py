import io
import unittest
from collections import Counter

from rich.console import Console
from rich.text import Text

import views


class ScreenTests(unittest.TestCase):
    def test_repaint_is_bounded_and_skips_unchanged_rows(self):
        from screen import Screen
        stream = io.StringIO()
        screen = Screen(stream)
        screen.resize(16, 3)
        screen.paint(Text("encabezado\nA\nB\nfuera"))
        first = stream.getvalue()
        self.assertNotIn("fuera", first)
        self.assertNotIn("\n", first)
        screen.paint(Text("encabezado\nA\nB\nfuera"))
        self.assertEqual(first, stream.getvalue())
        screen.paint(Text("encabezado\nC"))
        diff = stream.getvalue()[len(first):]
        self.assertNotIn("encabezado", diff)
        self.assertIn("\x1b[2;1H", diff)
        self.assertIn("\x1b[3;1H", diff)
        self.assertNotIn("\n", diff)
        screen.resize(5, 2)
        screen.paint(Text("1234567\nfin"))
        self.assertNotIn("12345", stream.getvalue()[len(first + diff):])

    def test_hour_view_uses_the_available_area(self):
        hours = Counter({(2, 19): 210})
        console = Console(width=140, height=38, color_system=None, file=io.StringIO())
        page = views.activity_page({"hours": hours}, 7, 140, 38)
        with console.capture() as capture:
            console.print(page)
        lines = capture.get().splitlines()
        self.assertLessEqual(len(lines), 38)
        self.assertGreaterEqual(len(lines), 29)
        self.assertGreater(max(len(line.rstrip()) for line in lines), 110)
        self.assertIn("19:00", capture.get())

    def test_main_metrics_fit_a_small_window(self):
        from usage import Usage
        console = Console(width=52, height=14, color_system=None, file=io.StringIO())
        with console.capture() as capture:
            console.print(views.dashboard(Usage().summary(7), 7, 0, console, True))
        content = capture.get()
        self.assertLessEqual(len(content.splitlines()), 14)
        for label in ("Entrada", "Salida", "Meta", "CPU", "Salir"):
            self.assertIn(label, content)

    def test_wide_dashboard_fills_viewport_and_distributes_days(self):
        from usage import Usage
        data = Usage().summary(30)
        for w, h in ((154, 34), (130, 41), (100, 26)):
            console = Console(width=w, height=h, color_system=None, file=io.StringIO())
            with console.capture() as capture:
                console.print(views.dashboard(data, 30, 0, console, True))
            lines = capture.get().splitlines()
            self.assertEqual(len(lines), h)
            self.assertIn("CPU", lines[-1])
            self.assertTrue(any("─" * (w // 2 - 5) in line for line in lines))
