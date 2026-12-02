import {execFileSync} from 'node:child_process';
import {lstatSync, readFileSync} from 'node:fs';
import {dirname, join, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

const root = fileURLToPath(new URL('../', import.meta.url));
export const credentialFile = resolve(root, process.env.GATEWAY_CREDENTIALS_FILE || 'gateway-private/credentials.json');
const tokenPattern = /^(?:in|ctl)_[a-zA-Z0-9_-]{43}$/;

export const validToken = (value, purpose) =>
    typeof value === 'string' && value.length === purpose.length + 44
    && tokenPattern.test(value) && value.startsWith(purpose + '_');
export const validTenantId = (value) => Number.isSafeInteger(value) && value > 0;
export const activeToken = (entry) => entry && entry.expires_at > Date.now() / 1000 ? entry.token : null;
export const isObject = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);

function invalidStore() {
    return new Error('Gateway credential storage is unavailable or invalid');
}

export function verifyCredentialDirectory(path, options = []) {
    const directory = dirname(path);
    if (process.platform === 'win32') {
        try {
            const powershell = join(process.env.SystemRoot, 'System32/WindowsPowerShell/v1.0/powershell.exe');
            execFileSync(powershell, [
                '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                '-File', join(root, 'backend/app/media_permissions.ps1'), '-MediaRoot', directory, '-Mode', 'Verify',
                ...options,
            ], { stdio: 'ignore', timeout: 120000, windowsHide: true });
        } catch {
            throw invalidStore();
        }
        return;
    }
    let parent = directory;
    const uid = process.geteuid();
    while (true) {
        const info = lstatSync(parent);
        const privateRoot = parent === directory;
        if (!info.isDirectory() || (info.uid !== uid && (privateRoot || info.uid !== 0))
            || (privateRoot ? info.mode & 0o077 : (info.mode & 0o022) && !(info.mode & 0o1000))) {
            throw invalidStore();
        }
        if (dirname(parent) === parent) break;
        parent = dirname(parent);
    }
}

function validateEntry(entry, purpose) {
    if (entry === null) return;
    if (!isObject(entry) || Object.keys(entry).length !== 2
        || !validToken(entry.token, purpose) || !validTenantId(entry.expires_at)) {
        throw invalidStore();
    }
}

export function readCredentialStore(path = credentialFile) {
    try {
        const info = lstatSync(path);
        if (!info.isFile() || info.nlink !== 1 || info.size > 1_000_000
            || (process.platform !== 'win32' && (info.uid !== process.geteuid() || info.mode & 0o077))) {
            throw invalidStore();
        }
        const data = JSON.parse(readFileSync(path, 'utf8'));
        if (!isObject(data) || Object.keys(data).length !== 2 || !isObject(data.tenants)) throw invalidStore();
        validateEntry(data.control, 'ctl');
        const seen = new Set();
        for (const [key, entry] of Object.entries(data.tenants)) {
            if (!validTenantId(Number(key)) || String(Number(key)) !== key) throw invalidStore();
            validateEntry(entry, 'in');
            if (entry !== null) {
                if (seen.has(entry.token)) throw invalidStore();
                seen.add(entry.token);
            }
        }
        return data;
    } catch {
        throw invalidStore();
    }
}
