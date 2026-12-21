"""Local task model, query engine and durable JSON storage."""
import base64
import calendar
import fcntl
import json
import logging
import os
import re
import shlex
import tempfile
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from uuid import uuid4

PRIORITIES = ("High", "Medium", "Low")
COLORS = {"Teal": "#07836c", "Blue": "#3676cd", "Violet": "#8562cc",
          "Rose": "#c84167", "Amber": "#b86a12", "Slate": "#64748b"}
UNITS = ("Never", "Days", "Weeks", "Months")
ORDERS = ("Newest first", "Oldest first", "Due date", "Priority", "Manual", "Title A–Z")


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def today_iso():
    return date.today().isoformat()


def next_month(day):
    return day.replace(day=1) + timedelta(days=calendar.monthrange(day.year, day.month)[1])


def uid():
    return uuid4().hex


def check_text(value):
    if not isinstance(value, str) or "\0" in value:
        raise ValueError("Expected text")
    value.encode("utf-8")


@dataclass(frozen=True)
class Task:
    title: str
    created_at: str
    completed: bool = False
    completed_at: str = None
    id: str = field(default_factory=uid)
    notes: str = ""
    due: str = field(default_factory=today_iso)
    deadline_time: str = ""
    deleted_at: str = ""
    muted: bool = False
    undated: bool = False
    deleted_by: str = ""
    retention_days: int = 30
    time: str = ""
    minutes: int = 30
    priority: str = "Medium"
    folder: str = ""
    project: str = ""
    section: str = ""
    tags: list = field(default_factory=list)
    color: str = "Teal"
    steps: list = field(default_factory=list)
    doing: bool = False
    repeat: str = "Never"
    interval: int = 1
    anchor: int = 0
    previous: str = ""
    habit: bool = False
    reminder: str = ""
    place: str = ""
    owner: str = ""
    watchers: list = field(default_factory=list)
    comments: list = field(default_factory=list)
    files: list = field(default_factory=list)
    history: list = field(default_factory=list)

    def __post_init__(self):
        for name, spec in self.__dataclass_fields__.items():
            value = getattr(self, name)
            if name == "completed_at" and value is None:
                continue
            if type(value) is not spec.type:
                raise ValueError(f"Invalid {name}")
            if spec.type is str:
                check_text(value)
        if not self.title.strip() or any(c in self.title for c in "\r\n"):
            raise ValueError("Enter a single-line title")
        if not re.fullmatch(r"[0-9a-f]{32}", self.id):
            raise ValueError("Invalid task ID")
        if self.completed != (self.completed_at is not None) or (self.completed and self.doing):
            raise ValueError("Inconsistent status")
        datetime.fromisoformat(self.created_at)
        if self.completed:
            datetime.fromisoformat(self.completed_at)
        if (not self.due and not self.undated) or (self.due and date.fromisoformat(self.due).isoformat() != self.due):
            raise ValueError("A deadline date is required. Use YYYY-MM-DD.")
        if self.deadline_time:
            if not re.fullmatch(r"[0-9]{2}:[0-9]{2}", self.deadline_time):
                raise ValueError("Use HH:MM for the deadline time")
            datetime.strptime(self.deadline_time, "%H:%M")
        if not 1 <= self.retention_days <= 3650:
            raise ValueError("Invalid retention")
        if self.deleted_at:
            stamp = datetime.fromisoformat(self.deleted_at)
            if stamp.date().isoformat() != self.deleted_at[:10]:
                raise ValueError("Invalid deletion date")
        if self.time:
            if not self.due or not re.fullmatch(r"\d\d:\d\d", self.time):
                raise ValueError("Set a date and use HH:MM for the start")
            datetime.strptime(self.time, "%H:%M")
        if self.reminder:
            # 2.0 accepted single-digit months, days and hours. Normalize for ISO parsing.
            parsed = datetime.strptime(self.reminder, "%Y-%m-%d %H:%M")
            object.__setattr__(self, "reminder", parsed.isoformat(sep=" ", timespec="minutes"))
        if self.priority not in PRIORITIES or self.color not in COLORS or self.repeat not in UNITS:
            raise ValueError("Invalid priority, color or recurrence")
        if not (1 <= self.minutes <= 1440 and 1 <= self.interval <= 999 and 0 <= self.anchor <= 31):
            raise ValueError("Invalid duration or repeat interval")
        if self.habit and self.repeat == "Never":
            raise ValueError("Choose how frequently this habit repeats")
        for text in self.tags + self.watchers + self.comments + self.history:
            check_text(text)
        for step in self.steps:
            if not isinstance(step, list) or len(step) != 2 or type(step[1]) is not bool:
                raise ValueError("Invalid checklist")
            check_text(step[0])
        for item in self.files:
            if not isinstance(item, list) or len(item) != 2:
                raise ValueError("Invalid attachment")
            check_text(item[0])
            check_text(item[1])
            if not item[0] or Path(item[0]).name != item[0] or item[0] in (".", ".."):
                raise ValueError("Invalid filename")
            base64.b64decode(item[1], validate=True)

    def expiry(self):
        stamp = datetime.fromisoformat(self.deleted_at)
        return datetime.fromtimestamp(stamp.timestamp() + 86400 * self.retention_days).astimezone()

    def expired(self, clock):
        if not self.deleted_at:
            return False
        if not isinstance(clock, datetime):
            clock = datetime.combine(clock, datetime.min.time())
        return self.expiry().timestamp() <= clock.timestamp()

    def overdue(self, clock):
        if self.completed or self.deleted_at or self.undated:
            return False
        end = datetime.fromisoformat(self.due + "T" + (self.deadline_time or "23:59"))
        return clock.replace(second=0, microsecond=0, tzinfo=None) > end

    def toggle(self):
        return replace(self, completed=not self.completed, doing=False,
                       completed_at=None if self.completed else now())

    def on_dashboard(self, today):
        if self.deleted_at:
            return False
        if self.completed:
            return self.completed_at[:10] == today or self.due == today
        return self.undated or self.due <= today

    def log(self, actor, message):
        return replace(self, history=self.history + [f"{now()[:16].replace('T', ' ')}  ·  {actor}  ·  {message}"])

    def following(self):
        start = date.fromisoformat(self.due)
        anchor = self.anchor or start.day
        if self.repeat == "Months":
            year, month = divmod(start.year * 12 + start.month - 1 + self.interval, 12)
            end = date(year, month + 1, min(anchor, calendar.monthrange(year, month + 1)[1]))
        else:
            end = start + timedelta(days=self.interval * (7 if self.repeat == "Weeks" else 1))
        reminder = ""
        if self.reminder:
            reminder = (datetime.fromisoformat(self.reminder) + (end - start)).strftime("%Y-%m-%d %H:%M")
        return replace(self, id=uid(), previous=self.id, created_at=now(), completed=False,
                       completed_at=None, doing=False, due=end.isoformat(), reminder=reminder,
                       anchor=anchor, steps=[[name, False] for name, _ in self.steps],
                       history=[], comments=[])


