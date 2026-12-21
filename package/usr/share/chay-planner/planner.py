"""Policy and task mutations shared by all GTK views."""
import hashlib
import hmac
import json
import os
import re
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta

from notifications import NotificationSchedule, PersonalAlerts
from tasks import atomic_write, encode, now, uid

ROLES = ("Read", "Edit", "Admin")
SCOPES = ("Today", "All tasks", "Upcoming", "Overdue", "Completed", "Habits", "Following")


def credentials(password):
    if len(password) < 6:
        raise ValueError("Use at least six characters")
    salt = os.urandom(16)
    return salt.hex() + ":" + digest(password, salt)


def digest(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600000).hex()


def mentioned(task, name):
    return any(re.search(r"(?<!\w)@" + re.escape(name) + r"(?![\w.-])", text, re.I)
               for text in task.comments)


def in_scope(task, scope, user, today, group=None, clock=None):
    if not group and scope == "Trash":
        return bool(task.deleted_at)
    if task.deleted_at:
        return False
    if group:
        kind, value = group
        if kind == "tag":
            return value in task.tags
        return (task.folder, task.project, task.section)[:len(value)] == tuple(value)
    if scope == "Today":
        return task.on_dashboard(today)
    if scope == "Upcoming":
        return not task.completed and not task.undated and task.due > today
    if scope == "Overdue":
        return task.overdue(clock or datetime.combine(date.fromisoformat(today), datetime.now().time()))
    if scope == "Completed":
        return task.completed
    if scope == "Habits":
        return task.habit
    if scope == "Following":
        return user in (task.owner, *task.watchers) or mentioned(task, user)
    return True


def stats(tasks, today):
    days = [date.fromisoformat(t.completed_at[:10]) for t in tasks if t.completed and not t.deleted_at]
    dates = set(days)
    cursor = today if today in dates else today - timedelta(days=1)
    streak = 0
    while cursor in dates:
        streak += 1
        cursor -= timedelta(days=1)
    return len(days), days.count(today), sum(0 <= (today - d).days < 7 for d in days), streak


