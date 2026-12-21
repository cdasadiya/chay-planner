<p align="center">
  <img src="package/usr/share/icons/hicolor/scalable/apps/chay-planner.svg" width="78" alt="">
</p>
<h1 align="center">Chay Planner</h1>
<p align="center">A daily task planner for Ubuntu and Debian. Plan your day, track deadlines and recover deleted tasks, all offline.</p>
<p align="center">
  <a href="#install-or-upgrade">Install</a> ·
  <a href="#sidebar">Sidebar</a> ·
  <a href="#daily-notifications">Notifications</a> ·
  <a href="#trash-and-recovery">Trash</a> ·
  <a href="#data-import-and-backups">Backups</a> ·
  <a href="#build-and-test">Build and test</a>
</p>

![Today in Chay Planner with pending and completed counts, time blocks and deadlines](docs/screenshots/dashboard.png)

## Features

| | What you can do |
| --- | --- |
| **Today** | See what’s pending, overdue and complete. Add a task with a sentence, edit its notes or break it into checklist steps. |
| **Scheduling** | Set deadlines independently of start times, block time on a calendar, repeat tasks at custom intervals and track habits. |
| **Organization** | Group by folder, project or section. Combine tags, colors, priorities and saved searches. |
| **Views** | Sort or drag tasks in a list, move cards on a Kanban board, or review a week or month. |
| **Focus** | Set a daily priority, run focus and break timers, and track streaks and completions. |
| **People** | Assign local owners and watchers, leave comments, mention profiles, attach files or voice notes and review activity. |
| **Personalization** | Choose a light or dark theme, accent color and compact rows. Use keyboard shortcuts or optional offline dictation. |
| **Data** | Recover tasks from Trash, make backups and move tasks between JSON, CSV and Markdown. |

**2.5.1 · Small screens** · The dashboard opens within the monitor work area. Search and view selectors share a row above the daily counts. Use **Ctrl+B** for a wider task list. [See the 768×1024 portrait layout](docs/screenshots/portrait.png).

**New in 2.5** · Recover multiple tasks together, set a retention period and review deadline summaries in the notification centre. See [architecture, deployment and rollback](docs/ARCHITECTURE.md) before upgrading.

| Create a task | Edit details | Review reminders |
| --- | --- | --- |
| ![Create](docs/screenshots/create.png) | ![Details](docs/screenshots/details.png) | ![Centre](docs/screenshots/centre.png) |

**In 2.4** · Choose **Add new task → Add manually** for the editor, or **Import tasks from template** to open the file picker directly. Press Enter in the quick-add field to save a typed task immediately.

**Batch import** · [Download the CSV task template](task-template.csv) or save it offline from **Import & export**.

