"""Simulate the calendar rather than waiting for wall-clock boundaries."""
import json
import tempfile
import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from maintenance import Schedule, cleanup, slot, summary
from planner import Workspace, in_scope, stats
from tasks import Store, Task, decode, encode, next_month, now, quick_add, select
from transfer import export_tasks, read_tasks


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "tasks.json"
        self.t = Task("Private title", "2028-02-12T10:00:00", due="2028-02-29",
                      project="Finance", deadline_time="12:00", time="09:30",
                      reminder="2028-02-01 09:00", place="Desk", steps=[["Check", True]],
                      notes="Notes", files=[["note.txt", "SGk="]], watchers=["Alex"])
        self.clock = datetime(2028, 2, 29, 13)
        self.send = Mock()

    def store(self):
        store = Store(self.path)
        self.addCleanup(store.close)
        return store

    def test_trash_restore_survives_restart(self):
        store = self.store()
        store.save([self.t])
        Workspace(store).apply(self.t, None)
        store.close()
        ws = Workspace(self.store())
        self.assertFalse(ws.visible())
        deleted, = ws.visible(trash=True)
        self.assertTrue(deleted.deleted_at)
        self.assertFalse(ws.alerts(self.clock, "Desk"))
        self.assertFalse(in_scope(deleted, "Following", "Alex", "2028-02-29"))
        self.assertFalse(in_scope(deleted, "All tasks", "Alex", "2028-02-29"))
        self.assertFalse(in_scope(deleted, "Finance", "Alex", "2028-02-29", ["path", ["", "Finance"]]))
        self.assertTrue(in_scope(deleted, "Trash", "Alex", "2028-02-29"))
        with self.assertRaises(ValueError):
            ws.apply(deleted, deleted.toggle())
        ws.from_trash(deleted)
        restored, = ws.visible()
        self.assertEqual(replace(restored, history=[]), self.t)
        self.assertIn("Restored", restored.history[-1])
        self.assertFalse(ws.visible(trash=True))

    def test_completed_restores_without_regenerating_occurrence(self):
        store = self.store()
        task = replace(self.t, repeat="Days").toggle()
        ws = Workspace(store)
        ws.apply(None, task)
        ws.apply(ws.find(task.id), None)
        trash, = ws.visible(trash=True)
        self.assertEqual(stats([trash], date.today())[0], 0)
        ws.from_trash(trash)
        self.assertTrue(ws.find(task.id).completed)
        self.assertEqual(len(store.tasks), 2)

    def test_permanent_and_permissions(self):
        store = self.store()
        ws = Workspace(store)
        task = replace(self.t, deleted_at=now())
        store.save([task])
        ws.account("Owner", "Admin", "owner-test")
        ws.account("Alex", "Read", "reader-test")
        ws.login("Alex", "reader-test")
        for permanent in (True, False):
            with self.assertRaises(PermissionError):
                ws.from_trash(task, permanent=permanent)
        ws.login("Owner", "owner-test")
        with self.assertRaises(ValueError):
            ws.from_trash(self.t, permanent=True)
        ws.from_trash(task, permanent=True)
        self.assertEqual(decode(self.path.read_bytes()), [])
        with self.assertRaises(ValueError):
            ws.from_trash(task)

    def test_failed_trash_write_does_not_discard_task(self):
        store = self.store()
        store.save([self.t])
        with patch("tasks.os.replace", side_effect=OSError("full")):
            with self.assertRaises(OSError):
                Workspace(store).apply(self.t, None)
        self.assertEqual(store.tasks, [self.t])
        self.assertEqual(decode(self.path.read_bytes()), [self.t])

    def test_month_rollover_and_catchup(self):
        self.assertEqual(next_month(date(2028, 2, 29)), date(2028, 3, 1))
        self.assertEqual(next_month(date(2028, 12, 31)), date(2029, 1, 1))
        old = replace(self.t, id="1"*32, deleted_at="2028-02-29T23:59:59-05:00")
        new = replace(self.t, id="2"*32, deleted_at="2028-03-01T00:00:00-05:00")
        self.path.write_bytes(encode([self.t, old, new]))
        job = Schedule(self.path, self.send)
        job.check(datetime(2028, 2, 29, 23, 59))
        self.assertEqual(len(decode(self.path.read_bytes())), 3)
        job.check(datetime(2028, 3, 1, 0, 0))
        self.assertEqual(decode(self.path.read_bytes()), [self.t, old, new])
        self.assertFalse(old.expired(datetime.fromisoformat("2028-03-31T04:59:58+00:00")))
        self.assertTrue(old.expired(datetime.fromisoformat("2028-03-31T04:59:59+00:00")))
        job.check(datetime(2028, 9, 9, 9, 10))
        self.assertEqual(decode(self.path.read_bytes()), [self.t])
        self.send.assert_not_called()

    def test_open_window_holds_writer_lock_and_runs_cleanup(self):
        store = self.store()
        old = replace(self.t, deleted_at="2028-01-30T10:00:00")
        store.save([old])
        self.assertFalse(cleanup(self.path, date(2028, 3, 1)))
        self.assertEqual(decode(self.path.read_bytes()), [old])
        self.assertTrue(store.purge_expired(date(2028, 3, 1)))
        self.assertEqual(store.tasks, [])
        self.assertFalse(store.purge_expired(date(2028, 3, 1)))

    def test_startup_purges_only_trash(self):
        old = replace(self.t, id="1"*32, deleted_at="2001-01-01T00:00:00")
        self.path.write_bytes(encode([old, self.t]))
        self.assertEqual(self.store().tasks, [self.t])

    def test_no_destructive_recovery_by_background_reader(self):
        self.path.write_bytes(b"{broken")
        with self.assertRaises(ValueError):
            Schedule(self.path, self.send).check(self.clock)
        self.assertEqual(self.path.read_bytes(), b"{broken")
        self.send.assert_not_called()

    def test_full_daily_schedule_and_restart(self):
        self.path.with_name("workspace.json").write_text('{"profiles":{},"notifications":{"interval":3}}')
        self.path.write_bytes(encode([self.t]))
        midnight = self.clock.replace(hour=0)
        job = Schedule(self.path, self.send)
        delivered = []
        for minute in range(1440):
            stamp = midnight + timedelta(minutes=minute)
            before = self.send.call_count
            job.check(stamp)
            job.check(stamp + timedelta(seconds=30))
            if self.send.call_count != before:
                delivered.append(stamp.strftime("%H:%M"))
                Schedule(self.path, self.send).check(stamp)
        self.assertEqual(delivered, ["07:00", "10:00", "13:00", "16:00", "19:00", "22:00"])
        self.assertEqual(self.send.call_count, 6)
        self.assertIn("Last check-in", self.send.call_args.args[0])
        job.check(midnight + timedelta(days=1, hours=7))
        self.assertEqual(self.send.call_count, 7)

    def test_only_pending_and_private_summary(self):
        completed = replace(self.t, id="2"*32).toggle()
        deleted = replace(self.t, id="3"*32, deleted_at="2028-02-05T11:00:00")
        self.assertIsNone(summary([completed, deleted], self.clock))
        result = summary([self.t, completed, deleted], self.clock)
        self.assertIn("1 pending task", result)
        self.assertIn("1 overdue", result)
        self.assertIn("2028-02-29 12:00", result)
        self.assertNotIn(self.t.title, result)
        self.path.write_bytes(encode([self.t]))
        self.path.with_name("workspace.json").write_text('{"profiles":{"Lee":{"role":"Read"}},"notifications":{"interval":3}}')
        Schedule(self.path, self.send).check(self.clock)
        self.assertIn("sign in", self.send.call_args.args[1])
        self.assertNotIn("2028", self.send.call_args.args[1])

    def test_empty_slot_and_delivery_failure(self):
        self.path.with_name("workspace.json").write_text('{"profiles":{},"notifications":{"interval":3}}')
        self.path.write_bytes(b"[]")
        job = Schedule(self.path, self.send)
        job.check(self.clock)
        self.send.assert_not_called()
        self.path.write_bytes(encode([self.t]))
        later = self.clock + timedelta(hours=3)
        self.send.side_effect = OSError("Notification server unavailable")
        with self.assertRaises(OSError):
            job.check(later)
        self.assertEqual(job.last, slot(self.clock))
        self.send.side_effect = None
        job.check(later + timedelta(seconds=15))
        self.assertEqual(job.last, slot(later))

    def test_deadline_validation_defaulting_and_import(self):
        self.assertEqual(quick_add("A task", self.clock.date()).due, "2028-02-29")
        for field in (dict(due=""), dict(due="2027-02-29"), dict(deadline_time="25:13"),
                      dict(deadline_time="9:5"), dict(deleted_at="bad date")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                replace(self.t, **field)
        raw = json.dumps([dict(title="Existing", created_at=now(), id="a"*32, due="")]).encode()
        self.path.write_bytes(raw)
        store = self.store()
        self.assertEqual(next(self.path.parent.glob("before-upgrade-*.json")).read_bytes(), raw)
        self.assertEqual(store.tasks[0].due, "")
        self.assertTrue(store.tasks[0].undated)
        self.assertFalse(store.tasks[0].overdue(self.clock))
        self.assertEqual(store.tasks[0].id, "a"*32)
        self.assertEqual(decode(self.path.read_bytes()), store.tasks)
        for suffix in ("csv", "json"):
            dest = self.path.with_suffix(".out." + suffix)
            export_tasks(dest, [self.t])
            self.assertEqual(read_tasks(dest)[0].deadline_time, "12:00")

    def test_upgrade_keeps_legacy_reminders_and_completed_dates(self):
        raw = json.dumps([dict(title="Legacy", created_at=now(), due="", completed=True,
                               completed_at="2027-04-09T16:00:00", reminder="2027-4-9 9:05")]).encode()
        self.path.write_bytes(raw)
        task, = self.store().tasks
        self.assertEqual(task.due, "2027-04-09")
        self.assertEqual(task.reminder, "2027-04-09 09:05")
        self.assertEqual(decode(self.path.read_bytes()), [task])

    def test_csv_without_deadline_uses_completion_date_or_today(self):
        path = self.path.with_suffix(".csv")
        path.write_text("title,completed,completed_at\nOld,true,2025-03-04T11:30:00\nNew,false,\n")
        old, new = read_tasks(path)
        self.assertEqual(old.due, "2025-03-04")
        self.assertEqual(new.due, date.today().isoformat())

    def test_deadline_separate_from_block_and_repeat(self):
        first = replace(self.t, repeat="Days")
        self.assertFalse(first.overdue(self.clock.replace(hour=12, second=59)))
        self.assertTrue(first.overdue(self.clock.replace(hour=12, minute=1)))
        self.assertFalse(first.toggle().overdue(self.clock))
        following = first.following()
        self.assertEqual((following.due, following.deadline_time, following.time),
                         ("2028-03-01", "12:00", "09:30"))
        last = replace(first, time="07:00", deadline_time="")
        self.assertEqual(select([last, first], order="Due date")[2][0][1], first)
        self.assertFalse(last.overdue(self.clock.replace(hour=23, minute=59)))
        self.assertTrue(last.overdue(self.clock.replace(day=1, month=3)))

    def test_quick_deadline_and_quiet_hours(self):
        from maintenance import custom_alert_hours
        friday = quick_add("Submit deck by Friday 4pm", date(2026, 1, 12))
        self.assertEqual((friday.title, friday.due, friday.deadline_time, friday.time),
                         ("Submit deck", "2026-01-16", "16:00", ""))
        self.assertEqual(quick_add("Call tomorrow by 09:15").deadline_time, "09:15")
        self.assertTrue(custom_alert_hours(self.clock.replace(hour=21, minute=59)))
        self.assertFalse(custom_alert_hours(self.clock.replace(hour=22)))
        self.assertFalse(custom_alert_hours(self.clock.replace(hour=6)))
        self.assertTrue(custom_alert_hours(self.clock.replace(hour=7)))

    def test_bulk_expiry_and_project_permissions(self):
        store = self.store()
        ws = Workspace(store)
        ws.set_retention(14)
        store.save([self.t, Task("Other", now(), project="Restricted")])
        for task in store.tasks.copy():
            ws.apply(task, None)
        first, second = store.tasks
        self.assertEqual((first.deleted_by, first.retention_days), ("Me", 14))
        ws.account("Admin", "Admin", "owner-test")
        ws.account("Lee", "Edit", "reader-test", {"Restricted": "Hidden"})
        ws.login("Lee", "reader-test")
        self.assertEqual(ws.visible(True), [first])
        with self.assertRaises(PermissionError):
            ws.bulk_trash([first, second], True)
        self.assertEqual(store.tasks, [first, second])
        ws.login("Admin", "owner-test")
        ws.bulk_trash([first, second])
        self.assertEqual(len(ws.visible()), 2)
        self.assertFalse(ws.visible()[0].deleted_by)
        with self.assertRaises(ValueError):
            ws.bulk_trash([first, second], True)
        for task in store.tasks.copy():
            ws.apply(task, None)
        ws.bulk_trash(store.tasks, True)
        self.assertFalse(store.tasks)
