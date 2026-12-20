"""User-defined schedules, privacy, profile options and live helper updates."""
import json
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from maintenance import Schedule, slot
from notifications import NotificationSchedule, PersonalAlerts
from planner import Workspace
from tasks import Store, Task, now


class NotificationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "tasks.json"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.ws = Workspace(self.store)
        self.send = Mock()
        self.job = Schedule(self.path, self.send)
        self.clock = datetime(2028, 2, 29, 9, 15)  # Tuesday
        self.task = Task("Review notes", now(), reminder="2028-02-29 09:00", place="Desk")
        self.store.save([self.task])
        self.schedule = NotificationSchedule(start="09:15", end="17:45", interval=4, days=(1,))

    def test_custom_minutes_final_and_weekdays(self):
        self.assertEqual(self.schedule.times, ("09:15", "13:15", "17:15", "17:45"))
        self.assertTrue(slot(self.clock, self.schedule))
        self.assertFalse(slot(self.clock + timedelta(days=1), self.schedule))
        self.assertFalse(slot(self.clock - timedelta(minutes=1), self.schedule))
        self.assertTrue(self.schedule.allows_reminders(self.clock))
        final = self.clock.replace(hour=17, minute=45)
        self.assertFalse(self.schedule.allows_reminders(final))
        self.assertTrue(slot(final, self.schedule))
        once = replace(self.schedule, interval=0)
        self.assertEqual(once.times, ("17:45",))
        self.assertEqual(replace(self.schedule, end="17:15").times, ("09:15", "13:15", "17:15"))

    def test_running_helper_reloads_edits_and_honors_existing_stamp(self):
        self.job.check(self.clock)
        self.send.assert_not_called()
        self.ws.save_notifications(self.schedule, PersonalAlerts())
        self.job.check(self.clock)
        self.send.assert_called_once()
        self.ws.save_notifications(replace(self.schedule, interval=2), PersonalAlerts())
        self.job.check(self.clock + timedelta(seconds=15))
        Schedule(self.path, self.send).check(self.clock + timedelta(seconds=30))
        self.send.assert_called_once()
        self.job.check(self.clock + timedelta(hours=2))
        self.assertEqual(self.send.call_count, 2)
        self.job.check(self.clock.replace(hour=17, minute=45))
        self.assertIn("Last check-in", self.send.call_args.args[0])
        self.job.check(self.clock + timedelta(days=1))
        self.assertEqual(self.send.call_count, 3)

    def test_muting_does_not_stop_cleanup_or_consume_alerts(self):
        self.ws.save_notifications(replace(self.schedule, enabled=False), PersonalAlerts())
        self.assertFalse(self.ws.alerts(self.clock, "Desk"))
        self.store.save([self.task, Task("Expired", now(), deleted_at="2028-01-01T10:00:00")])
        self.store.close()
        self.job.check(self.clock)
        self.send.assert_not_called()
        self.assertEqual([t["title"] for t in json.loads(self.path.read_bytes())], ["Review notes"])
        self.assertNotIn("alerts", self.ws.prefs)

    def test_independent_switches_and_snooze(self):
        self.ws.save_notifications(replace(self.schedule, summaries=False), PersonalAlerts(snooze=17))
        self.job.check(self.clock)
        self.send.assert_not_called()
        self.assertEqual(self.ws.alerts(self.clock), [self.task])
        self.ws.acknowledge(self.task, self.clock, "", self.ws.personal_alerts.snooze)
        ws = Workspace(self.store)
        self.assertFalse(ws.alerts(self.clock + timedelta(minutes=16)))
        self.assertEqual(ws.alerts(self.clock + timedelta(minutes=17)), [self.task])
        ws.save_notifications(self.schedule, PersonalAlerts(reminders=False))
        self.assertFalse(ws.alerts(self.clock + timedelta(minutes=18), "Desk"))
        self.job.check(self.clock + timedelta(hours=4))
        self.send.assert_called_once()

    def test_profile_permissions_and_atomic_save(self):
        self.ws.account("Owner", "Admin", "owner-pass")
        self.ws.account("Lee", "Read", "reader-pass")
        self.ws.save_notifications(self.schedule, PersonalAlerts(snooze=20))
        self.ws.login("Lee", "reader-pass")
        with self.assertRaises(PermissionError):
            self.ws.save_notifications(NotificationSchedule(), PersonalAlerts())
        self.ws.save_notifications(self.schedule, PersonalAlerts(focus=False))
        self.assertFalse(self.ws.personal_alerts.focus)
        self.ws.login("Owner", "owner-pass")
        self.assertEqual(self.ws.personal_alerts, PersonalAlerts(snooze=20))
        self.job.check(self.clock)
        self.assertIn("sign in", self.send.call_args.args[1])
        with patch("planner.atomic_write", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.ws.save_notifications(NotificationSchedule(), PersonalAlerts())
        self.assertEqual(self.ws.schedule, self.schedule)
        reopened = Workspace(self.store)
        self.assertTrue(reopened.login("Owner", "owner-pass"))
        self.assertEqual(reopened.personal_alerts.snooze, 20)

    def test_invalid_values_and_damaged_settings(self):
        for change in (dict(start="24:00"), dict(end="09:15"), dict(end="08:00"),
                       dict(days=[]), dict(days=[7]), dict(days=[True]), dict(interval=-1),
                       dict(start="08:70"), dict(interval=13), dict(enabled="false")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replace(self.schedule, **change)
        for minutes in (False, 0, 121):
            with self.assertRaises(ValueError):
                PersonalAlerts(snooze=minutes)
        self.ws.configure(notifications={"days": "weekends"})
        self.assertFalse(self.ws.schedule.enabled)
        self.job.check(self.clock.replace(hour=10, minute=0))
        self.send.assert_not_called()
