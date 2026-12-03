"""Read numeric usage events from local Codex rollouts and Claude Code transcripts."""
from __future__ import annotations

import json
import os
from configparser import ConfigParser
from collections import Counter, defaultdict, namedtuple
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path


FIELDS = ("input_tokens", "output_tokens", "cached_input_tokens")
CODEX, CLAUDE = "Codex", "Claude Code"

# delta is (input, output, cached input); input already includes the cached part.
Event = namedtuple("Event", "stamp key day model session turn delta agent project project_path")


def git_dir(marker):
    """Resolve a repository's .git directory, including worktree marker files."""
    if marker.is_dir():
        return marker
    try:
        prefix, location = marker.read_text(encoding="utf-8").strip().split(":", 1)
    except (OSError, ValueError):
        return None
    return (marker.parent / location.strip()).resolve() if prefix.lower() == "gitdir" else None


def remote_name(root, marker):
    """Prefer the origin repository name, falling back to the local root folder."""
    directory = git_dir(marker)
    if directory:
        parser = ConfigParser()
        try:
            parser.read(directory / "config", encoding="utf-8")
            url = parser.get('remote "origin"', "url", fallback="")
        except (OSError, ValueError):
            url = ""
        name = url.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
        if name.endswith(".git"):
            name = name[:-4]
        if name:
            return name
    return root.name


@lru_cache(maxsize=512)
def project_identity(cwd):
    """The nearest local Git repository's display name and root path."""
    if not cwd:
        return "Sin proyecto", ""
    try:
        path = Path(cwd).expanduser().resolve()
    except (OSError, ValueError):
        return "Sin proyecto", ""
    for root in (path, *path.parents):
        marker = root / ".git"
        if marker.exists():
            return remote_name(root, marker), str(root)
    return "Sin proyecto", ""


@dataclass
class Log:
    """One session file, read incrementally from where the last read stopped."""
    offset: int = 0
    file_id: int = 0
    changed: int = 0
    session: str = ""
    model: str = "Sin identificar"
    turn: str = ""
    project: str = "Sin proyecto"
    project_path: str = ""
    events: list = field(default_factory=list)
    spans: list = field(default_factory=list)
    quota: tuple | None = None

    def begin(self, stamp, key):
        self.spans.append([stamp.timestamp(), stamp.timestamp(), key or self.session, self.agent])

    def touch(self, stamp):
        """A turn works from its first record until its last reported activity."""
        if self.spans:
            self.spans[-1][1] = max(self.spans[-1][1], stamp.timestamp())

    def read_tail(self, path):
        with path.open("rb") as stream:
            stream.seek(self.offset)
            for line in stream:
                if not line.endswith(b"\n"):
                    break
                self.offset += len(line)
                if any(tag in line for tag in self.TAGS):
                    try:
                        self.consume(json.loads(line))
                    except (ValueError, KeyError, TypeError, AttributeError):
                        continue


@dataclass
class Rollout(Log):
    """A Codex session. Token reports are cumulative, so usage is their increments."""
    provider: str = ""
    previous: tuple | None = None
    agent = CODEX
    TAGS = (b'"session_meta"', b'"turn_context"', b'"token_count"')

    def consume(self, record):
        kind = record.get("type")
        data = record.get("payload")
        if not isinstance(data, dict):
            return
        if kind == "session_meta":
            self.session = data.get("id") or self.session
            self.provider = (data.get("model_provider") or "").lower()
            self.project, self.project_path = project_identity(data.get("cwd"))
        elif kind == "turn_context":
            self.model = data.get("model") or "Sin identificar"
            turn = data.get("turn_id") or ""
            if self.provider == "openai" and (turn != self.turn or not self.spans):
                self.begin(datetime.fromisoformat(record["timestamp"]), turn)
            self.turn = turn
        elif (kind, data.get("type"), self.provider) == ("event_msg", "token_count", "openai"):
            self.record_count(datetime.fromisoformat(record["timestamp"]), data)

    def record_count(self, stamp, data):
        self.touch(stamp)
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
            key = stamp.timestamp(), current, self.turn or self.session
            self.events.append(Event(stamp.timestamp(), key, stamp.astimezone().date(), self.model,
                                     self.session, self.turn, delta, CODEX, self.project, self.project_path))


