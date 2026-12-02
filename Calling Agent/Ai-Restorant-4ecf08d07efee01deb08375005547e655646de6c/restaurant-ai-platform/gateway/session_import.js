import {closeSync, fsyncSync, lstatSync, mkdirSync, openSync,
    readFileSync, readdirSync, renameSync, rmSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {validTenantId} from './gateway_credentials.js';
import {acquireSessionWriter} from './session_storage.js';

function exists(path) {
    try {
        lstatSync(path);
        return true;
    } catch (error) {
        if (error.code === 'ENOENT') return false;
        throw error;
    }
}

function durableMarker(path, text) {
    const temporary = `${path}.pending`;
    rmSync(temporary, {force: true});
    const fd = openSync(temporary, 'wx', 0o600);
    try {
        writeFileSync(fd, text);
        fsyncSync(fd);
    } finally {
        closeSync(fd);
    }
    renameSync(temporary, path);
}

function copyAuth(source, target) {
    if (!lstatSync(source).isDirectory()) throw new Error('Invalid legacy directory');
    mkdirSync(target, {mode: 0o700});
    for (const name of readdirSync(source)) {
        const path = join(source, name);
        const info = lstatSync(path);
        if (!info.isFile() || info.nlink !== 1) throw new Error('Unsafe legacy authentication entry');
        const destination = join(target, name);
        const fd = openSync(destination, 'wx', 0o600);
        try {
            writeFileSync(fd, readFileSync(path));
            fsyncSync(fd);
        } finally {
            closeSync(fd);
        }
    }
    const creds = JSON.parse(readFileSync(join(target, 'creds.json'), 'utf8'));
    if (!creds?.me?.id || creds.registered === false) throw new Error('Legacy link is not registered');
}

export function importLegacySession(root, source, id, confirmedId, publish = renameSync) {
    if (!validTenantId(id) || id !== confirmedId) throw new Error('Explicit ownership confirmation required');
    const destination = join(root, String(id));
    const owner = join(root, '.legacy-import-owner');
    const prepared = join(root, '.legacy-import-prepared');
    const stage = join(root, '.legacy-import-stage');
    const release = acquireSessionWriter(root);
    try {
        if (exists(destination) || exists(join(root, `.retired-${id}`)) || exists(join(root, `.cleanup-${id}`))) {
            throw new Error('Destination unavailable');
        }
        if (!exists(owner)) durableMarker(owner, String(id));
        if (readFileSync(owner, 'utf8') !== String(id)) throw new Error('Legacy ownership already recorded');

        if (exists(prepared)) {
            // A missing stage after preparation means it was already published.
            if (!exists(stage)) throw new Error('Legacy import already consumed');
        } else {
            rmSync(stage, {recursive: true, force: true});
            mkdirSync(stage, {mode: 0o700});
            copyAuth(source, join(stage, 'auth'));
            durableMarker(prepared, String(id));
        }
        if (readFileSync(prepared, 'utf8') !== String(id) || exists(destination)) {
            throw new Error('Legacy import state inconsistent');
        }
        publish(stage, destination);
    } finally {
        release();
    }
}
