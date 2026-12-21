"""Per-login Ubuntu notification and daily maintenance agent. No GTK window."""
import fcntl
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

from gi.repository import Gio, GLib

from inbox import deliver
from notifications import NotificationSchedule
from tasks import atomic_write, decode, encode, retained

DATA = Path.home() / ".local/share/chay-planner/tasks.json"
DEFAULT_SCHEDULE = NotificationSchedule()
INTERVAL = 15


def slot(clock, schedule=DEFAULT_SCHEDULE):
    """Only deliver in the scheduled minute. Never replay overnight or missed slots."""
    if schedule.summaries and schedule.active(clock) and clock.strftime("%H:%M") in schedule.times:
        return clock.strftime("%Y-%m-%dT%H:%M")
    return None


def custom_alert_hours(clock, schedule=DEFAULT_SCHEDULE):
    return schedule.allows_reminders(clock)


def summary(tasks, clock, private=False):
    pending = [task for task in tasks if not task.completed and not task.deleted_at and not task.muted and not task.undated]
    if not pending:
        return None
    if private:
        return "Open Chay Planner and sign in to review your pending tasks."
    late = sum(t.overdue(clock) for t in pending)
    today = sum(t.due == clock.date().isoformat() and not t.overdue(clock) for t in pending)
    tomorrow = sum((datetime.fromisoformat(t.due).date() - clock.date()).days == 1 for t in pending)
    high = sum(t.priority == "High" for t in pending)
    later = len(pending) - late - today - tomorrow
    first = min(pending, key=lambda t: (t.due, t.deadline_time or "23:59"))
    nearest = first.due + " " + (first.deadline_time or "23:59")
    noun = "task" if len(pending) == 1 else "tasks"
    return (f"{len(pending)} pending {noun} · {late} overdue · {today} due today\n"
            f"{tomorrow} tomorrow · {later} later · {high} high priority\n"
            f"Earliest deadline  {nearest}")


def send_notification(bus, title, text, *, wait=True, callback=None):
    params = GLib.Variant("(susssasa{sv}i)", ("Chay Planner", 0, "chay-planner", title,
        GLib.markup_escape_text(text), [], {"desktop-entry": GLib.Variant("s", "chay-planner")}, 10000))
    address = ("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
               "org.freedesktop.Notifications", "Notify", params, GLib.VariantType.new("(u)"),
               Gio.DBusCallFlags.NONE, 4000, None)
    if wait:
        # Only record a scheduled delivery after the server acknowledges it.
        bus.call_sync(*address)
    else:
        # Never block the GTK event loop on the notification server.
        bus.call(*address, callback)


def cleanup(path, day):
    """The GUI owns maintenance while open. Never race its in-memory list."""
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        tasks = decode(path.read_bytes())
        kept = retained(tasks, day)
        if len(kept) != len(tasks):
            atomic_write(path, encode(kept))
            logging.info("Trash cleanup removed %d records", len(tasks) - len(kept))
        return True
    finally:
        os.close(fd)


class Schedule:
    """One instance per Linux user, guarded by the agent lock in main()."""

    def __init__(self, path, send):
        self.path = path
        self.send = send
        self.stamp = path.with_name("last-summary")
        self.checked_day = None
        try:
            self.last = self.stamp.read_text(encoding="ascii").strip()
        except (FileNotFoundError, UnicodeError):
            self.last = ""

    def check(self, clock):
        if not self.path.exists():
            return
        day = clock.date()
        if day != self.checked_day and cleanup(self.path, clock):
            self.checked_day = day
        # Re-read the atomically replaced settings without restarting the helper.
        settings = self.path.with_name("workspace.json")
        try:
            config = json.loads(settings.read_text(encoding="utf-8"))
        except FileNotFoundError:
            config = {"profiles": {}}
        if not isinstance(config, dict) or not isinstance(config.get("profiles"), dict):
            raise ValueError("Invalid workspace settings")
        schedule = NotificationSchedule.load(config)
        current = slot(clock, schedule)
        deliver(self.path, config, schedule, clock, current if current != self.last else None,
                self.send, summary)
        if current and current != self.last:
            self.last = current
            atomic_write(self.stamp, current.encode())


def main():
    logging.basicConfig(level=logging.INFO)
    # Login on a machine with other users must not create data for non-users.
    if not DATA.is_file():
        return
    with DATA.with_name(".agent.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.set_exit_on_close(True)
        schedule = Schedule(DATA, lambda title, text: send_notification(bus, title, text))
        loop = GLib.MainLoop()
        script = Path(__file__).resolve()
        installed = script.stat().st_ino

        def tick():
            if not script.exists() or not DATA.exists():
                loop.quit()
                return False
            if script.stat().st_ino != installed:
                os.execv(sys.executable, [sys.executable, "-B", str(script)])
            try:
                schedule.check(datetime.now())
            except (GLib.Error, OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError):
                logging.exception("Planner maintenance failed")
            return True

        if tick():
            GLib.timeout_add_seconds(INTERVAL, tick)
            loop.run()


if __name__ == "__main__":
    main()
