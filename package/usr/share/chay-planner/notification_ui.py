"""Notification settings. Changes remain local to the dialog until Save."""
from dataclasses import replace

from zoneinfo import available_timezones
from inbox import history
from notifications import Digest, CATEGORIES
from maintenance import send_notification
from notifications import NotificationSchedule, PersonalAlerts
from widgets import (GLib, Gtk, alert, box, button, choices, entry, field, label, line,
                     popup, scroll, spin, styled, symbol)

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
FREQUENCIES = ("At end only", "Every hour") + tuple(f"Every {i} hours" for i in range(2, 13))


def switch(name):
    control = Gtk.Switch(valign=Gtk.Align.CENTER)
    control.get_accessible().set_name(name)
    return control


def row(title, detail, control):
    text = box(label(title, "option-title"), label(detail, "option-detail"), spacing=2)
    text.set_hexpand(True)
    return line(text, control, spacing=18)


class NotificationDialog:
    def __init__(self, ui, parent=None):
        self.ui = ui
        self.ws = ui.ws
        self.window = popup(parent or ui, "Notifications", "Save", 530)
        self.window.set_name("notification-settings")
        if self.ws.prefs.get("theme") == "Dark":
            styled(self.window, "dark")
        self.enabled = switch("Allow notifications")
        self.summaries = switch("Pending task summaries")
        self.reminders = switch("Task reminders")
        self.focus = switch("Focus and break alerts")
        self.start = entry("", "07:00", 6)
        self.end = entry("", "22:00", 6)
        self.interval = choices(FREQUENCIES, FREQUENCIES[self.ws.schedule.interval])
        self.interval.set_hexpand(True)
        self.snooze = spin(10, 120)
        self.snooze.get_accessible().set_name("Snooze minutes")
        self.days = [styled(Gtk.ToggleButton(label=name), "weekday") for name in DAYS]
        weekdays = line(*self.days, spacing=5)
        weekdays.set_homogeneous(True)
        self.preview = label("", "preview")
        self.preview.set_line_wrap(True)
        self.preview.set_max_width_chars(52)
        self.preview.get_accessible().set_name("Summary schedule")

        info = "Applies to everyone on this desktop." if self.ws.profiles else "All Chay Planner alerts on this desktop."
        if not self.ws.admin:
            info = "An administrator manages the shared schedule."
        master = row("Allow notifications", info, self.enabled)
        master.set_sensitive(self.ws.admin)
        self.shared = styled(box(
            row("Pending task summaries", "Runs even when the planner window is closed.", self.summaries),
            line(field("Start · HH:MM", self.start), field("Summary frequency", self.interval),
                 field("End · HH:MM", self.end), spacing=12),
            weekdays, self.preview, spacing=12), "settings-card")
        digest = Digest.load(self.ws.config, self.ws.user)
        self.daily = switch("Daily digest")
        self.daily.set_active(digest.daily)
        self.at = entry(digest.time, "09:45", 6)
        self.zone = choices(sorted(available_timezones()), digest.zone)
        self.desktop = Gtk.CheckButton(label="Desktop", active=digest.desktop)
        self.inbox = Gtk.CheckButton(label="Notification centre", active=digest.inbox)
        self.categories = [Gtk.CheckButton(label=c, active=c in digest.categories) for c in CATEGORIES]
        self.personal = styled(box(
            row("Daily digest", "Use one daily time instead of the shared frequency.", self.daily),
            line(field("Time · HH:MM", self.at), field("Digest timezone", self.zone)),
            line(self.desktop, self.inbox),
            label("Include tasks matching any selected category", "caption"),
            line(*self.categories[:3]), line(*self.categories[3:]),
            Gtk.Separator(),
            row("Task reminders", "Time and place alerts during the hours and days above.", self.reminders),
            row("Snooze minutes", "Keep the window open or minimized for reminders.", self.snooze),
            row("Focus and break alerts", "Notify and play a sound when a timer ends.", self.focus),
            spacing=12), "settings-card")
        self.test_button = button(line(symbol("preferences-system-notifications"), label("Send test")),
                                  "Send a test notification", self.test)
        self.reset_button = button(label("Restore defaults"), "Restore default notification settings",
                                   self.reset)
        actions = line(self.test_button)
        actions.pack_end(self.reset_button, False, False, 0)
        area = self.window.get_content_area()
        area.add(master)
        sections = box(self.shared, spacing=12)
        if self.ws.profiles:
            sections.add(label("My profile · " + self.ws.user, "option-title"))
        sections.add(self.personal)
        # Keep Save and Cancel reachable with large fonts or a long schedule preview.
        pane = scroll(sections)
        pane.set_overlay_scrolling(False)
        monitor = ui.get_display().get_monitor_at_window(ui.get_window())
        pane.set_max_content_height(max(200, monitor.get_workarea().height - 270))
        pane.set_propagate_natural_height(True)
        area.add(pane)
        area.add(actions)

        self.load(self.ws.schedule, self.ws.personal_alerts)
        for toggle in (self.enabled, self.summaries, self.reminders, self.daily):
            toggle.connect("notify::active", self.update)
        for control in (self.start, self.end, self.interval, self.at, self.zone):
            control.connect("changed", self.update)
        for day in self.days:
            day.connect("toggled", self.update)
        self.update()

    def load(self, schedule, personal):
        self.enabled.set_active(schedule.enabled)
        self.summaries.set_active(schedule.summaries)
        self.start.set_text(schedule.start)
        self.end.set_text(schedule.end)
        self.interval.set_active(schedule.interval)
        for index, day in enumerate(self.days):
            day.set_active(index in schedule.days)
        self.reminders.set_active(personal.reminders)
        self.focus.set_active(personal.focus)
        self.snooze.set_value(personal.snooze)

    def reset(self):
        self.daily.set_active(True)
        self.at.set_text("09:45")
        self.zone.set_active(sorted(available_timezones()).index("Asia/Kolkata"))
        for item in [self.inbox, self.desktop, *self.categories]:
            item.set_active(True)
        self.load(NotificationSchedule() if self.ws.admin else self.ws.schedule, PersonalAlerts())

    def schedule(self):
        if not self.ws.admin:
            return self.ws.schedule
        try:
            return NotificationSchedule(
                enabled=self.enabled.get_active(), summaries=self.summaries.get_active(),
                start=self.start.get_text().strip(), end=self.end.get_text().strip(),
                interval=self.interval.get_active(),
                days=tuple(i for i, day in enumerate(self.days) if day.get_active()))
        except ValueError:
            if self.enabled.get_active():
                raise
            # Muting should always work, even partway through typing a new time.
            return replace(self.ws.schedule, enabled=False)

    def update(self, *_):
        enabled = self.enabled.get_active()
        self.shared.set_sensitive(self.ws.admin and enabled)
        self.personal.set_sensitive(enabled)
        self.snooze.set_sensitive(self.reminders.get_active())
        self.interval.set_sensitive(self.summaries.get_active())
        self.at.set_sensitive(self.daily.get_active())
        self.zone.set_sensitive(self.daily.get_active())
        self.test_button.set_sensitive(enabled)
        try:
            schedule = self.schedule()
            if enabled and self.daily.get_active():
                Digest(time=self.at.get_text().strip(), zone=self.zone.get_active_text())
        except ValueError as error:
            self.preview.set_text(str(error))
            self.preview.get_style_context().add_class("invalid")
            self.window.set_response_sensitive(Gtk.ResponseType.OK, False)
            return
        self.window.set_response_sensitive(Gtk.ResponseType.OK, True)
        self.preview.get_style_context().remove_class("invalid")
        if not schedule.enabled:
            self.preview.set_text("All notifications are off.")
        elif not schedule.summaries:
            self.preview.set_text("Summaries are off. These hours still apply to task reminders.")
        elif self.daily.get_active():
            self.preview.set_text("Daily · " + self.at.get_text() + " · " + self.zone.get_active_text())
        else:
            self.preview.set_text("Shared schedule   " + "  ·  ".join(schedule.times))

    def test(self):
        app = self.ui.get_application()
        bus = app.get_dbus_connection() if app else None
        if not bus:
            alert(self.window, "Notifications unavailable", "Sign in to a desktop session and try again.")
            return
        self.test_button.set_sensitive(False)

        def finished(connection, result):
            try:
                connection.call_finish(result)
            except GLib.Error as error:
                if self.window.get_visible():
                    alert(self.window, "Couldn’t deliver the test notification", error.message)
            if self.window.get_visible():
                self.update()

        send_notification(bus, "Chay Planner", "Your test notification is working.",
                          wait=False, callback=finished)

    def save(self):
        self.snooze.update()
        personal = PersonalAlerts(reminders=self.reminders.get_active(),
                                  focus=self.focus.get_active(),
                                  snooze=self.snooze.get_value_as_int())
        at = self.at.get_text().strip() if self.daily.get_active() and self.enabled.get_active() else Digest.load(self.ws.config, self.ws.user).time
        digest = Digest(self.daily.get_active(), at, self.zone.get_active_text(),
                        self.desktop.get_active(), self.inbox.get_active(),
                        tuple(item.get_label() for item in self.categories if item.get_active()))
        self.ws.save_notifications(self.schedule(), personal, digest)
        self.ui.ticks = 0

    def run(self):
        self.window.show_all()
        while self.window.run() == Gtk.ResponseType.OK:
            try:
                self.save()
                break
            except (OSError, ValueError) as error:
                alert(self.window, "Couldn’t save notifications", str(error))
        self.window.destroy()

