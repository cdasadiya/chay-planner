# Chay Planner · desktop architecture

The GTK client and login helper share a private directory under the Linux home directory. No database, remote API, secrets, environment file or web server is required.

```mermaid
flowchart LR
  GTK[GTK dashboard] --> Workspace --> Store --> JSON[(Local JSON)]
  XDG[Desktop login] --> Helper
  GTK --> Helper
  Helper --> JSON
  Helper --> DBus[Session D-Bus] --> Banners
```

## Profiles and task lifecycle

```mermaid
flowchart TD
  Open --> Profiles{Profiles configured?}
  Profiles -->|No| Me[Default workspace]
  Profiles -->|Yes| Login[Local password verification]
  Login -->|Success| Role[Apply project permissions]
  Login -->|Failure| Login
  Role --> Visible[Visible tasks]
  Me --> Visible
```

```mermaid
stateDiagram-v2
  [*] --> Pending
  Pending --> Completed
  Completed --> Pending: Reopen
  Completed --> NextPending: Create recurring successor
  Pending --> Trash
  Completed --> Trash
  Trash --> Restored: Recover prior status
  Trash --> [*]: Purge
```

## Deletion, restore and cleanup

```mermaid
flowchart LR
  Edit[Check edit access] --> Confirm --> Stamp[Record deletion time, actor and retention]
  Stamp --> Trash --> Recheck[Check access and expiry]
  Recheck --> Restore[Restore task and nested data]
  Recheck --> Yes[Confirm permanent removal] --> Remove
```

```mermaid
flowchart LR
  Check[Startup or daily check] --> Lock{Writer available?}
  Lock -->|Yes| Scan[Compare elapsed time per deletion]
  Lock -->|No| Later[Active writer handles cleanup]
  Scan --> Expired{Any expired?}
  Expired -->|Yes| Write[Atomically replace task list]
  Expired -->|No| Keep[Keep file]
```

## Background worker and delivery

```mermaid
flowchart LR
  Start[Login or app launch] --> Lock[Single helper lock]
  Lock --> Poll[Load current schedule]
  Poll --> Check[Check cleanup and delivery slots]
  Check --> Sleep[Wait 15 seconds] --> Poll
```

```mermaid
flowchart TD
  Slot[Profile time or shared slot] --> Seen{Already delivered?}
  Seen -->|No| Filter[Apply access, status, mute and date filters]
  Filter --> Save[Store eligible IDs for enabled inbox]
  Save --> Banner{Desktop enabled and tasks pending?}
  Banner -->|Yes| Send[D-Bus notification]
  Send -->|Failure| Retry[Recheck within scheduled minute]
  Send -->|Success| Record[Record delivery]
  Banner -->|No| Record
```

## Deployment and recovery

1. Close the window and stop the old login helper before upgrading. Back up the entire private directory including attachments and workspace settings. Keep the old package with this snapshot.
2. Follow the [install instructions](../README.md#install-or-upgrade). Log out and back in to reload XDG autostart. Run as a regular user. The app loads legacy JSON locally. No schema command is needed.
3. Check pending counts, legacy undated tasks, Trash expiry and shared schedules. Use **Send test**, then verify a real scheduled alert with the window closed. Check system notification settings, session D-Bus and Do Not Disturb if missing.
4. Roll back with both processes stopped. Preserve current data separately, reinstall the previous package with APT using its local path and the --allow-downgrades option, then restore its matching snapshot before login. Older readers may reject new fields. Reconcile later edits separately.

Local profiles cannot protect files from the Linux account that owns them. Limit filesystem access and encrypt backups. Removal preserves home data. Purging a task leaves independent snapshots intact. A damaged inbox may block summaries. Stop both processes, preserve the file for diagnosis and move it aside before restarting. This resets history and deduplication.

This offline build has no Chrome subscription, service worker, PWA or push gateway. Banners depend on the logged-in desktop. Sleeping through a scheduled minute skips it. A crash between sending and recording can repeat a banner. The dashboard supports 768×1024 portrait and 800×600 landscape displays at standard text scale. Collapse the sidebar with Ctrl+B for more space.

## Contributing

Use an isolated test home and the [build and test guide](../README.md#build-and-test). Include regression coverage, synthetic screenshots for UI changes, migration notes and a rollback plan in your PR. Keep private user files out of fixtures.
