import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import Mock

from inbox import history
from maintenance import Schedule
from notifications import Digest, NotificationSchedule, PersonalAlerts
from planner import Workspace
from tasks import Store, Task, now


class DigestTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "tasks.json"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.ws = Workspace(self.store)
        self.clock = datetime(2028, 2, 29, 4, 15, tzinfo=timezone.utc)
        self.send = Mock()
        self.job = Schedule(self.path, self.send)
        self.task = Task("Internal", now(), due="2028-02-29", project="Shared")
        self.store.save([self.task])

    def test_default_0945_ist_and_live_history(self):
        self.job.check(self.clock - timedelta(minutes=1))
        self.send.assert_not_called()
        self.job.check(self.clock)
        Schedule(self.path, self.send).check(self.clock)
        self.send.assert_called_once()
        row, items, unread = next(history(self.ws))
        self.assertEqual(items, [self.task])
        self.assertTrue(unread)
        self.ws.prefer(read_alerts=[row["key"]])
        self.assertFalse(next(history(self.ws))[2])
        self.ws.apply(self.task, None)
        self.assertFalse(list(history(self.ws)))

    def test_categories_and_exclusions(self):
        tasks = [Task(str(i), now(), due=(self.clock.date() + timedelta(days=i)).isoformat())
                 for i in range(-1, 3)]
        tasks += [Task("Muted", now(), muted=True), Task("Done", now()).toggle(),
                  Task("Trash", now(), deleted_at=now())]
        self.store.save(tasks)
        self.job.check(self.clock)
        body = self.send.call_args.args[1]
        for text in ("4 pending", "1 overdue", "1 due today", "1 tomorrow", "1 later"):
            self.assertIn(text, body)

    def test_retry_rechecks_and_retains_inbox(self):
        self.send.side_effect = OSError("offline")
        with self.assertRaises(OSError):
            self.job.check(self.clock)
        self.assertEqual(len(list(history(self.ws))), 1)
        self.ws.apply(self.task, self.task.toggle())
        self.job.check(self.clock)
        self.send.assert_called_once()
        self.assertFalse(list(history(self.ws)))

    def test_profile_access_and_timezone(self):
        self.ws.account("Owner", "Admin", "owner-pass")
        self.ws.account("Lee", "Read", "reader-pass", {"Shared": "Hidden"})
        self.ws.save_notifications(NotificationSchedule(), PersonalAlerts(),
                                   Digest(zone="UTC", time="07:45", desktop=False))
        self.job.check(self.clock)
        self.job.check(self.clock.replace(hour=7, minute=45))
        self.send.assert_not_called()
        self.assertEqual(len(list(history(self.ws))), 1)
        self.ws.login("Lee", "reader-pass")
        self.assertFalse(list(history(self.ws)))

    def test_fall_back_only_once(self):
        self.ws.save_notifications(NotificationSchedule(), PersonalAlerts(),
                                   Digest(zone="America/New_York", time="01:30"))
        first = datetime(2026, 11, 1, 5, 30, tzinfo=timezone.utc)
        self.job.check(first)
        self.job.check(first + timedelta(hours=1))
        self.send.assert_called_once()
    def test_invalid_zone_disables_delivery(self):
        self.ws.prefer(digest={"zone": "Missing/Invalid"})
        self.job.check(self.clock)
        self.send.assert_not_called()
        self.assertFalse(list(history(self.ws)))
