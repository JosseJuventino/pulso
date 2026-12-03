import io
import unittest
from unittest.mock import patch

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
        self.assertIn("\x1b[1;1H   encabezado", first)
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

    def test_main_metrics_fit_a_small_window(self):
        from usage import Usage
        console = Console(width=52, height=14, color_system=None, file=io.StringIO())
        with console.capture() as capture:
            console.print(views.dashboard(Usage().summary(7), 7, console, True))
        content = capture.get()
        self.assertLessEqual(len(content.splitlines()), 14)
        for label in ("Entrada", "Salida", "Tareas", "CPU", "salir"):
            self.assertIn(label, content)

    def test_wide_dashboard_fills_viewport_with_or_without_a_sprite(self):
        from usage import Usage
        data = Usage().summary(30)
        sprite = "prueba", {"palette": ["#ffffff"], "rows": ["0.0"] * 21}
        for w, h, art in ((154, 34, sprite), (130, 41, None), (100, 26, sprite), (100, 23, None)):
            console = Console(width=w, height=h, color_system=None, file=io.StringIO())
            with console.capture() as capture:
                console.print(views.dashboard(data, 30, console, True, art))
            lines = capture.get().splitlines()
            self.assertEqual(len(lines), h)
            self.assertIn("CPU", capture.get())
            self.assertIn("RAM", capture.get())
            self.assertIn("GPU", capture.get())
            self.assertIn("DISCO", capture.get())
            self.assertIn("Historial", lines[-1])
            self.assertLessEqual(max(map(len, lines)), w)

    def test_large_figures_keep_their_digits(self):
        self.assertEqual(views.figure("101.5M"), ("101.5", "M"))
        self.assertEqual(views.figure("1 110"), ("1 110", ""))
        self.assertEqual(views.figure("23 min"), ("23", "min"))
        self.assertEqual(views.big("17"), ["▄█  ▀▀█", " █    █", "▀▀▀   ▀"])

    def test_project_labels_link_only_one_unambiguous_path(self):
        from screen import Screen

        linked = views.project_label("tienda", [r"C:\dev\tienda"])
        self.assertEqual(linked.plain, "tienda")
        self.assertEqual(linked.style.link, "file:///C:/dev/tienda/")

        stream = io.StringIO()
        screen = Screen(stream)
        screen.resize(40, 2)
        screen.paint(linked)
        self.assertIn("file:///C:/dev/tienda/", stream.getvalue())
        self.assertIn("\x1b]8;;file:///C:/dev/tienda/", stream.getvalue())
        self.assertNotIn("\x1b]8;id=", stream.getvalue())

        first = stream.getvalue()
        screen.paint(views.project_label("tienda", [r"C:\dev\tienda"]))
        self.assertEqual(first, stream.getvalue())

        ambiguous = views.project_label("tienda", [r"C:\a\tienda", r"D:\b\tienda"])
        self.assertIsNone(getattr(ambiguous.style, "link", None))

    def test_nvidia_usage_is_read_without_a_new_dependency(self):
        with patch("views.subprocess.run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = "37\n"
            self.assertEqual(views.nvidia_percent(), 37)
            run.assert_called_once()
