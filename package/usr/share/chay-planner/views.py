"""GTK list, board, and calendar views. Drops always identify tasks by ID."""
import calendar
from datetime import date, datetime, timedelta

from tasks import COLORS
from widgets import (Gdk, GLib, Gtk, box, button, glyph, guarded, label, line,
                     small, styled, symbol)

TARGET = [Gtk.TargetEntry.new("application/x-chay-task", Gtk.TargetFlags.SAME_APP, 1)]


def source(widget, key):
    widget.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, TARGET, Gdk.DragAction.MOVE)
    widget.connect("drag-data-get", lambda _, ctx, data, info, time:
                   data.set(data.get_target(), 8, key.encode()))


def destination(widget, ui, action):
    def dropped(target, context, x, y, data, info, time):
        key = bytes(data.get_data()).decode()
        after = y > target.get_allocated_height() / 2
        Gtk.drag_finish(context, True, False, time)

        def apply():
            guarded(ui, lambda: action(ui.ws.find(key), after))
            ui.refresh(False)
            return False
        GLib.idle_add(apply)

    widget.drag_dest_set(Gtk.DestDefaults.ALL, TARGET, Gdk.DragAction.MOVE)
    widget.connect("drag-data-received", dropped)


def schedule_text(task):
    if task.undated:
        return "Set deadline"
    day = date.fromisoformat(task.due)
    offset = (day - date.today()).days
    when = {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get(offset, day.strftime("%b %-d"))
    return when + ("  " + task.deadline_time if task.deadline_time else "")


def subtitle(task):
    bits = []
    if task.time:
        bits.append(task.time + " start")
    if task.project or task.section:
        bits.append(" / ".join(filter(None, [task.project, task.section])))
    if task.tags:
        bits.append("  ".join("#" + s for s in task.tags))
    if task.owner:
        bits.append("@" + task.owner)
    if task.steps:
        bits.append(f"{sum(done for _, done in task.steps)}/{len(task.steps)} steps")
    if task.repeat != "Never":
        bits.append({"Days": "↻ Daily", "Weeks": "↻ Weekly", "Months": "↻ Monthly"}[task.repeat]
                    if task.interval == 1 else f"↻ {task.interval} {task.repeat.lower()}")
    if task.files:
        bits.append(f"{len(task.files)} files")
    if task.comments:
        bits.append(f"{len(task.comments)} comments")
    return "   ·   ".join(bits)


def task_row(ui, task):
    can_edit = ui.ws.editable(task)
    check = styled(Gtk.CheckButton(active=task.completed), "check")
    hint = "Mark incomplete" if task.completed else "Mark complete"
    check.get_accessible().set_name(f"{hint} — {task.title}")
    check.set_tooltip_text(hint)
    check.set_sensitive(can_edit)
    check.connect("clicked", lambda _: ui.change(task, task.toggle()))
    title = small(task.title, "finished" if task.completed else "title-text")
    if task.completed:
        title.set_markup("<s>" + GLib.markup_escape_text(task.title) + "</s>")
    caption = subtitle(task)
    text = box(title, spacing=3)
    if caption:
        text.add(small(caption))
    detail = button(text, task.title, lambda: ui.edit(task), "task-link")
    detail.set_hexpand(True)
    detail.set_halign(Gtk.Align.FILL)
    day = schedule_text(task)
    overdue = task.overdue(datetime.now())
    prefix = "Done · " if task.completed else "Overdue · " if overdue else ""
    tone = ("complete" if task.completed else "neutral" if task.undated else "late" if overdue
            else "today" if day.startswith("Today") else "tomorrow" if day.startswith("Tomorrow") else "future")
    due = label(prefix + day, "timestamp", tone)
    due.set_tooltip_text(f"Deadline {task.due} {task.deadline_time or '23:59'}\n"
                         "Created " + task.created_at[:16].replace("T", " "))
    if task.undated:
        due.set_tooltip_text("Choose a deadline in Schedule")
    elif not task.completed:
        delta = datetime.fromisoformat(task.due + "T" + (task.deadline_time or "23:59")) - datetime.now()
        hours, minutes = divmod(int(abs(delta.total_seconds()) / 60), 60)
        due.set_tooltip_text(due.get_tooltip_text() + f"\n{hours}h {minutes}m " +
                             ("overdue" if overdue else "remaining"))
    badge = label(task.priority, "badge", task.priority.lower())
    badge.set_valign(Gtk.Align.CENTER)
    ink = "#afc9c1" if ui.ws.prefs.get("theme") == "Dark" else "#617573"
    edit = button(glyph("edit", color=ink), "Task details", lambda: ui.edit(task))
    delete = button(glyph("delete", color=ink), "Move to Trash", lambda: ui.delete(task))
    delete.set_sensitive(can_edit)
    dot = label("")
    dot.set_markup(f'<span foreground="{COLORS[task.color]}">●</span>')
    dot.set_tooltip_text(task.color)
    row = styled(line(check, dot, detail, due, badge, edit, delete, spacing=7), "task")
    if ui.order.get_text() == "Manual" and can_edit:
        handle = Gtk.EventBox()
        handle.add(symbol("list-drag-handle"))
        handle.set_tooltip_text("Drag to reorder")
        row.pack_start(handle, False, False, 0)
        row.reorder_child(handle, 0)
        source(handle, task.id)
        destination(row, ui, lambda src, after: ui.ws.reorder(src, task, after))
    return row


def trash_row(ui, task):
    deleted = datetime.fromisoformat(task.deleted_at).strftime("%b %-d at %H:%M")
    status = "Completed" if task.completed else "In progress" if task.doing else "Pending"
    expiry = task.expiry()
    days = max(0, (expiry - datetime.now().astimezone()).days)
    check = Gtk.CheckButton(active=task.id in ui.selected_trash)
    check.get_accessible().set_name("Select " + task.title)
    check.set_sensitive(ui.ws.editable(task))
    check.connect("toggled", lambda w: ui.select_trash(task.id, w.get_active()))
    detail = box(small(task.title, "title-text"),
                 small(f"{status} · {task.project or task.folder or 'Inbox'} · {deleted} · {task.deleted_by or 'Unknown'}"),
                 small(f"Expires {expiry:%Y-%m-%d %H:%M} · {days} full days left"), spacing=4)
    restore = button(line(symbol("edit-undo"), label("Restore"), spacing=5),
                     "Restore task", lambda: ui.restore(task), "restore")
    erase = button(label("Delete permanently"), "Delete permanently",
                   lambda: ui.erase(task), "erase")
    restore.set_sensitive(ui.ws.editable(task))
    erase.set_sensitive(ui.ws.editable(task))
    return styled(line(check, detail, restore, erase, spacing=12), "task")


def card(ui, task, calendar_view=False):
    title = small(task.title, "finished" if task.completed else "title-text")
    content = box(spacing=4)
    if calendar_view:
        if task.time:
            end = datetime.fromisoformat(task.due + " " + task.time) + timedelta(minutes=task.minutes)
            content.add(small(task.time + "–" + end.strftime("%H:%M"), "time-slot"))
        content.add(title)
        if task.deadline_time:
            content.add(small("Due " + task.deadline_time, "time-slot"))
    else:
        content.add(title)
        if subtitle(task):
            content.add(small(subtitle(task)))
        content.add(line(label(task.priority, "badge", task.priority.lower()),
                         small(schedule_text(task), "subtle")))
    item = button(content, task.title + "\n" + schedule_text(task), lambda: ui.edit(task),
                  "event" if calendar_view else "card")
    styled(item, "edge-" + task.color)
    if ui.ws.editable(task):
        source(item, task.id)
    return item


def board(ui, tasks):
    columns = Gtk.Box(spacing=12, homogeneous=True)
    for name in ("To do", "In progress", "Done"):
        matches = [t for t in tasks if ("Done" if t.completed else "In progress" if t.doing
                                      else "To do") == name]
        content = styled(box(line(label(name, "column-title"), label(str(len(matches)), "subtle"))),
                         "lane")
        for task in matches:
            content.add(card(ui, task))
        if not matches:
            content.add(label("Drop a task here", "drop-hint"))
        target = Gtk.EventBox()
        target.add(content)
        destination(target, ui, lambda src, after, column=name: ui.move_column(src, column))
        columns.add(target)
    return columns


def calendar_view(ui, tasks, month):
    selected = ui.cursor
    first = selected - timedelta(days=selected.weekday())
    if month:
        weeks = calendar.Calendar().monthdatescalendar(selected.year, selected.month)
        caption = selected.strftime("%B %Y")
    else:
        weeks = [[first + timedelta(days=i) for i in range(7)]]
        caption = first.strftime("%b %-d") + " – " + weeks[0][-1].strftime("%b %-d, %Y")
    header = line(button(symbol("go-previous"), "Previous", lambda: ui.shift(-1)),
                  label(caption, "column-title"),
                  button(symbol("go-next"), "Next", lambda: ui.shift(1)),
                  button(label("Today"), "Jump to today", lambda: ui.shift(0)))
    result = box(header, spacing=7)
    grid = Gtk.Grid(column_homogeneous=True, column_spacing=4, row_spacing=4)
    for i, day in enumerate(weeks[0]):
        grid.attach(label(day.strftime("%a"), "caption"), i, 0, 1, 1)
    for row, week in enumerate(weeks, start=1):
        for col, day in enumerate(week):
            key = day.isoformat()
            plus = ui.task_menu(label(str(day.day)), "Add new task · " + key, "day-number", key)
            content = styled(box(plus, spacing=4), "cell")
            if day == date.today():
                styled(content, "current")
            if month and selected.month != day.month:
                styled(content, "outside")
            content.set_size_request(-1, 82 if month else 250)
            scheduled = sorted((t for t in tasks if not t.undated and t.due == key), key=lambda t: t.time)
            for task in scheduled:
                content.add(card(ui, task, True))
            if not month:
                content.add(ui.task_menu(symbol("list-add"), "Add new task · " + key,
                                         "plain", key, "09:00"))
            target = Gtk.EventBox()
            target.add(content)
            destination(target, ui, lambda src, after, d=key: ui.reschedule(src, d))
            grid.attach(target, col, row, 1, 1)
    result.add(grid)
    return result
