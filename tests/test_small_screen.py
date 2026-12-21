from gtk_case import DashboardCase, Gtk
from chay_planner import MODES
from editor import Editor
from notification_ui import NotificationDialog
from tasks import Task, now
from widgets import GLib


class SmallScreenTests(DashboardCase):
    def settle(self):
        loop = GLib.MainLoop()
        GLib.timeout_add(120, loop.quit)
        loop.run()

    def test_portrait_and_short_windows(self):
        ui = self.ui
        self.store.save([Task("Review draft", now()), Task("Archive", now(), deleted_at=now())])
        for width, height in [(736, 900), (768, 512), (1024, 680)]:
            ui.change_scope("Today")
            ui.resize(width, height)
            for mode in (*MODES, "Trash"):
                with self.subTest(width=width, mode=mode):
                    if mode == "Trash":
                        ui.change_scope(mode)
                    else:
                        ui.set_mode(mode)
                    self.settle()
                    self.assertLessEqual(ui.get_size().width, width)
                    self.assertLessEqual(ui.get_size().height, height)
                    self.assertGreater(ui.scroll.get_allocated_height(), 80)
                    self.assertTrue(ui.search.get_mapped())
                    self.assertTrue(ui.sidebar_toggle.get_mapped())
                    self.assertTrue((ui.trash_actions if mode == "Trash" else ui.add_button).get_mapped())

    def test_dialogs_fit_workarea(self):
        area = self.ui.get_display().get_monitor_at_window(self.ui.get_window()).get_workarea()
        for dialog in (Editor(self.ui, Task("Test", now())), NotificationDialog(self.ui)):
            window = dialog.window
            try:
                window.show_all()
                self.settle()
                self.assertLessEqual(window.get_allocated_height(), area.height)
                self.assertLessEqual(window.get_allocated_width(), area.width)
                self.assertTrue(window.get_widget_for_response(Gtk.ResponseType.OK).get_mapped())
            finally:
                window.destroy()
