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

    def title(self):
        detail = self.first()[2]
        return detail.get_child().get_children()[0].get_text()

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
        self.assertEqual(self.title(), "Pay rent")
        self.ui.search.set_text("MiLK")
        self.assertEqual(self.title(), "Milk")
        created = self.read()[0]["created_at"]
        self.answer_dialog(self.first()[-2], "Milk & <tea>")
        self.assertEqual(self.read()[0]["title"], "Milk & <tea>")
        self.assertEqual(self.read()[0]["created_at"], created)
        self.first()[0].clicked()
        self.assertTrue(self.read()[0]["completed"])
        self.assertEqual(self.ui.done.get_text(), "1")
        self.assertEqual(self.ui.pending.get_text(), "1")
        self.ui.tabs["Pending"].clicked()
        self.assertEqual(self.first()[1].get_text(), "No matching tasks")
        self.ui.search.set_text("")
        self.assertEqual(self.title(), "Pay rent")
        self.ui.tabs["Completed"].clicked()
        self.assertEqual(self.title(), "Milk & <tea>")
        self.first()[0].clicked()
        self.assertFalse(self.read()[0]["completed"])
        self.ui.tabs["All"].clicked()
        self.answer_dialog(self.first()[-1], cancel=True)
        self.assertEqual(len(self.read()), 2)
        self.answer_dialog(self.first()[-1])
        self.assertEqual([t.title for t in self.ui.ws.visible()], ["Milk & <tea>"])
        self.assertEqual([t.title for t in self.ui.ws.visible(trash=True)], ["Pay rent"])
        self.ui.change_scope("Trash")
        self.assertFalse(self.ui.composer.get_visible())
        self.assertTrue(self.ui.trash_note.get_visible())
        self.first()[-2].clicked()
        self.assertEqual(len(self.ui.ws.visible()), 2)
        self.ui.change_scope("All tasks")
        self.assertTrue(self.ui.composer.get_visible())
        self.answer_dialog(self.first()[-1])
        self.ui.change_scope("Trash")
        self.answer_dialog(self.first()[-1], cancel=True)
        self.assertEqual(len(self.read()), 2)
        self.answer_dialog(self.first()[-1])
        self.assertEqual([t["title"] for t in self.read()], ["Milk & <tea>"])
        self.store.close()
        reopened = Store(self.path)
        self.addCleanup(reopened.close)
        self.assertEqual(len(reopened.tasks), 1)
        saved = reopened.tasks[0]
        self.assertEqual((saved.title, saved.created_at, saved.completed), ("Milk & <tea>", created, False))
        self.assertIn("Reopened", saved.history[-1])

    def test_archived_tasks_and_sort(self):
        old = "2001-03-01T11:40:00+00:00"
        self.store.save([Task("Yesterday", old, True, old, due=old[:10])])
        self.add("Today")
        self.assertEqual(self.ui.done.get_text(), "0")
        self.ui.change_scope("All dates")
        self.assertEqual(self.ui.done.get_text(), "1")
        self.ui.change_order("Oldest first")
        self.assertEqual(self.title(), "Yesterday")
        self.ui.change_order("Title A–Z")
        self.assertEqual(self.title(), "Today")

    def test_editor_metadata_and_checklists(self):
        from editor import Editor
        self.add("Write notes")
        task = self.store.tasks[0]
        editor = Editor(self.ui, task)
        editor.inputs["project"].set_text("Studio")
        editor.inputs["tags"].set_text("design, draft")
        editor.due.set_text("2026-06-18")
        editor.time.set_text("09:45")
        editor.deadline.set_text("12:15")
        editor.at_start()
        editor.priority.set_active(0)
        editor.add_step("Confirm with team", True)
        editor.notes.get_buffer().set_text("Launch")
        editor.comment.set_text("Ready @Lee")
        editor.repeat.set_active(1)
        editor.habit.set_active(True)
        updated = editor.result()
        editor.window.destroy()
        self.ui.change(task, updated)
        saved = self.read()[0]
        self.assertEqual(saved["deadline_time"], "12:15")
        self.assertEqual(saved["reminder"], "2026-06-18 09:45")
        self.assertEqual(saved["tags"], ["design", "draft"])
        self.assertEqual(saved["priority"], "High")
        self.assertEqual(saved["steps"], [["Confirm with team", True]])
        self.assertIn("Ready @Lee", saved["comments"][0])
        self.assertEqual(saved["notes"], "Launch")
        self.ui.change_scope("Habits")
        self.assertEqual(self.title(), "Write notes")

    def test_board_calendar_filters_and_theme(self):
        self.add("Send review tomorrow 4pm !high #work")
        self.assertEqual(self.ui.scope.get_text(), "All tasks")
        self.ui.set_mode("Board")
        task = self.store.tasks[0]
        self.ui.move_column(task, "In progress")
        self.assertTrue(self.read()[0]["doing"])
        self.ui.move_column(self.store.tasks[0], "Done")
        self.assertTrue(self.read()[0]["completed"])
        self.ui.set_mode("Month")
        self.ui.shift(1)
        self.ui.set_mode("Week")
        self.ui.reschedule(self.store.tasks[0], "2026-08-23")
        self.assertEqual(self.read()[0]["due"], "2026-08-23")
        self.ui.ws.prefer(theme="Dark", accent="Ocean", compact=True)
        self.ui.apply_theme()
        self.assertTrue(self.ui.get_style_context().has_class("dark"))
        self.ui.restore_search(["All tasks", None, "Completed", "Priority", "#work"])
        self.assertEqual(self.title(), "Send review")
        self.ui.ws.prefer(theme="Light")
        self.ui.apply_theme()

    def test_focus_and_dialogs(self):
        import time
        from tools_ui import accounts, preferences, save_search, data_dialog, plan_day
        for action in (self.ui.focus.show, lambda: preferences(self.ui),
                       lambda: accounts(self.ui), lambda: save_search(self.ui),
                       lambda: data_dialog(self.ui), lambda: plan_day(self.ui),
                       self.ui.place_dialog):
            def cancel():
                for window in Gtk.Window.list_toplevels():
                    if isinstance(window, Gtk.Dialog) and window.get_visible():
                        window.response(Gtk.ResponseType.CANCEL)
                return False
            GLib.idle_add(cancel)
            action()
        self.ui.focus.end = time.monotonic() - 2
        self.ui.focus.tick()
        self.assertEqual(sum(self.ui.ws.prefs["sessions"].values()), 1)
