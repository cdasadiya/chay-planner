from unittest.mock import patch

from gtk_case import DashboardCase
from tools_ui import data_dialog
from transfer import read_tasks
from widgets import GLib, Gtk


class BatchTests(DashboardCase):
    def test_template_import_export(self):
        downloads = self.path.parent / "Downloads"
        downloads.mkdir()
        template = downloads / "tasks.csv"
        output = downloads / "output.csv"

        def click(hint):
            def respond():
                dialog = next(w for w in Gtk.Window.list_toplevels()
                              if isinstance(w, Gtk.Dialog) and w.get_visible())

                def visit(widget):
                    if widget.get_tooltip_text() == hint:
                        widget.clicked()
                        return True
                    if isinstance(widget, Gtk.Container):
                        return any(visit(c) for c in widget.get_children())
                    return False
                try:
                    visit(dialog)
                finally:
                    dialog.response(Gtk.ResponseType.CANCEL)
                return False
            GLib.idle_add(respond)
            data_dialog(self.ui)

        with patch("tools_ui.choose_file", side_effect=[template, template, output]), \
                patch("tools_ui.alert"), patch("tools_ui.confirm", return_value=True):
            click("Save a reusable task template")
            self.assertEqual(len(read_tasks(template)), 2)
            click("Append tasks")
            self.assertEqual(len(self.store.tasks), 2)
            click("Export csv")
            self.assertEqual([t.title for t in read_tasks(output)], [t.title for t in self.store.tasks])

    def test_batch_validation_and_backup(self):
        path = self.path.with_name("batch.csv")
        path.write_text("title,completed\nFirst,false\nSecond,invalid\n")
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "line 3"):
            self.ui.ws.import_tasks(read_tasks(path))
        self.assertEqual(self.path.read_bytes(), before)
        path.write_text("title\n" + "".join(f"Task {i}\n" for i in range(100)))
        self.ui.ws.import_tasks(read_tasks(path))
        self.assertEqual(len(self.store.tasks), 100)
        self.ui.ws.import_tasks(read_tasks(path))
        self.assertEqual(len(self.store.tasks), 200)
        self.assertEqual(len(read_tasks(next(path.parent.glob("before-import-*.json")))), 100)
