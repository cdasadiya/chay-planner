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

    def test_add_menu(self):
        self.ui.entry.set_text("Unfinished draft")
        self.ui.add_button.set_active(True)
        manual, batch, _, download = self.ui.add_button.get_popover().get_child().get_children()
        with patch.object(self.ui, "create") as editor:
            manual.clicked()
            editor.assert_called_once()
        folder = self.path.parent / "Downloads"
        folder.mkdir()
        sample = folder / "template.csv"
        with patch("tools_ui.choose_file", side_effect=[sample, None, sample]) as choose, \
                patch("tools_ui.alert"), patch("tools_ui.confirm", return_value=True):
            download.clicked()
            self.assertTrue(sample.exists())
            batch.clicked()
            self.assertFalse(self.store.tasks)
            batch.clicked()
            self.assertEqual(choose.call_count, 3)
            self.assertEqual(len(self.store.tasks), 2)
            self.assertEqual(self.ui.entry.get_text(), "Unfinished draft")
        self.ui.ws.account("Owner", "Admin", "owner-test")
        self.ui.ws.account("Editor", "Edit", "editor-test")
        self.ui.ws.login("Editor", "editor-test")
        self.ui.reload_user()
        self.ui.add_button.set_active(True)
        self.assertFalse(batch.is_sensitive())
        self.assertTrue(manual.is_sensitive())

    def test_calendar_menus(self):
        def menus(widget):
            if isinstance(widget, Gtk.MenuButton):
                yield widget
            elif isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    yield from menus(child)

        for mode in ("Week", "Month"):
            self.ui.set_mode(mode)
            controls = list(menus(self.ui.rows))
            self.assertGreaterEqual(len(controls), 14)
            for control in controls:
                manual, batch, _, link = control.get_popover().get_child().get_children()
                self.assertIsInstance(link, Gtk.LinkButton)
                with patch("tools_ui.choose_file", return_value=None) as picker:
                    batch.clicked()
                    picker.assert_called_once()
                with patch.object(self.ui, "create") as editor:
                    manual.clicked()
                    self.assertIn(editor.call_args.args[0], control.get_tooltip_text())

    def test_csv_palette_and_priority(self):
        path = self.path.with_suffix(".csv")
        colors = [" RED ", "pink", "Orange", "YELLOW", "Green", "Purple", "Blue", " "]
        path.write_text("title,color,priority\n" + "".join(f"Task,{c}, high \n" for c in colors))
        tasks = read_tasks(path)
        self.assertEqual([t.color for t in tasks],
                         ["Rose", "Rose", "Amber", "Amber", "Teal", "Violet", "Blue", "Teal"])
        self.assertTrue(all(t.priority == "High" for t in tasks))

    def test_invalid_choice_identifies_field_before_import(self):
        path = self.path.with_suffix(".csv")
        for field in ("color", "priority"):
            path.write_text(f"title,{field}\nFirst,\nSecond,Unknown\n")
            with self.assertRaisesRegex(ValueError, f"CSV line 3 .*Unknown {field} 'Unknown'"):
                self.ui.ws.import_tasks(read_tasks(path))
            self.assertFalse(self.store.tasks)
