# Chay Planner

Chay Planner is an offline task dashboard for Ubuntu and Debian desktops. It uses Python 3 and GTK 3, with a plain JSON file for each user.

![Chay Planner dashboard with example tasks](docs/dashboard.png)

## Install and launch

If you have the Debian package, run these commands in its directory.

```sh
sudo apt install ./chay-planner_1.1.0-1_all.deb
chay-planner
```

You can also open **Chay Planner** from the applications menu. Run the app as your regular user.

APT can install the dependencies from the standard Ubuntu or Debian repositories. For a disconnected installation, Python 3.8+, `python3-gi`, `gir1.2-gtk-3.0` (GTK 3.24+) and `librsvg2-common` must already be installed or available locally. Once installed, the app requires no network access.

### Upgrading from an earlier build

Close the old application before installing Chay Planner. APT replaces the previous package and removes its launcher. Chay Planner uses the first existing list in this order.

1. `~/.local/share/chay-planner/tasks.json` (current)
2. `~/.local/share/chay-to-do/tasks.json` (interim Chay To Do build)
3. `~/.local/share/dayleaf/tasks.json` (Dayleaf)

Chay Planner copies earlier tasks into its own file and leaves the originals intact. An existing list always takes precedence over the next one, even if it is empty. If none exists, the app creates an empty list.

## Using the dashboard

- **Today** includes tasks created today, tasks completed today and unfinished tasks from earlier dates. Pick **All dates** from the Today menu to search earlier completions.
- Enter a title and press Enter or click **Add task**. Use the checkbox to complete or reopen a task, the pencil to edit it and the trash button to delete it after confirmation.
- Search titles and combine the search with **All**, **Pending** or **Completed**. Counts reflect the full date range you selected. Sort by newest first, oldest first or title.
- Hover over a timestamp to see the full creation date. Use **Ctrl+N** for a new task, **Ctrl+F** to search and **Ctrl+Q** to quit.

## Local data and recovery

The app stores titles, completion states and local creation and completion timestamps in `~/.local/share/chay-planner/tasks.json`. It saves each change by writing a temporary file and then atomically replacing the previous file. Only one session can write to the directory at a time.

If the JSON is unreadable due to invalid encoding, syntax or task records, the app copies the original bytes to a unique `tasks.corrupt-*.json` file in the Chay Planner directory, shows the backup path and starts with an empty list. Close the app before restoring a repaired copy. Save any new tasks separately first.

To uninstall, run `sudo apt remove chay-planner`. Package removal and purging preserve personal files. To erase all task data yourself, close the app and delete the Chay Planner data directory and any earlier task files you no longer need. If you keep an earlier file and delete the current one, the next launch will import the earlier tasks again.

## Build from source

To get a copy of the repository, run

```sh
git clone https://github.com/cdasadiya/chay-planner.git
cd chay-planner
```

From the repository root, run

```sh
./build.sh
dpkg-deb --info dist/chay-planner_1.1.0-1_all.deb
dpkg-deb --contents dist/chay-planner_1.1.0-1_all.deb
sudo apt install ./dist/chay-planner_1.1.0-1_all.deb
chay-planner
```

The [build script](build.sh) stages the tracked package files with their required permissions and runs `dpkg-deb --build --root-owner-group -Zxz`. The package includes the [control file](package/DEBIAN/control), launcher in `/usr/bin`, [desktop entry](package/usr/share/applications/chay-planner.desktop), icon and [application files](package/usr/share/chay-planner). Building requires no root privileges.

## Tests

Run the tests in a graphical session with the runtime dependencies installed. Tests use temporary data. GTK tests skip when no display is available.

```sh
PYTHONPATH=package/usr/share/chay-planner /usr/bin/python3 -B -m unittest discover -s tests -v
desktop-file-validate package/usr/share/applications/chay-planner.desktop
```

The optional desktop entry validator comes from `desktop-file-utils`. For headless GUI testing, use `xvfb-run -a` before `/usr/bin/python3` in the test command with `xvfb` and `xauth` installed.

### Manual checks

- [ ] Add two tasks. Edit one title and verify its creation timestamp stays the same.
- [ ] Complete and reopen a task. Check both counts and each status filter.
- [ ] Search for part of a title using different capitalization. Try sorting the results.
- [ ] Cancel a deletion, then confirm it. Restart the app and verify the remaining tasks.
- [ ] In a disposable home directory, try a valid Dayleaf list and verify that it imports once. Clear the new list, restart and verify it remains empty.
- [ ] In the same disposable home, close the app and replace the new JSON with invalid text. Relaunch and verify the backup contains the original bytes and the new list is empty.
