// SPDX-License-Identifier: GPL-3.0-or-later

/**
 * Unit tests for extension/clipboard.js. Run with: gjs -m tests/extension/test_clipboard.js
 */

import System from 'system';

import {classify, parseFileList, pasteFormat} from '../../extension/clipboard.js';

let failures = 0;

/**
 * Compare two values by their JSON representation and record the result.
 */
function check(name, actual, expected) {
    const a = JSON.stringify(actual);
    const e = JSON.stringify(expected);
    if (a === e) {
        print(`ok   ${name}`);
    } else {
        failures++;
        print(`FAIL ${name}\n     expected ${e}\n     actual   ${a}`);
    }
}

check('no mime types', classify([]), null);
check('null mime types', classify(null), null);
check('plain text', classify(['text/plain;charset=utf-8', 'UTF8_STRING']), {kind: 'text', mime: 'text/plain'});
check('legacy text target', classify(['STRING']), {kind: 'text', mime: 'text/plain'});
check('text with html', classify(['text/html', 'text/plain']), {kind: 'html', mime: 'text/html'});
check('image only', classify(['image/png', 'image/bmp']), {kind: 'image', mime: 'image/png'});
check('image with text prefers text', classify(['image/png', 'text/plain']), {kind: 'text', mime: 'text/plain'});
check('nautilus files', classify(['x-special/gnome-copied-files', 'text/uri-list', 'text/plain']),
    {kind: 'files', mime: 'text/uri-list'});
check('gnome copied files only', classify(['x-special/gnome-copied-files']),
    {kind: 'files', mime: 'x-special/gnome-copied-files'});
check('password manager hint', classify(['text/plain', 'x-kde-passwordManagerHint']), null);
check('unsupported only', classify(['application/x-custom']), null);

check('uri list', parseFileList('# comment\r\nfile:///a.txt\r\nfile:///b%20c.txt\r\n', 'text/uri-list'),
    'file:///a.txt\nfile:///b%20c.txt');
check('gnome copied files', parseFileList('copy\nfile:///a.txt\nfile:///b.txt', 'x-special/gnome-copied-files'),
    'file:///a.txt\nfile:///b.txt');
check('empty list', parseFileList('', 'text/uri-list'), '');

check('paste text', pasteFormat('text', 'hola', 'text/plain', false), {text: 'hola'});
check('paste html as text', pasteFormat('html', 'bold', 'text/html', false), {text: 'bold'});
check('paste empty text', pasteFormat('text', '', 'text/plain', false), null);
check('paste image', pasteFormat('image', '', 'image/png', false), {mime: 'image/png'});
check('paste image as plain text', pasteFormat('image', '', 'image/png', true), null);
check('paste files', pasteFormat('files', 'file:///a\nfile:///b', 'text/uri-list', false), {mime: 'text/uri-list'});
check('paste files as plain text', pasteFormat('files', 'file:///a\nfile:///b', 'text/uri-list', true),
    {text: 'file:///a\nfile:///b'});

if (failures > 0) {
    print(`${failures} test(s) failed`);
    System.exit(1);
}
