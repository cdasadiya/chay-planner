"""Task editor with a working copy. Cancel discards all changes."""
import base64
from dataclasses import replace
from datetime import datetime, date

from audio import play, record
from tasks import COLORS, PRIORITIES, UNITS, atomic_write, now
from transfer import split_list
from widgets import (Gtk, alert, box, button, choices, choose_file, clear, entry, field,
                     guarded, label, line, popup, scroll, small, spin, symbol, title_from)


def calendar_picker(parent, target):
    window = popup(parent, "Choose date", "Select", 340)
    calendar = Gtk.Calendar()
    try:
        current = date.fromisoformat(target.get_text()[:10])
        calendar.select_month(current.month - 1, current.year)
        calendar.select_day(current.day)
    except ValueError:
        pass
    window.get_content_area().add(calendar)
    calendar.connect("day-selected-double-click", lambda *_: window.response(Gtk.ResponseType.OK))
    window.show_all()
    if window.run() == Gtk.ResponseType.OK:
        y, m, d = calendar.get_date()
        target.set_text(date(y, m + 1, d).isoformat())
    window.destroy()


class Editor:
    def __init__(self, parent, task, editable=True, creating=False):
        self.task = task
        self.user = parent.ws.user
        self.data_folder = parent.store.path.parent.resolve()
        self.editable = editable
        self.window = popup(parent, "New task" if creating else "Task details",
                            "Save" if editable else None, 612)
        area = self.window.get_content_area()
        self.title = entry(task.title, "Task title")
        self.title.set_activates_default(True)
        self.title.set_editable(editable)
        area.add(self.title)
        self.pages = Gtk.Notebook()
        area.add(self.pages)
        self.inputs = {}
        self.completed = Gtk.CheckButton(label="Completed", active=task.completed)
        self.priority = choices(PRIORITIES, task.priority)
        self.color = choices(COLORS, task.color)
        self.notes = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, editable=editable,
                                  left_margin=8, right_margin=8, top_margin=8)
        self.notes.get_buffer().set_text(task.notes)
        self.due = entry("" if task.undated else task.due, "YYYY-MM-DD", 11)
        self.deadline = entry(task.deadline_time, "23:59", 6)
        self.time = entry(task.time, "HH:MM", 6)
        self.minutes = spin(task.minutes, 1440)
        self.reminder = entry(task.reminder, "YYYY-MM-DD HH:MM")
        self.place = entry(task.place, "Wi-Fi name or check-in")
        self.repeat = choices(UNITS, task.repeat)
        self.interval = spin(task.interval, 999)
        self.habit = Gtk.CheckButton(label="Track habit", active=task.habit)
        self.page("Details", box(
            line(field("Priority", self.priority), field("Label color", self.color), self.completed),
            field("Notes", scroll(self.notes, 75)),
            line(self.input("folder", "Folder"), self.input("project", "Project"),
                 self.input("section", "Section")),
            self.input("tags", "Tags", "Separate with commas"),
            line(self.input("owner", "Owner"), self.input("watchers", "Watchers", "Separate with commas")),
            label("Created " + task.created_at[:16].replace("T", " "), "caption")))
        picker = button(symbol("x-office-calendar"), "Choose date",
                        lambda: calendar_picker(self.window, self.due))
        self.muted = Gtk.CheckButton(label="Mute this task in reminders and summaries", active=task.muted)
        self.page("Schedule", box(
            line(field("Deadline date · required", line(self.due, picker)),
                 field("Due by · HH:MM", line(self.deadline,
                    button(symbol("alarm"), "Pick time", self.pick_time)))),
            line(field("Time block start · optional", self.time), field("Minutes", self.minutes)),
            line(field("Repeat every", self.interval), field("Unit", self.repeat), self.habit),
            self.muted, field("Time reminder · local time", self.reminder),
            button(label("Set reminder at start"), "Use the scheduled start", self.at_start),
            field("Place reminder", self.place),
            label("Use an exact Wi-Fi name or check in from the sidebar.", "caption"),
            label("Keep the window open or minimized for custom alerts.", "caption"), spacing=7))
        self.steps = box(spacing=6)
        for name, done in task.steps:
            self.add_step(name, done)
        self.page("Checklist", box(button(label("+  Add step"), "New checklist item",
                                          self.add_step), self.steps))
        self.files = list(task.files)
        self.file_rows = box()
        self.comment = entry("", "Add a comment or @mention a profile")
        actions = line(button(label("Attach file"), "Copy into this task", self.attach),
                       button(label("Record voice note"), "Use microphone", self.voice))
        actions.set_sensitive(editable)
        self.comment.set_editable(editable)
        self.page("Discussion", box(actions, self.file_rows, self.comment,
                                    *(self.wrap(c) for c in reversed(task.comments))), True)
        self.render_files()
        self.page("Activity", box(*(self.wrap(h) for h in reversed(task.history))
                                  or [label("No changes yet")]), True)
        self.title.grab_focus()

    def wrap(self, text):
        result = label(text)
        result.set_line_wrap(True)
        result.set_max_width_chars(52)
        result.set_selectable(True)
        return result

    def page(self, name, content, always=False):
        content.set_border_width(14)
        if not always and not self.editable:
            content.set_sensitive(False)
        monitor = self.window.get_display().get_monitor_at_window(self.window.get_transient_for().get_window())
        height = min(420, max(180, monitor.get_workarea().height - 255))
        self.pages.append_page(scroll(content, height), Gtk.Label(label=name))

    def input(self, name, caption, hint=""):
        value = getattr(self.task, name)
        if isinstance(value, list):
            value = ", ".join(value)
        self.inputs[name] = entry(value, hint, 10)
        return field(caption, self.inputs[name])

    def at_start(self):
        day = self.due.get_text().strip() or date.today().isoformat()
        self.reminder.set_text(day + " " + (self.time.get_text().strip() or "09:00"))

    def add_step(self, name="", done=False):
        text = entry(name, "Describe the next step")
        row = line(Gtk.CheckButton(active=done), text,
                   button(symbol("edit-delete"), "Remove step", lambda: row.destroy()))
        self.steps.add(row)
        row.show_all()
        if not name:
            text.grab_focus()

    def render_files(self):
        clear(self.file_rows)
        for i, (name, data) in enumerate(self.files):
            row = line(small(name), button(label("Save as…"), "Save a copy",
                       lambda n=name, d=data: guarded(self.window, lambda: self.download(n, d))))
            if name.lower().endswith(".wav"):
                row.add(button(symbol("media-playback-start"), "Play WAV",
                               lambda d=data: guarded(self.window, lambda: play(base64.b64decode(d)))))
            if self.editable:
                row.add(button(symbol("edit-delete"), "Detach", lambda index=i: self.detach(index)))
            self.file_rows.add(row)
        self.file_rows.show_all()

    def detach(self, index):
        self.files.pop(index)
        self.render_files()

    def download(self, name, data):
        path = choose_file(self.window, "Save attachment", name)
        if path:
            if path.resolve().parent == self.data_folder:
                raise ValueError("Choose a location outside Chay Planner’s data directory")
            atomic_write(path, base64.b64decode(data))

    def attach(self):
        path = choose_file(self.window, "Attach a file")
        if path:
            def copy():
                if not path.is_file() or path.stat().st_size > 10 * 1024 * 1024:
                    raise ValueError("Choose a regular file up to 10 MiB")
                self.files.append([path.name, base64.b64encode(path.read_bytes()).decode()])
                self.render_files()
            guarded(self.window, copy)

    def voice(self):
        data = guarded(self.window, lambda: record(self.window))
        if data:
            self.files.append([datetime.now().strftime("Voice-%Y%m%d-%H%M%S.wav"),
                               base64.b64encode(data).decode()])
            self.render_files()

    def pick_time(self):
        window = popup(self.window, "Pick deadline time", "Set time")
        try:
            value = datetime.strptime(self.deadline.get_text(), "%H:%M")
        except ValueError:
            value = datetime.now().replace(hour=23, minute=59)
        hour, minute = spin(value.hour, 23, 0), spin(value.minute, 59, 0)
        window.get_content_area().add(line(field("Hour", hour), field("Minute", minute)))
        window.show_all()
        if window.run() == Gtk.ResponseType.OK:
            self.deadline.set_text(f"{hour.get_value_as_int():02d}:{minute.get_value_as_int():02d}")
        window.destroy()

    def result(self):
        task = self.task
        if self.completed.get_active() != task.completed:
            task = task.toggle()
        fields = {key: title_from(widget) for key, widget in self.inputs.items()}
        for name in ("tags", "watchers"):
            fields[name] = split_list(fields[name])
        steps = []
        for row in self.steps.get_children():
            check, text, _ = row.get_children()
            if title_from(text):
                steps.append([title_from(text), check.get_active()])
        comments = task.comments.copy()
        if title_from(self.comment):
            comments.append(f"{now()[:16].replace('T', ' ')}  ·  {self.user}  ·  {title_from(self.comment)}")
        buffer = self.notes.get_buffer()
        return replace(task, title=title_from(self.title), notes=buffer.get_text(*buffer.get_bounds(), True),
                       due=title_from(self.due), undated=False, muted=self.muted.get_active(), deadline_time=title_from(self.deadline),
                       time=title_from(self.time), minutes=self.minutes.get_value_as_int(),
                       priority=self.priority.get_active_text(), color=self.color.get_active_text(),
                       reminder=title_from(self.reminder), place=title_from(self.place),
                       repeat=self.repeat.get_active_text(), interval=self.interval.get_value_as_int(),
                       habit=self.habit.get_active(), comments=comments, files=self.files, steps=steps, **fields)

    def run(self, save):
        self.window.show_all()
        while self.window.run() == Gtk.ResponseType.OK and self.editable:
            try:
                save(self.result())
                break
            except (OSError, ValueError, OverflowError) as error:
                alert(self.window, "Check your task", str(error))
        self.window.destroy()