@dataclass
class Transcript(Log):
    """A Claude Code session. Each API response reports its own usage, repeated on every line it spans."""
    seen: set = field(default_factory=set)
    agent = CLAUDE
    TAGS = (b'"user"', b'"assistant"')

    def consume(self, record):
        kind = record.get("type")
        message = record.get("message")
        if not isinstance(message, dict) or kind not in ("user", "assistant"):
            return
        stamp = datetime.fromisoformat(record["timestamp"])
        self.session = record.get("sessionId") or self.session
        if kind == "user":
            content = message.get("content")
            typed = isinstance(content, str) or any(block.get("type") != "tool_result" for block in content)
            if typed and not record.get("isMeta"):
                # Subagent prompts add working time but are not turns of their own.
                self.turn = "" if record.get("isSidechain") else record.get("uuid") or ""
                self.begin(stamp, record.get("uuid"))
            return
        self.touch(stamp)
        usage = message.get("usage")
        ident = message.get("id")
        if not isinstance(usage, dict) or ident in self.seen or message.get("model") == "<synthetic>":
            return
        self.seen.add(ident)
        cached = int(usage.get("cache_read_input_tokens") or 0)
        fresh = int(usage.get("input_tokens") or 0) + int(usage.get("cache_creation_input_tokens") or 0)
        delta = fresh + cached, int(usage.get("output_tokens") or 0), cached
        if sum(delta[:2]):
            project, path = project_identity(record.get("cwd"))
            self.events.append(Event(stamp.timestamp(), ident, stamp.astimezone().date(),
                                     message.get("model") or "Sin identificar", self.session, self.turn,
                                     delta, CLAUDE, project, path))


def counters(source):
    return tuple(max(0, int(source.get(k) or 0)) for k in FIELDS)


def increments(current, previous, last):
    if previous is not None:
        delta = tuple(a - b for a, b in zip(current, previous))
        if min(delta) >= 0:
            return delta
    return counters(last) if isinstance(last, dict) else current