def centre(ui):
    window = popup(ui, "Notification centre", None, 540)
    area = window.get_content_area()
    rows = box()
    unread = Gtk.CheckButton(label="Unread only")
    selected = []

    def mark(keys):
        seen = list(dict.fromkeys(ui.ws.prefs.get("read_alerts", []) + keys))
        ui.ws.prefer(read_alerts=seen[-500:])
        refresh()

    def open_task(key, task):
        mark([key])
        selected.append(task.id)
        window.response(Gtk.ResponseType.CLOSE)

    def refresh():
        for child in rows.get_children():
            child.destroy()
        for row, tasks, fresh in history(ui.ws):
            if unread.get_active() and not fresh:
                continue
            key = row["key"]
            stamp = row["stamp"].replace("T", " ")
            heading = line(label(("New · " if fresh else "") + stamp, "column-title"))
            if fresh:
                heading.add(button(label("Mark read"), "Mark read",
                                   lambda k=key: guarded(window, lambda: mark([k]))))
            rows.add(heading)
            for task in tasks:
                rows.add(button(label(task.title[:42] + "  ·  " + task.due), "View task",
                                lambda t=task, k=key: guarded(window, lambda: open_task(k, t))))
        if not rows.get_children():
            rows.add(label("No pending notifications."))
        rows.show_all()

    def all_read():
        mark([row["key"] for row, _, fresh in history(ui.ws) if fresh])

    unread.connect("toggled", lambda _: guarded(window, refresh))
    area.add(line(unread, button(label("Mark all read"), "Mark all read",
                                 lambda: guarded(window, all_read)),
                  button(label("Settings"), "Notifications", lambda: ui.notification_settings(window))))
    area.add(scroll(rows, 280))
    refresh()
    window.show_all()
    window.run()
    window.destroy()
    ui.update_badge()
    if selected:
        task = next((t for t in ui.ws.visible() if t.id == selected[0]), None)
        if task:
            ui.edit(task)
