#!/usr/bin/python3
"""Chay Planner for GTK 3."""
import subprocess
import sys
import threading
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

from widgets import (Gdk, GdkPixbuf, GLib, Gtk, HERE, ICON, alert, box, button, clear,
                     confirm, dropdown, entry, glyph, guarded, label, line, popup, scroll,
                     small, spin, styled, symbol, title_from)
from audio import record
from editor import Editor
from maintenance import custom_alert_hours, send_notification
from notification_ui import NotificationDialog, centre
from inbox import history
from notifications import Digest
from planner import SCOPES, Workspace, in_scope
from tasks import ORDERS, Store, Task, next_month, now, quick_add, select
from tools_ui import (ACCENTS, Focus, accounts, data_dialog, import_tasks, template_link, login, plan_day, preferences,
                      save_search)
from views import board, calendar_view, task_row, trash_row

DATA = Path.home() / ".local/share/chay-planner/tasks.json"
LEGACY_DATA = tuple(DATA.parents[1] / name / "tasks.json" for name in ("chay-to-do", "dayleaf"))
MODES = ("List", "Board", "Week", "Month")
ICONS = ("x-office-calendar", "view-list", "go-next", "alarm", "object-select",
         "media-playlist-repeat", "avatar-default")


class Dashboard(Gtk.ApplicationWindow):
    def __init__(self, app, store, workspace=None):
        super().__init__(application=app, title="Chay Planner")
        self.store = store
        self.ws = workspace or Workspace(store)
        self.day = self.cursor = date.today()
        self.cleaned = self.day
        self.minute = datetime.now().replace(second=0, microsecond=0)
        self.cleanup_failed = False
        self.status = "All"
        self.group = None
        self.mode = "List"
        self.network = self.checkin = ""
        self.scanning = False
        self.ticks = 0
        self.busy = False
        screen = self.get_display().get_primary_monitor() or self.get_display().get_monitor(0)
        area = screen.get_workarea()
        self.narrow_monitor = area.width < 900
        self.set_default_size(min(1110, area.width - 64), min(730, area.height - 100))
        self.set_size_request(600, 480)
        self.set_icon_from_file(str(ICON))
        self.set_name("chay-planner")
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(
            self.get_screen(), self.css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.apply_theme()

        header = styled(Gtk.HeaderBar(show_close_button=True, title="Chay Planner"), "bar")
        logo = Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(str(ICON), 30, 30, True))
        self.brand = line(logo, label("Chay Planner", "brand"), spacing=8)
        self.brand.show_all()
        self.brand.set_no_show_all(True)
        self.sidebar_toggle = styled(button(symbol("sidebar-show"), "Close sidebar",
                                            self.toggle_sidebar), "sidebar-toggle")
        header.pack_start(line(self.brand, self.sidebar_toggle))
        self.modes = {}
        modes = styled(line(spacing=2), "modes")
        for name in MODES:
            tab = button(label(name), name, lambda n=name: self.set_mode(n), "mode")
            self.modes[name] = tab
            modes.add(tab)
        header.set_custom_title(Gtk.Box())
        self.search = styled(Gtk.SearchEntry(placeholder_text="Search tasks", width_chars=18), "search")
        self.search.set_tooltip_text('Ctrl+F · Try #work, priority:high or owner:Me')
        self.search.connect("changed", lambda _: self.refresh())
        self.timer_text = label("Focus")
        self.focus = Focus(self)
        header.pack_end(button(symbol("preferences-system"), "Preferences", lambda: preferences(self)))
        header.pack_end(button(line(symbol("alarm"), self.timer_text), "Focus & progress", self.focus.show))
        header.pack_end(button(symbol("bookmark-new"), "Save current view", lambda: save_search(self)))
        self.unread = label("")
        header.pack_end(button(line(symbol("preferences-system-notifications"), self.unread, spacing=2),
                               "Notification centre", lambda: guarded(self, lambda: centre(self))))
        self.set_titlebar(header)

        self.side = styled(box(spacing=2), "navigation")
        self.side_panel = styled(box(scroll(self.side), spacing=0), "sidebar")
        self.side_panel.set_hexpand(False)
        self.footer = styled(box(spacing=1), "sidebar-footer")
        self.side_panel.add(self.footer)
        body = styled(box(spacing=0), "body")
        body.set_hexpand(True)
        self.add(line(self.side_panel, body, spacing=0))
        banner = styled(box(spacing=4), "banner")
        banner.connect("size-allocate", self.fit_banner)
        self.today = label("", "date")
        banner.add(line(glyph("calendar", 16, "#336b60"), self.today))
        self.scope = small("Today", "heading")
        self.scope.set_size_request(235, -1)
        self.scope.set_hexpand(False)
        banner.add(self.scope)
        self.pending = label("", "count")
        self.done = label("", "count")
        banner.add(styled(line(glyph("pending", 18, "#af680f"), self.pending,
                               label("pending"), styled(Gtk.Separator(), "divider"),
                               glyph("done", 18, "#087660"), self.done, label("completed"),
                               spacing=6), "counts"))
        self.banner = banner
        self.search.set_hexpand(True)
        toolbar = line(modes, self.search, spacing=12)
        toolbar.set_margin_bottom(10)
        body.add(toolbar)
        body.add(banner)
        self.entry = styled(entry("", "Add a task, e.g. Submit deck by Friday 4pm #work"), "new")
        self.entry.connect("activate", self.add_task)
        self.entry.get_accessible().set_name("New task title")
        self.entry.set_tooltip_text("Enter to add · !high  +Project  @owner  #label · Ctrl+N")
        self.add_button = self.task_menu(line(glyph("plus", 18, "white"), label("Add new task"),
                                              glyph("down", 16, "white"), spacing=5))
        self.composer = styled(line(self.entry,
                                    button(symbol("audio-input-microphone"), "Dictate (Ctrl+D)", self.dictate),
                                    button(symbol("document-edit"), "Detailed task (Ctrl+Shift+N)", self.create),
                                    self.add_button, spacing=8), "composer")
        body.add(self.composer)
        self.trash_note = styled(line(symbol("user-trash"), small("", "notice")), "trash-note")
        self.trash_note.set_no_show_all(True)
        self.trash_note.get_children()[0].show()
        self.trash_note.get_children()[1].show()
        body.add(self.trash_note)
        self.selected_trash = set()
        self.selection = label("0 selected")
        self.trash_actions = line(self.selection,
            button(label("Restore selected"), "Restore selected tasks", lambda: self.bulk(False)),
            button(label("Delete selected"), "Permanently delete selected", lambda: self.bulk(True)),
            button(label("Empty Trash"), "Delete all editable trashed tasks", lambda: self.bulk(True, True)))
        self.trash_actions.show_all()
        self.trash_actions.set_no_show_all(True)
        body.add(self.trash_actions)
        self.retention_button = button(label("Retention"), "Retention for future deletions", self.retention_dialog)
        self.trash_note.add(self.retention_button)
        self.retention_button.show_all()
        self.filters = styled(Gtk.Box(spacing=3), "filters")
        self.tabs = {}
        for name in ("All", "Pending", "Completed"):
            self.tabs[name] = button(label(name), name, lambda n=name: self.change_status(n), "tab")
            self.filters.add(self.tabs[name])
        self.order = label(self.ws.prefs.get("order", "Newest first"))
        sort = dropdown(line(glyph("sort"), self.order, glyph("down", 16), spacing=6),
                        "Sort tasks", ORDERS, self.change_order)
        self.filters.pack_end(sort, False, False, 0)
        body.add(self.filters)
        self.rows = box(spacing=0)
        self.rows.set_valign(Gtk.Align.START)
        self.scroll = scroll(self.rows)
        self.scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        body.add(self.scroll)
        self.connect("key-press-event", self.shortcut)
        self.tabs["All"].grab_focus()
        self.alive = True
        self.refresh()
        self.timer = GLib.timeout_add_seconds(1, self.tick)
        self.connect("destroy", self.shutdown)

    def fit_banner(self, banner, rect):
        self.mark(banner, "wide", rect.width > 865)
        self.mark(banner, "narrow", rect.width < 560)
        hint = "Add a task" if rect.width < 620 else "Add a task, e.g. Submit deck by Friday 4pm #work"
        if self.entry.get_placeholder_text() != hint:
            self.entry.set_placeholder_text(hint)

    def shutdown(self, *_):
        self.alive = False
        GLib.source_remove(self.timer)
        Gtk.StyleContext.remove_provider_for_screen(self.get_screen(), self.css)

    @staticmethod
    def mark(widget, name, active):
        style = widget.get_style_context()
        (style.add_class if active else style.remove_class)(name)

    def apply_theme(self):
        prefs = self.ws.prefs
        dark = prefs.get("theme") == "Dark"
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", dark)
        self.mark(self, "compact", prefs.get("compact", False))
        self.mark(self, "dark", dark)
        accent = ACCENTS[prefs.get("accent", "Forest")]
        sheet = (HERE / "style.css").read_text().replace("valley.svg", (HERE / "valley.svg").as_uri())
        self.css.load_from_data(sheet.replace("ACCENT", accent).encode())

    def reload_user(self):
        self.focus = Focus(self)
        self.network = self.checkin = ""
        self.entry.set_text("")
        self.apply_theme()
        self.order.set_text(self.ws.prefs.get("order", "Newest first"))
        self.change_scope("Today")

    def switch(self):
        if login(self, self.ws):
            self.reload_user()

    def shortcut(self, _, event):
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            key = Gdk.keyval_to_lower(event.keyval)
            if self.in_trash and key in (Gdk.KEY_n, Gdk.KEY_d):
                self.change_scope("Today")
            if key == Gdk.KEY_n and event.state & Gdk.ModifierType.SHIFT_MASK:
                self.create()
            elif key in (Gdk.KEY_f, Gdk.KEY_n):
                widget = self.search if key == Gdk.KEY_f else self.entry
                widget.grab_focus()
                widget.select_region(0, -1)
            elif key == Gdk.KEY_d:
                self.dictate()
            elif key == Gdk.KEY_b:
                self.toggle_sidebar()
            elif key == Gdk.KEY_q:
                self.close()
            elif Gdk.KEY_1 <= key <= Gdk.KEY_4:
                self.set_mode(MODES[key - Gdk.KEY_1])
            else:
                return False
            return True
        return False

    def dictate(self):
        text = guarded(self, lambda: record(self, True))
        if text:
            self.entry.set_text(text)
            self.entry.grab_focus()

    def toggle_sidebar(self):
        collapsed = not self.ws.prefs.get("sidebar_collapsed", False)
        guarded(self, lambda: self.ws.prefer(sidebar_collapsed=collapsed))
        self.navigation(self.ws.visible())

    def navigation(self, tasks):
        collapsed = self.ws.prefs.get("sidebar_collapsed", False)
        self.side_panel.set_size_request(64 if collapsed else 192 if self.narrow_monitor else 222, -1)
        self.mark(self.side_panel, "rail", collapsed)
        self.brand.set_visible(not collapsed)
        hint = "Open sidebar" if collapsed else "Close sidebar"
        self.sidebar_toggle.set_tooltip_text(hint)
        self.sidebar_toggle.get_accessible().set_name(hint)
        clear(self.side)
        clear(self.footer)

        def nav(parent, icon, name, action, active=False, count=None):
            content = symbol(icon)
            if not collapsed:
                content = line(content, small(name, "nav-text"), spacing=10)
                if count is not None:
                    content.add(label(str(count), "side-count"))
            item = button(content, name, action, "nav")
            self.mark(item, "selected", active)
            parent.add(item)

        if not collapsed:
            self.side.add(label("PLANNER", "eyebrow"))
        for name, icon in zip(SCOPES, ICONS):
            count = sum(in_scope(t, name, self.ws.user, self.day.isoformat()) and
                        (name == "Completed" or not t.completed) for t in tasks)
            nav(self.side, icon, name, lambda n=name: self.change_scope(n),
                not self.group and self.scope.get_text() == name, count)

        nav(self.side, "user-trash", "Trash", lambda: self.change_scope("Trash"),
            self.in_trash, len(self.ws.visible(trash=True)))
        self.group_navigation(tasks, nav, collapsed)
        if self.ws.prefs.get("prompt", True):
            goal = self.ws.prefs.get("plans", {}).get(self.day.isoformat(), "")
            nav(self.footer, "weather-clear", goal or "Set today’s priority", lambda: plan_day(self))
        nav(self.footer, "find-location", self.checkin or self.network or "Check in", self.place_dialog)
        nav(self.footer, "preferences-system-notifications", "Notifications", lambda: self.notification_settings())
        nav(self.footer, "document-save", "Import & export", lambda: data_dialog(self))
        if self.ws.admin:
            nav(self.footer, "system-users", "Access & roles", lambda: accounts(self))
        if self.ws.profiles:
            nav(self.footer, "avatar-default", self.ws.user + " · Switch", self.switch)
        self.side_panel.show_all()

    def group_navigation(self, tasks, nav, collapsed):
        saved = self.ws.prefs.get("saved", {})
        groups = set()
        for task in tasks:
            path = (task.folder, task.project, task.section)
            for depth in range(3):
                if path[depth]:
                    groups.add(path[:depth + 1])
        tags = sorted({s for task in tasks for s in task.tags})
        if collapsed:
            # One menu per section keeps the rail usable with many projects or tags.
            if saved or groups or tags:
                self.side.add(Gtk.Separator())
            if saved:
                self.side.add(dropdown(symbol("starred"), "Saved views", saved,
                                       lambda name: self.restore_search(saved[name]), kind="nav"))
            if groups:
                def path_label(path):
                    kind = ("Folder", "Project", "Section")[len(path) - 1]
                    return " / ".join(filter(None, path)) + "  ·  " + kind

                projects = dropdown(symbol("folder"), "Projects", sorted(groups),
                                    lambda p: self.change_scope(p[-1], ["path", list(p)]),
                                    kind="nav", display=path_label)
                self.mark(projects, "selected", self.group and self.group[0] == "path")
                self.side.add(projects)
            if tags:
                bookmarks = dropdown(symbol("user-bookmarks"), "Tags", tags,
                                     lambda t: self.change_scope("#" + t, ["tag", t]), kind="nav")
                self.mark(bookmarks, "selected", self.group and self.group[0] == "tag")
                self.side.add(bookmarks)
            return
        if saved:
            self.side.add(label("SAVED VIEWS", "eyebrow"))
        for name, values in saved.items():
            row = line(spacing=0)
            nav(row, "starred", name, lambda v=values: self.restore_search(v))
            row.add(button(symbol("window-close"), "Remove saved view",
                           lambda n=name: self.remove_search(n)))
            self.side.add(row)
        if groups:
            self.side.add(label("PROJECTS", "eyebrow"))
        for path in sorted(groups):
            key = ["path", list(path)]
            name = path[-1]
            nav(self.side, ["folder", "folder-open", "view-list"][len(path) - 1],
                "   " * sum(bool(p) for p in path[:-1]) + name,
                lambda n=name, k=key: self.change_scope(n, k), self.group == key)
        if tags:
            self.side.add(label("TAGS", "eyebrow"))
        for tag in tags:
            group = ["tag", tag]
            nav(self.side, "user-bookmarks", "#" + tag, lambda n=tag, k=group: self.change_scope("#" + n, k),
                self.group == group)

    @property
    def in_trash(self):
        return not self.group and self.scope.get_text() == "Trash"

    def change_scope(self, name, group=None):
        self.group = group
        self.scope.set_text("All tasks" if name == "All dates" and not group else name)
        self.scope.set_tooltip_text(name)
        self.status = "All"
        self.search.set_text("")
        if not group and name in ("Today", "Upcoming", "Overdue", "Completed", "Trash"):
            self.mode = "List"
        self.refresh()

    def change_order(self, name):
        guarded(self, lambda: self.ws.prefer(order=name))
        self.order.set_text(name)
        self.refresh()

    def change_status(self, name):
        self.status = name
        self.refresh()

    def set_mode(self, mode):
        if self.in_trash:
            return
        self.mode = mode
        if mode in ("Week", "Month") and not self.group and self.scope.get_text() == "Today":
            self.scope.set_text("All tasks")
            self.scope.set_tooltip_text("All tasks")
        self.refresh()

    def restore_search(self, values):
        name, self.group, self.status, order, keyword = values
        self.scope.set_text(name)
        self.scope.set_tooltip_text(name)
        self.order.set_text(order)
        self.search.set_text(keyword)
        self.mode = "List"
        self.refresh()

    def remove_search(self, name):
        items = self.ws.prefs["saved"].copy()
        items.pop(name)
        guarded(self, lambda: self.ws.prefer(saved=items))
        self.refresh()

    def shift(self, delta):
        if not delta:
            self.cursor = date.today()
        elif self.mode == "Week":
            self.cursor += timedelta(days=delta * 7)
        else:
            y, m = divmod(self.cursor.year * 12 + self.cursor.month - 1 + delta, 12)
            self.cursor = date(y, m + 1, 1)
        self.refresh()

    def update_badge(self):
        try:
            count = sum(fresh for _, _, fresh in history(self.ws))
            self.unread.set_text(str(count) if count else "")
        except (OSError, ValueError):
            self.unread.set_text("!")

    def refresh(self, reset=True):
        self.update_badge()
        self.day = date.today()
        self.today.set_text(self.day.strftime("%A, %B %-d").upper())
        tasks = self.ws.visible()
        scope = self.scope.get_text()
        self.navigation(tasks)
        if self.in_trash:
            tasks = self.ws.visible(trash=True)
            self.mode = "List"
            self.trash_note.get_children()[1].set_text(
                f"New deletions are kept for {self.ws.retention} days. Each task expires separately.")
        self.trash_actions.set_visible(self.in_trash)
        self.retention_button.set_visible(self.ws.admin)
        self.trash_note.set_visible(self.in_trash)
        self.composer.set_no_show_all(self.in_trash)
        self.composer.set_visible(not self.in_trash)
        for mode, tab in self.modes.items():
            tab.set_sensitive(not self.in_trash or mode == "List")
        pending, done, visible = select(tasks, None, self.status, self.search.get_text(),
                                        self.order.get_text(), lambda t: in_scope(
                                            t, scope, self.ws.user, self.day.isoformat(), self.group))
        self.pending.set_text(str(pending))
        self.done.set_text(str(done))
        for name, tab in self.tabs.items():
            self.mark(tab, "selected", name == self.status)
            tab.set_sensitive(bool(self.group) or not (
                (scope == "Completed" and name == "Pending") or
                (scope in ("Overdue", "Upcoming") and name == "Completed")))
        for mode, tab in self.modes.items():
            self.mark(tab, "selected", mode == self.mode)
        self.mark(self.rows, "rows", self.mode == "List")
        self.mark(self.banner, "short", self.mode in ("Week", "Month"))
        self.add_button.update_permissions()
        self.composer.set_sensitive(self.ws.admin or self.ws.role("") == "Edit" or
                                    "Edit" in self.ws.profiles[self.ws.user]["overrides"].values())
        clear(self.rows)
        shown = [t for _, t in visible]
        self.selected_trash.intersection_update(t.id for t in shown if self.in_trash and self.ws.editable(t))
        self.selection.set_text(f"{len(self.selected_trash)} selected")
        if self.mode == "Board":
            self.rows.add(board(self, shown))
        elif self.mode in ("Week", "Month"):
            self.rows.add(calendar_view(self, shown, self.mode == "Month"))
        elif shown:
            for task in shown:
                self.rows.add(trash_row(self, task) if self.in_trash else task_row(self, task))
        else:
            if self.search.get_text().strip():
                title, text = "No matching tasks", "Try a different keyword or change the filters."
            elif self.in_trash:
                title, text = ("Trash is empty", "Tasks you delete will appear here.") if not tasks else (
                    "No matching tasks", "Try a different status.")
            elif self.status == "Completed" or scope == "Completed":
                title, text = "No completed tasks yet", "Check off a task to see it here."
            elif pending + done or scope in ("Overdue", "Upcoming"):
                title, text = "All caught up", "There’s nothing else in this view."
            else:
                title, text = "A fresh start", "Add your first task above to get started."
            empty = styled(box(glyph("list", 33, "#0b8169"), label(title, "empty-title"),
                               label(text), spacing=7), "empty")
            empty.set_halign(Gtk.Align.CENTER)
            self.rows.add(empty)
        self.rows.show_all()
        if reset:
            self.scroll.get_vadjustment().set_value(0)

    def prepare(self, task):
        if self.group:
            kind, value = self.group
            if kind == "tag":
                task = replace(task, tags=list(dict.fromkeys([value, *task.tags])))
            elif not task.project:
                task = replace(task, **dict(zip(("folder", "project", "section"), value)))
        elif self.scope.get_text() == "Habits":
            task = replace(task, habit=True, repeat="Days" if task.repeat == "Never" else task.repeat,
                           due=task.due or self.day.isoformat())
        elif self.scope.get_text() == "Following" and not task.owner:
            task = replace(task, owner=self.ws.user)
        return task

    def finish_add(self, task):
        self.ws.apply(None, task)
        self.entry.set_text("")
        self.search.set_text("")
        self.status = "All"
        if task.due:
            self.cursor = date.fromisoformat(task.due)
        if not in_scope(task, self.scope.get_text(), self.ws.user, self.day.isoformat(), self.group):
            self.change_scope("All tasks")
        else:
            self.refresh()

    def task_menu(self, content, hint="Add new task", kind="primary", day="", start=""):
        menu = styled(Gtk.MenuButton(), kind)
        menu.add(content)
        menu.set_tooltip_text(hint)
        menu.get_accessible().set_name(hint)
        popover = Gtk.Popover()

        def choose(action):
            popover.popdown()
            guarded(self, action)

        manual = button(label("Add manually"), "Open task editor",
                        lambda: choose(lambda: self.create(day, start)))
        batch = button(label("Import tasks from template…"), "Choose a batch file",
                       lambda: choose(lambda: import_tasks(self, self)))
        options = box(manual, batch, Gtk.Separator(), template_link(self, self, popover), spacing=6)
        options.set_border_width(10)
        popover.add(options)
        options.show_all()

        def permissions(*_):
            batch.set_sensitive(self.ws.admin)
            batch.set_tooltip_text("Choose a batch file" if self.ws.admin else "Administrator access required")

        menu.update_permissions = permissions
        permissions()
        menu.set_popover(popover)
        return menu

    def add_task(self, *_):
        text = title_from(self.entry)
        self.entry.grab_focus()
        if text:
            def save():
                task = quick_add(text) if self.ws.prefs.get("parse", True) else Task(text, now())
                self.finish_add(self.prepare(task))
            guarded(self, save)

    def create(self, day="", start=""):
        def open_editor():
            text = title_from(self.entry)
            task = self.prepare(Task(text or "New task", now(), due=day or date.today().isoformat(), time=start))
            editor = Editor(self, task, creating=True)
            editor.title.set_text(text)
            editor.run(self.finish_add)
        guarded(self, open_editor)

    def edit(self, task):
        Editor(self, task, self.ws.editable(task)).run(lambda new: self.ws.apply(task, new))
        self.refresh(False)

    def retention_dialog(self):
        window = popup(self, "Trash retention")
        days = spin(self.ws.retention, 3650)
        window.get_content_area().add(line(label("Days for future deletions"), days))
        window.show_all()
        if window.run() == Gtk.ResponseType.OK:
            guarded(window, lambda: self.ws.set_retention(days.get_value_as_int()))
            self.refresh(False)
        window.destroy()

    def select_trash(self, key, active):
        (self.selected_trash.add if active else self.selected_trash.discard)(key)
        self.selection.set_text(f"{len(self.selected_trash)} selected")

    def bulk(self, permanent, empty=False):
        tasks = [t for t in self.ws.visible(trash=True) if self.ws.editable(t)
                 and (empty or t.id in self.selected_trash)]
        if not tasks:
            alert(self, "No selection", "Select editable tasks first.", Gtk.MessageType.INFO)
            return
        if permanent and not confirm(self, "Delete permanently?",
                f"Delete {len(tasks)} tasks and their files? " +
                ("This includes all editable tasks hidden by filters. " if empty else "") +
                "This cannot be undone.", "Delete permanently"):
            return
        self.apply_trash(tasks, permanent)

    def apply_trash(self, tasks, permanent):
        def apply():
            self.ws.bulk_trash(tasks, permanent)
            self.refresh(False)
            if not permanent:
                self.trash_note.get_children()[1].set_text(f"Restored {len(tasks)} task(s) to their original lists.")
        guarded(self, apply)

    def delete(self, task):
        if confirm(self, "Move task to Trash?", f"Restore within {self.ws.retention} days.\n\n{task.title}",
                   "Move to Trash"):
            self.change(task, None)

    def restore(self, task):
        self.apply_trash([task], False)

    def erase(self, task):
        if confirm(self, "Delete permanently?",
                   f"This permanently removes the task and its attachments from the planner. "
                   f"You cannot undo this action.\n\n{task.title}", "Delete permanently"):
            guarded(self, lambda: self.ws.from_trash(task, permanent=True))
            self.refresh(False)

    def change(self, task, new):
        guarded(self, lambda: self.ws.apply(task, new))
        self.refresh(False)

    def move_column(self, task, column):
        moved = task.toggle() if task.completed != (column == "Done") else task
        self.ws.apply(task, replace(moved, doing=column == "In progress"))

    def reschedule(self, task, day):
        reminder = task.reminder
        if reminder and task.due:
            offset = date.fromisoformat(day) - date.fromisoformat(task.due)
            reminder = (datetime.fromisoformat(reminder) + offset).strftime("%Y-%m-%d %H:%M")
        self.ws.apply(task, replace(task, due=day, reminder=reminder))

    def place_dialog(self):
        window = popup(self, "Check in", "Apply")
        place = entry(self.checkin, "Place name, e.g. Studio")
        window.get_content_area().add(box(label("Enter a saved place or clear it to check out."), place,
                                          label("Detected Wi-Fi: " + (self.network or "none"), "caption")))
        window.show_all()
        if window.run() == Gtk.ResponseType.OK:
            self.checkin = title_from(place)
            self.refresh(False)
            self.ticks = 0
        window.destroy()

    def notification_settings(self, parent=None):
        NotificationDialog(self, parent).run()

    def notify(self, title, message):
        app = self.get_application()
        if app and app.get_dbus_connection() and Digest.load(self.ws.config, self.ws.user).desktop:
            send_notification(app.get_dbus_connection(), title, message, wait=False)

    def scan(self):
        def finish(place):
            self.scanning = False
            if self.alive and self.ws.prefs.get("wifi") and place != self.network:
                self.network = place
                self.refresh(False)
                self.ticks = 0
            return False

        def detect():
            try:
                output = subprocess.check_output(
                    ["nmcli", "-t", "-e", "no", "-f", "IN-USE,SSID", "device", "wifi", "list",
                     "--rescan", "no"], text=True, timeout=4, stderr=subprocess.DEVNULL)
                place = next((s[2:] for s in output.splitlines() if s.startswith("*:")), "")
            except (OSError, UnicodeError, subprocess.SubprocessError):
                place = ""
            GLib.idle_add(finish, place)

        self.scanning = True
        threading.Thread(target=detect, daemon=True).start()

    def tick(self):
        self.focus.tick()
        clock = datetime.now()
        minute = clock.replace(second=0, microsecond=0)
        if (self.cleaned != clock.date() and not self.busy
                and (not self.cleanup_failed or self.minute != minute)):
            self.busy = True
            try:
                self.store.purge_expired(clock.astimezone())
                self.cleaned = clock.date()
                self.cleanup_failed = False
                self.refresh(False)
            except OSError as error:
                if not self.cleanup_failed:
                    self.cleanup_failed = True
                    alert(self, "Could not clean up Trash", str(error))
            finally:
                self.busy = False
        if self.minute != minute:
            previous, self.minute = self.minute, minute
            # Avoid rebuilding the list during a drag or losing keyboard focus every minute.
            if any(t.deadline_time and t.overdue(previous) != t.overdue(clock)
                   for t in self.ws.visible()):
                self.refresh(False)
        if (self.ticks % 30 == 0 and self.ws.prefs.get("wifi") and not self.scanning
                and any(t.place and not t.completed for t in self.ws.visible())):
            self.scan()
        if self.ticks % 15 == 0:
            self.update_badge()
        self.ticks += 1
        if self.ticks % 10 != 1 or self.busy:
            return True
        if any(w.get_visible() and w.get_modal() for w in Gtk.Window.list_toplevels()):
            return True
        self.busy = True
        try:
            guarded(self, self.reminders)
        finally:
            self.busy = False
        return True

    def reminders(self):
        place = self.checkin or self.network
        snooze = self.ws.personal_alerts.snooze
        for task in self.ws.alerts(datetime.now(), place):
            if not custom_alert_hours(datetime.now(), self.ws.schedule):
                break
            self.notify("Chay Planner reminder", f"{task.title} · {task.due} {task.deadline_time or '23:59'}")
            dialog = popup(self, "Task reminder", "Dismiss")
            dialog.get_widget_for_response(Gtk.ResponseType.CANCEL).set_label(f"Snooze {snooze} min")
            dialog.get_content_area().add(box(small(task.title, "column-title"),
                                              small(task.reminder or task.place)))
            dialog.show_all()
            response = dialog.run()
            dialog.destroy()
            self.ws.acknowledge(task, datetime.now(), place, 0 if response == Gtk.ResponseType.OK else snooze)


