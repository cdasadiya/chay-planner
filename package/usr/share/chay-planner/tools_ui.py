"""Profile, data, preferences, reminder and focus dialogs."""
import time
from datetime import date
from shutil import which

from planner import ROLES, stats
from tasks import atomic_write, encode
from transfer import export_tasks, read_tasks, split_list
from widgets import (HERE, Gtk, alert, box, button, choices, choose_file, confirm, entry, field,
                     guarded, label, line, popup, run, scroll, small, spin, title_from)

ACCENTS = {"Forest": "#087963", "Ocean": "#265fc3", "Plum": "#8045ae", "Berry": "#b13963"}


def login(parent, ws):
    if not ws.profiles:
        return True
    window = popup(parent, "Unlock Chay Planner", "Sign in")
    names = choices(ws.profiles, ws.user or next(iter(ws.profiles)))
    password = Gtk.Entry(visibility=False, activates_default=True)
    window.get_content_area().add(box(field("Local profile", names), field("Password", password)))
    window.show_all()
    password.grab_focus()
    while window.run() == Gtk.ResponseType.OK:
        if ws.login(names.get_active_text(), password.get_text()):
            window.destroy()
            return True
        alert(window, "Incorrect password", "Try again.")
        password.set_text("")
    window.destroy()
    return False


def accounts(ui):
    ws = ui.ws
    window = popup(ui, "Local profiles", None, 520)
    area = window.get_content_area()
    area.add(label("Permissions apply inside the app on this Linux account.", "caption"))
    users = box()

    def edit(name=""):
        dialog = popup(window, "Profile access", "Save", 470)
        data = ws.profiles.get(name, {})
        user = entry(name or ("Me" if not ws.profiles else ""), "Name without spaces")
        user.set_editable(not name)
        role = choices(ROLES, data.get("role", "Read" if ws.profiles else "Admin"))
        role.set_sensitive(bool(ws.profiles) and name != ws.user)
        password = entry("", "Leave blank to keep current password" if name else "At least 6 characters")
        password.set_visibility(False)
        overrides = data.get("overrides", {})
        inputs = {access: entry(", ".join(p for p, r in overrides.items() if r == access))
                  for access in ("Read", "Edit", "Hidden")}
        content = box(line(field("Profile", user), field("Default role", role)),
                      field("Password", password),
                      label("Project overrides · comma-separated project names", "caption"),
                      *(field(access, widget) for access, widget in inputs.items()),
                      label("Admins can access all projects and manage profiles.", "caption"))
        dialog.get_content_area().add(content)
        dialog.show_all()
        while dialog.run() == Gtk.ResponseType.OK:
            try:
                target = title_from(user)
                if not name and target in ws.profiles:
                    raise ValueError("Profile already exists")
                overrides = {project: access for access, control in inputs.items()
                             for project in split_list(control.get_text())}
                ws.account(target, role.get_active_text(), password.get_text(), overrides)
                break
            except (ValueError, OSError) as error:
                alert(dialog, "Couldn’t save profile", str(error))
        dialog.destroy()
        refresh()

    def remove(name):
        if confirm(window, "Remove local profile?", name, "Delete"):
            guarded(window, lambda: ws.account(name, "Read", remove=True))
            refresh()

    def refresh():
        for child in users.get_children():
            child.destroy()
        for name, data in ws.profiles.items():
            row = line(small(name + "  ·  " + data["role"]),
                       button(label("Edit"), "Change role", lambda n=name: edit(n)))
            if name != ws.user:
                row.add(button(label("Remove"), "Remove profile", lambda n=name: remove(n)))
            users.add(row)
        users.add(button(label("Add profile" if ws.profiles else "Set up administrator"),
                         "New local profile", edit))
        users.show_all()

    refresh()
    area.add(scroll(users, 240))
    run(window)
    ui.reload_user()


def preferences(ui):
    ws = ui.ws
    prefs = ws.prefs
    window = popup(ui, "Preferences", "Apply")
    theme = choices(("Light", "Dark"), prefs.get("theme", "Light"))
    accent = choices(ACCENTS, prefs.get("accent", "Forest"))
    compact = Gtk.CheckButton(label="Compact task rows", active=prefs.get("compact", False))
    wifi = Gtk.CheckButton(label="Detect saved Wi-Fi places with NetworkManager",
                           active=prefs.get("wifi", False))
    if not which("nmcli"):
        wifi.set_active(False)
        wifi.set_sensitive(False)
        wifi.set_label("Install network-manager to detect Wi-Fi places")
    prompts = Gtk.CheckButton(label="Show a daily planning prompt", active=prefs.get("prompt", True))
    natural = Gtk.CheckButton(label="Recognize dates and tags in quick add",
                              active=prefs.get("parse", True))
    window.get_content_area().add(box(line(field("Appearance", theme), field("Accent", accent)),
                                      compact, prompts, natural, wifi,
                                      label("Wi-Fi detection uses local network names only.", "caption"),
                                      Gtk.Separator(),
                                      button(label("Notifications…"), "Notifications",
                                             lambda: ui.notification_settings(window))))
    window.show_all()
    if window.run() == Gtk.ResponseType.OK:
        guarded(ui, lambda: ws.prefer(theme=theme.get_active_text(), accent=accent.get_active_text(),
                                      compact=compact.get_active(), prompt=prompts.get_active(),
                                      wifi=wifi.get_active(), parse=natural.get_active()))
        ui.network = ""
        ui.apply_theme()
        ui.refresh()
    window.destroy()


