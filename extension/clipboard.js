// SPDX-License-Identifier: GPL-3.0-or-later

/**
 * Selection of the clipboard format to capture.
 *
 * This module has no GNOME Shell dependencies so that it can be tested with gjs.
 */

/** Mime types that password managers use to mark content as confidential. */
export const SENSITIVE_MIMETYPES = Object.freeze(['x-kde-passwordManagerHint']);

const FILE_MIMETYPES = Object.freeze(['text/uri-list', 'x-special/gnome-copied-files']);
const IMAGE_MIMETYPES = Object.freeze(['image/png', 'image/jpeg', 'image/webp', 'image/gif', 'image/bmp']);
const TEXT_MIMETYPES = Object.freeze([
    'text/plain;charset=utf-8',
    'UTF8_STRING',
    'text/plain',
    'STRING',
    'TEXT',
]);
const HTML_MIMETYPE = 'text/html';

/**
 * Decide which representation of the clipboard content to store.
 *
 * File lists take precedence over everything else, images are captured only
 * when no text is offered, and text accompanied by HTML is stored as HTML.
 *
 * @param {string[]|null} mimetypes Mime types offered by the clipboard owner.
 * @returns {{kind: string, mime: string}|null} The kind of history entry and the
 *     mime type to request, or null if the content must not be captured.
 */
export function classify(mimetypes) {
    if (!mimetypes || mimetypes.length === 0)
        return null;

    const offered = new Set(mimetypes);
    if (SENSITIVE_MIMETYPES.some(m => offered.has(m)))
        return null;

    const fileMime = FILE_MIMETYPES.find(m => offered.has(m));
    if (fileMime)
        return {kind: 'files', mime: fileMime};

    const hasText = TEXT_MIMETYPES.some(m => offered.has(m));
    const imageMime = IMAGE_MIMETYPES.find(m => offered.has(m));
    if (imageMime && !hasText)
        return {kind: 'image', mime: imageMime};

    if (hasText && offered.has(HTML_MIMETYPE))
        return {kind: 'html', mime: HTML_MIMETYPE};

    if (hasText)
        return {kind: 'text', mime: 'text/plain'};

    return null;
}

/**
 * Convert a file list from the clipboard into newline-separated URIs.
 *
 * @param {string} raw Content of the clipboard in the given mime type.
 * @param {string} mime Either "text/uri-list" or "x-special/gnome-copied-files".
 * @returns {string} The URIs, one per line.
 */
export function parseFileList(raw, mime) {
    let lines = raw.split(/\r?\n/).map(line => line.trim());
    if (mime === 'x-special/gnome-copied-files')
        lines = lines.slice(1);
    else
        lines = lines.filter(line => !line.startsWith('#'));
    return lines.filter(line => line.length > 0).join('\n');
}
