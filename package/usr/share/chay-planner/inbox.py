"""Profile-specific delivery history. Only IDs are stored, never titles."""
import json
from datetime import date
from zoneinfo import ZoneInfo

from notifications import Digest
from tasks import atomic_write, decode


def records(path):
    try:
        rows = json.loads(path.with_name("inbox.json").read_bytes())
    except FileNotFoundError:
        return []
    if not isinstance(rows, list) or any(not isinstance(row, dict) or not isinstance(row.get("user"), str) or
            not isinstance(row.get("ids"), list) or not isinstance(row.get("key"), str)
            or not isinstance(row.get("stamp"), str) for row in rows):
        raise ValueError("Invalid notification history")
    return rows


def history(ws):
    visible = {t.id: t for t in ws.visible() if not t.completed and not t.muted}
    seen = ws.prefs.get("read_alerts", [])
    for row in reversed(records(ws.store.path)):
        if row.get("user") != ws.user or not row.get("inbox"):
            continue
        tasks = [visible[k] for k in row["ids"] if isinstance(k, str) and k in visible]
        if tasks:
            yield row, tasks, row["key"] not in seen


def category(task, clock):
    if task.overdue(clock):
        return "Overdue"
    delta = (date.fromisoformat(task.due) - clock.date()).days
    return {0: "Today", 1: "Tomorrow"}.get(delta, "Later")


def eligible(tasks, profile, prefs, clock):
    for task in tasks:
        if task.completed or task.deleted_at or task.muted or task.undated:
            continue
        if profile is not None and profile.get("role") != "Admin":
            role = profile.get("overrides", {}).get(task.project, profile.get("role"))
            if role not in ("Read", "Edit"):
                continue
        if category(task, clock) in prefs.categories or (
                task.priority == "High" and "High priority" in prefs.categories):
            yield task


def deliver(path, config, schedule, clock, shared_slot, send, summarize):
    """Check each profile, grouping simultaneous desktop alerts for privacy."""
    if not schedule.enabled or not schedule.summaries:
        return
    profiles = config["profiles"]
    due = []
    for user, profile in (profiles or {"Me": None}).items():
        prefs = Digest.load(config, user)
        local = clock.astimezone(ZoneInfo(prefs.zone)) if prefs.daily else clock
        if prefs.daily:
            if local.weekday() not in schedule.days or local.strftime("%H:%M") != prefs.time:
                continue
            key = "daily-" + local.date().isoformat()
        elif shared_slot:
            key = shared_slot
        else:
            continue
        due.append((user, profile, prefs, key))
    if not due:
        return
    rows = records(path)
    seen = {(r["user"], r["key"]) for r in rows if r.get("sent")}
    due = [v for v in due if (v[0], v[3]) not in seen]
    if not due:
        return
    retry = {(user, key) for user, _, _, key in due}
    rows = [r for r in rows if (r["user"], r["key"]) not in retry]
    tasks = decode(path.read_bytes())
    stamp = clock.astimezone().isoformat(timespec="minutes")
    pending = []
    for user, profile, prefs, key in due:
        items = list(eligible(tasks, profile, prefs, clock))
        row = dict(user=user, stamp=stamp, key=key, inbox=prefs.inbox,
                   ids=[t.id for t in items] if prefs.inbox else [])
        if items and prefs.desktop:
            pending.append(items)
        rows.append(row)
    target = path.with_name("inbox.json")
    # Save in-app delivery even if desktop banners are unavailable.
    def save():
        atomic_write(target, json.dumps(rows[-500:]).encode())
    if pending:
        final = shared_slot and clock.strftime("%H:%M") == schedule.end
        title = "Chay Planner · Last check-in" if final else "Chay Planner · Pending tasks"
        save()
        send(title, summarize(pending[0], clock, bool(profiles)))
    for row in rows[-len(due):]:
        row["sent"] = True
    save()
