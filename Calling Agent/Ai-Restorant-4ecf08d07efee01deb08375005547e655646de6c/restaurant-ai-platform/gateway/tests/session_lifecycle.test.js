import assert from 'node:assert/strict';
import {EventEmitter} from 'node:events';
import {spawnSync} from 'node:child_process';
import {existsSync, mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync} from 'node:fs';
import {homedir, tmpdir} from 'node:os';
import {join} from 'node:path';
import {test} from 'node:test';
import {fileURLToPath} from 'node:url';
import {authOperation, generationGuard, onSessionEvent, openGenerationSocket, socketIsCurrent,
    startGeneration, stopGeneration} from '../session_lifecycle.js';
import {acquireSessionWriter, restoreEligibleSessions, sessionStorage} from '../session_storage.js';
import {importLegacySession} from '../session_import.js';
import {checkSessionEligibility} from '../session_eligibility.js';
import {verifyCredentialDirectory} from '../gateway_credentials.js';

function deferred() {
    let resolve;
    const promise = new Promise((done) => { resolve = done; });
    return {promise, resolve};
}

function tempRoot(t) {
    const root = mkdtempSync(join(tmpdir(), 'gateway-session-test-'));
    t.after(() => rmSync(root, {recursive: true, force: true}));
    return root;
}

function fixture(t) {
    const root = tempRoot(t);
    const storage = sessionStorage(root);
    const runtime = {sock: null, sessionEpoch: 0, lifecycleEpoch: 0, pendingAuth: new Set()};
    const sockets = [];
    const effects = [];
    function start({auth, version, publishHook} = {}) {
        return startGeneration(runtime, async (current, epoch) => {
            const opened = await openGenerationSocket(
                current,
                () => authOperation(runtime, current, async () => {
                    const dir = storage.authPath(1, true);
                    if (auth) await auth();
                    return dir;
                }),
                version ?? (() => Promise.resolve()),
                () => {
                    const socket = {ev: new EventEmitter(), closes: 0, async end() { this.closes += 1; }};
                    sockets.push(socket);
                    return socket;
                },
                (socket) => { runtime.sock = socket; publishHook?.(); },
            );
            if (!opened || !current()) return;
            const {socket, auth: dir} = opened;
            const owns = () => socketIsCurrent(runtime, socket, epoch);
            onSessionEvent(socket, 'creds.update', owns, async (wait) => {
                await authOperation(runtime, owns, async () => {
                    if (wait) await wait;
                    writeFileSync(join(dir, 'creds.json'), 'fixture');
                });
            }, () => assert.fail('Unexpected persist failure'));
            for (const event of ['messages.upsert', 'messages.update', 'connection.update']) {
                onSessionEvent(socket, event, owns, async () => effects.push(event), () => assert.fail());
            }
        });
    }
    const reset = () => stopGeneration(runtime, () => storage.clear(1));
    return {root, runtime, storage, sockets, effects, start, reset};
}

test('reset during auth loading waits for the auth directory writer and does not create a socket', async (t) => {
    const f = fixture(t);
    const entered = deferred();
    const release = deferred();
    const started = f.start({auth: () => { entered.resolve(); return release.promise; }});
    await entered.promise;
    const stopped = f.reset();
    assert.ok(f.runtime.activeStop);
    release.resolve();
    await Promise.all([started, stopped]);
    assert.deepEqual(f.sockets, []);
    assert.equal(existsSync(join(f.root, '1')), false);
});

test('disconnect finishes while obsolete version lookup is pending without closing the replacement', async (t) => {
    const f = fixture(t);
    const entered = deferred();
    const version = deferred();
    const old = f.start({version: () => { entered.resolve(); return version.promise; }});
    await entered.promise;
    await f.reset();
    await f.start();
    const replacement = f.runtime.sock;
    version.resolve();
    await old;
    assert.deepEqual(f.sockets, [replacement]);
    assert.equal(replacement.closes, 0);
});

test('reset immediately after socket publication closes that socket before reporting completion', async (t) => {
    const f = fixture(t);
    let stopped;
    await f.start({publishHook: () => { stopped = f.reset(); }});
    await stopped;
    assert.equal(f.sockets[0].closes, 1);
    assert.equal(f.runtime.sock, null);
    assert.equal(existsSync(join(f.root, '1')), false);
});

test('overlapping starts coalesce and stale socket events cannot update disk or runtime', async (t) => {
    const f = fixture(t);
    const first = f.start();
    assert.equal(f.start(), first);
    await first;
    const [old] = f.sockets;
    await f.reset();
    for (const name of ['creds.update', 'messages.upsert', 'messages.update']) old.ev.emit(name);
    await f.start();
    old.ev.emit('connection.update');
    assert.deepEqual(f.effects, []);
    assert.equal(existsSync(join(f.root, '1', 'auth', 'creds.json')), false);
    assert.equal(f.runtime.sock, f.sockets[1]);
    assert.equal(f.sockets[1].closes, 0);
    f.sockets[1].ev.emit('messages.upsert');
    assert.deepEqual(f.effects, ['messages.upsert']);
});

