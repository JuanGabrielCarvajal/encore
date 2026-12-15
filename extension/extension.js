// SPDX-License-Identifier: GPL-3.0-or-later

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {classify, parseFileList, pasteFormat} from './clipboard.js';

const APP_ID = 'io.github.JuanGabrielCarvajal.Encore';
const APP_PATH = '/io/github/JuanGabrielCarvajal/Encore';
const SERVICE_NAME = `${APP_ID}.Service`;
const HISTORY_PATH = '/io/github/JuanGabrielCarvajal/Encore/History';
const HISTORY_INTERFACE = `${APP_ID}.History`;
const SHELL_PATH = '/io/github/JuanGabrielCarvajal/Encore/Shell';
const SHORTCUT_KEY = 'toggle-popup';
const PASTE_DELAY_MS = 120;

const SHELL_INTERFACE_XML = `
<node>
  <interface name="${APP_ID}.Shell">
    <method name="Paste">
      <arg direction="in" name="id" type="x"/>
      <arg direction="in" name="plain" type="b"/>
    </method>
  </interface>
</node>`;

/**
 * Integrates Encore with GNOME Shell.
 *
 * The extension forwards clipboard changes to the history service, opens the
 * popup with a configurable keyboard shortcut, places the popup next to the
 * pointer, and pastes history entries into the previously focused window on
 * request of the popup through the ``Paste`` D-Bus method.
 *
 * The extension, not the popup, owns the clipboard when an entry is pasted, so
 * that the content stays available regardless of the popup process.
 */
export default class EncoreExtension extends Extension {
    enable() {
        this._clipboard = St.Clipboard.get_default();
        this._cancellable = new Gio.Cancellable();
        this._settings = this.getSettings();
        this._serial = 0;
        this._errorReported = false;
        this._previousWindow = null;
        this._previousWindowUnmanagedId = 0;
        this._pasteTimeoutId = 0;
        this._settingClipboard = false;

        this._selection = global.display.get_selection();
        this._ownerChangedId = this._selection.connect('owner-changed', (_selection, type) => {
            if (type === Meta.SelectionType.SELECTION_CLIPBOARD && !this._settingClipboard)
                this._capture().catch(error => this._reportError(error));
        });

        this._windowCreatedId = global.display.connect('window-created',
            (_display, window) => this._onWindowCreated(window));

        Main.wm.addKeybinding(SHORTCUT_KEY, this._settings, Meta.KeyBindingFlags.NONE,
            Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW, () => this._togglePopup());

        const seat = Clutter.get_default_backend().get_default_seat();
        this._keyboard = seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);