class Workspace:
    def __init__(self, store):
        self.store = store
        self.path = store.path.with_name("workspace.json")
        self.config = {"profiles": {}, "preferences": {}}
        if self.path.exists():
            config = json.loads(self.path.read_text(encoding="utf-8"))
            if (not isinstance(config, dict) or not isinstance(config.get("profiles"), dict)
                    or not isinstance(config.get("preferences"), dict)):
                raise ValueError("Invalid workspace settings")
            for profile in config["profiles"].values():
                if (not isinstance(profile, dict) or profile.get("role") not in ROLES
                        or not isinstance(profile.get("overrides"), dict)
                        or not re.fullmatch("[0-9a-f]{32}:[0-9a-f]{64}", profile.get("auth", ""))):
                    raise ValueError("Invalid profile settings. Check workspace.json")
            self.config = config
        self.user = None if self.profiles else "Me"

    @property
    def profiles(self):
        return self.config["profiles"]

    @property
    def prefs(self):
        return self.config["preferences"].get(self.user, {})

    @property
    def admin(self):
        return self.user is not None and (not self.profiles or self.profiles[self.user]["role"] == "Admin")

    def configure(self, **changes):
        updated = {**self.config, **changes}
        atomic_write(self.path, json.dumps(updated, ensure_ascii=False, indent=2).encode())
        self.config = updated

    def prefer(self, **updates):
        if not self.user:
            raise PermissionError("Sign in first")
        self.configure(preferences={**self.config["preferences"], self.user: {**self.prefs, **updates}})

    @property
    def schedule(self):
        return NotificationSchedule.load(self.config)

    @property
    def personal_alerts(self):
        return PersonalAlerts.load(self.prefs)

    def save_notifications(self, schedule, personal, digest=None):
        if not self.user or (not self.admin and schedule != self.schedule):
            raise PermissionError("Only administrators can change the shared schedule")
        if not isinstance(schedule, NotificationSchedule) or not isinstance(personal, PersonalAlerts):
            raise ValueError("Invalid notification settings")
        # Commit both sets of options in a single atomic workspace update.
        prefs = {**self.prefs, "notifications": asdict(personal)}
        if digest is not None:
            prefs["digest"] = asdict(digest)
        changes = {"preferences": {**self.config["preferences"], self.user: prefs}}
        if self.admin:
            changes["notifications"] = asdict(schedule)
            if digest is not None:
                changes["default_daily"] = self.config.get("default_daily", "notifications" not in self.config)
        self.configure(**changes)

    def account(self, name, role, password="", overrides=None, remove=False):
        if not self.admin:
            raise PermissionError("Only administrators can manage profiles")
        if not re.fullmatch(r"[\w.-]{1,40}", name) or role not in ROLES:
            raise ValueError("Use a name with letters, digits, dots, dashes or underscores")
        profiles = self.profiles.copy()
        if not profiles and (role != "Admin" or remove):
            raise ValueError("Create your administrator account first")
        if name == self.user and (remove or role != "Admin"):
            raise ValueError("Keep your own administrator account")
        if remove:
            profiles.pop(name, None)
        else:
            auth = profiles.get(name, {}).get("auth")
            if password or not auth:
                auth = credentials(password)
            profiles[name] = dict(auth=auth, role=role, overrides=overrides or {})
        preferences = self.config["preferences"].copy()
        if remove:
            preferences.pop(name, None)
        if not self.profiles and name != self.user:
            preferences[name] = preferences.pop(self.user, {})
        self.configure(profiles=profiles, preferences=preferences)
        if self.user not in profiles:
            self.user = name

    def login(self, name, password):
        if name not in self.profiles:
            return False
        salt, expected = self.profiles[name]["auth"].split(":")
        if not hmac.compare_digest(digest(password, bytes.fromhex(salt)), expected):
            return False
        self.user = name
        return True

    def role(self, project):
        if self.admin:
            return "Admin"
        if not self.user:
            return "Hidden"
        profile = self.profiles[self.user]
        return profile["overrides"].get(project, profile["role"])

    def editable(self, task):
        return self.role(task.project) in ("Admin", "Edit")

    def visible(self, trash=False):
        return [t for t in self.store.tasks if bool(t.deleted_at) == trash
                and self.role(t.project) != "Hidden"]

    @property
    def retention(self):
        return self.config.get("retention_days", 30)

    def set_retention(self, days):
        if not self.admin:
            raise PermissionError("Administrator access required")
        if type(days) is not int or not 1 <= days <= 3650:
            raise ValueError("Choose 1 to 3650 days")
        self.configure(retention_days=days)

    def from_trash(self, task, *, permanent=False):
        self.bulk_trash([task], permanent)

    def bulk_trash(self, selected, permanent=False):
        current = {t.id: t for t in self.store.tasks}
        ids = set()
        for task in selected:
            if not self.editable(task):
                raise PermissionError("Project edit access required")
            if not task.deleted_at or current.get(task.id) != task:
                raise ValueError("Trash changed. Refresh and try again.")
            if not permanent and task.expired(datetime.now().astimezone()):
                raise ValueError("Retention has ended for this task.")
            ids.add(task.id)
        if not ids:
            raise ValueError("Select tasks in Trash first.")
        tasks = []
        for task in self.store.tasks:
            if task.id not in ids:
                tasks.append(task)
            elif not permanent:
                tasks.append(replace(task, deleted_at="", deleted_by="", retention_days=30)
                             .log(self.user, "Restored from Trash"))
        self.store.save(tasks)

    def find(self, key):
        return next(t for t in self.visible() if t.id == key)

    def apply(self, original, task):
        """Edit, add or delete. Check both sides of project moves."""
        for item in (original, task):
            if item and item.deleted_at:
                raise ValueError("Restore this task before editing it")
            if item and not self.editable(item):
                raise PermissionError("You need edit access to this project")
        tasks = self.store.tasks.copy()
        if original is None:
            tasks.append(task.log(self.user, "Created"))
            if task.completed and task.repeat != "Never":
                tasks.append(task.following().log(self.user, "Next occurrence"))
        else:
            index = tasks.index(original)
            if task is None:
                tasks[index] = replace(original, deleted_at=now(), deleted_by=self.user, retention_days=self.retention).log(self.user, "Moved to Trash")
            else:
                if task.id != original.id:
                    raise ValueError("Task ID changed")
                changes = []
                if task.completed != original.completed:
                    changes.append("Completed" if task.completed else "Reopened")
                if (task.due, task.deadline_time) != (original.due, original.deadline_time):
                    before = f"{original.due} {original.deadline_time or '23:59'}"
                    after = f"{task.due} {task.deadline_time or '23:59'}"
                    changes.append(f"Due {before} → {after}")
                    if task.due != original.due:
                        task = replace(task, anchor=0)
                if (task.time, task.minutes) != (original.time, original.minutes):
                    changes.append("Updated time block")
                for key in ("owner", "priority", "project", "repeat"):
                    if getattr(task, key) != getattr(original, key):
                        changes.append(key.title() + " → " + (getattr(task, key) or "none"))
                for key in ("steps", "notes", "comments", "watchers", "files", "tags", "title", "doing"):
                    if getattr(task, key) != getattr(original, key):
                        changes.append("Updated " + key)
                tasks[index] = task.log(self.user, ", ".join(changes) or "Updated schedule")
                if (task.completed and not original.completed and task.repeat != "Never"
                        and not any(t.previous == task.id for t in tasks)):
                    tasks.append(task.following().log(self.user, "Next occurrence"))
        self.store.save(tasks)

    def reorder(self, source, target, after):
        if source.deleted_at or target.deleted_at:
            raise ValueError("Restore tasks before reordering")
        if source == target:
            return
        if not all(self.editable(t) for t in (source, target)):
            raise PermissionError("You need edit access to reorder these tasks")
        tasks = self.store.tasks.copy()
        tasks.remove(source)
        tasks.insert(tasks.index(target) + int(after), source.log(self.user, "Reordered"))
        self.store.save(tasks)

    def import_tasks(self, received, restore=False):
        if not self.admin:
            raise PermissionError("Only administrators can import or restore")
        received = [t for t in received if not t.expired(datetime.now().astimezone())]
        existing = self.store.tasks
        if existing:
            backup = self.store.path.with_name("before-import-" + uid()[:12] + ".json")
            atomic_write(backup, encode(existing))
        if restore:
            self.store.save(received)
        else:
            ids = {task.id: uid() for task in received}
            self.store.save(existing + [replace(t, id=ids[t.id], previous=ids.get(t.previous, ""))
                                        for t in received])

    def alerts(self, clock, place=""):
        """Collect pending alerts for the active profile. Persist snooze across restarts."""
        if not self.personal_alerts.reminders or not self.schedule.allows_reminders(clock):
            return []
        alerts = self.prefs.get("alerts", {}).copy()
        result = []
        for task in self.visible():
            if task.completed or task.muted or not (task.reminder or task.place):
                continue
            rule = [task.reminder, task.place]
            state = alerts.get(task.id, {})
            if state.get("rule") != rule:
                state = {"rule": rule}
            at_place = bool(task.place and task.place.casefold() == place.casefold())
            due = task.reminder and datetime.fromisoformat(task.reminder) <= clock
            if state.get("snooze"):
                if datetime.fromisoformat(state["snooze"]) <= clock:
                    result.append(task)
            elif (due and not state.get("time")) or (at_place and not state.get("place")):
                result.append(task)
            if not at_place and state.get("place"):
                alerts[task.id] = {**state, "place": False}
        if alerts != self.prefs.get("alerts", {}):
            self.prefer(alerts=alerts)
        return result

    def acknowledge(self, task, clock, place, snooze=0):
        state = dict(rule=[task.reminder, task.place],
                     time=bool(task.reminder and datetime.fromisoformat(task.reminder) <= clock),
                     place=bool(task.place and task.place.casefold() == place.casefold()),
                     snooze=(clock + timedelta(minutes=snooze)).isoformat() if snooze else "")
        self.prefer(alerts={**self.prefs.get("alerts", {}), task.id: state})
