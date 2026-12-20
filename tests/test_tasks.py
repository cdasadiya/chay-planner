import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from tasks import Store, Task, now, select


class StorageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "chay-planner/tasks.json"

    def open_store(self, **kwargs):
        store = Store(self.path, **kwargs)
        self.addCleanup(store.close)
        return store

    def test_import_preserves_legacy_file_and_respects_new_list(self):
        legacy = self.path.parents[1] / "dayleaf/tasks.json"
        legacy.parent.mkdir()
        tasks = [Task("Pending", now()), Task("Finished", now()).toggle()]
        original = json.dumps([vars(t) for t in tasks]).encode()
        legacy.write_bytes(original)
        store = self.open_store(legacy_paths=(legacy,))
        self.assertEqual(store.tasks, tasks)
        self.assertEqual(json.loads(self.path.read_bytes()), json.loads(original))
        store.save([])
        store.close()
        self.assertEqual(self.open_store(legacy_paths=(legacy,)).tasks, [])
        self.assertEqual(legacy.read_bytes(), original)

    def test_prefer_the_most_recent_app_over_dayleaf(self):
        share = self.path.parents[1]
        interim = share / "chay-to-do/tasks.json"
        old = share / "dayleaf/tasks.json"
        for path in (interim, old):
            path.parent.mkdir()
        old.write_text(json.dumps([vars(Task("Old task", now()))]))
        interim.write_text("[]")
        self.assertEqual(self.open_store(legacy_paths=(interim, old)).tasks, [])
        self.assertEqual(json.loads(self.path.read_bytes()), [])

    def test_corrupt_legacy_file_is_backed_up_and_untouched(self):
        legacy = self.path.parents[1] / "dayleaf/tasks.json"
        legacy.parent.mkdir()
        legacy.write_bytes(b"{broken")
        store = self.open_store(legacy_paths=(legacy,))
        self.assertEqual(store.backup.read_bytes(), b"{broken")
        self.assertEqual(legacy.read_bytes(), b"{broken")
        self.assertEqual(json.loads(self.path.read_bytes()), [])

    def test_before_upgrade_backup_and_stable_id(self):
        self.path.parent.mkdir()
        raw = json.dumps([dict(title="Old", created_at=now())]).encode()
        self.path.write_bytes(raw)
        store = self.open_store()
        identifier = store.tasks[0].id
        store.close()
        self.assertEqual(next(self.path.parent.glob("before-upgrade-*.json")).read_bytes(), raw)
        self.assertEqual(self.open_store().tasks[0].id, identifier)
        self.assertEqual(len(list(self.path.parent.glob("before-upgrade-*.json"))), 1)

    def test_first_run_and_restart(self):
        store = self.open_store()
        self.assertEqual(json.loads(self.path.read_text()), [])
        task = Task("Résumé & 日本語", now())
        store.save([task])
        self.assertEqual(json.loads(self.path.read_text())[0]["title"], task.title)
        done = replace(task, title="Revised").toggle()
        store.save([done])
        store.close()
        reopened = self.open_store()
        self.assertEqual(reopened.tasks, [done])
        self.assertEqual(done.created_at, task.created_at)
        self.assertFalse(done.toggle().completed)
        reopened.save([])
        reopened.close()
        self.assertEqual(self.open_store().tasks, [])

    def test_malformed_data_is_preserved(self):
        self.path.parent.mkdir()
        backups = set()
        for raw in (b"{", b"{}", b"null", b"\xff", b'[{"title":2}]', b'[null]',
                    b'[{"title":"Test","created_at":"bad"}]',
                    b'[{"title":"a","completed":1,"created_at":"2026-01-05T12:00:00"}]'):
            with self.subTest(raw=raw):
                self.path.write_bytes(raw)
                store = self.open_store()
                self.assertEqual(store.backup.read_bytes(), raw)
                self.assertNotIn(store.backup, backups)
                backups.add(store.backup)
                self.assertEqual(json.loads(self.path.read_text()), [])
                self.assertEqual(store.tasks, [])
                store.close()

    def test_backup_error_keeps_original(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b"broken")
        with patch("tasks.tempfile.NamedTemporaryFile", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                Store(self.path)
        self.assertEqual(self.path.read_bytes(), b"broken")

    def test_replace_error_keeps_old_list_and_file(self):
        store = self.open_store()
        first = Task("First", now())
        store.save([first])
        before = self.path.read_bytes()
        with patch("tasks.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                store.save([])
        self.assertEqual(store.tasks, [first])
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_second_writer_blocked(self):
        self.open_store()
        with self.assertRaisesRegex(OSError, "already open"):
            Store(self.path)


class FilterTests(unittest.TestCase):
    def test_daily_and_history(self):
        old = "2026-01-01T12:00:00+00:00"
        today = "2026-01-02T12:00:00+00:00"
        tasks = [Task("older", old, True, old, due=old[:10]), Task("Milk", old, due=old[:10]),
                 Task("Fresh milk", today, due=today[:10]), Task("Straße", old, True, today, due=old[:10])]
        day = today[:10]
        self.assertEqual(select(tasks, day)[:2], (2, 1))
        self.assertEqual(select(tasks)[:2], (2, 2))
        self.assertEqual(select(tasks, day, "Completed", "STRASSE")[2], [(3, tasks[3])])
        self.assertEqual(select(tasks, day, "Pending", "MILK")[2],
                         [(2, tasks[2]), (1, tasks[1])])
        self.assertEqual(select(tasks, day, "Pending", order="Oldest first")[2][0][0], 1)
        self.assertEqual(select(tasks, order="Title A–Z")[2][0][0], 2)