test('reset drains a credential write already underway before removing files', async (t) => {
    const f = fixture(t);
    await f.start();
    const release = deferred();
    f.runtime.sock.ev.emit('creds.update', release.promise);
    await Promise.resolve();
    const stopped = f.reset();
    release.resolve();
    await stopped;
    assert.equal(existsSync(join(f.root, '1')), false);
});

test('socket close failure prevents successful cleanup and the same socket can be retried', async (t) => {
    const f = fixture(t);
    await f.start();
    const socket = f.runtime.sock;
    socket.end = async () => { throw new Error('close failed'); };
    await assert.rejects(f.reset(), /close failed/);
    assert.equal(existsSync(join(f.root, '1')), true);
    socket.end = async () => {};
    await assert.rejects(f.start(), /Retry session cleanup before starting/);
    assert.equal(f.sockets.length, 1);
    await f.reset();
    assert.equal(existsSync(join(f.root, '1')), false);
    await f.start();
    assert.equal(f.sockets.length, 2);
});

test('failed directory cleanup blocks new sockets and restoration until cleanup is retried', async (t) => {
    const f = fixture(t);
    await f.start();
    const failingStorage = sessionStorage(f.root, () => { throw new Error('directory busy'); });
    await assert.rejects(stopGeneration(f.runtime, () => failingStorage.clear(1),
        () => failingStorage.beginCleanup(1)), /directory busy/);
    await assert.rejects(f.start(), /Retry session cleanup before starting/);
    assert.equal(f.sockets.length, 1);
    const reopenedStorage = sessionStorage(f.root);
    assert.equal(reopenedStorage.cleanupPending(1), true);
    await restoreEligibleSessions(reopenedStorage, () => assert.fail('Unexpected eligibility check'),
        () => assert.fail('Unexpected restore'), () => assert.fail('Unexpected restoration error'));
    await f.reset();
    assert.equal(reopenedStorage.cleanupPending(1), false);
    await f.start();
    assert.equal(f.sockets.length, 2);
});

test('delayed post-scan work loses its generation when a newer start replaces the socket', async (t) => {
    const f = fixture(t);
    await f.start();
    const current = generationGuard(f.runtime);
    const delay = deferred();
    const recovery = delay.promise.then(() => current() ? f.start() : undefined);
    await f.start();
    const replacement = f.runtime.sock;
    delay.resolve();
    await recovery;
    assert.equal(f.sockets.length, 2);
    assert.equal(f.runtime.sock, replacement);
    assert.equal(replacement.closes, 0);
});

test('startup restoration skips a tenant whose generation changed during eligibility lookup', async (t) => {
    const f = fixture(t);
    await f.start();
    const pending = deferred();
    const restore = restoreEligibleSessions(f.storage, () => pending.promise,
        () => assert.fail('Superseded restoration'), () => assert.fail('Unexpected restoration error'),
        () => f.runtime.sessionEpoch);
    await f.reset();
    await f.start();
    pending.resolve(true);
    await restore;
    assert.equal(f.sockets.length, 2);
    assert.equal(f.runtime.sock.closes, 0);
});

test('cleanup errors surface, do not affect another tenant, and retirement is retryable', (t) => {
    const root = tempRoot(t);
    const storage = sessionStorage(root, () => {});
    const one = storage.authPath(1, true);
    const two = storage.authPath(2, true);
    storage.retire(1);
    assert.throws(() => storage.clear(1), /cleanup incomplete/);
    assert.ok(existsSync(one) && existsSync(two));
    const retry = sessionStorage(root);
    retry.retire(1);
    retry.clear(1);
    retry.clear(1);
    assert.equal(existsSync(one), false);
    assert.ok(existsSync(two) && retry.retired(1));
});

test('restoration skips deleted, retired, malformed and failing sessions and continues', async (t) => {
    const root = tempRoot(t);
    const storage = sessionStorage(root);
    for (const id of [1, 2, 3, 4, 5]) storage.authPath(id, true);
    storage.retire(3);
    mkdirSync(join(root, '01'));
    writeFileSync(join(root, '6'), 'invalid session entry');
    for (const id of [0, -1, 1.5, '7', '../escape']) assert.throws(() => storage.authPath(id, true));
    const attempted = [];
    const restored = [];
    const failures = [];
    await restoreEligibleSessions(storage, async (id) => id !== 2, async (id) => {
        attempted.push(id);
        if (id === 4) throw new Error('fixture failure');
        restored.push(id);
    }, (id) => failures.push(id));
    assert.deepEqual(attempted, [1, 4, 5]);
    assert.deepEqual(restored, [1, 5]);
    assert.deepEqual(failures, [4, 6]);
    assert.equal(existsSync(join(root, '7')), false);
});

