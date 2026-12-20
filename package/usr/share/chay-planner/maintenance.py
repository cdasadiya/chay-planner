"""Per-login Ubuntu notification and monthly maintenance agent. No GTK window."""
import fcntl
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

from gi.repository import Gio, GLib

from tasks import atomic_write, decode, encode

DATA = Path.home() / ".local/share/chay-planner/tasks.json"
HOURS = tuple(range(7, 23, 3))
INTERVAL = 15


def slot(clock):
    """Only deliver in the scheduled minute. Never replay overnight or missed slots."""
    if clock.hour in HOURS and clock.minute == 0:
        return clock.strftime("%Y-%m-%dT%H:%M")
    return None


def custom_alert_hours(clock):
    # The 22:00 summary is the final automatic task notification.
    return HOURS[0] <= clock.hour < HOURS[-1]


def summary(tasks, clock, private=False):
    pending = [task for task in tasks if not task.completed and not task.deleted_at]
    if not pending:
        return None
    if private:
        return "Open Chay Planner and sign in to review your pending tasks."
    late = sum(t.overdue(clock) for t in pending)
    today = sum(t.due == clock.date().isoformat() and not t.overdue(clock) for t in pending)
    first = min(pending, key=lambda t: (t.due, t.deadline_time or "23:59"))
    nearest = first.due + " " + (first.deadline_time or "23:59")
    noun = "task" if len(pending) == 1 else "tasks"
    return (f"{len(pending)} pending {noun} · {late} overdue · {today} due today\n"
            f"Earliest deadline  {nearest}")


def send_notification(bus, title, text, *, wait=True):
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
        bus.call(*address, None, None)


def cleanup(path, day):
    """The GUI owns maintenance while open. Never race its in-memory list."""
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        tasks = decode(path.read_bytes())
        kept = [t for t in tasks if not t.expired(day)]
        if len(kept) != len(tasks):
            atomic_write(path, encode(kept))
        return True
    finally:
        os.close(fd)


class Schedule:
    """One instance per Linux user, guarded by the agent lock in main()."""

    def __init__(self, path, send):
        self.path = path
        self.send = send
        self.stamp = path.with_name("last-summary")
        self.month = None
        try:
            self.last = self.stamp.read_text(encoding="ascii").strip()
        except (FileNotFoundError, UnicodeError):
            self.last = ""

    def check(self, clock):
        if not self.path.exists():
            return
        month = clock.year, clock.month
        if month != self.month and cleanup(self.path, clock.date()):
            self.month = month
        current = slot(clock)
        if not current or current == self.last:
            return
        settings = self.path.with_name("workspace.json")
        private = settings.exists() and bool(json.loads(settings.read_text(encoding="utf-8"))["profiles"])
        body = summary(decode(self.path.read_bytes()), clock, private)
        if body:
            title = "Chay Planner · Last check-in" if clock.hour == HOURS[-1] else "Chay Planner · Pending tasks"
            self.send(title, body)
        self.last = current
        atomic_write(self.stamp, current.encode())


def main():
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
