"""Exercise the GTK settings dialog and its effects on actual controls."""
import time
from unittest.mock import patch

from gtk_case import DashboardCase
from notification_ui import NotificationDialog
from notifications import NotificationSchedule, PersonalAlerts
from planner import Workspace
from widgets import GLib, Gtk


class NotificationDialogTests(DashboardCase):
    def dialog(self):
        panel = NotificationDialog(self.ui)
        self.addCleanup(panel.window.destroy)
        panel.window.show_all()
        return panel

    def test_save_preview_restart_and_cancel(self):
        panel = self.dialog()
        panel.daily.set_active(False)
        panel.start.set_text("09:20")
        panel.end.set_text("16:35")
        panel.interval.set_active(4)
        panel.days[6].clicked()
        panel.snooze.set_value(25)
        panel.focus.set_active(False)
        self.assertIn("13:20", panel.preview.get_text())
        self.assertIn("16:35", panel.preview.get_text())
        GLib.idle_add(panel.window.response, Gtk.ResponseType.OK)
        panel.run()
        ws = Workspace(self.store)
        self.assertEqual(ws.schedule.times, ("09:20", "13:20", "16:35"))
        self.assertEqual(ws.schedule.days, tuple(range(6)))
        self.assertEqual(ws.personal_alerts, PersonalAlerts(focus=False, snooze=25))
        draft = self.dialog()
        draft.reset_button.clicked()
        self.assertEqual(draft.schedule(), NotificationSchedule())
        GLib.idle_add(draft.window.response, Gtk.ResponseType.CANCEL)
        draft.run()
        self.assertEqual(self.ui.ws.schedule, ws.schedule)
        self.assertEqual(Workspace(self.store).personal_alerts, ws.personal_alerts)

    def test_invalid_input_and_switch_states(self):
        panel = self.dialog()
        save = panel.window.get_widget_for_response(Gtk.ResponseType.OK)
        panel.start.set_text("23:90")
        self.assertFalse(save.get_sensitive())
        panel.start.set_text("21:30")
        self.assertTrue(save.get_sensitive())
        for day in panel.days:
            day.set_active(False)
        self.assertFalse(save.get_sensitive())
        panel.days[0].clicked()
        self.assertTrue(save.get_sensitive())
        panel.summaries.set_active(False)
        self.assertFalse(panel.interval.is_sensitive())
        self.assertTrue(panel.start.is_sensitive())
        panel.reminders.set_active(False)
        self.assertFalse(panel.snooze.is_sensitive())
        panel.enabled.set_active(False)
        self.assertFalse(panel.focus.is_sensitive())
        self.assertFalse(panel.test_button.is_sensitive())
        panel.save()
        self.assertFalse(Workspace(self.store).schedule.enabled)

    def test_mute_while_editing_keeps_saved_schedule(self):
        self.ui.ws.save_notifications(NotificationSchedule(start="06:05"), PersonalAlerts())
        panel = self.dialog()
        panel.start.set_text("08:")
        panel.enabled.set_active(False)
        self.assertTrue(panel.window.get_widget_for_response(Gtk.ResponseType.OK).get_sensitive())
        panel.save()
        self.assertEqual(Workspace(self.store).schedule, NotificationSchedule(enabled=False, start="06:05"))

    def test_muted_focus_still_counts_completed_sessions(self):
        self.ui.ws.save_notifications(NotificationSchedule(), PersonalAlerts(focus=False))
        self.ui.focus.end = time.monotonic() - 1
        with patch.object(self.ui, "notify") as notify:
            self.ui.focus.tick()
            notify.assert_not_called()
        self.assertEqual(sum(self.ui.ws.prefs["sessions"].values()), 1)

    def test_reader_only_edits_personal_settings(self):
        ws = self.ui.ws
        ws.account("Owner", "Admin", "owner-test")
        ws.account("Sam", "Read", "read-test")
        ws.save_notifications(NotificationSchedule(interval=5), PersonalAlerts())
        ws.login("Sam", "read-test")
        self.ui.reload_user()
        panel = self.dialog()
        self.assertFalse(panel.enabled.is_sensitive())
        self.assertFalse(panel.start.is_sensitive())
        self.assertTrue(panel.reminders.is_sensitive())
        panel.reset_button.clicked()
        panel.snooze.set_value(7)
        panel.save()
        self.assertEqual(ws.schedule.interval, 5)
        self.assertEqual(ws.personal_alerts.snooze, 7)
