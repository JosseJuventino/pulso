"""Read numeric usage events from local Codex rollouts."""
from __future__ import annotations

import json
import os
from collections import Counter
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
            self.provider = data.get("model_provider") or ""
        elif kind == "turn_context":
            self.model = data.get("model") or "Sin identificar"
            self.turn = data.get("turn_id") or ""
        elif kind == "event_msg" and data.get("type") == "token_count":
            if self.provider.lower() != "openai":
                return
            stamp = datetime.fromisoformat(record["timestamp"])
            local_day = stamp.astimezone().date()
            limit = data.get("rate_limits")
            if isinstance(limit, dict) and limit.get("limit_id") in ("codex", None):
                if limit.get("primary") or limit.get("secondary"):
                    self.quota = (stamp.timestamp(), limit)
            info = data.get("info") or {}
            total = info.get("total_token_usage")
            last = info.get("last_token_usage")
            if not isinstance(total, dict):
                return
            current = tuple(int(total.get(k) or 0) for k in FIELDS)
            if current == self.previous:
                return
            if self.previous is not None and all(a >= b for a, b in zip(current, self.previous)):
                delta = tuple(a - b for a, b in zip(current, self.previous))
            else:
                source = last if isinstance(last, dict) else total
                delta = tuple(max(0, int(source.get(k) or 0)) for k in FIELDS)
            self.previous = current
            if delta[0] + delta[1]:
                self.events.append((stamp.timestamp(), current, local_day, self.model,
                                    self.session, self.turn, delta))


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
                stat = path.stat()
                item = self.files.get(path)
                if (item is None or item.file_id != stat.st_ino or stat.st_size < item.offset
                        or (stat.st_size == item.offset and stat.st_mtime_ns != item.changed)):
                    item = self.files[path] = Rollout(file_id=stat.st_ino, session=path.stem)
                if item.offset == stat.st_size:
                    continue
                with path.open("rb") as stream:
                    stream.seek(item.offset)
                    for line in stream:
                        if not line.endswith(b"\n"):
                            break  # An active writer can be partway through its last record.
                        item.offset += len(line)
                        if any(tag in line for tag in (b'"session_meta"', b'"turn_context"', b'"token_count"')):
                            try:
                                item.consume(json.loads(line))
                            except (ValueError, KeyError, TypeError, AttributeError):
                                continue
                item.changed = stat.st_mtime_ns
            except OSError:
                self.unreadable += 1

    def summary(self, days, today=None):
        today = today or date.today()
        start = today - timedelta(days=days - 1) if days else date.min
        month = today.replace(day=1)
        daily, models = Counter(), Counter()
        sessions, turns, seen = set(), set(), set()
        totals = [0, 0, 0]
        monthly = 0
        quota = None
        for item in self.files.values():
            if item.quota and (quota is None or item.quota[0] > quota[0]):
                quota = item.quota
            for stamp, cumulative, day, model, session, turn, delta in item.events:
                # Archived copies and forks may repeat the same original accounting event.
                key = (stamp, cumulative, turn)
                if key in seen or day > today:
                    continue
                seen.add(key)
                amount = delta[0] + delta[1]
                if day >= month:
                    monthly += amount
                if day < start:
                    continue
                daily[day] += amount
                models[model] += amount
                sessions.add(session)
                if turn:
                    turns.add(turn)
                for i, n in enumerate(delta):
                    totals[i] += n
        return dict(totals=totals, daily=daily, models=models, monthly=monthly,
                    sessions=len(sessions), turns=len(turns), quota=quota, errors=self.unreadable)
