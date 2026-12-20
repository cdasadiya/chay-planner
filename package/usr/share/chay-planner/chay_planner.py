#!/usr/bin/python3
"""A small GTK dashboard for local tasks."""
import sys
from dataclasses import replace
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango

from tasks import Store, Task, now, select

HERE = Path(__file__).resolve().parent
ICON = HERE.parent / "icons/hicolor/scalable/apps/chay-planner.svg"
DATA = Path.home() / ".local/share/chay-planner/tasks.json"
LEGACY_DATA = tuple(DATA.parents[1] / name / "tasks.json" for name in ("chay-to-do", "dayleaf"))
GLYPHS = {
    "down": "M6 9l6 6 6-6",
    "plus": "M12 5v14M5 12h14",
    "pending": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0",
    "done": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M8 12l3 3 5-6",
    "edit": "M4 16L16 4q2-2 4 0t0 4L8 20l-5 1zM14 6l4 4",
    "delete": "M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7",
    "sort": "M4 6h16M4 12h11M4 18h6",
    "calendar": "M4 5h16v16H4zM4 10h16M8 3v4M16 3v4",
    "list": "M10 6h11M10 12h11M10 18h11M3 5l2 2 2-3M3 12h2M3 18h2",
}


def styled(widget, *classes):
    for name in classes:
        widget.get_style_context().add_class(name)
    return widget


