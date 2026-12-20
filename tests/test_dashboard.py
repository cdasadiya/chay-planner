"""Drive the actual GTK controls against a disposable JSON file."""
import json
import tempfile
import unittest
from pathlib import Path

from chay_planner import Dashboard, GLib, Gtk, Store, Task


@unittest.skipUnless(Gtk.init_check()[0], "A GTK display is required")
class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Gtk.Application()
        cls.app.register(None)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "tasks.json"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.ui = Dashboard(self.app, self.store)
        self.addCleanup(self.ui.destroy)
        self.ui.show_all()

    def add(self, title):
        self.ui.entry.set_text(title)
        self.ui.entry.emit("activate")

    def read(self):
        return json.loads(self.path.read_text())

    def first(self):
        return self.ui.rows.get_children()[0].get_children()

    def answer_dialog(self, button, title=None, cancel=False):
        answered = []
        def respond():
            for dialog in Gtk.Window.list_toplevels():
                if isinstance(dialog, Gtk.Dialog) and dialog.get_visible():
                    if title is not None:
                        dialog.get_content_area().get_children()[0].set_text(title)
                    answered.append(True)
                    dialog.response(Gtk.ResponseType.CANCEL if cancel else Gtk.ResponseType.OK)
                    break
            return False
        GLib.idle_add(respond)
        button.clicked()
        self.assertTrue(answered)

    def test_crud_filter_and_search(self):
        self.add("   ")
        self.assertEqual(self.read(), [])
        self.add(" Milk ")
        self.add("Pay rent")
        self.assertEqual(self.ui.pending.get_text(), "2")
        self.assertEqual(self.first()[1].get_text(), "Pay rent")
        self.ui.search.set_text("MiLK")
        self.assertEqual(self.first()[1].get_text(), "Milk")
        created = self.read()[0]["created_at"]
        self.answer_dialog(self.first()[3], "Milk & <tea>")
        self.assertEqual(self.read()[0]["title"], "Milk & <tea>")
        self.assertEqual(self.read()[0]["created_at"], created)
        self.first()[0].clicked()
        self.assertTrue(self.read()[0]["completed"])
        self.assertEqual(self.ui.done.get_text(), "1")
        self.assertEqual(self.ui.pending.get_text(), "1")
        self.ui.tabs["Pending"].clicked()
        self.assertEqual(self.first()[1].get_text(), "No matching tasks")
        self.ui.search.set_text("")
        self.assertEqual(self.first()[1].get_text(), "Pay rent")
        self.ui.tabs["Completed"].clicked()
        self.assertEqual(self.first()[1].get_text(), "Milk & <tea>")
        self.first()[0].clicked()
        self.assertFalse(self.read()[0]["completed"])
        self.ui.tabs["All"].clicked()
        self.answer_dialog(self.first()[4], cancel=True)
        self.assertEqual(len(self.read()), 2)
        self.answer_dialog(self.first()[4])
        self.assertEqual([t["title"] for t in self.read()], ["Milk & <tea>"])
        self.store.close()
        reopened = Store(self.path)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.tasks, [Task("Milk & <tea>", created)])

    def test_archived_tasks_and_sort(self):
        old = "2001-03-01T11:40:00+00:00"
        self.store.save([Task("Yesterday", old, True, old)])
        self.add("Today")
        self.assertEqual(self.ui.done.get_text(), "0")
        self.ui.change_scope("All dates")
        self.assertEqual(self.ui.done.get_text(), "1")
        self.ui.change_order("Oldest first")
        self.assertEqual(self.first()[1].get_text(), "Yesterday")
        self.ui.change_order("Title A–Z")
        self.assertEqual(self.first()[1].get_text(), "Today")
