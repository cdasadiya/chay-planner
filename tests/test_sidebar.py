"""Exercise the persistent sidebar and its compact navigation controls."""
from types import SimpleNamespace
from unittest.mock import Mock, patch

from chay_planner import Dashboard, Gdk, Gtk, Task, now
from gtk_case import DashboardCase


class SidebarTests(DashboardCase):
    def control(self, name):
        controls = self.ui.side.get_children() + self.ui.footer.get_children()
        return next(item for item in controls if item.get_tooltip_text() == name)

    def assert_sidebar(self, collapsed):
        hint = "Open sidebar" if collapsed else "Close sidebar"
        self.assertEqual(self.ui.sidebar_toggle.get_tooltip_text(), hint)
        self.assertEqual(self.ui.sidebar_toggle.get_accessible().get_name(), hint)
        self.assertEqual(self.ui.brand.get_visible(), not collapsed)
        self.assertEqual(self.ui.side_panel.get_style_context().has_class("rail"), collapsed)
        self.assertEqual(isinstance(self.control("Today").get_child(), Gtk.Image), collapsed)

    def test_toggle_and_shortcut_preserve_context(self):
        self.ui.search.set_text("meeting")
        self.ui.entry.set_text("unfinished draft")
        self.ui.change_status("Pending")
        self.ui.set_mode("Board")
        self.assert_sidebar(False)
        self.ui.sidebar_toggle.clicked()
        self.assert_sidebar(True)
        self.assertTrue(self.control("Today").get_style_context().has_class("selected"))
        event = SimpleNamespace(state=Gdk.ModifierType.CONTROL_MASK, keyval=Gdk.KEY_b)
        self.assertTrue(self.ui.shortcut(None, event))
        self.assert_sidebar(False)
        self.assertEqual(self.ui.mode, "Board")
        self.assertEqual(self.ui.status, "Pending")
        self.assertEqual(self.ui.search.get_text(), "meeting")
        self.assertEqual(self.ui.entry.get_text(), "unfinished draft")

    def test_profile_preference_survives_reopen_and_switch(self):
        self.ui.sidebar_toggle.clicked()
        self.ui.destroy()
        self.ui = Dashboard(self.app, self.store)
        self.addCleanup(self.ui.destroy)
        self.ui.show_all()
        self.assert_sidebar(True)
        ws = self.ui.ws
        ws.account("Owner", "Admin", "owner-test")
        ws.account("Lee", "Read", "reader-test")
        self.assertTrue(ws.login("Lee", "reader-test"))
        self.ui.reload_user()
        self.assert_sidebar(False)
        self.assertTrue(ws.login("Owner", "owner-test"))
        self.ui.reload_user()
        self.assert_sidebar(True)

    def test_rail_actions_and_group_menus(self):
        self.store.save([Task("Call", now(), folder="Client", project="Studio", tags=["urgent"])])
        self.ui.ws.prefer(saved={"Calls": ["All tasks", None, "Pending", "Priority", "call"]})
        self.ui.notification_settings = Mock()
        self.control("Notifications").clicked()
        self.ui.sidebar_toggle.clicked()
        self.control("Notifications").clicked()
        self.assertEqual(self.ui.notification_settings.call_count, 2)
        self.control("Trash").clicked()
        self.assertTrue(self.ui.in_trash)
        self.control("Projects").get_popup().get_children()[1].activate()
        self.assertEqual(self.ui.group, ["path", ["Client", "Studio"]])
        self.assertTrue(self.control("Projects").get_style_context().has_class("selected"))
        self.control("Tags").get_popup().get_children()[0].activate()
        self.assertEqual(self.ui.group, ["tag", "urgent"])
        self.assertTrue(self.control("Tags").get_style_context().has_class("selected"))
        self.control("Saved views").get_popup().get_children()[0].activate()
        self.assertEqual(self.ui.search.get_text(), "call")
        self.assert_sidebar(True)

    def test_duplicate_names_in_project_menu(self):
        self.store.save([Task("One", now(), folder="Studio"), Task("Two", now(), project="Studio")])
        self.ui.sidebar_toggle.clicked()
        rows = self.control("Projects").get_popup().get_children()
        self.assertEqual(len(rows), 2)
        self.assertNotEqual(rows[0].get_label(), rows[1].get_label())

    def test_failed_write_keeps_original_state(self):
        with patch("planner.atomic_write", side_effect=OSError("disk full")), patch("widgets.alert") as warning:
            self.ui.sidebar_toggle.clicked()
            warning.assert_called_once()
        self.assert_sidebar(False)
