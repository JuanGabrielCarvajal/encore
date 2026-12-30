# Encore

Encore is a clipboard manager for GNOME on Wayland. It keeps a searchable
history of copied content and is operated primarily from the keyboard. Its
feature set is modeled on [Ditto](https://ditto-cp.sourceforge.io/) for Windows.

[Versión en español](README.es.md)

## Status

Encore is in early development (version 0.1). The history service, the
command-line client, clipboard capture and the popup window are functional. See the [roadmap](docs/ROADMAP.md).

## Design

On Wayland, regular applications cannot read the clipboard in the background,
register global shortcuts or send input to other windows. Encore therefore
delegates these tasks to a GNOME Shell extension, which communicates with a
history service over D-Bus:

```
GNOME Shell extension  --D-Bus-->  Encore service  <--D-Bus--  popup window, CLI
(clipboard monitoring,             (SQLite history, search,
 shortcut, paste)                   pinned items, groups)
```

## Features

Implemented:

- Persistent history of text, HTML, images and file lists.
- Substring search that ignores case and diacritics.
- Deduplication: copying existing content moves it to the top of the history.
- Pinned items, groups and notes.
- Retention limits by item count and age.
- History database readable only by the owning user.
- Command-line client.
- Automatic capture through a GNOME Shell extension, excluding content marked
  as sensitive by password managers.

- Popup window opened with Ctrl+Shift+V, with incremental search, keyboard
  navigation and paste into the previously focused application.

- Quick paste with Ctrl+1 to Ctrl+9.
- Preferences: keyboard shortcut, history limits and excluded applications.

Planned: image previews, pasting HTML with formatting, group management and
translations.

## Usage

Press Ctrl+Shift+V to open the popup. Type to filter the history.

| Key | Action |
|---|---|
| Up, Down, Page Up, Page Down | Select an entry |
| Enter, or a click | Paste the selected entry |
| Ctrl+1 to Ctrl+9 | Paste the entry with that number |
| Shift+Enter | Paste as plain text |
| Ctrl+P | Pin or unpin the selected entry |
| Shift+Delete | Delete the selected entry |
| Ctrl+, | Open the preferences |
| Escape | Close the popup |

Entries are pasted with Shift+Insert. HTML entries are currently pasted as text. In terminals, where Ctrl+Shift+V is the
usual paste shortcut, Shift+Insert pastes as well.

The preferences, opened with the button next to the search field, with
Ctrl+, or with `encore preferences`, set the keyboard shortcut, the history
limits and the applications whose copied content is not saved.

## Development

Requirements: Python 3.11 or later, PyGObject and SQLite 3.34 or later with
FTS5. On Ubuntu:

```bash
sudo apt install python3-gi
```

Running from the source tree:

```bash
export PYTHONPATH=src
python3 -m encore daemon &
echo "example" | python3 -m encore add
python3 -m encore list
python3 -m encore search exam
python3 -m encore --help
```

Installing a development build for the current user (command launcher, D-Bus
activation and GNOME Shell extension). A new session is required to load the
extension:

```bash
tools/dev-install.sh
tools/dev-install.sh uninstall
```

Running the tests (the extension tests require `gjs`):

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Data locations

| Data | Location |
|---|---|
| History | `~/.local/share/encore/history.db` |
| Settings | `~/.config/encore/settings.json` |

## License

Encore is free software distributed under the
[GNU General Public License, version 3 or later](LICENSE).
