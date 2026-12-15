# Roadmap

This document describes the planned scope of Encore. The feature set is modeled
on [Ditto](https://ditto-cp.sourceforge.io/) and adapted to GNOME on Wayland.

## Architecture

| Component | Technology | Responsibility |
|---|---|---|
| History service | Python, SQLite (FTS5), D-Bus | Storage, search, pinned items, groups, retention limits |
| GNOME Shell extension | GJS | Clipboard monitoring, global shortcut, paste simulation |
| Popup window | GTK 4, libadwaita | Search and selection of history entries |
| Command-line client | Python | Scripting and diagnostics |

The extension is required because Wayland only permits the compositor to read
the clipboard in the background, register global shortcuts and send input to
other windows.

D-Bus name: `io.github.JuanGabrielCarvajal.Encore`. Interface:
`io.github.JuanGabrielCarvajal.Encore.History`.

## Milestones

| Milestone | Status |
|---|---|
| Phase 0: Project setup | Done |
| Phase 1: History service | Done |
| Phase 2: Clipboard capture | Done |
| Phase 3: Popup window (first usable release) | Planned for 0.x |
| Phase 4: Feature completion | Planned for 1.0 |
| Phase 5: Distribution | Planned for 1.0 |
| Later | Not scheduled |

### Phase 0: Project setup (done)

- Repository, GPL-3.0-or-later license and README.
- Continuous integration running the test suite.

### Phase 1: History service (done)

- SQLite schema with versioned migrations.
- Text, HTML, image and file-list entries.
- Deduplication: copying existing content moves it to the top of the history.
- Substring, case-insensitive and accent-insensitive search.
- Pinned items, notes and groups.
- Retention limits by item count and age.
- D-Bus service with a `Changed` signal.
- Command-line client.
- Unit and end-to-end tests.

### Phase 2: Clipboard capture (done)

- GNOME Shell extension that sends clipboard changes to the service. Implemented
  for GNOME 50; support for earlier versions pending verification.
- Capture of text, HTML, images and file lists. Implemented.
- Content marked as sensitive by password managers is not captured. Implemented.
- On-demand start of the service through D-Bus activation. Implemented.
- Excluded applications and a pause option. Deferred to 1.0.

### Phase 3: Popup window

- Global keyboard shortcut to open the popup.
- Incremental search; navigation with arrow keys, Enter to paste, Escape to close.
- Paste into the previously focused application.
- Pin and delete entries from the popup; paste as plain text.
- Automatic start with the user session (systemd user service).

### Phase 4: Feature completion

- Image thumbnails and a preview pane.
- Group management, entry editing and notes in the user interface.
- Quick paste with Ctrl+1 through Ctrl+9.
- Text transformations: upper case, lower case, trimming.
- Preferences window: limits, shortcut, excluded applications.
- Translations through gettext, starting with Spanish.
- Meson build, AppStream metadata, desktop entry and icon.

### Phase 5: Distribution

- GNOME Shell extension on extensions.gnome.org.
- Flathub.
- Ubuntu PPA.
- AUR and Fedora COPR (later).

### Later

- Pasting several entries at once.
- Per-entry keyboard shortcuts.
- Export and import.
- Encrypted history.
- Synchronization between computers.
- Support for X11 and desktops other than GNOME.
