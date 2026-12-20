"""Integration tests for the local planner. No system profiles or home files are used."""
import json
import tempfile
import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

from planner import Workspace, in_scope, stats
from tasks import Task, Store, decode, encode, now, quick_add, select
from transfer import export_tasks, read_tasks


class PlannerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root / "tasks.json")
        self.addCleanup(self.store.close)
        self.ws = Workspace(self.store)
        self.task = Task("Deck", now(), due="2026-01-31", time="14:00", deadline_time="16:00", priority="High",
                         folder="Clients", project="Orchid", section="Launch", notes="Review proof",
                         tags=["design"], steps=[["Read", True]], owner="Rita", watchers=["Kai"],
                         comments=["@Mira ready"], files=[["file.txt", "SGk="]])

    def test_quick_add(self):
        day = date(2026, 1, 12)
        task = quick_add("Submit deck Friday 4pm !high #work +Orchid @Rita", day)
        self.assertEqual((task.title, task.due, task.time), ("Submit deck", "2026-01-16", "16:00"))
        self.assertEqual((task.owner, task.priority, task.project), ("Rita", "High", "Orchid"))
        self.assertEqual(task.tags, ["work"])
        self.assertEqual(quick_add("Today", day).title, "Today")
        self.assertEqual(quick_add("Pay rent tomorrow at 12am", day).time, "00:00")
        self.assertEqual(quick_add("Walk daily", day).repeat, "Days")
        self.assertEqual(quick_add("Review every 3 weeks", day).interval, 3)
        with self.assertRaises(ValueError):
            quick_add("Review 29:30")

    def test_scopes_search_and_sort(self):
        task = self.task
        day = "2026-01-01"
        self.assertTrue(in_scope(task, "Upcoming", "Me", day))
        self.assertFalse(in_scope(task, "Today", "Me", day))
        self.assertTrue(in_scope(task, "Overdue", "Me", "2026-02-01"))
        self.assertTrue(in_scope(task, "", "Me", day, ["path", ["Clients", "Orchid"]]))
        for name in ("Mira", "Rita", "Kai"):
            self.assertTrue(in_scope(task, "Following", name, day))
        self.assertFalse(in_scope(task, "Following", "Mir", day))
        other = Task("Email", now(), due="2026-01-01", priority="Low")
        tasks = [other, task]
        self.assertEqual(select(tasks, order="Due date")[2][0][1], other)
        self.assertEqual(select(tasks, order="Priority")[2][0][1], task)
        self.assertEqual(select(tasks, query='proof #design priority:High project:"Orchid"')[2],
                         [(1, task)])
        self.assertFalse(select(tasks, query="owner:Kai")[2])

    def test_recurrence_clamps_and_returns_to_month_end(self):
        task = replace(self.task, repeat="Months", reminder="2026-01-31 15:30", habit=True)
        self.ws.apply(None, task)
        current = self.ws.find(task.id)
        self.ws.apply(current, current.toggle())
        follow = self.store.tasks[1]
        self.assertEqual(follow.due, "2026-02-28")
        self.assertEqual(follow.reminder, "2026-02-28 15:30")
        self.assertEqual(follow.steps, [["Read", False]])
        self.assertFalse(follow.completed)
        self.assertEqual(follow.following().due, "2026-03-31")
        for _ in range(2):
            current = self.ws.find(task.id)
            self.ws.apply(current, current.toggle())
        self.assertEqual(len(self.store.tasks), 2)
        self.assertEqual(replace(task, repeat="Weeks", interval=2).following().due, "2026-02-14")

    def test_manual_order_and_due_history(self):
        second = Task("Later", now())
        self.store.save([self.task, second])
        self.ws.reorder(second, self.task, False)
        self.assertEqual(decode(self.store.path.read_bytes())[0].id, second.id)
        self.ws.apply(self.task, replace(self.task, due="2026-02-14"))
        self.assertIn("2026-01-31 16:00 → 2026-02-14", self.ws.find(self.task.id).history[-1])

    def test_auth_and_granular_permissions(self):
        self.ws.account("Me", "Admin", "initial-password")
        self.ws.account("Pat", "Read", "reader-password", {"Orchid": "Edit", "Secret": "Hidden"})
        self.store.save([self.task, Task("Personal", now()), Task("Private", now(), project="Secret")])
        ws = Workspace(self.store)
        self.assertEqual(ws.visible(), [])
        self.assertFalse(ws.login("Pat", "wrong"))
        self.assertTrue(ws.login("Pat", "reader-password"))
        self.assertEqual(len(ws.visible()), 2)
        self.assertTrue(ws.editable(self.task))
        with self.assertRaises(PermissionError):
            ws.apply(ws.visible()[1], None)
        with self.assertRaises(PermissionError):
            ws.apply(self.task, replace(self.task, project="Secret"))
        with self.assertRaises(PermissionError):
            ws.account("Pat", "Admin")
        with self.assertRaises(PermissionError):
            ws.import_tasks([], True)
        self.assertTrue(ws.login("Me", "initial-password"))
        self.assertEqual(len(ws.visible()), 3)

    def test_reminders_snooze_and_arrival(self):
        clock = datetime(2026, 1, 31, 15, 30)
        task = replace(self.task, reminder="2026-01-31 15:30", place="Desk")
        self.store.save([task])
        self.assertFalse(self.ws.alerts(clock - timedelta(minutes=1)))
        self.assertEqual(self.ws.alerts(clock), [task])
        self.ws.acknowledge(task, clock, "", 10)
        self.assertFalse(Workspace(self.store).alerts(clock + timedelta(minutes=9)))
        later = clock + timedelta(minutes=10)
        self.assertEqual(self.ws.alerts(later), [task])
        self.ws.acknowledge(task, later, "")
        self.assertFalse(self.ws.alerts(later))
        self.assertTrue(self.ws.alerts(later, "Desk"))
        self.ws.acknowledge(task, later, "Desk")
        self.assertFalse(self.ws.alerts(later, "Desk"))
        self.assertFalse(self.ws.alerts(later))
        self.assertTrue(self.ws.alerts(later, "Desk"))

    def test_streak_and_stats(self):
        tasks = [replace(self.task, completed=True, completed_at=f"2026-01-{d:02d}T13:00:00")
                 for d in [12, 12, 11, 10, 8]]
        self.assertEqual(stats(tasks, date(2026, 1, 12)), (5, 2, 5, 3))
        self.assertEqual(stats(tasks, date(2026, 1, 13))[-1], 3)

    def test_portability(self):
        task = replace(self.task, notes="=formula", title="Meeting, café").toggle()
        for ext in ("csv", "json", "md"):
            path = self.root / ("tasks." + ext)
            export_tasks(path, [task])
            item = read_tasks(path)[0]
            self.assertEqual((item.title, item.completed), (task.title, True))
            if ext == "json":
                self.assertEqual(item, task)
            elif ext == "md":
                self.assertEqual(item.steps, task.steps)
            else:
                self.assertIn("'=formula", path.read_text())
                self.assertEqual((item.due, item.notes), (task.due, task.notes))

    def test_backup_before_import_and_restore(self):
        self.store.save([self.task])
        self.ws.import_tasks([self.task])
        self.assertNotEqual(self.store.tasks[0].id, self.store.tasks[1].id)
        backup = next(self.root.glob("before-import-*.json"))
        self.ws.import_tasks(read_tasks(backup), True)
        self.assertEqual(self.store.tasks, [self.task])

    def test_existing_json_and_malformed_attachments(self):
        raw = json.dumps([dict(title="Old", created_at=now(), completed=False, completed_at=None)])
        self.assertEqual(decode(raw.encode())[0].title, "Old")
        with self.assertRaises(ValueError):
            replace(self.task, files=[["../data", "AAAA"]])
        with self.assertRaises(ValueError):
            decode(encode([self.task, self.task]))