        this._dbusObject = Gio.DBusExportedObject.wrapJSObject(SHELL_INTERFACE_XML, {
            Paste: (id, plain) => {
                this._paste(id, plain).catch(error => this._reportError(error));
            },
        });
        this._dbusObject.export(Gio.DBus.session, SHELL_PATH);
    }

    disable() {
        this._dbusObject?.unexport();
        this._dbusObject = null;

        Main.wm.removeKeybinding(SHORTCUT_KEY);

        if (this._windowCreatedId)
            global.display.disconnect(this._windowCreatedId);
        this._windowCreatedId = 0;

        if (this._selection && this._ownerChangedId)
            this._selection.disconnect(this._ownerChangedId);
        this._selection = null;
        this._ownerChangedId = 0;

        if (this._pasteTimeoutId)
            GLib.source_remove(this._pasteTimeoutId);
        this._pasteTimeoutId = 0;

        this._setPreviousWindow(null);
        this._keyboard?.run_dispose();
        this._keyboard = null;
        this._cancellable?.cancel();
        this._cancellable = null;
        this._clipboard = null;
        this._settings = null;
    }

    /**
     * @param {Meta.Window|null} window
     * @returns {boolean} Whether the window belongs to the Encore popup.
     */
    _isPopup(window) {
        return window !== null && window !== undefined &&
            (window.get_gtk_application_id() === APP_ID || window.get_wm_class() === APP_ID);
    }

    /**
     * Remember the window that receives the paste, forgetting it if it closes.
     *
     * @param {Meta.Window|null} window
     */
    _setPreviousWindow(window) {
        if (this._previousWindow && this._previousWindowUnmanagedId)
            this._previousWindow.disconnect(this._previousWindowUnmanagedId);
        this._previousWindow = window;
        this._previousWindowUnmanagedId = window
            ? window.connect('unmanaged', () => {
                this._previousWindow = null;
                this._previousWindowUnmanagedId = 0;
            })
            : 0;
    }

    /**
     * Ask the Encore application to open or close the popup. The application
     * is started through D-Bus activation if it is not running.
     */
    _togglePopup() {
        const focused = global.display.focus_window;
        if (focused && !this._isPopup(focused))
            this._setPreviousWindow(focused);

        Gio.DBus.session.call(
            APP_ID, APP_PATH, 'org.freedesktop.Application', 'ActivateAction',
            new GLib.Variant('(sava{sv})', ['toggle', [], {}]),
            null, Gio.DBusCallFlags.NONE, -1, this._cancellable,
            (connection, result) => {
                try {
                    connection.call_finish(result);
                } catch (error) {
                    this._reportError(error);
                }
            });
    }

    /**
     * Place each new popup window next to the pointer and give it focus once
     * its first frame has been drawn.
     *
     * @param {Meta.Window} window
     */
    _onWindowCreated(window) {
        const actor = window.get_compositor_private();
        if (!actor)
            return;
        const id = actor.connect('first-frame', () => {
            actor.disconnect(id);
            if (this._isPopup(window))
                this._placePopup(window);
        });
    }

    /**
     * @param {Meta.Window} window
     */
    _placePopup(window) {
        const [pointerX, pointerY] = global.get_pointer();
        const area = window.get_work_area_for_monitor(global.display.get_current_monitor());
        const frame = window.get_frame_rect();
        const x = Math.max(area.x, Math.min(pointerX, area.x + area.width - frame.width));
        const y = Math.max(area.y, Math.min(pointerY, area.y + area.height - frame.height));
        window.make_above();
        window.move_frame(true, x, y);
        Main.activateWindow(window);
    }

    /**
     * Place a history entry on the clipboard, move it to the top of the
     * history, focus the window that was active before the popup opened and
     * send Shift+Insert to it. Shift+Insert is used instead of Ctrl+V because
     * terminals accept it and it does not collide with the default shortcut.
     *
     * @param {number} id Identifier of the history entry.
     * @param {boolean} plain Whether to paste only plain text.
     */
    async _paste(id, plain) {
        const cancellable = this._cancellable;
        const kind = await this._entryKind(id, cancellable);
        const content = await this._callHistory('GetContent', new GLib.Variant('(x)', [id]), '(says)', cancellable);
        const [text, data, mime] = content.deepUnpack();
        const format = pasteFormat(kind, text, mime, plain);
        if (!format || cancellable.is_cancelled())
            return;

        this._settingClipboard = true;
        try {
            if ('text' in format) {
                this._clipboard.set_text(St.ClipboardType.CLIPBOARD, format.text);
                this._clipboard.set_text(St.ClipboardType.PRIMARY, format.text);
            } else if (kind === 'files') {
                const uris = text.split('\n').filter(line => line.trim().length > 0);
                const list = new TextEncoder().encode(`${uris.join('\r\n')}\r\n`);
                this._clipboard.set_content(St.ClipboardType.CLIPBOARD, format.mime, new GLib.Bytes(list));
            } else {
                this._clipboard.set_content(St.ClipboardType.CLIPBOARD, format.mime, new GLib.Bytes(data));
            }
        } finally {
            this._settingClipboard = false;
        }

        this._callHistory('Touch', new GLib.Variant('(x)', [id]), '(b)', cancellable)
            .catch(error => this._reportError(error));

        if (this._previousWindow)
            Main.activateWindow(this._previousWindow);

        if (this._pasteTimeoutId)
            GLib.source_remove(this._pasteTimeoutId);
        this._pasteTimeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, PASTE_DELAY_MS, () => {
            this._pasteTimeoutId = 0;
            this._sendKeys([Clutter.KEY_Shift_L, Clutter.KEY_Insert]);
            return GLib.SOURCE_REMOVE;
        });
    }

    /**
     * Press the given keys in order, then release them in reverse order.
     *
     * @param {number[]} keyvals
     */
    _sendKeys(keyvals) {
        if (!this._keyboard)
            return;
        const time = GLib.get_monotonic_time();
        for (const keyval of keyvals)
            this._keyboard.notify_keyval(time, keyval, Clutter.KeyState.PRESSED);
        for (const keyval of [...keyvals].reverse())
            this._keyboard.notify_keyval(time, keyval, Clutter.KeyState.RELEASED);
    }

    /**
     * @param {number} id Identifier of the history entry.
     * @returns {Promise<string>} The kind of the entry.
     */
    async _entryKind(id, cancellable) {
        const reply = await this._callHistory('Get', new GLib.Variant('(x)', [id]), '((xsssbxsxt))', cancellable);
        return reply.deepUnpack()[0][1];
    }

    /**
     * Call a method of the history service.
     *
     * @returns {Promise<GLib.Variant>} The reply parameters.
     */
    _callHistory(method, parameters, replyType, cancellable) {
        return new Promise((resolve, reject) => {
            Gio.DBus.session.call(
                SERVICE_NAME, HISTORY_PATH, HISTORY_INTERFACE, method, parameters,
                new GLib.VariantType(replyType), Gio.DBusCallFlags.NONE, -1, cancellable,
                (connection, result) => {
                    try {
                        resolve(connection.call_finish(result));
                    } catch (error) {
                        reject(error);
                    }
                });
        });
    }

    /**
     * Read the current clipboard content and send it to the service.
     *
     * A newer clipboard change supersedes a capture still in progress, so
     * that the history order matches the order of the copies.
     */
    async _capture() {
        const serial = ++this._serial;
        const cancellable = this._cancellable;
        const target = classify(this._clipboard.get_mimetypes(St.ClipboardType.CLIPBOARD));
        if (!target)
            return;

        const focused = global.display.focus_window;
        const sourceApp = this._isPopup(focused)
            ? ''
            : Shell.WindowTracker.get_default().focus_app?.get_id() ?? '';
        let text = '';
        let data = new Uint8Array(0);

        switch (target.kind) {
        case 'text':
            text = await this._getText();
            break;
        case 'html':
            text = await this._getText();
            data = await this._getBytes(target.mime);
            break;
        case 'image':
            data = await this._getBytes(target.mime);
            break;
        case 'files':
            text = parseFileList(new TextDecoder().decode(await this._getBytes(target.mime)), target.mime);
            break;
        }

        if (cancellable.is_cancelled() || serial !== this._serial)
            return;
        if (!text && data.length === 0)
            return;
        if (target.kind === 'html' && !text)
            return;

        const mime = target.kind === 'files' ? 'text/uri-list' : target.mime;
        await this._addToHistory(target.kind, text, data, mime, sourceApp, cancellable);
        this._errorReported = false;
    }

    /**
     * @returns {Promise<string>} The clipboard text, or an empty string.
     */
    _getText() {
        return new Promise(resolve => {
            this._clipboard.get_text(St.ClipboardType.CLIPBOARD, (_clipboard, text) => resolve(text ?? ''));
        });
    }

    /**
     * @param {string} mime Mime type to request from the clipboard owner.
     * @returns {Promise<Uint8Array>} The raw content, or an empty array.
     */
    _getBytes(mime) {
        return new Promise(resolve => {
            this._clipboard.get_content(St.ClipboardType.CLIPBOARD, mime, (_clipboard, bytes) => {
                resolve(bytes ? bytes.toArray() : new Uint8Array(0));
            });
        });
    }

    /**
     * Call the Add method of the history service.
     *
     * @returns {Promise<void>}
     */
    async _addToHistory(kind, text, data, mime, sourceApp, cancellable) {
        const parameters = new GLib.Variant('(ssayss)', [kind, text, data, mime, sourceApp]);
        await this._callHistory('Add', parameters, '(x)', cancellable);
    }

    /**
     * Log a failure once until the next successful capture, so that an
     * unavailable service does not flood the journal.
     */
    _reportError(error) {
        if (error.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED))
            return;
        if (this._errorReported)
            return;
        this._errorReported = true;
        console.warn(`Encore: ${error.message}`);
    }
}