test('legacy import requires confirmed ownership and never reruns after the destination is cleared', async (t) => {
    const root = tempRoot(t);
    const source = join(root, 'legacy');
    mkdirSync(source);
    writeFileSync(join(source, 'creds.json'), JSON.stringify({registered: true, me: {id: 'fixture'}}));
    const storage = sessionStorage(root);
    await restoreEligibleSessions(storage, async () => true, () => assert.fail('Unexpected restore'));
    assert.equal(existsSync(join(root, '1')), false);
    assert.throws(() => importLegacySession(root, source, 2, 1), /confirmation/);
    storage.authPath(1, true);
    assert.throws(() => importLegacySession(root, source, 1, 1), /Destination unavailable/);
    storage.beginCleanup(2);
    assert.equal(existsSync(join(root, '2')), false);
    assert.throws(() => importLegacySession(root, source, 2, 2), /Destination unavailable/);
    storage.clear(2);
    const release = acquireSessionWriter(root);
    assert.throws(() => importLegacySession(root, source, 2, 2));
    release();
    assert.throws(() => importLegacySession(root, source, 2, 2, () => { throw new Error('interrupted'); }), /interrupted/);
    assert.throws(() => importLegacySession(root, source, 3, 3), /ownership/);
    importLegacySession(root, source, 2, 2);
    assert.ok(existsSync(join(root, '2', 'auth', 'creds.json')));
    assert.ok(existsSync(join(source, 'creds.json')));
    storage.clear(2);
    assert.throws(() => importLegacySession(root, source, 2, 2), /already consumed/);
    assert.equal(existsSync(join(root, '2')), false);
});

test('session directories and credentials cannot traverse linked tenant paths', (t) => {
    const root = tempRoot(t);
    const other = tempRoot(t);
    const store = sessionStorage(root);
    symlinkSync(other, join(root, '1'), 'junction');
    assert.throws(() => store.authPath(1, true), /Unsafe session directory/);
    assert.throws(() => store.clear(1), /Unsafe session directory/);
    assert.equal(existsSync(join(other, 'auth')), false);
});

test('Windows root ACL verification isolates an unsafe tenant from a valid one', {
    skip: process.platform !== 'win32',
}, (t) => {
    const root = mkdtempSync(join(homedir(), 'zuno-session-acl-'));
    t.after(() => rmSync(root, {recursive: true, force: true}));
    const valid = join(root, '1');
    mkdirSync(valid);
    const powershell = join(process.env.SystemRoot, 'System32/WindowsPowerShell/v1.0/powershell.exe');
    const provisioner = fileURLToPath(new URL('../../backend/app/media_permissions.ps1', import.meta.url));
    const result = spawnSync(powershell, ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
        '-File', provisioner, '-MediaRoot', root, '-Mode', 'Provision'], {encoding: 'utf8'});
    assert.ifError(result.error);
    assert.equal(result.status, 0, result.stderr);
    symlinkSync(valid, join(root, '2'), 'junction');
    assert.doesNotThrow(() => verifyCredentialDirectory(join(root, '.acl-check'), ['-RootOnly']));
    assert.doesNotThrow(() => verifyCredentialDirectory(join(valid, '.acl-check'), ['-AllowInheritedRoot']));
    assert.throws(() => verifyCredentialDirectory(join(root, '2', '.acl-check'), ['-AllowInheritedRoot']));
});

test('eligibility uses the matched credential pair and refuses a foreign or malformed response', async () => {
    const entry = (token) => ({token, expires_at: 4_000_000_000});
    const control = 'ctl_' + 'A'.repeat(43);
    const inbound = 'in_' + 'B'.repeat(43);
    const store = {control: entry(control), tenants: {1: entry(inbound)}};
    const url = 'http://127.0.0.1:8000/api/chat';
    const unavailable = () => assert.fail('Unexpected HTTP call');
    assert.equal(await checkSessionEligibility(99, url, store, unavailable), false);
    for (const [data, expected] of [
        [{restaurant_id: 1, eligible: true}, true],
        [{restaurant_id: 1, eligible: false}, false],
        [{restaurant_id: 2, eligible: true}, false],
        [{restaurant_id: 1, eligible: 'true'}, false],
    ]) {
        assert.equal(await checkSessionEligibility(1, url, store, async (dest, options) => {
            assert.equal(dest, 'http://127.0.0.1:8000/api/internal/gateway/session-eligibility');
            assert.equal(options.maxRedirects, 0);
            assert.ok(options.headers['X-Gateway-Control-Token'] === control);
            assert.ok(options.headers['X-Gateway-Tenant-Token'] === inbound);
            return {data};
        }), expected);
    }
});