class Usage:
    def __init__(self, root=None, claude=None):
        # An explicit Codex root reads only that root, so tests never touch real transcripts.
        if root is None and claude is None:
            claude = Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
        self.root = root or Path(os.getenv("CODEX_HOME") or Path.home() / ".codex")
        self.claude = claude
        self.files = {}
        self.unreadable = 0

    def sources(self):
        for folder in ("sessions", "archived_sessions"):
            for path in (self.root / folder).rglob("*.jsonl"):
                yield path, Rollout
        if self.claude:
            for path in (self.claude / "projects").rglob("*.jsonl"):
                yield path, Transcript

    def refresh(self):
        paths = dict(self.sources())
        self.unreadable = 0
        for missing in self.files.keys() - paths.keys():
            del self.files[missing]
        for path, kind in paths.items():
            try:
                self.refresh_file(path, kind)
            except OSError:
                self.unreadable += 1

    def refresh_file(self, path, kind=Rollout):
        stat = path.stat()
        item = self.files.get(path)
        if (item is None or item.file_id != stat.st_ino or stat.st_size < item.offset
                or (stat.st_size == item.offset and stat.st_mtime_ns != item.changed)):
            item = self.files[path] = kind(file_id=stat.st_ino, session=path.stem)
        if item.offset < stat.st_size:
            item.read_tail(path)
        item.changed = stat.st_mtime_ns

    def summary(self, days, today=None):
        today = today or date.today()
        start = today - timedelta(days=days - 1) if days else date.min
        prior_start = start - timedelta(days=days)
        current = Period()
        previous = Period()
        for event in self.unique_events(today):
            if event.day >= start:
                current.add(event)
            elif event.day >= prior_start:
                previous.add(event)
        for begin, end, _, agent in self.unique_spans():
            day = datetime.fromtimestamp(begin).date()
            if start <= day <= today:
                current.work(day, begin, end, agent)
            elif prior_start <= day < start:
                previous.work(day, begin, end, agent)
        quotas = (item.quota for item in self.files.values() if item.quota)
        quota = max(quotas, default=None, key=lambda q: q[0])
        return dict(totals=current.totals, input_daily=current.input_daily,
                    output_daily=current.output_daily, model_io=dict(current.model_io),
                    previous=previous.comparison(),
                    sessions=len(current.sessions), turns=len(current.turns), quota=quota,
                    session_daily={day: len(ids) for day, ids in current.session_days.items()},
                    seconds=current.seconds, time_daily=current.time_daily,
                    peak_agents=current.busiest(),
                    model_tasks={model: len(ids) for model, ids in current.model_sessions.items()},
                    model_agent=current.model_agent,
                    agents={name: (io[0], io[1], len(ids), current.agent_seconds[name])
                            for name, (io, ids) in current.agents.items()},
                    projects={name: (io[0], io[1], len(ids), sorted(agents))
                              for name, (io, ids, agents) in current.projects.items()},
                    project_paths={name: sorted(paths) for name, paths in current.project_paths.items()},
                    errors=self.unreadable)

    def unique_events(self, today):
        seen = set()
        for item in self.files.values():
            for event in item.events:
                if event.day <= today and event.key not in seen:
                    seen.add(event.key)
                    yield event

    def unique_spans(self):
        seen = set()
        for item in self.files.values():
            for begin, end, key, agent in item.spans:
                if (begin, key) not in seen:
                    seen.add((begin, key))
                    yield begin, end, key, agent


class Period:
    def __init__(self):
        self.input_daily = Counter()
        self.output_daily = Counter()
        self.model_io = defaultdict(lambda: (0, 0))
        self.sessions = set()
        self.turns = set()
        self.session_days = defaultdict(set)
        self.totals = [0, 0, 0]
        self.model_sessions = defaultdict(set)
        self.model_agent = {}
        self.agents = defaultdict(lambda: ([0, 0], set()))
        self.agent_seconds = Counter()
        self.projects = defaultdict(lambda: ([0, 0], set(), set()))
        self.project_paths = defaultdict(set)
        self.seconds = 0
        self.time_daily = Counter()
        self.spans = []

    def add(self, event):
        incoming, outgoing, _ = event.delta
        self.input_daily[event.day] += incoming
        self.output_daily[event.day] += outgoing
        prior_in, prior_out = self.model_io[event.model]
        self.model_io[event.model] = prior_in + incoming, prior_out + outgoing
        self.model_agent[event.model] = event.agent
        self.sessions.add(event.session)
        self.model_sessions[event.model].add(event.session)
        self.session_days[event.day].add(event.session)
        if event.turn:
            self.turns.add(event.turn)
        io, ids = self.agents[event.agent]
        io[0] += incoming
        io[1] += outgoing
        ids.add(event.session)
        if event.project_path:
            io, ids, agents = self.projects[event.project]
            io[0] += incoming
            io[1] += outgoing
            ids.add(event.session)
            agents.add(event.agent)
            self.project_paths[event.project].add(event.project_path)
        for i, value in enumerate(event.delta):
            self.totals[i] += value

    def work(self, day, begin, end, agent):
        self.seconds += end - begin
        self.agent_seconds[agent] += end - begin
        self.time_daily[day] += end - begin
        self.spans.append((begin, end))

    def busiest(self):
        """The most turns that were running at the same moment."""
        marks = sorted(mark for begin, end in self.spans if end > begin for mark in ((begin, 1), (end, -1)))
        running = peak = 0
        for _, step in marks:
            running += step
            peak = max(peak, running)
        return peak

    def comparison(self):
        if self.sessions:
            return self.totals[0], self.totals[1], len(self.sessions), len(self.turns), self.seconds
        return None
