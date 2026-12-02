import {closeSync, fsyncSync, lstatSync, mkdirSync, openSync, readdirSync, rmdirSync, rmSync, unlinkSync} from 'node:fs';
import {join, resolve} from 'node:path';
import {validTenantId} from './gateway_credentials.js';

function entry(path) {
    try {
        return lstatSync(path);
    } catch (error) {
        if (error.code !== 'ENOENT') throw error;
    }
}

function directory(path) {
    const info = entry(path);
    if (info && !info.isDirectory()) throw new Error('Unsafe session directory');
    return info;
}

function verifyTree(path) {
    for (const name of readdirSync(path)) {
        const child = join(path, name);
        const info = lstatSync(child);
        if (process.platform !== 'win32' && (info.uid !== process.geteuid() || (info.mode & 0o022))) {
            throw new Error('Unsafe session entry permissions');
        }
        if (info.isDirectory()) verifyTree(child);
        else if (!info.isFile() || info.nlink !== 1) throw new Error('Unsafe session entry');
    }
}

export function sessionStorage(rootPath, remove = rmSync, verifyTenant = () => {}) {
    const root = resolve(rootPath);
    function tenantPath(id, create = false) {
        if (!validTenantId(id)) throw new Error('Invalid session restaurant ID');
        if (!directory(root)) throw new Error('Session root unavailable');
        const path = join(root, String(id));
        if (!directory(path) && create) mkdirSync(path, {mode: 0o700});
        return path;
    }
    function authPath(id, create = false) {
        const tenant = tenantPath(id, create);
        const path = join(tenant, 'auth');
        if (directory(path)) verifyTree(path);
        else if (create) mkdirSync(path, {mode: 0o700});
        return path;
    }
    function retired(id) {
        tenantPath(id);
        return Boolean(entry(join(root, `.retired-${id}`)));
    }
    function cleanupPending(id) {
        tenantPath(id);
        return Boolean(entry(join(root, `.cleanup-${id}`)));
    }
    function createMarker(path) {
        const fd = openSync(path, 'wx', 0o600);
        try {
            fsyncSync(fd);
        } finally {
            closeSync(fd);
        }
    }
    return {
        tenantPath,
        authPath,
        verify(id) {
            const path = tenantPath(id);
            if (directory(path)) verifyTenant(path);
        },
        file(id, name) {
            if (name !== 'poll-store.json' && name !== 'poll-debug.log') throw new Error('Invalid session file');
            const path = join(tenantPath(id), name);
            const info = entry(path);
            if (info && (!info.isFile() || info.nlink !== 1)) throw new Error('Unsafe session file');
            return path;
        },
        ids() {
            if (!directory(root)) throw new Error('Session root unavailable');
            return readdirSync(root).filter((name) => /^[1-9][0-9]{0,15}$/.test(name))
                .map(Number).filter(validTenantId);
        },
        retired,
        cleanupPending,
        beginCleanup(id) {
            if (!cleanupPending(id)) createMarker(join(root, `.cleanup-${id}`));
        },
        retire(id) {
            if (retired(id)) return;
            createMarker(join(root, `.retired-${id}`));
        },
        clear(id) {
            const path = tenantPath(id);
            if (directory(path)) {
                verifyTenant(path);
                verifyTree(path);
                remove(path, {recursive: true, force: true, maxRetries: 5, retryDelay: 120});
                if (entry(path)) throw new Error('Session cleanup incomplete');
            }
            if (cleanupPending(id)) unlinkSync(join(root, `.cleanup-${id}`));
        },
    };
}

export function acquireSessionWriter(root) {
    if (!directory(root)) throw new Error('Session root unavailable');
    const lock = join(root, '.gateway-session-writer');
    mkdirSync(lock, {mode: 0o700});
    return () => rmdirSync(lock);
}

export async function restoreEligibleSessions(storage, eligible, restore, onFailure, generation = () => 0) {
    for (const id of storage.ids()) {
        try {
            const epoch = generation(id);
            if (!storage.retired(id) && !storage.cleanupPending(id) && await eligible(id)
                && epoch === generation(id) && !storage.retired(id) && !storage.cleanupPending(id)) await restore(id);
        } catch {
            onFailure(id);
        }
    }
}