def quick_add(text, today=None):
    """Extract common English dates, times, priorities, owners and labels."""
    today = today or date.today()
    original = text.strip()
    args = {"tags": [], "due": today.isoformat()}

    def capture(pattern):
        nonlocal text
        match = re.search(pattern, text, re.I)
        if match:
            text = text[:match.start()] + " " + text[match.end():]
        return match

    repeat = capture(r"\b(daily|weekly|monthly|every\s+(?:(\d+)\s+)?(day|week|month)s?)\b")
    if repeat:
        args["repeat"] = (repeat[3] or {"daily": "day", "weekly": "week",
                                          "monthly": "month"}[repeat[1].lower()]).title() + "s"
        args["interval"] = int(repeat[2] or 1)
    days = "monday tuesday wednesday thursday friday saturday sunday".split()
    when = capture(r"\b(?:on\s+|by\s+)?(today|tomorrow|\d{4}-\d\d-\d\d|" + "|".join(days) + r")\b")
    day = today
    if when:
        token = when[1].lower()
        if token in days:
            day += timedelta(days=(days.index(token) - today.weekday()) % 7)
        elif token == "tomorrow":
            day += timedelta(days=1)
        elif token != "today":
            day = date.fromisoformat(token)
    clock = capture(r"\b(?:(?:at|by)\s+)?(\d{1,2})(?::(\d\d))?\s*(am|pm)\b|\b(?:(?:at|by)\s+)?(\d{1,2}):(\d\d)\b")
    if clock:
        hour = int(clock[1] or clock[4])
        if clock[3]:
            if not 1 <= hour <= 12:
                raise ValueError("Use 1–12 with am or pm")
            hour = hour % 12 + (12 if clock[3].lower() == "pm" else 0)
        deadline = clock[0].lower().startswith("by ") or (when and when[0].lower().startswith("by "))
        args["deadline_time" if deadline else "time"] = f"{hour:02}:{clock[2] or clock[5] or '00'}"
    if clock or when or repeat:
        args["due"] = day.isoformat()
    priority = capture(r"(?<!\S)!(high|medium|low)\b")
    if priority:
        args["priority"] = priority[1].title()
    owner = capture(r"(?<!\S)@([\w.-]+)")
    if owner:
        args["owner"] = owner[1]
    project = capture(r"(?<!\S)\+([\w.-]+)")
    if project:
        args["project"] = project[1]
    while True:
        tag = capture(r"(?<!\S)#([\w-]+)")
        if not tag:
            break
        args["tags"].append(tag[1])
    if not text.strip():
        return Task(original, now(), due=today.isoformat())
    return Task(" ".join(text.split()), now(), **args)


