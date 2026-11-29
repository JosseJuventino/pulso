import io
import json
import tempfile
import unittest
from unittest.mock import patch
from datetime import date, datetime, time, timedelta
from pathlib import Path
from rich.console import Console

from usage import Usage
from pulso import dashboard
import views


class MonitorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        directory = root / "sessions"
        directory.mkdir()
        self.file = directory / "sample.jsonl"
        self.usage = Usage(root)
        self.today = date.today()
        self.add("session_meta", {"id": "one", "model_provider": "openai"})
        self.add("turn_context", {"turn_id": "turn-one", "model": "modelo-prueba"})

    def add(self, kind, payload, days_ago=0, hour=12):
        stamp = datetime.combine(self.today - timedelta(days=days_ago), time(hour)).astimezone()
        record = dict(type=kind, timestamp=stamp.isoformat(), payload=payload)
        with self.file.open("a", encoding="utf8") as stream:
            print(json.dumps(record), file=stream)

    def tokens(self, incoming, outgoing, cached, days_ago=0, hour=12):
        counts = dict(input_tokens=incoming, output_tokens=outgoing, cached_input_tokens=cached)
        self.add("event_msg", dict(type="token_count", info=dict(total_token_usage=counts)),
                 days_ago, hour)

    def summary(self):
        self.usage.refresh()
        return self.usage.summary(7, self.today)

    def test_periods_and_local_hours(self):
        self.tokens(20, 2, 10, 7)
        self.tokens(120, 12, 50, 0, 9)
        self.tokens(150, 20, 60, 0, 10)
        self.tokens(150, 20, 60, 0, 10)
        summary = self.summary()
        self.assertEqual(tuple(summary["totals"]), (130, 18, 50))
        self.assertEqual(summary["previous"], (20, 2, 1, 1))
        self.assertEqual(summary["input_daily"][self.today], 130)
        self.assertEqual(summary["output_daily"][self.today], 18)
        self.assertEqual(summary["hours"][(self.today.weekday(), 9)], 110)
        self.assertEqual(summary["hours"][(self.today.weekday(), 10)], 38)
        self.assertEqual(summary["model_io"]["modelo-prueba"], (130, 18))

    def test_empty_and_all_time_have_no_comparison(self):
        self.assertIsNone(self.summary()["previous"])
        self.tokens(1, 2, 0)
        self.usage.refresh()
        self.assertIsNone(self.usage.summary(0)["previous"])

    def test_wide_and_narrow_dashboard(self):
        self.tokens(1200, 20, 500)
        for width in (60, 128):
            output = io.StringIO()
            console = Console(file=output, width=width, height=40, color_system=None)
            console.print(dashboard(self.summary(), 7, 2500, console, True))
            for label in ("Entrada", "Salida", "Tokens por día", "Actividad por hora", "Modelos",
                          "modelo-prueba", "Meta", "CPU"):
                self.assertIn(label, output.getvalue())
            self.assertLessEqual(max(map(len, output.getvalue().splitlines())), width)

    def test_heat_page_shows_peak_and_local_hour(self):
        self.tokens(10, 2, 0, hour=3)
        self.tokens(62, 5, 20, hour=19)
        output = io.StringIO()
        console = Console(file=output, width=46, color_system=None)
        console.print(views.activity_page(self.summary(), 7, console.width))
        self.assertIn("19:00", output.getvalue())
        self.assertIn("55 tokens", output.getvalue())

    def test_pc_view_and_partial_quota(self):
        output = io.StringIO()
        console = Console(file=output, width=85, color_system=None)
        console.print(views.pc_page([(2**20, "editor.exe", 123)], False))
        self.assertIn("editor.exe", output.getvalue())
        self.assertIn("GiB libres", output.getvalue())
        console.print(views.quota_line((1000, {"primary": {"used_percent": 15,
                    "window_minutes": 300, "resets_at": 2000}})))
        self.assertIn("5h vencida", output.getvalue())

    def test_meta_is_local_and_month_ignores_selected_period(self):
        from pulso import get_goal, put_goal
        with patch("pulso.CONFIG", self.file.parent / "goal.json"):
            self.assertEqual(get_goal(), 0)
            put_goal(300)
            self.assertEqual(get_goal(), 300)
            with self.assertRaises(ValueError):
                put_goal(-2)
        self.tokens(10, 3, 2)
        self.assertEqual(self.summary()["monthly"], 13)

    def test_daily_counts_are_distinct_and_resets_use_last_call(self):
        self.tokens(20, 5, 4)
        self.tokens(40, 10, 8)
        self.add("event_msg", {"type": "token_count", "info": {
            "total_token_usage": {"input_tokens": 15, "output_tokens": 7},
            "last_token_usage": {"input_tokens": 5, "output_tokens": 2}}})
        data = self.summary()
        self.assertEqual(data["totals"], [45, 12, 8])
        self.assertEqual(data["session_daily"][self.today], 1)
        self.assertEqual(data["turn_daily"][self.today], 1)

    def test_uncached_calls_do_not_recount_prior_tokens(self):
        self.tokens(30, 5, 0, hour=10)
        self.tokens(70, 12, 0, hour=11)
        self.tokens(70, 12, 0, hour=12)
        data = self.summary()
        self.assertEqual(data["totals"], [70, 12, 0])
        self.assertEqual(data["hours"][self.today.weekday(), 11], 47)

    def test_key_navigation_and_cli(self):
        import pulso
        output = io.StringIO()
        console = Console(file=output, width=112, height=35)
        monitor = pulso.Monitor(console, 30, False)
        monitor.usage = self.usage
        for key, label in [("1", "7d"), ("h", "Actividad por hora"), ("p", "Procesos con más RAM"),
                           ("p", "Modelos"), ("x", "Tokens por día")]:
            monitor.navigate(key)
            output.seek(0)
            output.truncate()
            console.print(monitor.render(True))
            self.assertIn(label, output.getvalue())
        with patch("sys.argv", ["pulso", "--pc", "--resumen"]), patch("pulso.Console", return_value=console):
            pulso.main()
        self.assertIn("GiB libres", output.getvalue())
