"""Read numeric usage events from local Codex rollouts."""
from __future__ import annotations

import json
import os
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path


FIELDS = ("input_tokens", "output_tokens", "cached_input_tokens")


@dataclass
class Rollout:
    offset: int = 0
    file_id: int = 0
    changed: int = 0
    session: str = ""
    model: str = "Sin identificar"
    turn: str = ""
    provider: str = ""
    previous: tuple | None = None
    events: list = field(default_factory=list)
    quota: tuple | None = None

    def consume(self, record):
        kind = record.get("type")
        data = record.get("payload")
        if not isinstance(data, dict):
            return
        if kind == "session_meta":
            self.session = data.get("id") or self.session
            self.provider = (data.get("model_provider") or "").lower()
        elif kind == "turn_context":
            self.model = data.get("model") or "Sin identificar"
            self.turn = data.get("turn_id") or ""
        elif (kind, data.get("type"), self.provider) == ("event_msg", "token_count", "openai"):
            self.record_count(datetime.fromisoformat(record["timestamp"]), data)

    def record_count(self, stamp, data):
        limit = data.get("rate_limits")
        if isinstance(limit, dict) and limit.get("limit_id") in ("codex", None):
            if limit.get("primary") or limit.get("secondary"):
                self.quota = stamp.timestamp(), limit
        info = data.get("info") or {}
        total = info.get("total_token_usage")
        if not isinstance(total, dict):
            return
        current = counters(total)
        delta = increments(current, self.previous, info.get("last_token_usage"))
        self.previous = current
        if sum(delta[:2]):
            self.events.append((stamp.timestamp(), current, stamp.astimezone().date(),
                                self.model, self.session, self.turn, delta))

    def read_tail(self, path):
        with path.open("rb") as stream:
            stream.seek(self.offset)
            for line in stream:
                if not line.endswith(b"\n"):
                    break
                self.offset += len(line)
                if any(tag in line for tag in (b'"session_meta"', b'"turn_context"', b'"token_count"')):
                    try:
                        self.consume(json.loads(line))
                    except (ValueError, KeyError, TypeError, AttributeError):
                        continue


def counters(source):
    return tuple(max(0, int(source.get(k) or 0)) for k in FIELDS)


def increments(current, previous, last):
    if previous is not None:
        delta = tuple(a - b for a, b in zip(current, previous))
        if min(delta) >= 0:
            return delta
    return counters(last) if isinstance(last, dict) else current


class Usage:
    def __init__(self, root=None):
        self.root = root or Path(os.getenv("CODEX_HOME") or Path.home() / ".codex")
        self.files = {}
        self.unreadable = 0

    def refresh(self):
        paths = set()
        self.unreadable = 0
        for folder in ("sessions", "archived_sessions"):
            paths.update((self.root / folder).rglob("*.jsonl"))
        for missing in self.files.keys() - paths:
            del self.files[missing]
        for path in paths:
            try:
                self.refresh_file(path)
            except OSError:
                self.unreadable += 1

    def refresh_file(self, path):
        stat = path.stat()
        item = self.files.get(path)
        if (item is None or item.file_id != stat.st_ino or stat.st_size < item.offset
                or (stat.st_size == item.offset and stat.st_mtime_ns != item.changed)):
            item = self.files[path] = Rollout(file_id=stat.st_ino, session=path.stem)
        if item.offset < stat.st_size:
            item.read_tail(path)
        item.changed = stat.st_mtime_ns

    def summary(self, days, today=None):
        today = today or date.today()
        start = today - timedelta(days=days - 1) if days else date.min
        prior_start = start - timedelta(days=days)
        events = list(self.unique_events(today))
        current = Period()
        previous = Period()
        for event in events:
            day = event[2]
            if day >= start:
                current.add(event)
            elif day >= prior_start:
                previous.add(event)
        monthly = sum(e[-1][0] + e[-1][1] for e in events if e[2] >= today.replace(day=1))
        quotas = (item.quota for item in self.files.values() if item.quota)
        quota = max(quotas, default=None, key=lambda q: q[0])
        return dict(totals=current.totals, input_daily=current.input_daily,
                    output_daily=current.output_daily, model_io=dict(current.model_io),
                    monthly=monthly, hours=current.hours, previous=previous.comparison(),
                    sessions=len(current.sessions), turns=len(current.turns), quota=quota,
                    session_daily={day: len(ids) for day, ids in current.session_days.items()},
                    turn_daily={day: len(ids) for day, ids in current.turn_days.items()},
                    errors=self.unreadable)

    def unique_events(self, today):
        seen = set()
        for item in self.files.values():
            for event in item.events:
                stamp, cumulative, day, _, session, turn, _ = event
                key = (stamp, cumulative, turn or session)
                if day <= today and key not in seen:
                    seen.add(key)
                    yield event


class Period:
    def __init__(self):
        self.input_daily = Counter()
        self.output_daily = Counter()
        self.model_io = defaultdict(lambda: (0, 0))
        self.hours = Counter()
        self.sessions = set()
        self.turns = set()
        self.session_days = defaultdict(set)
        self.turn_days = defaultdict(set)
        self.totals = [0, 0, 0]

    def add(self, event):
        stamp, _, day, model, session, turn, delta = event
        incoming, outgoing, _ = delta
        self.input_daily[day] += incoming
        self.output_daily[day] += outgoing
        self.hours[day.weekday(), datetime.fromtimestamp(stamp).hour] += incoming + outgoing
        prior_in, prior_out = self.model_io[model]
        self.model_io[model] = prior_in + incoming, prior_out + outgoing
        self.sessions.add(session)
        self.session_days[day].add(session)
        if turn:
            self.turns.add(turn)
            self.turn_days[day].add(turn)
        for i, value in enumerate(delta):
            self.totals[i] += value

    def comparison(self):
        if self.sessions:
            return self.totals[0], self.totals[1], len(self.sessions), len(self.turns)
        return None