def matches(t, query):
    try:
        terms = shlex.split(query.casefold())
    except ValueError:
        terms = query.casefold().split()
    words = " ".join([t.title, t.notes, t.owner, t.project, t.folder, t.section,
                      t.priority, *t.tags, *t.watchers, *t.comments, *(s[0] for s in t.steps)]).casefold()
    for token in terms:
        key, sep, val = token.partition(":")
        if token.startswith("#"):
            if token[1:] not in [tag.casefold() for tag in t.tags]:
                return False
        elif sep and key in ("priority", "owner", "project", "folder", "section", "color", "due"):
            if getattr(t, key).casefold() != val:
                return False
        elif token not in words:
            return False
    return True


def select(tasks, day=None, status="All", query="", order="Newest first", include=None):
    rows = [(i, t) for i, t in enumerate(tasks) if (day is None or t.on_dashboard(day))
            and (include is None or include(t))]
    done = sum(t.completed for _, t in rows)
    pending = len(rows) - done
    rows = [(i, t) for i, t in rows if matches(t, query)
            and (status == "All" or t.completed == (status == "Completed"))]
    if order in ("Newest first", "Oldest first"):
        if order == "Newest first":
            rows.reverse()
        rows.sort(key=lambda row: row[1].created_at, reverse=order == "Newest first")
    elif order == "Title A–Z":
        rows.sort(key=lambda row: row[1].title.casefold())
    elif order == "Priority":
        rows.sort(key=lambda row: PRIORITIES.index(row[1].priority))
    elif order == "Due date":
        rows.sort(key=lambda row: (row[1].undated, row[1].due, row[1].deadline_time or "23:59", row[1].time))
    return pending, done, rows


def atomic_write(path, content):
    out = tempfile.NamedTemporaryFile(delete=False, dir=path.parent, prefix=".planner-")
    try:
        with out:
            out.write(content)
            out.flush()
            os.fsync(out.fileno())
        os.replace(out.name, path)
    except BaseException:
        Path(out.name).unlink(missing_ok=True)
        raise


def encode(tasks):
    return (json.dumps([asdict(t) for t in tasks], ensure_ascii=False, indent=2) + "\n").encode()


def parse_items(items):
    if not isinstance(items, list):
        raise ValueError("Expected a task list")
    tasks = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Expected a task object")
        if item.get("due") in (None, "") and not item.get("undated"):
            # Before 2.1 tasks could be unscheduled. Do not backdate pending work.
            completed = item.get("completed_at")
            default = completed[:10] if isinstance(completed, str) else ""
            item = dict(item, due=default, undated=not bool(completed))
        tasks.append(Task(**item))
    if len({t.id for t in tasks}) != len(tasks):
        raise ValueError("Duplicate task IDs")
    return tasks


def decode(raw):
    return parse_items(json.loads(raw.decode("utf-8-sig")))


class Store:
    """Hold a directory lock while open, so two sessions cannot overwrite each other."""

    def __init__(self, path, *, legacy_paths=()):
        self.path = Path(path)
        self.backup = None
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.fd = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise OSError("Chay Planner is already open in another session.") from error
            self._load(legacy_paths)
            self.purge_expired(datetime.now().astimezone())
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def _load(self, legacy_paths):
        # Take the first available file. An empty list is intentional.
        for source in (self.path, *legacy_paths):
            try:
                raw = source.read_bytes()
                break
            except FileNotFoundError:
                continue
        else:
            self.save([])
            return
        try:
            items = json.loads(raw.decode("utf-8-sig"))
            self.tasks = parse_items(items)
        except (ValueError, TypeError, RecursionError, OverflowError):
            # Make a private, unique copy before replacing the damaged original.
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False,
                                             prefix=f"tasks.corrupt-{stamp}-",
                                             suffix=".json") as backup:
                backup.write(raw)
                backup.flush()
                os.fsync(backup.fileno())
                self.backup = Path(backup.name)
            self.save([])
        else:
            if source != self.path:
                self.save(self.tasks)
            elif any("id" not in item or "deleted_at" not in item or (not item.get("due") and not item.get("undated"))
                     for item in items):
                # Preserve the user's previous JSON verbatim before adding IDs or deadlines.
                backup = self.path.with_name("before-upgrade-" + uid()[:12] + ".json")
                atomic_write(backup, raw)
                self.save(self.tasks)

    def purge_expired(self, day):
        kept = retained(self.tasks, day)
        if len(kept) == len(self.tasks):
            return False
        count = len(self.tasks) - len(kept)
        self.save(kept)
        logging.info("Trash cleanup removed %d records", count)
        return True

    def save(self, tasks):
        atomic_write(self.path, encode(tasks))
        self.tasks = tasks

def retained(tasks, clock):
    # Scan in bounded groups, with one atomic replacement for the JSON list.
    kept = []
    for offset in range(0, len(tasks), 500):
        kept.extend(t for t in tasks[offset:offset + 500] if not t.expired(clock))
    return kept