def activate(app):
    window = app.get_active_window()
    if window:
        window.present()
        return
    try:
        store = Store(DATA, legacy_paths=LEGACY_DATA)
        try:
            workspace = Workspace(store)
        except Exception:
            store.close()
            raise
    except (OSError, ValueError, TypeError, KeyError) as error:
        alert(None, "Could not open your tasks", str(error))
        return
    # The XDG entry covers subsequent logins. Start it now for a first install.
    # A per-user lock makes repeated launches harmless.
    if app.get_dbus_connection():
        try:
            subprocess.Popen([sys.executable, "-B", str(HERE / "maintenance.py")],
                             start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as error:
            alert(None, "Could not start background reminders", str(error))
    if not login(None, workspace):
        store.close()
        return
    window = Dashboard(app, store, workspace)
    window.connect("destroy", lambda *_: store.close())
    window.show_all()
    if store.backup:
        alert(window, "Started a fresh task list",
              f"Chay Planner couldn’t read your tasks. The original file is backed up at\n\n{store.backup}",
              Gtk.MessageType.WARNING)


if __name__ == "__main__":
    GLib.set_prgname("chay-planner")
    GLib.set_application_name("Chay Planner")
    application = Gtk.Application(application_id="io.github.cdasadiya.ChayPlanner")
    application.connect("activate", activate)
    sys.exit(application.run(sys.argv))
