"""Chay Planner's local task model and JSON storage. No GUI dependencies."""
import fcntl
import json
import os
import tempfile
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass(frozen=True)
class Task:
    title: str
    created_at: str
    completed: bool = False
    completed_at: str = None

    def __post_init__(self):
        if not isinstance(self.title, str) or not self.title.strip():
            raise ValueError("Missing title")
        if any(c in self.title for c in "\x00\r\n"):
            raise ValueError("Invalid title")
        self.title.encode("utf-8")
        if type(self.completed) is not bool or self.completed != (self.completed_at is not None):
            raise ValueError("Inconsistent status")
        datetime.fromisoformat(self.created_at)
        if self.completed:
            datetime.fromisoformat(self.completed_at)

    def toggle(self):
        return replace(self, completed=not self.completed,
                       completed_at=None if self.completed else now())

    def on_dashboard(self, today):
        return (not self.completed or self.created_at[:10] == today
                or self.completed_at[:10] == today)


def select(tasks, day=None, status="All", query="", order="Newest first"):
    """Return dashboard counts and visible rows with their original list indices."""
    rows = [(i, task) for i, task in enumerate(tasks)
            if day is None or task.on_dashboard(day)]
    done = sum(t.completed for _, t in rows)
    pending = len(rows) - done
    query = query.strip().casefold()
    rows = [(i, t) for i, t in rows if query in t.title.casefold()
            and (status == "All" or t.completed == (status == "Completed"))]
    if order == "Newest first":
        rows.reverse()
    elif order == "Title A–Z":
        rows.sort(key=lambda row: row[1].title.casefold())
    return pending, done, rows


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
            items = json.loads(raw.decode("utf-8"))
            if not isinstance(items, list):
                raise ValueError("Expected a task list")
            self.tasks = [Task(**item) for item in items]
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

    def save(self, tasks):
        # A failed write leaves both the old file and the displayed list intact.
        out = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False,
                                          dir=self.path.parent, prefix=".tasks-")
        try:
            with out:
                json.dump([asdict(t) for t in tasks], out, ensure_ascii=False, indent=2)
                out.write("\n")
                out.flush()
                os.fsync(out.fileno())
            os.replace(out.name, self.path)
        except BaseException:
            Path(out.name).unlink(missing_ok=True)
            raise
        self.tasks = tasks
