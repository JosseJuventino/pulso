import io
import json
import tempfile
import unittest
from unittest.mock import patch
from datetime import date, datetime, time, timedelta
from pathlib import Path
from rich.console import Console

from usage import Usage, project_identity
from pulso import dashboard
import views


class MonitorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        directory = self.root / "sessions"
        directory.mkdir()
        self.file = directory / "sample.jsonl"
        self.usage = Usage(self.root)
        self.today = date.today()
        self.project = self.root / "tienda-local"
        (self.project / ".git").mkdir(parents=True)
        (self.project / ".git" / "config").write_text(
            '[remote "origin"]\n\turl = https://github.com/ejemplo/tienda.git\n', encoding="utf-8")
        worktree = self.project / "src"
        worktree.mkdir()
        self.add("session_meta", {"id": "one", "model_provider": "openai", "cwd": str(worktree)})
        self.add("turn_context", {"turn_id": "turn-one", "model": "modelo-prueba"})

    def stamp(self, days_ago=0, hour=12, minute=0):
        return datetime.combine(self.today - timedelta(days=days_ago), time(hour, minute)).astimezone().isoformat()

    def add(self, kind, payload, days_ago=0, hour=12):
        record = dict(type=kind, timestamp=self.stamp(days_ago, hour), payload=payload)
        with self.file.open("a", encoding="utf8") as stream:
            print(json.dumps(record), file=stream)

    def tokens(self, incoming, outgoing, cached, days_ago=0, hour=12):
        counts = dict(input_tokens=incoming, output_tokens=outgoing, cached_input_tokens=cached)
        self.add("event_msg", dict(type="token_count", info=dict(total_token_usage=counts)),
                 days_ago, hour)

    def claude(self, *records):
        """Write a Claude Code transcript and make the reader include it."""
        folder = self.root / "claude" / "projects" / "C--dev-blog"
        folder.mkdir(parents=True)
        project = self.root / "blog"
        (project / ".git").mkdir(parents=True)
        with (folder / "chat.jsonl").open("w", encoding="utf8") as stream:
            for kind, minute, message, extra in records:
                print(json.dumps(dict(type=kind, timestamp=self.stamp(0, 15, minute), sessionId="chat",
                                      cwd=str(project), uuid=f"u{minute}", message=message, **extra)),
                      file=stream)
        self.usage.claude = self.root / "claude"

    def summary(self):
        self.usage.refresh()
        return self.usage.summary(7, self.today)

    def test_periods_and_previous_totals(self):
        self.tokens(20, 2, 10, 7)
        self.tokens(120, 12, 50, 0, 9)
        self.tokens(150, 20, 60, 0, 10)
        self.tokens(150, 20, 60, 0, 10)
        summary = self.summary()
        self.assertEqual(tuple(summary["totals"]), (130, 18, 50))
        self.assertEqual(summary["previous"], (20, 2, 1, 1, 0))
        self.assertEqual(summary["input_daily"][self.today], 130)
        self.assertEqual(summary["output_daily"][self.today], 18)
        self.assertEqual(summary["model_io"]["modelo-prueba"], (130, 18))
        self.assertEqual(summary["projects"]["tienda"], (130, 18, 1, ["Codex"]))
        self.assertEqual(summary["project_paths"]["tienda"], [str(self.project.resolve())])
        self.assertEqual(project_identity(str(self.root / "documentos")), ("Sin proyecto", ""))

    def test_empty_and_all_time_have_no_comparison(self):
        self.assertIsNone(self.summary()["previous"])
        self.tokens(1, 2, 0)
        self.usage.refresh()
        self.assertIsNone(self.usage.summary(0)["previous"])

    def test_claude_code_counts_each_response_once_and_times_the_turn(self):
        self.tokens(100, 10, 0)
        usage = dict(input_tokens=5, cache_creation_input_tokens=15, cache_read_input_tokens=80, output_tokens=7)
        reply = dict(id="msg-1", model="claude-prueba", usage=usage)
        self.claude(("user", 0, {"content": "hola"}, {}),
                    ("assistant", 1, reply, {}),
                    ("assistant", 2, reply, {}),
                    ("user", 3, {"content": [{"type": "tool_result"}]}, {}),
                    ("assistant", 6, dict(reply, id="msg-2"), {}),
                    ("user", 7, {"content": "nota interna"}, {"isMeta": True}))
        data = self.summary()
        self.assertEqual(data["agents"]["Claude Code"], (200, 14, 1, 360))
        self.assertEqual(data["agents"]["Codex"][:3], (100, 10, 1))
        self.assertEqual(data["totals"], [300, 24, 160])
        self.assertEqual(data["projects"]["blog"], (200, 14, 1, ["Claude Code"]))
        self.assertEqual(data["project_paths"]["blog"], [str((self.root / "blog").resolve())])
        self.assertEqual(data["model_agent"], {"modelo-prueba": "Codex", "claude-prueba": "Claude Code"})
        self.assertEqual((data["sessions"], data["turns"], data["peak_agents"]), (2, 2, 1))

    def test_wide_and_narrow_dashboard(self):
        self.tokens(1200, 20, 500)
        for width in (60, 128):
            output = io.StringIO()
            console = Console(file=output, width=width, height=40, color_system=None)
            console.print(dashboard(self.summary(), 7, console, True))
            for label in ("RESUMEN", "ENTRADA", "SALIDA", "TAREAS", "TIEMPO DE AGENTE", "TOKENS POR DÍA", "AGENTES",
                          "Codex", "PROYECTOS", "tienda", "MODELOS", "modelo-prueba", "CPU"):
                self.assertIn(label, output.getvalue())
            self.assertLessEqual(max(map(len, output.getvalue().splitlines())), width)

    def test_pc_view_and_partial_quota(self):
        output = io.StringIO()
        console = Console(file=output, width=85, color_system=None)
        console.print(views.pc_page([(2**20, "editor.exe", 123)], False))
        self.assertIn("editor.exe", output.getvalue())
        self.assertIn("GiB libres", output.getvalue())
        self.assertIn("5h vencida", views.quota_line((1000, {"primary": {
            "used_percent": 15, "window_minutes": 300, "resets_at": 2000}})))

    def test_daily_counts_are_distinct_and_resets_use_last_call(self):
        self.tokens(20, 5, 4)
        self.tokens(40, 10, 8)
        self.add("event_msg", {"type": "token_count", "info": {
            "total_token_usage": {"input_tokens": 15, "output_tokens": 7},
            "last_token_usage": {"input_tokens": 5, "output_tokens": 2}}})
        data = self.summary()
        self.assertEqual(data["totals"], [45, 12, 8])
        self.assertEqual(data["session_daily"][self.today], 1)
        self.assertEqual(data["turns"], 1)

    def test_uncached_calls_do_not_recount_prior_tokens(self):
        self.tokens(30, 5, 0, hour=10)
        self.tokens(70, 12, 0, hour=11)
        self.tokens(70, 12, 0, hour=12)
        self.assertEqual(self.summary()["totals"], [70, 12, 0])

    def test_key_navigation_and_cli(self):
        import pulso
        output = io.StringIO()
        console = Console(file=output, width=112, height=35)
        monitor = pulso.Monitor(console, 30, False)
        monitor.usage = self.usage
        for key, label in [("1", "7d"), ("p", "PROCESOS CON MÁS RAM"), ("p", "MODELOS"), ("x", "TOKENS POR DÍA")]:
            monitor.navigate(key)
            output.seek(0)
            output.truncate()
            console.print(monitor.render(True))
            self.assertIn(label, output.getvalue())
        with patch("sys.argv", ["pulso", "--pc", "--resumen"]), patch("pulso.Console", return_value=console):
            pulso.main()
        self.assertIn("GiB libres", output.getvalue())
