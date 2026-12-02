import {timingSafeEqual} from 'node:crypto';
import {activeToken, validTenantId, validToken} from './gateway_credentials.js';

export const MAX_BODY_BYTES = 16 * 1024;
const MAX_REPLY_CODE_POINTS = 2000;
const MAX_SAFE_ID = BigInt(Number.MAX_SAFE_INTEGER);
const OPERATIONS = new Set(['/resume', '/connect', '/disconnect', '/reset', '/send', '/retire']);

export function sessionStatusReaders(sessions, serialize) {
    return {
        status: (id) => serialize(sessions.get(id) ?? {restaurantId: id, status: 'disconnected'}),
        statusAll: (tenants) => [...sessions.values()]
            .filter((runtime) => Object.hasOwn(tenants, String(runtime.restaurantId)))
            .map(serialize),
    };
}

export class ControlRequestError extends Error {
    constructor(status, message) {
        super(message);
        this.status = status;
    }
}

function respond(res, status, data) {
    res.writeHead(status, {
        'Content-Type': 'application/json',
        'Cache-Control': 'no-store',
        ...(status === 413 ? { Connection: 'close' } : {}),
    });
    res.end(JSON.stringify(data));
}

function authorized(headers, store) {
    const token = headers['x-gateway-control-token'];
    const expected = activeToken(store.control);
    return expected && validToken(token, 'ctl')
        && headers.authorization === undefined && headers['x-gateway-secret'] === undefined
        && headers['x-gateway-tenant-token'] === undefined
        && timingSafeEqual(Buffer.from(token), Buffer.from(expected));
}

function parseControlObject(source) {
    // Every permitted request is a flat object with string, boolean or integer values.
    // Check the original integer spelling and decode keys before checking uniqueness.
    const member = /[ \t\r\n]*("(?:[^"\\]|\\[\s\S])*")[ \t\r\n]*:[ \t\r\n]*("(?:[^"\\]|\\[\s\S])*"|true|false|[1-9][0-9]{0,15})[ \t\r\n]*([,}])/y;
    const start = /^[ \t\r\n]*\{/.exec(source);
    if (!start) throw new SyntaxError();
    const payload = Object.create(null);
    let offset = start[0].length;
    if (/^[ \t\r\n]*\}[ \t\r\n]*$/.test(source.slice(offset))) return {};
    while (offset < source.length) {
        member.lastIndex = offset;
        const match = member.exec(source);
        if (!match) break;
        const [, rawKey, rawValue, delimiter] = match;
        const key = JSON.parse(rawKey);
        if (Object.hasOwn(payload, key)) break;
        if (key === 'restaurant_id' &&
            (!/^[1-9][0-9]{0,15}$/.test(rawValue) || BigInt(rawValue) > MAX_SAFE_ID)) break;
        payload[key] = JSON.parse(rawValue);
        offset = member.lastIndex;
        if (delimiter === '}') {
            if (/^[ \t\r\n]*$/.test(source.slice(offset))) return {...payload};
            break;
        }
    }
    throw new SyntaxError();
}

async function readBody(req) {
    const length = req.headers['content-length'];
    if (length !== undefined && !/^[0-9]+$/.test(length)) {
        throw new ControlRequestError(400, 'Invalid request body');
    }
    if (Number(length) > MAX_BODY_BYTES) throw new ControlRequestError(413, 'Request body too large');
    if (typeof req.headers['content-type'] !== 'string'
        || req.headers['content-type'].split(';', 1)[0].trim().toLowerCase() !== 'application/json') {
        throw new ControlRequestError(415, 'Expected application/json');
    }
    const chunks = [];
    let size = 0;
    for await (const chunk of req.iterator({ destroyOnReturn: false })) {
        size += chunk.length;
        if (size > MAX_BODY_BYTES) throw new ControlRequestError(413, 'Request body too large');
        chunks.push(chunk);
    }
    try {
        return parseControlObject(new TextDecoder('utf-8', { fatal: true }).decode(Buffer.concat(chunks)));
    } catch {
        // JSON and decoding errors share a public diagnostic.
    }
    throw new ControlRequestError(400, 'Invalid JSON object');
}

