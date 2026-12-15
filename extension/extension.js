// SPDX-License-Identifier: GPL-3.0-or-later

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

import {classify, parseFileList} from './clipboard.js';

const BUS_NAME = 'io.github.JuanGabrielCarvajal.Encore';
const OBJECT_PATH = '/io/github/JuanGabrielCarvajal/Encore';
const INTERFACE_NAME = 'io.github.JuanGabrielCarvajal.Encore.History';

/**
 * Forwards every clipboard change to the Encore history service.
 *
 * The service is started on demand through D-Bus activation. Only the
 * CLIPBOARD selection is captured; the PRIMARY selection is ignored.
 */
export default class EncoreExtension extends Extension {
    enable() {
        this._clipboard = St.Clipboard.get_default();
        this._cancellable = new Gio.Cancellable();
        this._serial = 0;
        this._serviceErrorReported = false;
        this._selection = global.display.get_selection();
        this._ownerChangedId = this._selection.connect('owner-changed', (_selection, type) => {
            if (type === Meta.SelectionType.SELECTION_CLIPBOARD)
                this._capture().catch(error => this._reportError(error));
        });
    }

    disable() {
        if (this._selection && this._ownerChangedId)
            this._selection.disconnect(this._ownerChangedId);
        this._cancellable?.cancel();
        this._selection = null;
        this._ownerChangedId = 0;
        this._clipboard = null;
        this._cancellable = null;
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

        const sourceApp = Shell.WindowTracker.get_default().focus_app?.get_id() ?? '';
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
        this._serviceErrorReported = false;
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
    _addToHistory(kind, text, data, mime, sourceApp, cancellable) {
        const parameters = new GLib.Variant('(ssayss)', [kind, text, data, mime, sourceApp]);
        return new Promise((resolve, reject) => {
            Gio.DBus.session.call(
                BUS_NAME, OBJECT_PATH, INTERFACE_NAME, 'Add', parameters,
                new GLib.VariantType('(x)'), Gio.DBusCallFlags.NONE, -1, cancellable,
                (connection, result) => {
                    try {
                        connection.call_finish(result);
                        resolve();
                    } catch (error) {
                        reject(error);
                    }
                });
        });
    }

    /**
     * Log a capture failure once until the next successful capture, so that
     * an unavailable service does not flood the journal.
     */
    _reportError(error) {
        if (error.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED))
            return;
        if (this._serviceErrorReported)
            return;
        this._serviceErrorReported = true;
        console.warn(`Encore: could not store clipboard content: ${error.message}`);
    }
}