# The Debian build places the repository template beside the application.
TEMPLATE = HERE / "task-template.csv"
if HERE.parents[2].name == "package":
    TEMPLATE = HERE.parents[3] / "task-template.csv"


def save_template(ui, window):
    path = choose_file(window, "Save task template", "task-template.csv")
    if path:
        if path.resolve().parent == ui.store.path.parent.resolve():
            raise ValueError("Save the template outside the planner data directory.")
        if path.suffix.lower() != ".csv":
            raise ValueError("Use a .csv filename.")
        atomic_write(path, TEMPLATE.read_bytes())
        alert(window, "Template saved", "Replace the two example rows with your tasks, then choose Import tasks.", Gtk.MessageType.INFO)


def template_link(ui, window, popover=None):
    link = Gtk.LinkButton.new_with_label(TEMPLATE.as_uri(),
                                         "Download CSV template")
    link.set_tooltip_text("Save a reusable task template")

    def download(_):
        if popover:
            popover.popdown()
        guarded(window, lambda: save_template(ui, window))
        return True

    link.connect("activate-link", download)
    return link


def import_tasks(ui, window, restore=False):
    ws = ui.ws
    if not ws.admin:
        raise PermissionError("Only administrators can import tasks.")
    path = choose_file(window, "Restore JSON backup" if restore else "Import tasks")
    if not path:
        return
    if restore and path.suffix.lower() != ".json":
        raise ValueError("Choose a .json backup")
    tasks = read_tasks(path)
    if not restore and not tasks:
        raise ValueError("No tasks to import.")
    action = "Restore" if restore else "Import"
    message = (f"Replace your list with {len(tasks)} tasks?" if restore
               else f"Add {len(tasks)} tasks to your existing list?")
    preview = "\n".join("• " + task.title[:48] for task in tasks[:4])
    if len(tasks) > 4:
        preview += f"\n… and {len(tasks) - 4} more"
    if confirm(window, action + " tasks", message + "\n" + preview, action):
        ws.import_tasks(tasks, restore)
        ui.change_scope("All tasks")
        if window is not ui:
            window.response(Gtk.ResponseType.CANCEL)


def data_dialog(ui):
    window = popup(ui, "Import, export & backups", None, 500)
    ws = ui.ws

    def export(ext):
        path = choose_file(window, "Export tasks", "chay-planner." + ext)
        if path:
            if path.resolve().parent == ui.store.path.parent.resolve():
                raise ValueError("Choose a location outside Chay Planner’s data directory")
            export_tasks(path, ws.visible())
            alert(window, "Export complete", str(path), Gtk.MessageType.INFO)

    def backup():
        path = ui.store.path.with_name("backup-" + time.strftime("%Y%m%d-%H%M%S") + ".json")
        if path.exists():
            raise ValueError("A backup already exists for this second")
        atomic_write(path, encode(ws.store.tasks))
        alert(window, "Task backup saved", str(path), Gtk.MessageType.INFO)

    area = window.get_content_area()
    area.add(label("Batch import", "column-title"))
    area.add(label("Replace the example rows with one task per row. Only title is required.", "caption"))
    download = template_link(ui, window)
    if ws.admin:
        area.add(line(download, button(label("Import tasks…"), "Append tasks",
                                       lambda: guarded(window, lambda: import_tasks(ui, window)))))
        area.add(label("CSV, JSON or Markdown · Existing tasks are backed up before import.", "caption"))
    else:
        area.add(download)
        area.add(label("An administrator can import the completed file.", "caption"))
    area.add(Gtk.Separator())
    area.add(label("Export all tasks visible to this profile", "column-title"))
    for ext, caption in (("json", "JSON  ·  Full tasks, files and history"),
                         ("csv", "CSV  ·  Core fields and notes"),
                         ("md", "Markdown  ·  Titles and checklist steps")):
        area.add(button(label(caption), "Export " + ext, lambda x=ext: guarded(window, lambda: export(x))))
    if ws.admin:
        area.add(label("Backups", "column-title"))
        area.add(line(button(label("Back up now"), "Local task backup", lambda: guarded(window, backup)),
                      button(label("Restore"), "Replace tasks from JSON",
                             lambda: guarded(window, lambda: import_tasks(ui, window, True)))))
        area.add(label("Backups exclude profile passwords and preferences.", "caption"))
    run(window)


