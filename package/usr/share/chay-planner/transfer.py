"""Portable task files. JSON backups include the attachments and activity history."""
import csv
import io
from dataclasses import replace
import re
from pathlib import Path

from tasks import Task, atomic_write, decode, encode, now

COLUMNS = ("title", "completed", "due", "deadline_time", "time", "minutes", "priority", "folder", "project",
           "section", "tags", "color", "owner", "notes", "created_at", "completed_at")


def export_tasks(path, tasks):
    path = Path(path)
    if path.suffix.lower() == ".json":
        data = encode(tasks)
    elif path.suffix.lower() == ".csv":
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        writer.writerow(COLUMNS)
        for task in tasks:
            values = [getattr(task, name) if name != "tags" else ", ".join(task.tags)
                      for name in COLUMNS]
            writer.writerow(["'" + v if isinstance(v, str) and v.startswith(("=", "@", "+", "-", "\t"))
                             else v for v in values])
        data = stream.getvalue().encode()
    elif path.suffix.lower() == ".md":
        lines = ["# Chay Planner", ""]
        for task in tasks:
            lines.append(f"- [{'x' if task.completed else ' '}] {task.title}")
            for name, done in task.steps:
                lines.append(f"  - [{'x' if done else ' '}] {name}")
        data = ("\n".join(lines) + "\n").encode()
    else:
        raise ValueError("Use a .json, .csv or .md filename")
    atomic_write(path, data)


def read_tasks(path):
    path = Path(path)
    if path.suffix.lower() == ".json":
        return decode(path.read_bytes())
    text = path.read_text(encoding="utf-8-sig")
    tasks = []
    if path.suffix.lower() == ".csv":
        for row in csv.DictReader(io.StringIO(text)):
            fields = {key: re.sub(r"^'(?=[=@+\-\t])", "", value)
                      for key, value in row.items() if key in COLUMNS and value}
            fields.setdefault("created_at", now())
            fields["completed"] = fields.get("completed", "").lower() in ("true", "yes", "1", "x")
            if fields["completed"]:
                fields.setdefault("completed_at", now())
                fields.setdefault("due", fields["completed_at"][:10])
            fields["minutes"] = int(fields.get("minutes", "30"))
            fields["tags"] = split_list(fields.get("tags", ""))
            tasks.append(Task(**fields))
    elif path.suffix.lower() == ".md":
        for line in text.splitlines():
            match = re.fullmatch(r"(\s*)[-*+] \[([ xX])\]\s+(.+)", line)
            if match:
                indent, flag, title = match.groups()
                done = bool(flag.strip())
                if indent and tasks:
                    tasks[-1] = replace(tasks[-1], steps=tasks[-1].steps + [[title, done]])
                else:
                    tasks.append(Task(title, now(), done, now() if done else None))
    if not tasks:
        raise ValueError("No tasks found. Choose JSON, CSV with a title column, or Markdown checkboxes.")
    return tasks


def split_list(text):
    return list(dict.fromkeys(v.strip() for v in text.split(",") if v.strip()))
