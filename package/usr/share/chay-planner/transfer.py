"""Portable task files. JSON backups include the attachments and activity history."""
import csv
import io
from dataclasses import replace
import re
from pathlib import Path

from tasks import COLORS, PRIORITIES, Task, atomic_write, decode, encode, now

CSV_COLORS = {name.casefold(): name for name in COLORS}
CSV_COLORS.update(red="Rose", pink="Rose", orange="Amber", yellow="Amber",
                  green="Teal", purple="Violet")
CSV_PRIORITIES = {name.casefold(): name for name in PRIORITIES}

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
        reader = csv.DictReader(io.StringIO(text), strict=True)
        names = [name.strip().lower() for name in reader.fieldnames or []]
        if "title" not in names or len(set(names)) != len(names):
            raise ValueError("Use unique CSV headers including title. Start with the task template.")
        reader.fieldnames = names
        try:
            for row in reader:
                if None in row:
                    raise ValueError("Too many columns. Quote fields containing commas.")
                if not any(v and v.strip() for v in row.values()):
                    continue
                fields = {key: re.sub(r"^'(?=[=@+\-\t])", "", value)
                          for key, value in row.items() if key in COLUMNS and value}
                if not fields.get("title", "").strip():
                    raise ValueError("A task title is required.")
                fields.setdefault("created_at", now())
                status = fields.get("completed", "").strip().lower()
                if status not in ("", "true", "yes", "1", "x", "completed", "false", "no", "0", "pending"):
                    raise ValueError("Use true or false for completed.")
                fields["completed"] = status in ("true", "yes", "1", "x", "completed")
                if fields["completed"]:
                    fields.setdefault("completed_at", now())
                    fields.setdefault("due", fields["completed_at"][:10])
                for key, options in (("priority", CSV_PRIORITIES), ("color", CSV_COLORS)):
                    value = fields.pop(key, "").strip()
                    if value:
                        if value.casefold() not in options:
                            choices = ", ".join(dict.fromkeys(options.values()))
                            raise ValueError(f"Unknown {key} {value!r}. Use {choices} or leave blank.")
                        fields[key] = options[value.casefold()]
                fields["minutes"] = int(fields.get("minutes", "30"))
                fields["tags"] = split_list(fields.get("tags", ""))
                tasks.append(Task(**fields))
        except (ValueError, csv.Error) as error:
            raise ValueError(f"CSV line {reader.line_num} — {error}") from error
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