def save_search(ui):
    dialog = popup(ui, "Save current view", "Save")
    name = entry("", "View name")
    name.set_activates_default(True)
    dialog.get_content_area().add(box(name, label("Saves the current group, status, sort and keywords."),
                                      label('Try #home, priority:high or project:"New site".', "caption")))
    dialog.show_all()
    if dialog.run() == Gtk.ResponseType.OK and title_from(name):
        saved = ui.ws.prefs.get("saved", {}).copy()
        saved[title_from(name)] = [ui.scope.get_text(), ui.group, ui.status,
                                   ui.order.get_text(), ui.search.get_text()]
        guarded(ui, lambda: ui.ws.prefer(saved=saved))
        ui.refresh()
    dialog.destroy()


def plan_day(ui):
    dialog = popup(ui, "Plan today", "Save")
    day = date.today().isoformat()
    goal = entry(ui.ws.prefs.get("plans", {}).get(day, ""), "What matters most today?")
    goal.set_activates_default(True)
    dialog.get_content_area().add(box(label("One priority for today"), goal))
    dialog.show_all()
    if dialog.run() == Gtk.ResponseType.OK:
        plans = {**ui.ws.prefs.get("plans", {}), day: title_from(goal)}
        guarded(ui, lambda: ui.ws.prefer(plans=plans))
        ui.refresh()
    dialog.destroy()


class Focus:
    def __init__(self, ui):
        self.ui = ui
        self.end = None
        self.remaining = 0
        self.phase = "Focus"
        self.display = None

    def tick(self):
        if self.end:
            self.remaining = max(0, round(self.end - time.monotonic()))
            if not self.remaining:
                self.end = None
                if self.phase == "Focus":
                    day = date.today().isoformat()
                    counts = self.ui.ws.prefs.get("sessions", {})
                    guarded(self.ui, lambda: self.ui.ws.prefer(
                        sessions={**counts, day: counts.get(day, 0) + 1}))
                if self.ui.ws.schedule.enabled and self.ui.ws.personal_alerts.focus:
                    self.ui.notify(self.phase + " finished", "Take a break or start another session.")
                    self.ui.get_display().beep()
                if self.display:
                    self.pause.set_label("Pause")
        text = f"{self.remaining // 60:02}:{self.remaining % 60:02}"
        caption = f"{self.phase}  {text}" if self.remaining else "Focus"
        self.ui.timer_text.set_text(caption)
        if self.display:
            self.display.set_text(text if self.remaining else "Ready")

    def show(self):
        dialog = popup(self.ui, "Focus & progress", None, 490)
        self.display = label("Ready", "timer")
        length = spin(25, 180)
        rest = spin(5, 60)

        def start(phase, control):
            self.phase = phase
            self.end = time.monotonic() + control.get_value_as_int() * 60
            self.pause.set_label("Pause")
            self.tick()

        def pause():
            if self.end:
                self.end = None
                self.pause.set_label("Resume")
            elif self.remaining:
                self.end = time.monotonic() + self.remaining
                self.pause.set_label("Pause")

        def stop():
            self.end, self.remaining = None, 0
            self.tick()

        self.pause = button(label("Pause"), "Pause or resume", pause)
        self.pause.set_label("Resume" if self.remaining and not self.end else "Pause")
        today = date.today()
        total, daily, week, streak = stats(self.ui.ws.visible(), today)
        sessions = self.ui.ws.prefs.get("sessions", {}).get(today.isoformat(), 0)
        area = dialog.get_content_area()
        area.add(box(self.display,
                     line(field("Focus minutes", length), field("Break minutes", rest)),
                     line(button(label("Start focus"), "Start", lambda: start("Focus", length)),
                          button(label("Break"), "Start break", lambda: start("Break", rest)),
                          self.pause, button(label("Reset"), "Stop", stop)),
                     Gtk.Separator(), label("Completions", "column-title"),
                     label(f"{daily} today    ·    {week} in 7 days    ·    {total} total"),
                     label(f"{streak} day streak    ·    {sessions} focus sessions today")))
        habits = {}
        for task in self.ui.ws.visible():
            if task.habit:
                habits.setdefault((task.project, task.title), []).append(task)
        if habits:
            groups = box()
            for (project, title), group in habits.items():
                count, _, _, days = stats(group, today)
                groups.add(small(f"{title}   ·   {count} done   ·   {days} day streak"))
            area.add(scroll(groups, 90))
        self.tick()
        run(dialog)
        self.display = None