@lru_cache(maxsize=32)
def icon_pixbuf(name, size, color):
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"
        width="{size}" height="{size}"><path d="{GLYPHS[name]}" fill="none"
        stroke="{color}" stroke-width="1.9" stroke-linecap="round"
        stroke-linejoin="round"/></svg>"""
    loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
    loader.write(svg.encode())
    loader.close()
    return loader.get_pixbuf()


def glyph(name, size=18, color="#617573"):
    return Gtk.Image.new_from_pixbuf(icon_pixbuf(name, size, color))


def title_from(entry):
    return " ".join(entry.get_text().splitlines()).strip()


def line(*widgets, spacing=8):
    box = Gtk.Box(spacing=spacing)
    for widget in widgets:
        box.add(widget)
    return box


def label(text, *classes):
    return styled(Gtk.Label(label=text, xalign=0), *classes)


def button(content, hint, action, kind="plain"):
    control = styled(Gtk.Button(), kind)
    control.add(content)
    control.set_tooltip_text(hint)
    control.get_accessible().set_name(hint)
    control.connect("clicked", lambda _: action())
    return control


def dropdown(content, hint, options, choose):
    control = styled(Gtk.MenuButton(), "plain")
    control.set_tooltip_text(hint)
    control.get_accessible().set_name(hint)
    control.add(content)
    menu = Gtk.Menu()
    for option in options:
        item = Gtk.MenuItem(label=option)
        item.connect("activate", lambda _, value=option: choose(value))
        menu.append(item)
    menu.show_all()
    control.set_popup(menu)
    return control


def alert(parent, title, detail, level=Gtk.MessageType.ERROR):
    dialog = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=level,
                               buttons=Gtk.ButtonsType.OK, text=title)
    dialog.format_secondary_text(detail)
    dialog.run()
    dialog.destroy()


class Dashboard(Gtk.ApplicationWindow):
    def __init__(self, app, store):
        super().__init__(application=app, title="Chay Planner")
        self.store = store
        self.day = date.today()
        self.status = "All"
        self.set_default_size(864, 664)
        self.set_size_request(650, 490)
        self.set_icon_from_file(str(ICON))
        self.set_name("chay-planner")
        css = Gtk.CssProvider()
        css.load_from_path(str(HERE / "style.css"))
        Gtk.StyleContext.add_provider_for_screen(
            self.get_screen(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        header = styled(Gtk.HeaderBar(show_close_button=True, title="Chay Planner"), "bar")
        logo = Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(
            str(ICON), 30, 30, True))
        header.pack_start(line(logo, label("Chay Planner", "brand"), spacing=10))
        header.set_custom_title(Gtk.Box())
        self.search = styled(Gtk.SearchEntry(placeholder_text="Search tasks", width_chars=21),
                             "search")
        self.search.set_tooltip_text("Search titles in this view (Ctrl+F)")
        self.search.connect("changed", lambda _: self.refresh())
        header.pack_end(self.search)
        self.set_titlebar(header)

        body = styled(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "body")
        self.add(body)
        banner = styled(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6), "banner")
        banner.connect("size-allocate", self.size_banner)
        self.today = label("", "date")
        banner.add(line(glyph("calendar", 16, "#336b60"), self.today))
        self.scope = label("Today", "heading")
        menu = dropdown(line(self.scope, glyph("down", 22, "#18463f")),
                        "Choose which days to show", ("Today", "All dates"), self.change_scope)
        menu.set_halign(Gtk.Align.START)
        banner.add(menu)
        self.pending = label("", "count")
        self.done = label("", "count")
        banner.add(styled(line(glyph("pending", 18, "#af680f"), self.pending,
                               label("pending"), styled(Gtk.Separator(), "divider"),
                               glyph("done", 18, "#087660"), self.done, label("completed"),
                               spacing=6), "counts"))
        body.add(banner)

        self.entry = styled(Gtk.Entry(placeholder_text="What needs doing today?", hexpand=True),
                            "new")
        self.entry.connect("activate", self.add_task)
        self.entry.get_accessible().set_name("New task title")
        add = button(line(glyph("plus", 19, "white"), label("Add task"), spacing=5),
                     "Add task (Enter)", self.add_task, "primary")
        body.add(styled(line(self.entry, add, spacing=12), "composer"))

        filters = styled(Gtk.Box(spacing=4), "filters")
        self.tabs = {}
        self.changing = False
        for name in ("All", "Pending", "Completed"):
            tab = styled(Gtk.ToggleButton(label=name, active=name == self.status), "tab")
            tab.connect("clicked", self.change_status, name)
            self.tabs[name] = tab
            filters.add(tab)
        self.order = label("Newest first")
        sort = dropdown(line(glyph("sort"), self.order, glyph("down", 16), spacing=6),
                        "Sort tasks", ("Newest first", "Oldest first", "Title A–Z"),
                        self.change_order)
        filters.pack_end(sort, False, False, 0)
        body.add(filters)
        self.scroll = Gtk.ScrolledWindow(vexpand=True)
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.rows = styled(Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                                   valign=Gtk.Align.START), "rows")
        self.scroll.add(self.rows)
        body.add(self.scroll)
        self.connect("key-press-event", self.shortcut)
        self.refresh()
        self.tabs["All"].grab_focus()
        timer = GLib.timeout_add_seconds(30, self.check_date)
        self.connect("destroy", lambda *_: GLib.source_remove(timer))

    @staticmethod
    def size_banner(banner, rect):
        style = banner.get_style_context()
        if rect.width > 865:
            style.add_class("wide")
        else:
            style.remove_class("wide")

    def shortcut(self, _, event):
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            if event.keyval in (Gdk.KEY_f, Gdk.KEY_n):
                field = self.search if event.keyval == Gdk.KEY_f else self.entry
                field.grab_focus()
                field.select_region(0, -1)
                return True
            if event.keyval == Gdk.KEY_q:
                self.close()
                return True
        return False

    def check_date(self):
        if date.today() != self.day:
            self.refresh()
        return True

    def change_scope(self, name):
        self.scope.set_text(name)
        self.refresh()

    def change_order(self, name):
        self.order.set_text(name)
        self.refresh()

    def change_status(self, tab, name):
        if self.changing:
            return
        self.changing = True
        self.status = name
        for item in self.tabs.values():
            item.set_active(item is tab)
        self.changing = False
        self.refresh()

    def refresh(self, reset=True):
        self.day = date.today()
        self.today.set_text(self.day.strftime("%A, %B %-d").upper())
        day = self.day.isoformat() if self.scope.get_text() == "Today" else None
        pending, done, visible = select(self.store.tasks, day, self.status,
                                        self.search.get_text(), self.order.get_text())
        self.pending.set_text(str(pending))
        self.done.set_text(str(done))
        for row in self.rows.get_children():
            row.destroy()
        for index, task in visible:
            self.rows.add(self.task_row(index, task))
        if not visible:
            if self.search.get_text().strip():
                title, text = "No matching tasks", "Try a different title or change the filters."
            elif self.status == "Completed":
                title, text = "No completed tasks yet", "Check off a task to see it here."
            elif pending + done:
                title, text = "All caught up", "You’ve finished every task in this view."
            else:
                title, text = "A fresh start", "Add your first task above to get started."
            empty = styled(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7,
                                   halign=Gtk.Align.CENTER), "empty")
            empty.add(glyph("list", 33, "#0b8169"))
            empty.add(label(title, "empty-title"))
            empty.add(label(text))
            self.rows.add(empty)
        self.rows.show_all()
        if reset:
            self.scroll.get_vadjustment().set_value(0)

    def task_row(self, index, task):
        check = styled(Gtk.CheckButton(active=task.completed), "check")
        hint = "Mark incomplete" if task.completed else "Mark complete"
        check.set_tooltip_text(hint)
        check.get_accessible().set_name(f"{hint} — {task.title}")
        check.connect("clicked", lambda _: self.update_task(index, task.toggle()))
        title = label(task.title, "finished" if task.completed else "title-text")
        title.set_hexpand(True)
        title.set_ellipsize(Pango.EllipsizeMode.END)
        title.set_max_width_chars(1)
        title.set_tooltip_text(task.title)
        if task.completed:
            title.set_markup("<s>" + GLib.markup_escape_text(task.title) + "</s>")
        created = datetime.fromisoformat(task.created_at)
        fmt = "%H:%M" if created.date() == self.day else "%b %-d"
        if created.year != self.day.year:
            fmt = "%b %-d, %Y"
        timestamp = label(created.strftime(fmt), "timestamp")
        timestamp.set_tooltip_text(created.strftime("Created %A, %B %-d, %Y at %H:%M"))
        edit = button(glyph("edit"), "Edit task", lambda: self.dialog(index, task))
        delete = button(glyph("delete"), "Delete task", lambda: self.dialog(index, task, True))
        return styled(line(check, title, timestamp, edit, delete, spacing=6), "task")

    def commit(self, tasks):
        try:
            self.store.save(tasks)
            return True
        except OSError as error:
            alert(self, "Could not save your changes", str(error))
            return False

    def add_task(self, *_):
        title = title_from(self.entry)
        self.entry.grab_focus()
        if not title or not self.commit(self.store.tasks + [Task(title, now())]):
            return
        self.entry.set_text("")
        self.search.set_text("")
        if self.status == "Completed":
            self.tabs["All"].set_active(True)
        else:
            self.refresh()
        if self.order.get_text() == "Oldest first":
            def bottom():
                adjustment = self.scroll.get_vadjustment()
                adjustment.set_value(adjustment.get_upper())
            GLib.idle_add(bottom)

    def update_task(self, index, replacement):
        tasks = self.store.tasks.copy()
        if replacement is None:
            del tasks[index]
        else:
            tasks[index] = replacement
        self.commit(tasks)
        self.refresh(reset=False)

    def dialog(self, index, task, deleting=False):
        dialog = Gtk.Dialog(title="Delete task?" if deleting else "Edit task",
                            transient_for=self, modal=True, destroy_with_parent=True)
        dialog.set_default_size(430, -1)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        confirm = dialog.add_button("Delete" if deleting else "Save", Gtk.ResponseType.OK)
        styled(confirm, "destructive-action" if deleting else "suggested-action")
        area = dialog.get_content_area()
        area.set_border_width(20)
        if deleting:
            message = label(f"Delete “{task.title}”?")
            message.set_max_width_chars(48)
            message.set_line_wrap(True)
            message.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            message.set_ellipsize(Pango.EllipsizeMode.END)
            message.set_lines(6)
            area.add(message)
            dialog.set_default_response(Gtk.ResponseType.CANCEL)
        else:
            field = Gtk.Entry(text=task.title, activates_default=True)
            field.connect("changed", lambda w: confirm.set_sensitive(bool(title_from(w))))
            area.add(field)
            dialog.set_default_response(Gtk.ResponseType.OK)
            field.grab_focus()
            field.select_region(0, -1)
        dialog.show_all()
        response = dialog.run()
        if response == Gtk.ResponseType.OK:
            task = None if deleting else replace(task, title=title_from(field))
        dialog.destroy()
        if response == Gtk.ResponseType.OK:
            self.update_task(index, task)


def activate(app):
    window = app.get_active_window()
    if window:
        window.present()
        return
    try:
        store = Store(DATA, legacy_paths=LEGACY_DATA)
    except OSError as error:
        alert(None, "Could not open your tasks", str(error))
        return
    window = Dashboard(app, store)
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
