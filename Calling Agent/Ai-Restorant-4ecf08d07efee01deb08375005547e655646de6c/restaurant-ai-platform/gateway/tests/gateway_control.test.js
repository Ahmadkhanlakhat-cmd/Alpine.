import assert from 'node:assert/strict';
import {mkdtempSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {Readable} from 'node:stream';
import {test} from 'node:test';
import {createControlHandler, MAX_BODY_BYTES, sessionStatusReaders} from '../gateway_control.js';
import {forwardChat} from '../gateway_chat.js';
import {readCredentialStore} from '../gateway_credentials.js';

const control = 'ctl_' + 'C'.repeat(43);
const rotated = 'ctl_' + 'D'.repeat(43);
const tenantToken = 'in_' + 'A'.repeat(43);
const entry = (token) => ({token, expires_at: 4_000_000_000});
const headers = (token = control) => ({'x-gateway-control-token': token});
const actions = ['connect', 'resume', 'reset', 'disconnect', 'send', 'retire'];

function fixture(t) {
    const directory = mkdtempSync(join(tmpdir(), 'gateway-control-'));
    t.after(() => rmSync(directory, {force: true, recursive: true}));
    const file = join(directory, 'credentials.json');
    const setControl = (credential) => writeFileSync(file, JSON.stringify({
        control: credential, tenants: {1: entry(tenantToken), 2: null, [Number.MAX_SAFE_INTEGER]: null},
    }), {mode: 0o600});
    setControl(entry(control));
    const calls = [];
    const sessions = new Map([[1, {restaurantId: 1, status: 'pairing'}], [99, {restaurantId: 99}]]);
    const serialize = ({restaurantId, status}) => ({restaurant_id: restaurantId, status});
    const handler = createControlHandler({
        readStore: () => readCredentialStore(file),
        operations: {
            ...sessionStatusReaders(sessions, serialize),
            ...Object.fromEntries(actions.map((action) => [action, (id, payload) => {
                calls.push([action, id, payload]);
                return {restaurant_id: id};
            }])),
        },
    });
    return {handler, setControl, calls, sessions};
}

async function request(handler, {method = 'GET', url = '/status?restaurant_id=1', auth = headers(),
    body, chunks, beforeRead, extra = {}} = {}) {
    const req = Readable.from(chunks ?? (body === undefined ? [] : [Buffer.from(body)]));
    req.method = method;
    req.url = url;
    req.headers = {...auth, 'content-type': 'application/json', ...extra};
    const iterator = req.iterator.bind(req);
    let read = false;
    req.iterator = (options) => {
        read = true;
        beforeRead?.();
        return iterator(options);
    };
    const response = {};
    await handler(req, {
        writeHead(status, responseHeaders) { Object.assign(response, {status, responseHeaders}); },
        end(raw) { response.raw = raw; response.body = JSON.parse(raw); },
    });
    return {...response, read};
}

for (const [method, url] of [
    ['GET', '/status?restaurant_id=1'], ['GET', '/status-all'],
    ...actions.map((action) => ['POST', '/' + action]),
]) {
    test(`${method} ${url} rejects non-control identities before body reads or operations`, async (t) => {
        const {handler, calls, sessions} = fixture(t);
        const before = [...sessions.entries()];
        for (const auth of [{}, {'x-gateway-tenant-token': tenantToken}, headers(tenantToken), headers(rotated),
            {...headers(), 'x-gateway-tenant-token': tenantToken}, {...headers(), authorization: 'Bearer dashboard'},
            {'x-gateway-secret': 'retired-shared-secret'}]) {
            const response = await request(handler, {method, url, auth, body: '{'});
            assert.equal(response.status, 401);
            assert.equal(response.read, false);
            assert.equal(response.raw.includes(tenantToken), false);
            assert.equal(response.raw.includes(control), false);
        }
        assert.deepEqual(calls, []);
        assert.deepEqual([...sessions.entries()], before);
    });
}

test('control operations and exact, observational status routes', async (t) => {
    const {handler, calls, sessions} = fixture(t);
    const before = [...sessions.entries()];
    const pairing = {restaurant_id: 1, status: 'pairing'};
    assert.deepEqual((await request(handler)).body, pairing);
    assert.deepEqual((await request(handler, {url: '/status?restaurant_id=2'})).body,
        {restaurant_id: 2, status: 'disconnected'});
    assert.deepEqual((await request(handler, {url: '/status-all'})).body, {sessions: [pairing]});
    assert.equal((await request(handler, {url: '/status-more'})).status, 404);
    assert.equal((await request(handler, {url: '/status?restaurant_id=3'})).status, 404);
    assert.deepEqual([...sessions.entries()], before);
    assert.deepEqual(calls, []);
    for (const action of actions) {
        const payload = {restaurant_id: 2, ...(action === 'connect' ? {force: false} : {}),
            ...(action === 'send' ? {to: 'fixture', message: 'fixture'} : {})};
        const response = await request(handler, {method: 'POST', url: '/' + action, body: JSON.stringify(payload)});
        assert.equal(response.status, 200);
        assert.deepEqual(response.body, {ok: true, restaurant_id: 2});
        assert.equal(response.responseHeaders['Cache-Control'], 'no-store');
        assert.deepEqual(calls.at(-1), [action, 2, payload]);
    }
    const edge = await request(handler, {method: 'POST', url: '/connect',
        body: '{"restaurant_id":9007199254740991}'});
    assert.equal(edge.status, 200);
    assert.deepEqual(calls.at(-1), ['connect', Number.MAX_SAFE_INTEGER, {restaurant_id: Number.MAX_SAFE_INTEGER}]);
    const unenrolled = await request(handler, {method: 'POST', url: '/retire', body: '{"restaurant_id":3}'});
    assert.equal(unenrolled.status, 200);
    assert.deepEqual(calls.at(-1), ['retire', 3, {restaurant_id: 3}]);
});

const badBodies = [
    ['{', 400], ['[]', 400], ['null', 400], ['{}', 400], ['{"restaurant_id":"1"}', 400],
    ['{"restaurant_id":true}', 400], ['{"restaurant_id":0}', 400], ['{"restaurant_id":-1}', 400],
    ['{"restaurant_id":1.2}', 400], ['{"restaurant_id":9007199254740992}', 400],
    ['{"restaurant_id":1.00000000000000001}', 400], ['{"restaurant_id":1.5}', 400], ['{"restaurant_id":1e0}', 400],
    ['{"restaurant_id":1,"restaurant_id":2}', 400],
    ['{"restaurant_id":1,"restaurant_\\u0069d":2}', 400],
    ['{"restaurant_id":1,"force":false,"force":true}', 400],
    ['{"restaurant_id":1,"force":"true"}', 400], ['{"restaurant_id":1,"other":true}', 400],
    ['{"restaurant_id":3}', 404],
];
for (const [body, status] of badBodies) {
    test(`rejects invalid connect input ${body}`, async (t) => {
        const {handler, calls, sessions} = fixture(t);
        const before = [...sessions.entries()];
        assert.equal((await request(handler, {method: 'POST', url: '/connect', body})).status, status);
        assert.deepEqual(calls, []);
        assert.deepEqual([...sessions.entries()], before);
    });
}

test('invalid status queries, send shapes and oversized bodies never reach operations', async (t) => {
    const {handler, calls} = fixture(t);
    for (const query of ['', 'restaurant_id=1?junk', 'restaurant_id=1&restaurant_id=2',
        'restaurant_id=0', 'restaurant_id=9007199254740992', 'restaurant_id=1&force=true']) {
        assert.equal((await request(handler, {url: '/status?' + query})).status, 400);
    }
    const connect = {method: 'POST', url: '/connect'};
    assert.equal((await request(handler, {extra: {'content-length': '1'}})).status, 400);
    assert.equal((await request(handler, {extra: {'transfer-encoding': 'chunked'}})).status, 400);
    assert.equal((await request(handler, {extra: {'content-length': String(MAX_BODY_BYTES + 1)}})).status, 413);
    const oversized = await request(handler, {...connect, extra: {'content-length': String(MAX_BODY_BYTES + 1)}});
    assert.equal(oversized.status, 413);
    assert.equal(oversized.read, false);
    assert.equal((await request(handler, {...connect, chunks: [Buffer.alloc(MAX_BODY_BYTES), Buffer.alloc(1)]})).status, 413);
    assert.equal((await request(handler, {...connect, chunks: [Buffer.from([0xff])]})).status, 400);
    assert.equal((await request(handler, {...connect, extra: {'content-type': 'text/plain'}})).status, 415);
    assert.equal((await request(handler, {method: 'POST', url: '/send',
        body: '{"restaurant_id":1,"to":[],"message":"fixture"}'})).status, 400);
    assert.deepEqual(calls, []);
});

test('send counts Unicode code points before invoking the session operation', async (t) => {
    const {handler, calls} = fixture(t);
    for (const [message, expected] of [
        ['a'.repeat(2000), 200], ['a'.repeat(2001), 400],
        ['😀'.repeat(2000), 200], ['😀'.repeat(2001), 400],
        ['a'.repeat(1000) + '😀'.repeat(1000), 200], ['a'.repeat(1000) + '😀'.repeat(1001), 400],
        ['"\\'.repeat(1000), 200],
    ]) {
        const before = calls.length;
        const payload = {restaurant_id: 1, to: 'fixture', message};
        const response = await request(handler, {method: 'POST', url: '/send', body: JSON.stringify(payload)});
        assert.equal(response.status, expected);
        assert.equal(calls.length, before + (expected === 200 ? 1 : 0));
        if (expected === 200) assert.deepEqual(calls.at(-1), ['send', 1, payload]);
    }
});

test('rotation while the body arrives, revocation, and expiry all fail closed', async (t) => {
    const {handler, setControl, calls} = fixture(t);
    const response = await request(handler, {method: 'POST', url: '/reset', body: '{"restaurant_id":1}',
        beforeRead: () => setControl(entry(rotated))});
    assert.equal(response.status, 401);
    assert.equal((await request(handler)).status, 401);
    assert.equal((await request(handler, {auth: headers(rotated)})).status, 200);
    for (const invalid of [null, {...entry(rotated), expires_at: 1}]) {
        setControl(invalid);
        assert.equal((await request(handler, {auth: headers(rotated)})).status, 401);
    }
    assert.deepEqual(calls, []);
});

test('only the selected tenant credential is forwarded, with sanitized failures', async () => {
    const tenant2 = 'in_' + 'B'.repeat(43);
    const store = {control: entry(control), tenants: {1: entry(tenantToken), 2: entry(tenant2)}};
    const url = 'http://127.0.0.1:8000/api/chat';
    const calls = [];
    const post = async (...args) => {
        calls.push(args);
        return {data: {reply: 'fixture'}};
    };
    const payload = {restaurant_id: 2, customer_key: 'fixture', message: 'hi'};
    assert.deepEqual(await forwardChat(post, () => store, url, payload), {reply: 'fixture'});
    assert.deepEqual(calls, [[url, payload, {
        timeout: 20000, maxRedirects: 0, proxy: false, headers: {'X-Gateway-Tenant-Token': tenant2},
    }]]);
    for (const revokedOrExpired of [null, {...entry(tenant2), expires_at: 1}]) {
        store.tenants[2] = revokedOrExpired;
        await assert.rejects(forwardChat(post, () => store, url, payload), {
            message: 'Gateway tenant credentials unavailable',
        });
    }
    assert.equal(calls.length, 1);
    await assert.rejects(forwardChat(() => { throw new Error(tenantToken); }, () => store, url,
        {...payload, restaurant_id: 1}), {message: 'Backend gateway chat failed'});
});
