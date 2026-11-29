import io
import json
import tempfile
import unittest
from datetime import date, datetime, time, timedelta
from pathlib import Path
from rich.console import Console

from usage import Usage
from pulso import dashboard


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
