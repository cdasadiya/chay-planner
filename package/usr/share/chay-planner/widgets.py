#!/usr/bin/python3
"""Shared GTK widgets and dialogs."""
import csv
from functools import lru_cache
from pathlib import Path

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango


HERE = Path(__file__).resolve().parent
ICON = HERE.parent / "icons/hicolor/scalable/apps/chay-planner.svg"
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


def dropdown(content, hint, options, choose, *, kind="plain", display=str):
    control = styled(Gtk.MenuButton(), kind)
    control.set_tooltip_text(hint)
    control.get_accessible().set_name(hint)
    control.add(content)
    menu = Gtk.Menu()
    for option in options:
        item = Gtk.MenuItem(label=display(option))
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


def box(*children, spacing=10):
    widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    for child in children:
        widget.add(child)
    return widget


def small(text, cls="subtle"):
    item = label(text, cls)
    item.set_ellipsize(Pango.EllipsizeMode.END)
    item.set_max_width_chars(1)
    item.set_hexpand(True)
    item.set_tooltip_text(text)
    return item


def entry(value="", hint="", width=16):
    return Gtk.Entry(text=value, placeholder_text=hint, width_chars=width, hexpand=True)


def choices(options, current):
    items = list(options)
    widget = Gtk.ComboBoxText()
    for option in items:
        widget.append_text(option)
    widget.set_active(items.index(current))
    return widget


def field(name, widget):
    widget.get_accessible().set_name(name)
    return box(label(name, "caption"), widget, spacing=5)


def spin(value, maximum, minimum=1):
    widget = Gtk.SpinButton.new_with_range(minimum, maximum, 1)
    widget.set_value(value)
    return widget


def clear(widget):
    for child in widget.get_children():
        child.destroy()


def scroll(child, height=0):
    widget = Gtk.ScrolledWindow(hexpand=True, vexpand=True)
    widget.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    widget.set_min_content_height(height)
    widget.add(child)
    return widget


def popup(parent, title, ok="Save", width=430):
    dialog = Gtk.Dialog(title=title, transient_for=parent, modal=True, destroy_with_parent=True)
    dialog.set_default_size(width, -1)
    dialog.add_button("Cancel" if ok else "Close", Gtk.ResponseType.CANCEL)
    if ok:
        confirm = dialog.add_button(ok, Gtk.ResponseType.OK)
        styled(confirm, "destructive-action" if ok in ("Delete", "Restore", "Move to Trash", "Delete permanently") else "suggested-action")
        dialog.set_default_response(Gtk.ResponseType.CANCEL if ok in ("Delete", "Restore", "Move to Trash", "Delete permanently")
                                    else Gtk.ResponseType.OK)
    area = dialog.get_content_area()
    area.set_border_width(18)
    area.set_spacing(12)
    return dialog


def run(dialog):
    dialog.show_all()
    accepted = dialog.run() == Gtk.ResponseType.OK
    dialog.destroy()
    return accepted


def confirm(parent, title, detail, action):
    dialog = popup(parent, title, action)
    info = label(detail)
    info.set_max_width_chars(48)
    info.set_line_wrap(True)
    info.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    info.set_ellipsize(Pango.EllipsizeMode.END)
    info.set_lines(6)
    dialog.get_content_area().add(info)
    return run(dialog)


def choose_file(parent, title, default=None):
    dialog = Gtk.FileChooserNative.new(title, parent, Gtk.FileChooserAction.SAVE if default
                                       else Gtk.FileChooserAction.OPEN, None, None)
    if default:
        dialog.set_current_name(default)
        dialog.set_do_overwrite_confirmation(True)
    result = dialog.get_filename() if dialog.run() == Gtk.ResponseType.ACCEPT else None
    dialog.destroy()
    return Path(result) if result else None


def symbol(name, size=Gtk.IconSize.BUTTON):
    return Gtk.Image.new_from_icon_name(name + "-symbolic", size)


def guarded(parent, action):
    try:
        return action()
    except (OSError, ValueError, TypeError, OverflowError, RecursionError, csv.Error) as error:
        alert(parent, "Couldn’t complete the action", str(error))
        return None