**In 2.2** · [Customize your notifications](#daily-notifications) and [collapse the sidebar](#sidebar) for more room to plan. Upgrading keeps your existing tasks, Trash, preferences and default notification times.

## Install or upgrade

Close any running version. [Build the package](#build-and-test) or use a copy of the 2.5 Debian package. From the directory containing the file, run

```sh
sudo apt install ./chay-planner_2.5.4-1_all.deb
chay-planner
```

You can also open **Chay Planner** from the applications menu. Run the application as your regular user. APT resolves Python 3.9+, tzdata, PyGObject, GTK 3.24, the SVG loader, FFmpeg, PocketSphinx and the US English PocketSphinx model from standard repositories. For an offline install, dependencies need to be installed, cached or available locally.

The application runs locally using Python, GTK and plain JSON. It requires no online account, database or web service. Open it once after installation to initialize the workspace and start background reminders.

### Optional integrations

| Feature | What it needs |
| --- | --- |
| Voice notes and WAV playback | FFmpeg with PulseAudio input, a microphone and audio output. PipeWire's PulseAudio compatibility layer also works. |
| Offline English dictation | Standalone PocketSphinx and the US English model files from `pocketsphinx-en-us`. Review recognized text before pressing Enter. |
| Automatic place reminders | NetworkManager with `nmcli`. Enable Wi-Fi detection in Preferences. Manual check-in works without it. |

Upgrade Chay Planner to 2.5.3 or later first. To install the audio dependencies manually, run `sudo apt install ffmpeg pocketsphinx pocketsphinx-en-us`. FFmpeg records audio. PocketSphinx transcribes it without the optional FFmpeg `asr` filter. The recognizer uses `/usr/share/pocketsphinx/model/en-us`. Recording starts only when requested. Voice notes are limited to two minutes. Dictation audio is temporary.

## Sidebar

Click the **sidebar icon** next to Chay Planner or press **Ctrl+B** to switch between labels and icons. Click the same icon at the top left to expand again. Your current view, filters, search and unsaved quick-add text stay in place. Each local profile remembers its choice.

Hover over an icon for its name. In the collapsed sidebar, use the star, folder and bookmark menus to open saved views, projects and tags. Each menu appears when it has entries. The bell opens **Notifications** in either layout.

![Collapsed sidebar showing icon navigation alongside the full task list](docs/screenshots/sidebar.png)

## Plan a day

Type `Submit deck by Friday 4pm !high +Studio #work @Lee` and press Enter. Chay Planner extracts the weekday, time, priority, project, tag and owner. Other inputs include `today`, `tomorrow`, `2026-12-24`, `14:30`, `daily`, `weekly`, `monthly` and `every 3 weeks`. A weekday means its next occurrence including today. Turn off parsing in Preferences or use the detailed editor to keep a literal title.

Every new task defaults to **today at 23:59** local time. In **Schedule**, choose a required deadline date and optionally set **Due by**. The task becomes overdue after that minute. You can plan a separate start time and duration on the same day.

| Quick add | Result |
| --- | --- |
| `Submit deck by Friday 4pm` | Deadline on Friday at 16:00 |
| `Call tomorrow by 09:15` | Deadline tomorrow at 09:15 |
| `Review notes Friday 4pm` | Time block starting Friday at 16:00, due by the end of Friday |

![Schedule tab with deadline and reminder controls](docs/screenshots/deadline.png)

Use the pencil beside the new task field for a detailed task. Click an existing title or pencil to edit. The checkbox completes or reopens a task. The trash button asks for confirmation.

- **Details** holds notes, priority, label color, folder, project, section, comma-separated tags, owner and watchers. Groups in the sidebar come from the tasks. Selecting a group assigns it to new tasks. Hover over a task's date for its creation timestamp.
- **Schedule** provides a date picker, local start time, duration, recurrence, habit tracking and reminders. Set a repeat interval in days, weeks or months. Completing a repeating task archives the occurrence and creates the next one with unchecked steps. Monthly schedules clamp to the last valid day and retain the original day for later months. Reopening and completing the same occurrence again leaves its existing successor intact.
- **Checklist** adds editable steps with independent checkboxes. The task list shows step progress.
- **Discussion** stores comments, @mentions, voice notes and local file copies. Save the task to keep changes. Attachments up to 10 MiB each are embedded in the JSON, so large files increase load, save and backup costs. Use Save as to retrieve a copy.
- **Activity** shows timestamped changes including due-date changes, assignments, comments and completion.

## Daily notifications

Open the **Notifications** bell in the sidebar or choose **Preferences → Notifications**. Changes take effect when you click **Save**. The background helper checks for updates every 15 seconds, so you can leave it running.

![Daily digest, channels and shared notification settings](docs/screenshots/settings.png)

| Setting | How it works |
| --- | --- |
| **Allow notifications** | Mute or enable all Chay Planner alerts. Timers, progress tracking and daily Trash cleanup continue while muted. |
| **Pending task summaries** | Turn background summaries on or off independently of individual reminders. |
| **Start, End and days** | Select one or more weekdays and a same-day range in local 24-hour time. This range also applies to individual time and place reminders. |
| **Summary frequency** | Choose every 1–12 hours or **At end only**. The preview lists exact delivery times. The final summary always falls at the end time, even if the last interval is shorter. |
| **Task reminders** | Enable time and place alerts for your profile. Set snooze from 1 to 120 minutes. |
| **Focus and break alerts** | Enable the banner and sound when a timer ends. Focus timers run independently of the task schedule. |

Use **Send test** to check desktop delivery immediately. **Restore defaults** resets the draft. **Cancel** discards edits. With multiple profiles, an administrator manages the shared schedule and master switch. Each profile controls its own task reminders, snooze and focus alerts.

### Default schedule

New installations use **09:45 Asia/Kolkata** on each enabled day. Set a personal time and IANA timezone in **Daily digest**. Choose Desktop, Notification centre or both. Select deadline groups or include high priority across groups. Deadlines follow the computer’s local clock. Mute individual tasks under **Schedule**.

Open **Notification centre** to filter unread summaries, mark one or all read, or open a listed task. The centre shows current accessible pending tasks from past summaries. The local file `inbox.json` keeps the most recent 500 delivery records across profiles.

Turning off **Daily digest** uses the shared frequency. An explicitly saved older schedule continues to apply by default. The standard shared slots are 07:00, 10:00, 13:00, 16:00, 19:00 and 22:00 local time.

- A summary includes pending work across dates, the overdue count, tasks still due today and the earliest deadline. Completed tasks and Trash are excluded. An empty pending list stays silent.
- Task titles stay out of the summary. With local profiles configured, a generic sign-in prompt replaces the counts and deadline.
- The [background helper](package/usr/share/chay-planner/maintenance.py) starts with the app and at desktop login through [XDG autostart](package/etc/xdg/autostart/chay-planner-reminders.desktop). Closing the window leaves summaries running. A per-user lock and a delivery record prevent repeated launches from duplicating alerts.
- The computer must be awake and the desktop notification service available during the scheduled minute. Missed summaries are skipped. If banners are missing, check Ubuntu’s **Settings → Notifications** and **Do Not Disturb**.

### Custom reminders

Keep the window open or minimized for individual time and place reminders. Choose **Dismiss** or **Snooze** (10 minutes by default). Time reminders that become due outside the chosen days or hours wait until the next active period. Place reminders require a current match. Individual reminders stop at the end time to leave the final slot for the summary.

## Trash and recovery

![Trash showing the next cleanup date and per-task recovery controls](docs/screenshots/trash.png)

1. Select the bin beside a task and confirm **Move to Trash**. The task leaves active views, statistics, ordinary exports and reminders.
2. Open **Trash** to search or filter deleted tasks. **Restore** returns a task with its status, deadline, checklist, files and history. Both actions require edit access to the project.
3. Choose **Delete permanently** and confirm to remove a task immediately. Existing backups stay untouched.

> [!IMPORTANT]
> Each task expires **30 elapsed days after deletion** by default. An administrator can change **Trash → Retention** for future deletions. Startup and daily checks remove expired items. An offline computer catches up on the next run. Restore before expiry.

Select rows for **Restore** or **Delete selected**. **Empty Trash** includes every editable deleted task, even those hidden by search. Permanent deletion requires confirmation. [Review the confirmation](docs/screenshots/delete.png) or [see the restore result](docs/screenshots/restored.png).

## Views and search

**Today** includes overdue pending work, tasks due today and today's completions. **Upcoming** and **Overdue** show open tasks by local deadline. **Completed** is the archive. **Following** finds tasks you own, watch or are mentioned in. **All tasks** provides the full list visible to your profile. Header counts apply to the selected group before search and status filtering.

Search notes, titles, tags, comments, people and checklist text. Combine keywords and filters such as `#work priority:high`, `project:"Design team"`, `folder:Clients`, `section:Review`, `color:Blue`, `due:2026-12-24` or `owner:Lee`. Click the bookmark button to save the current scope, filter, sort and search.

| View | How to use it |
| --- | --- |
| List | Select **Manual** in the sort menu, then drag a row by its handle. Other sorts include due date, priority, title and creation order. |
| Board | Drag between To do, In progress and Done. Moving to Done completes the task. |
| Week and Month | Navigate periods with the arrows. Click a date or the weekly plus button to choose manual entry or batch import. Manual entry uses the selected date. Imported rows use their own deadlines. Click a card to edit its start and duration. Drag a card to another date to move the block and its time reminder. Switching from Today opens the full calendar. |

![Chay Planner board](docs/screenshots/board.png)

### Places and focus

Place reminders match the exact name of the connected Wi-Fi network or the place entered with **Check in**. Wi-Fi detection is opt-in and checks NetworkManager's local cache about every 30 seconds. A manual check-in takes precedence until you clear it. These are named-place triggers without GPS or a geocoding service.

Use **Set today’s priority** for a daily planning prompt. **Focus** offers adjustable focus and break timers, pause, resume and reset. Timers run in the app. Review completion counts, daily streaks, habit progress and today's completed focus sessions there. Habit counts group occurrences by project and title.

### Profiles and privacy

The initial workspace is a single-user administrator named Me. In **Access & roles**, set up an administrator password first, then create local profiles. Sign in on launch or use **Switch**. Use the same profile names in Owner, Watchers, and @mentions. Assignments and conversations are local to this workspace. There is no email delivery or network sync.

- **Read** can view and export visible tasks.
- **Edit** can also create, update, reorder, complete and delete tasks. Moving between projects requires edit permission in both.
- **Admin** can manage profiles, see all projects, import, back up and restore data.
- Override the default role with Read, Edit or Hidden for specific project names. Overrides apply to that project name across folders.

These are application-level controls on one Linux account. Anyone with direct access to the JSON files can read or alter them. Use separate OS accounts for filesystem isolation. Keep a secure copy of your administrator password.

### Preferences and shortcuts

Use the settings button for light or dark mode, accent color, compact rows, parsing, planning prompts and Wi-Fi detection.

![Compact view with dark mode and blue accent](docs/screenshots/compact.png)

| Keys | Action |
| --- | --- |
| Ctrl+B | Open or close the sidebar |
| Ctrl+N | Focus quick add |
| Ctrl+Shift+N | Open detailed editor |
| Ctrl+D | Dictate a title |
| Ctrl+F | Search |
| Ctrl+1 through Ctrl+4 | List, board, week, month |
| Ctrl+Q | Quit |

## Data, import and backups

### Import a batch

CSV color and priority names ignore case and surrounding spaces. Red and Pink map to Rose, Orange and Yellow to Amber, Green to Teal and Purple to Violet. Leave a color blank for Teal. Priorities are High, Medium (default) and Low.

1. Choose **Download CSV template** under **Add new task** or **Import & export**. The template is included in the app and works offline.
2. Keep the header and replace both examples with your own tasks, one per row. Only `title` is required. Use `YYYY-MM-DD` for `due`, `HH:MM` for `deadline_time`, and `High`, `Medium` or `Low` for priority.
3. Save as a comma-separated UTF-8 CSV. Choose **Import tasks**, select the file, review the count and sample titles, then confirm once. An invalid row stops the batch before any tasks are added.
4. Export CSV from this same screen to reuse the format. Import appends copies, so importing a file twice creates duplicates. Only administrators can import.

### Local storage

The data directory is `~/.local/share/chay-planner/`. The app reads `tasks.json` on startup, creates an empty list when needed, and saves changes atomically. `workspace.json` holds the shared schedule, sidebar and reminder preferences, salted password hashes, saved searches, plans and alert state. Close the app before manually editing or restoring either file.

On upgrade, Chay Planner saves the original task file as `before-upgrade-*.json` before adding missing IDs, deadlines or Trash fields. Undated legacy pending tasks display **Set deadline**. Assign a date to include them in deadline summaries. Completed tasks without dates use their completion date. Existing dates and IDs are preserved. If the current list is missing, the app checks `~/.local/share/chay-to-do/tasks.json` followed by `~/.local/share/dayleaf/tasks.json`. It leaves those originals untouched. An existing empty list takes precedence.

If task data is malformed, the app preserves the original bytes in `tasks.corrupt-*.json` and starts an empty list. A failed backup leaves the original file untouched.

**Import & export** offers three formats. Export covers visible tasks outside Trash, including completed tasks. Import appends new copies. Restore replaces the list from JSON. Both save a `before-import-*.json` copy of any existing tasks first.

| Format | Contents |
| --- | --- |
| JSON | Full task records including embedded attachments, recurrence, comments and activity |
| CSV | Titles, status, scheduling fields, project grouping, tags, owner, priority, color, notes and timestamps. A title column is required. |
| Markdown | Task checkboxes and indented steps using `- [ ]` and `- [x]` |

**Back up now** saves a local task snapshot including Trash. Import and restore skip Trash entries that have already expired. For a complete workspace backup including accounts, close the app and copy the entire data directory to secure storage. `sudo apt remove chay-planner` and package purging preserve personal data. To remove it permanently, delete the data directory and any earlier lists you no longer need.

## Build and test

From a checkout of this version, run

```sh
./build.sh
dpkg-deb --info dist/chay-planner_2.5.4-1_all.deb
dpkg-deb --contents dist/chay-planner_2.5.4-1_all.deb
sudo apt install ./dist/chay-planner_2.5.4-1_all.deb
```

The [build script](build.sh) stages the [package metadata](package/DEBIAN/control), executable, modules, theme, graphics, [desktop entry](package/usr/share/applications/chay-planner.desktop), [login entry](package/etc/xdg/autostart/chay-planner-reminders.desktop) and icon. It runs `dpkg-deb --build --root-owner-group -Zxz` without root privileges. The [repository](https://github.com/cdasadiya/chay-planner) excludes generated packages.

Run the automated suite from the repository root in a graphical session. GTK tests skip when there is no display. Use `xvfb-run -a` before `/usr/bin/python3` for headless testing with `xvfb` and `xauth` installed.

```sh
PYTHONPATH=package/usr/share/chay-planner /usr/bin/python3 -B -m unittest discover -s tests -v
desktop-file-validate package/usr/share/applications/chay-planner.desktop
desktop-file-validate package/etc/xdg/autostart/chay-planner-reminders.desktop
```

The [Ubuntu GNOME workflow](.github/workflows/ubuntu-gnome.yml) installs the Debian package on Ubuntu 24.04, starts GNOME Shell on a virtual X11 display, checks scheduled delivery through the GNOME notification service and resizes the running app. It then runs the GTK regression suite in a separate virtual display. These checks do not cover Wayland, physical displays or lock-screen policy.

To exercise short and portrait displays locally with the optional `xvfb` and `xauth` packages, run the following from the repository root.

```bash
export PYTHONPATH="$PWD/package/usr/share/chay-planner"
xvfb-run -a -s '-screen 0 800x600x24' /usr/bin/python3 -m unittest discover -s tests -v
xvfb-run -a -s '-screen 0 768x1024x24' /usr/bin/python3 -m unittest discover -s tests -v
```

The validator is part of `desktop-file-utils`. Tests use disposable task files. The [scheduler tests](tests/test_maintenance.py) simulate each minute of a day, delivery failures, restarts, quiet hours, leap days, missed months and the year boundary. No system clock changes are needed.

<details>
<summary>Source and package layout</summary>

```text
build.sh
docs/                                      Screenshots
tests/                                     Model, GTK, storage and scheduling tests
package/
├── DEBIAN/control                         Package metadata and dependencies
├── etc/xdg/autostart/chay-planner-reminders.desktop
└── usr/
    ├── bin/chay-planner                   Link to the GTK launcher
    └── share/
        ├── applications/chay-planner.desktop
        ├── icons/hicolor/scalable/apps/chay-planner.svg
        └── chay-planner/
            ├── chay_planner.py            Dashboard and application lifecycle
            ├── inbox.py                   Profile delivery history and filtering
            ├── maintenance.py             Scheduled notifications and cleanup
            ├── notifications.py           Delivery schedule and personal alerts
            ├── notification_ui.py         Notification settings and preview
            ├── tasks.py                   Model, quick add, search and JSON store
            ├── planner.py                 Workspace, roles and task operations
            ├── editor.py
            ├── views.py
            ├── tools_ui.py
            ├── widgets.py
            ├── audio.py
            ├── transfer.py
            ├── style.css
            └── valley.svg
```

</details>

### Manual checks

- [ ] Add and edit a task, toggle completion, search and filter. Restart and verify the status, due time and notes.
- [ ] Cancel a deletion, then move a task to Trash. Restore it and check its attachments. Trash it again and confirm permanent deletion.
- [ ] Test retention just before and at 30 elapsed days using disposable tasks.
- [ ] Toggle the sidebar with its icon and Ctrl+B. Try the collapsed group menus. Restart and verify the layout for each profile.
- [ ] Use Send test, change days and hours and verify the preview. Check Cancel, Save and Restore defaults. Try muted task and timer alerts.
- [ ] Allow desktop banners, leave a pending task and close the window. Check the next scheduled summary and the final alert. Complete all tasks and verify silence.
- [ ] Drag rows, move a board card and reschedule a calendar block. Restart and check dates, order and status.
- [ ] Complete a habit twice after reopening the first occurrence. Verify only one next occurrence.
- [ ] Test reminders, snoozing and a saved place. Verify voice capture on a system with a microphone.
- [ ] Switch profiles and check project permissions. Export and restore a JSON backup with an attachment.
- [ ] In a disposable home directory, test an upgrade and corrupt JSON recovery. Verify the original bytes are preserved.