function targetId(id, store) {
    if (!validTenantId(id)) throw new ControlRequestError(400, 'Invalid restaurant ID');
    if (!Object.hasOwn(store.tenants, String(id))) throw new ControlRequestError(404, 'Restaurant not provisioned');
    return id;
}

function validateOperation(path, payload, store) {
    const keys = { '/connect': ['force'], '/send': ['to', 'message'] }[path] || [];
    if (Object.keys(payload).some((key) => key !== 'restaurant_id' && !keys.includes(key))) {
        throw new ControlRequestError(400, 'Unexpected request fields');
    }
    // Retirement must also clean up a former or never-provisioned tenant.
    const id = payload.restaurant_id;
    if (path === '/retire') {
        if (!validTenantId(id)) throw new ControlRequestError(400, 'Invalid restaurant ID');
    } else {
        targetId(id, store);
    }
    if (path === '/connect' && Object.hasOwn(payload, 'force') && typeof payload.force !== 'boolean') {
        throw new ControlRequestError(400, 'Invalid force flag');
    }
    if (path === '/send' && (typeof payload.to !== 'string' || !payload.to.trim() || payload.to.length > 120
        || typeof payload.message !== 'string' || !payload.message.trim()
        || [...payload.message].length > MAX_REPLY_CODE_POINTS)) {
        throw new ControlRequestError(400, 'Invalid message or destination');
    }
    return id;
}

export function createControlHandler({ readStore, operations }) {
    return async (req, res) => {
        try {
            if (req.method === 'GET' && req.url === '/health') return respond(res, 200, { ok: true });
            let store;
            try {
                store = readStore();
            } catch {
                return respond(res, 503, { ok: false, error: 'Gateway credentials unavailable' });
            }
            if (!authorized(req.headers, store)) return respond(res, 401, { ok: false, error: 'Unauthorized' });

            const separator = req.url.indexOf('?');
            const path = separator < 0 ? req.url : req.url.slice(0, separator);
            const query = separator < 0 ? undefined : req.url.slice(separator + 1);
            if (req.method === 'GET' && (path === '/status' || path === '/status-all')) {
                const length = req.headers['content-length'];
                if (Number(length) > MAX_BODY_BYTES) throw new ControlRequestError(413, 'Request body too large');
                if (req.headers['transfer-encoding'] !== undefined || (length !== undefined && length !== '0')) {
                    throw new ControlRequestError(400, 'Status requests do not accept a body');
                }
            }
            if (req.method === 'GET' && path === '/status') {
                const values = [...new URLSearchParams(query)];
                const textId = values[0]?.[1];
                if (values.length !== 1 || values[0][0] !== 'restaurant_id' || String(Number(textId)) !== textId) {
                    throw new ControlRequestError(400, 'Invalid restaurant ID');
                }
                return respond(res, 200, operations.status(targetId(Number(textId), store)));
            }
            if (req.method === 'GET' && path === '/status-all' && query === undefined) {
                return respond(res, 200, { sessions: operations.statusAll(store.tenants) });
            }
            if (req.method === 'POST' && query === undefined && OPERATIONS.has(path)) {
                const payload = await readBody(req);
                // A credential rotated while the request body was arriving must not grant access.
                try {
                    store = readStore();
                } catch {
                    return respond(res, 503, { ok: false, error: 'Gateway credentials unavailable' });
                }
                if (!authorized(req.headers, store)) return respond(res, 401, { ok: false, error: 'Unauthorized' });
                const id = validateOperation(path, payload, store);
                const result = await operations[path.slice(1)](id, payload);
                return respond(res, 200, { ok: true, ...result });
            }
            return respond(res, 404, { ok: false, error: 'Not found' });
        } catch (error) {
            if (error instanceof ControlRequestError) {
                return respond(res, error.status, { ok: false, error: error.message });
            }
            return respond(res, 500, { ok: false, error: 'Gateway operation failed' });
        }
    };
}
