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

D-Bus names:

| Name | Owner | Object path and interface |
|---|---|---|
| `io.github.JuanGabrielCarvajal.Encore.Service` | History service | `/io/github/JuanGabrielCarvajal/Encore/History`, `io.github.JuanGabrielCarvajal.Encore.History` |
| `io.github.JuanGabrielCarvajal.Encore` | Popup application (GApplication) | `/io/github/JuanGabrielCarvajal/Encore`, `org.freedesktop.Application` |
| `org.gnome.Shell` | GNOME Shell extension | `/io/github/JuanGabrielCarvajal/Encore/Shell`, `io.github.JuanGabrielCarvajal.Encore.Shell` |

## Milestones

| Milestone | Status |
|---|---|
| Phase 0: Project setup | Done |
| Phase 1: History service | Done |
| Phase 2: Clipboard capture | Done |
| Phase 3: Popup window (first usable release) | Done |
| Phase 4: Feature completion | In progress |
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
- Excluded applications: implemented in phase 4. Pause option: deferred.

### Phase 3: Popup window (done)

- Global keyboard shortcut to open the popup, Ctrl+Shift+V by default, stored in
  the extension's GSettings so that it can be changed without restarting the session.
  Implemented.
- Popup placed next to the pointer and focused by the extension. Implemented.
- Incremental search; navigation with arrow keys, Enter to paste, Escape to close.
  Implemented.
- Paste into the previously focused application, simulated with Shift+Insert, which
  terminals also accept and which does not trigger the default shortcut. Implemented.
- Pin and delete entries from the popup; paste as plain text. Implemented.
- The extension owns the clipboard while pasting, so that the content remains
  available after the popup hides. HTML entries are pasted as text, because a
  GNOME Shell clipboard source offers a single format. Implemented.
- On-demand start of the service and the popup through D-Bus activation; the popup
  application stays resident after its first use. Implemented.
- Start with the user session and restart after failures (systemd user service).
  Deferred to packaging in phase 5.

### Phase 4: Feature completion (in progress)

- Paste HTML entries with their formatting, through a clipboard source in the
  extension that offers several formats.
- Image thumbnails and a preview pane.
- Group management, entry editing and notes in the user interface.
- Quick paste with Ctrl+1 through Ctrl+9, with the numbers shown in the list. Implemented.
- Text transformations: upper case, lower case, trimming.
- Preferences window: keyboard shortcut (with a shortcut recorder), history
  limits and excluded applications, applied without restarting. Implemented.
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
