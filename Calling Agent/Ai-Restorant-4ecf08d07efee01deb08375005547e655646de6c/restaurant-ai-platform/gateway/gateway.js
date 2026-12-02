import makeWASocket, {
    useMultiFileAuthState,
    DisconnectReason,
    DEFAULT_CONNECTION_CONFIG,
    fetchLatestBaileysVersion,
    Browsers,
    getAggregateVotesInPollMessage,
    decryptPollVote,
    getKeyAuthor,
    jidNormalizedUser,
    normalizeMessageContent,
    sha256,
    BufferJSON
} from '@whiskeysockets/baileys';
import { appendFileSync, existsSync, readFileSync, writeFileSync } from 'fs';
import { join, dirname } from 'path';
import { fileURLToPath } from 'url';
import axios from 'axios';
import pino from 'pino';
import http from 'http';
import QRCode from 'qrcode';
import {activeToken, credentialFile, readCredentialStore, verifyCredentialDirectory} from './gateway_credentials.js';
import {ControlRequestError, createControlHandler, sessionStatusReaders} from './gateway_control.js';
import {createInboundDeduplicator, forwardChat, inboundChatPayload} from './gateway_chat.js';
import {authOperation, generationGuard, onSessionEvent, openGenerationSocket, socketIsCurrent, startGeneration, stopGeneration} from './session_lifecycle.js';
import {acquireSessionWriter, restoreEligibleSessions, sessionStorage} from './session_storage.js';
import {checkSessionEligibility, eligibilityUrl} from './session_eligibility.js';

const __dirname = dirname(fileURLToPath(import.meta.url));
const FASTAPI_URL = process.env.FASTAPI_URL || 'http://127.0.0.1:8000/api/chat';
const POLL_SENDER = 'v6-votes';
const SESSIONS_ROOT = join(__dirname, 'sessions');
const storage = sessionStorage(SESSIONS_ROOT, undefined,
    (path) => verifyCredentialDirectory(join(path, '.acl-check'), ['-AllowInheritedRoot']));

async function sessionEligible(id) {
    const blocked = () => storage.retired(id) || storage.cleanupPending(id);
    if (blocked()) return false;
    if (!await checkSessionEligibility(id, FASTAPI_URL, readCredentialStore(), axios.get) || blocked()) {
        return false;
    }
    storage.verify(id);
    return true;
}

/** @type {Map<number, SessionRuntime>} */
const sessions = new Map();
/** whatsapp user id -> restaurant_id */
const jidOwners = new Map();

function logPoll(restaurantId, line) {
    const row = `[${new Date().toISOString()}] [r${restaurantId}] ${line}`;
    console.log(row);
    try {
        appendFileSync(storage.file(restaurantId, 'poll-debug.log'), `${row}\n`);
    } catch {
        // ignore
    }
}

function authPathFor(restaurantId) {
    return storage.authPath(restaurantId);
}

function pollStorePath(restaurantId) {
    return storage.file(restaurantId, 'poll-store.json');
}

function loadPollStore(runtime) {
    runtime.pollStore.clear();
    try {
        const raw = JSON.parse(readFileSync(pollStorePath(runtime.restaurantId), 'utf8'), BufferJSON.reviver);
        for (const [id, value] of Object.entries(raw || {})) {
            runtime.pollStore.set(id, value);
        }
    } catch {
        // first run
    }
}

function savePollStore(runtime) {
    try {
        writeFileSync(
            pollStorePath(runtime.restaurantId),
            JSON.stringify(Object.fromEntries(runtime.pollStore), BufferJSON.replacer)
        );
    } catch (error) {
        logPoll(runtime.restaurantId, `poll store save failed: ${error.message}`);
    }
}

function createRuntime(restaurantId) {
    const runtime = {
        restaurantId,
        sock: null,
        status: 'disconnected',
        qrDataUrl: '',
        phone: '',
        whatsappJid: '',
        error: '',
        pollStore: new Map(),
        pollLoaded: false,
        lastVote: new Map(),
        lastJid: new Map(),
        forwardInbound: createInboundDeduplicator(),
        activeStart: null,
        sessionEpoch: 0,
        lifecycleEpoch: 0,
        activeStop: null,
        pendingAuth: new Set(),
        reconnectTimer: null,
        reconnectAttempts: 0,
        pairingRequested: false,
        pairingSince: 0,
        reconnectSince: 0,
        postScanLink: false,
        reopenInProgress: false
    };
    sessions.set(restaurantId, runtime);
    return runtime;
}

function getRuntime(restaurantId) {
    const id = restaurantId;
    storage.tenantPath(id);
    if (!sessions.has(id)) return createRuntime(id);
    return sessions.get(id);
}

async function waitForRegisteredCreds(restaurantId, current, maxMs = 12000) {
    const deadline = Date.now() + maxMs;
    while (current() && Date.now() < deadline) {
        if (canResumeSession(restaurantId)) return true;
        await sleep(250);
    }
    return current() && canResumeSession(restaurantId);
}

async function reopenAfterScan(restaurantId) {
    const runtime = getRuntime(restaurantId);
    if (runtime.reopenInProgress) return;
    const epoch = runtime.lifecycleEpoch;
    const current = generationGuard(runtime);
    if (!current()) return;
    runtime.reopenInProgress = true;
    runtime.postScanLink = true;
    runtime.reconnectSince = Date.now();
    runtime.qrDataUrl = '';
    runtime.error = '';
    runtime.reconnectAttempts = 0;
    clearReconnectPlan(runtime);
    runtime.status = 'reconnecting';

    try {
        if (runtime.activeStart) {
            try {
                await runtime.activeStart;
            } catch {
                // ignore
            }
        }
        if (!current()) return;
        await sleep(900);
        if (!current()) return;
        const ready = await waitForRegisteredCreds(restaurantId, current, 8000);
        if (!current()) return;
        logPoll(
            restaurantId,
            ready ? 'creds registered — opening linked session' : 'opening session to finish post-scan link'
        );
        await startSession(restaurantId, { resume: true });
        if (runtime.lifecycleEpoch === epoch) await waitForConnected(runtime, 25000, epoch);
    } finally {
        if (runtime.lifecycleEpoch === epoch) runtime.reopenInProgress = false;
    }
}

function publicStatus(runtime) {
    if (!runtime) {
        return { restaurant_id: 0, status: 'disconnected', qr_data_url: '', phone: '', whatsapp_jid: '', error: 'Invalid restaurant' };
    }
    const showQr = runtime.status === 'pairing' && Boolean(runtime.qrDataUrl);
    let error = runtime.error ? 'WhatsApp gateway reported a session issue' : '';
    if (runtime.status === 'pairing' && !runtime.qrDataUrl && runtime.pairingSince) {
        const waited = Date.now() - runtime.pairingSince;
        if (waited > 15000 && !error) {
            error = 'QR is taking longer than usual. Tap Link new device (QR) or Clear saved session, then try again.';
        }
    }
    if (runtime.status === 'reconnecting' && runtime.reconnectSince) {
        const waited = Date.now() - runtime.reconnectSince;
        if (waited > 45000 && !error) {
            error =
                'Phone shows linked but the server did not finish. Tap Refresh status once, or Clear saved session and scan QR again.';
        }
    }
    return {
        restaurant_id: runtime.restaurantId,
        status: runtime.status,
        qr_data_url: showQr ? runtime.qrDataUrl : '',
        phone: runtime.phone || '',
        whatsapp_jid: runtime.whatsappJid || '',
        post_scan: Boolean(runtime.postScanLink),
        error
    };
}

function clearJidOwner(runtime) {
    if (runtime.whatsappJid && jidOwners.get(runtime.whatsappJid) === runtime.restaurantId) {
        jidOwners.delete(runtime.whatsappJid);
    }
}

function registerJidOwner(runtime, jid) {
    const normalized = String(jid || '').trim();
    if (!normalized) return null;
    const other = jidOwners.get(normalized);
    if (other && other !== runtime.restaurantId) {
        return other;
    }
    jidOwners.set(normalized, runtime.restaurantId);
    runtime.whatsappJid = normalized;
    const digits = normalized.split('@')[0].replace(/\D/g, '');
    if (digits.startsWith('92') && digits.length >= 12) {
        runtime.phone = `0${digits.slice(2)}`;
    } else {
        runtime.phone = digits;
    }
    return null;
}

function pollOptionsFromMessage(message) {
    return (
        message?.pollCreationMessageV5?.options ||
        message?.pollCreationMessageV3?.options ||
        message?.pollCreationMessageV2?.options ||
        message?.pollCreationMessage?.options ||
        message?.pollCreationMessageV4?.message?.pollCreationMessage?.options ||
        []
    );
}

function votesFromUpdate(storedMessage, pollUpdates) {
    const options = pollOptionsFromMessage(storedMessage);
    return getAggregateVotesInPollMessage({
        message: {
            ...storedMessage,
            pollCreationMessage: storedMessage?.pollCreationMessage || { options }
        },
        pollUpdates
    });
}

function rememberPoll(runtime, sent, jid, altJid, customerPhone) {
    if (!sent?.key?.id || !sent.message) return;
    runtime.pollStore.set(sent.key.id, {
        message: sent.message,
        jid,
        altJid,
        customerPhone,
        key: sent.key
    });
    savePollStore(runtime);
}

function jidVariants(...jids) {
    const out = [];
    for (const jid of jids) {
        if (!jid) continue;
        out.push(jid);
        const normalized = jidNormalizedUser(jid);
        if (normalized) out.push(normalized);
    }
    return [...new Set(out)];
}

function optionNameFromVote(pollMessage, selectedOptions) {
    const options = pollOptionsFromMessage(pollMessage);
    const hashes = new Map(
        options.map((option) => [sha256(Buffer.from(option.optionName || '')).toString(), option.optionName])
    );
    for (const option of selectedOptions || []) {
        const name = hashes.get(Buffer.from(option).toString());
        if (name) return name;
    }
    return null;
}

async function choiceFromPollUpdate(runtime, sock, msg) {
    const update = msg.message?.pollUpdateMessage;
    if (!update?.vote || !update.pollCreationMessageKey?.id) return null;

    const creationKey = update.pollCreationMessageKey;
    const stored = runtime.pollStore.get(creationKey.id);
    if (!stored?.message) {
        logPoll(runtime.restaurantId, `vote for unknown poll ${creationKey.id}`);
        return null;
    }

    const pollEncKey = stored.message.messageContextInfo?.messageSecret;
    if (!pollEncKey) {
        logPoll(runtime.restaurantId, `poll ${creationKey.id} missing messageSecret`);
        return null;
    }

    const meId = sock.user?.id;
    const meLid = sock.user?.lid;
    const creators = jidVariants(
        getKeyAuthor(creationKey, jidNormalizedUser(meId)),
        getKeyAuthor(stored.key || creationKey, jidNormalizedUser(meId)),
        meId,
        meLid,
        sock.user?.phoneNumber
    );
    const voters = jidVariants(
        getKeyAuthor(msg.key, jidNormalizedUser(meId)),
        msg.key.remoteJid,
        msg.key.remoteJidAlt,
        msg.key.participant,
        msg.key.participantAlt
    );

    let lastError;
    for (const pollCreatorJid of creators) {
        for (const voterJid of voters) {
            try {
                const voteMsg = decryptPollVote(update.vote, {
                    pollEncKey,
                    pollCreatorJid,
                    pollMsgId: creationKey.id,
                    voterJid
                });
                const name = optionNameFromVote(stored.message, voteMsg.selectedOptions);
                if (name) {
                    return { name, stored };
                }
            } catch (error) {
                lastError = error;
            }
        }
    }

    logPoll(runtime.restaurantId, `vote decrypt failed for ${creationKey.id}: ${lastError?.message || lastError}`);
    return null;
}

async function applyVote(runtime, sock, pollId, choice, stored, providerId) {
    const stamp = `${pollId}:${choice}`;
    if (runtime.lastVote.get(pollId) === stamp) return;
    runtime.lastVote.set(pollId, stamp);
    logPoll(runtime.restaurantId, `vote from ${stored.customerPhone}: ${choice}`);
    await handleIncoming(runtime, sock, {
        key: { id: providerId, remoteJid: stored.jid, remoteJidAlt: stored.altJid }
    }, choice);
}

async function sendNativePoll(sock, jid, question, options, quoted) {
    const sent = await sock.sendMessage(jid, {
        poll: {
            name: question,
            values: options,
            selectableCount: 1
        }
    }, quoted ? { quoted } : {});
    if (!sent?.key?.id) throw new Error('WhatsApp poll send returned no message id');
    return sent;
}

async function sendMenuImages(sock, senderJid, images, current) {
    for (const img of images || []) {
        if (!current()) return;
        const file = String(img?.path || '').trim();
        if (!file || !existsSync(file)) {
            console.error('Menu image missing:', file);
            continue;
        }
        await sock.sendMessage(senderJid, {
            image: readFileSync(file),
            caption: String(img.caption || '')
        });
    }
}

function numberedList(poll) {
    const options = poll?.options || [];
    const lines = [poll?.question || 'Choose one', ''];
    options.forEach((option, index) => lines.push(`${index + 1}. ${option}`));
    lines.push('', 'Poll mein tap karein, ya number likhein.');
    return lines.join('\n');
}

async function sendBotReply(runtime, sock, senderJid, customerPhone, data, quoted) {
    const current = () => socketIsCurrent(runtime, sock) && !runtime.socketClosed;
    if (!current()) return;
    if (Array.isArray(data?.images) && data.images.length) {
        try {
            await sendMenuImages(sock, senderJid, data.images, current);
        } catch (error) {
            console.error(`[r${runtime.restaurantId}] Menu image send failed:`, error.message);
        }
    }

    if (!current()) return;
    const poll = data?.poll;
    const options = (poll?.options || []).map((value) => String(value).trim()).filter(Boolean);

    if (options.length >= 2) {
        const question = String(poll.question || 'Choose one').slice(0, 115);
        const values = options.map((value) => value.slice(0, 100));
        try {
            const extra = String(data?.reply || '').trim();
            if (extra && !extra.startsWith(question)) {
                await sock.sendMessage(senderJid, { text: extra });
            }
            if (!current()) return;
            const sent = await sendNativePoll(sock, senderJid, question, values);
            if (!current()) return;
            rememberPoll(runtime, sent, senderJid, quoted?.key?.remoteJidAlt, customerPhone);
            return;
        } catch (error) {
            if (!current()) return;
            logPoll(runtime.restaurantId, `poll send failed, falling back to text: ${error?.message || error}`);
            await sock.sendMessage(senderJid, { text: data?.reply || numberedList(poll) });
            return;
        }
    }

    if (data?.reply) {
        await sock.sendMessage(senderJid, { text: data.reply });
    }
}

async function handleIncoming(runtime, sock, msg, incomingText) {
    if (!socketIsCurrent(runtime, sock) || runtime.socketClosed) return;
    const senderJid = msg.key.remoteJid;
    const chatJid = jidNormalizedUser(senderJid) || senderJid;
    const customerPhone = String(chatJid).split('@')[0];
    const payload = inboundChatPayload(runtime.restaurantId, customerPhone, incomingText, msg.key.id);
    const data = await runtime.forwardInbound(runtime.whatsappJid, chatJid, payload.provider_message_id,
        () => forwardChat(axios.post, readCredentialStore, FASTAPI_URL, payload));
    if (!data || !socketIsCurrent(runtime, sock) || runtime.socketClosed) return;
    runtime.lastJid.set(customerPhone, chatJid);
    await sendBotReply(runtime, sock, chatJid, customerPhone, data, msg);
}

function rememberTarget(runtime, to, jid) {
    if (!to || !jid) return;
    runtime.lastJid.set(String(to), jid);
}

function resolveJid(runtime, to) {
    const raw = String(to || '').trim();
    if (!raw) return null;
    if (runtime.lastJid.has(raw)) return runtime.lastJid.get(raw);
    if (raw.includes('@')) return raw;
    const digits = raw.replace(/\D/g, '');
    if (runtime.lastJid.has(digits)) return runtime.lastJid.get(digits);
    if (digits.startsWith('03') && digits.length === 11) return `92${digits.slice(1)}@s.whatsapp.net`;
    if (digits.startsWith('92') && digits.length >= 12) return `${digits}@s.whatsapp.net`;
    if (digits.length >= 10) return `${digits}@lid`;
    return null;
}

async function setQr(runtime, qr, current) {
    if (!qr) {
        runtime.qrDataUrl = '';
        return;
    }
    runtime.status = 'pairing';
    runtime.pairingSince = Date.now();
    try {
        const url = await QRCode.toDataURL(qr, { margin: 1, width: 280 });
        if (!current()) return;
        runtime.qrDataUrl = url;
        logPoll(runtime.restaurantId, 'QR ready for scan');
    } catch {
        if (current()) runtime.qrDataUrl = '';
    }
}

function clearReconnectPlan(runtime) {
    if (runtime.reconnectTimer) {
        clearTimeout(runtime.reconnectTimer);
        runtime.reconnectTimer = null;
    }
}

function scheduleReconnect(restaurantId, runtime, reason) {
    if (!hasSavedAuth(restaurantId)) return;
    if (runtime.pairingRequested && runtime.status === 'pairing') return;
    if (runtime.status === 'conflict') return;
    if (runtime.reconnectTimer || runtime.activeStart) return;
    if (runtime.reconnectAttempts >= 12) {
        runtime.status = 'error';
        runtime.error =
            'WhatsApp keeps disconnecting. Tap “Clear saved session”, remove extra Linked devices on the phone, then scan QR again.';
        return;
    }
    runtime.reconnectAttempts += 1;
    const delay = Math.min(4000 * 2 ** (runtime.reconnectAttempts - 1), 60000);
    logPoll(restaurantId, `reconnect in ${delay}ms (${reason}, attempt ${runtime.reconnectAttempts})`);
    runtime.status = 'reconnecting';
    const epoch = runtime.sessionEpoch;
    runtime.reconnectTimer = setTimeout(() => {
        if (epoch !== runtime.sessionEpoch || runtime.activeStop) return;
        runtime.reconnectTimer = null;
        if (runtime.sock && runtime.status === 'connected') return;
        const lifecycle = runtime.lifecycleEpoch;
        Promise.resolve().then(() => {
            if (epoch === runtime.sessionEpoch && !runtime.activeStop) {
                return startSession(restaurantId, {resume: true});
            }
        }).catch(() => {
            if (runtime.activeStop || runtime.lifecycleEpoch !== lifecycle) return;
            runtime.error = 'Session reconnect failed';
            runtime.status = 'disconnected';
        });
    }, delay);
}

function stopSession(runtime) {
    clearReconnectPlan(runtime);
    runtime.qrDataUrl = '';
    clearJidOwner(runtime);
    runtime.whatsappJid = '';
    runtime.phone = '';
    runtime.status = 'disconnected';
    runtime.error = '';
    runtime.pairingRequested = false;
    runtime.reopenInProgress = false;
    runtime.reconnectAttempts = 0;
    runtime.resuming = false;
    runtime.postScanLink = false;
    runtime.reconnectSince = 0;
    runtime.pairingSince = 0;
    runtime.pollStore.clear();
    runtime.pollLoaded = false;
    runtime.lastVote.clear();
    runtime.lastJid.clear();
    const stopped = stopGeneration(runtime, () => {
        storage.clear(runtime.restaurantId);
    }, () => storage.beginCleanup(runtime.restaurantId));
    const epoch = runtime.lifecycleEpoch;
    return stopped.catch((error) => {
        if (runtime.lifecycleEpoch === epoch) runtime.error = 'WhatsApp session cleanup failed';
        throw error;
    });
}

async function resetSession(restaurantId) {
    const runtime = getRuntime(restaurantId);
    await stopSession(runtime);
    return runtime;
}

function readCreds(restaurantId) {
    const credsPath = join(authPathFor(restaurantId), 'creds.json');
    if (!existsSync(credsPath)) return null;
    try {
        return JSON.parse(readFileSync(credsPath, 'utf8'));
    } catch {
        return null;
    }
}

/** Fully linked session (safe to resume). Mid-QR creds have registered:false and must not resume. */
function canResumeSession(restaurantId) {
    const creds = readCreds(restaurantId);
    if (!creds?.me?.id) return false;
    if (creds.registered === false) return false;
    return true;
}

function hasPartialPairingCreds(restaurantId) {
    const creds = readCreds(restaurantId);
    return Boolean(creds?.me?.id && creds.registered === false);
}

function hasSavedAuth(restaurantId) {
    return canResumeSession(restaurantId);
}

/** Saved full link or phone-scanned creds that still need the post-QR (515) handshake. */
function hasRestorableSession(restaurantId) {
    return canResumeSession(restaurantId) || hasPartialPairingCreds(restaurantId);
}

function safeAuthKey(key) {
    return typeof key === 'string' && !/[\\\x00-\x1f]/.test(key);
}

async function sessionVersion() {
    let timer;
    try {
        return await Promise.race([
            fetchLatestBaileysVersion(),
            new Promise((resolve) => {
                timer = setTimeout(() => resolve({version: DEFAULT_CONNECTION_CONFIG.version}), 8000);
            }),
        ]);
    } finally {
        clearTimeout(timer);
    }
}

async function startSessionInner(runtime, {resume = false}, current, epoch) {
    const restaurantId = runtime.restaurantId;
    if (!await sessionEligible(restaurantId)) throw new Error('Restaurant is not eligible for a session');
    if (!current()) return;
    if (!runtime.pollLoaded) {
        loadPollStore(runtime);
        runtime.pollLoaded = true;
    }
    runtime.error = '';
    clearReconnectPlan(runtime);
    runtime.status = resume ? 'reconnecting' : 'pairing';
    runtime.resuming = resume;
    if (resume) {
        runtime.reconnectSince = Date.now();
        runtime.qrDataUrl = '';
        runtime.pairingSince = 0;
    } else {
        runtime.pairingSince = Date.now();
        runtime.postScanLink = false;
    }
    const opened = await openGenerationSocket(
        current,
        () => authOperation(runtime, current, () => useMultiFileAuthState(storage.authPath(restaurantId, true))),
        sessionVersion,
        ({state}, {version}) => makeWASocket({
            version,
            auth: {
                creds: state.creds,
                keys: {
                    get: (type, ids) => {
                        if (!current() || ![type, ...ids].every(safeAuthKey)) return Promise.resolve({});
                        return authOperation(runtime, current, () => state.keys.get(type, ids)).then((keys) => keys ?? {});
                    },
                    set: (data) => authOperation(runtime, current, () => {
                        if (Object.entries(data).every(([type, keys]) =>
                            safeAuthKey(type) && Object.keys(keys).every(safeAuthKey))) return state.keys.set(data);
                    }),
                },
            },
            browser: Browsers.macOS(`Restaurant-${restaurantId}`),
            printQRInTerminal: false,
            logger: pino({level: 'silent'}),
            markOnlineOnConnect: false,
            syncFullHistory: false,
            getMessage: async (key) => current() ? runtime.pollStore.get(key.id)?.message : undefined,
        }),
        (socket) => {
            runtime.sock = socket;
            runtime.socketClosed = false;
        },
    );
    if (!opened || !current()) return;
    const {socket: sock, auth: {saveCreds}} = opened;
    const ownsSocket = () => socketIsCurrent(runtime, sock, epoch);
    const live = () => ownsSocket() && !runtime.socketClosed;

    sock.ev.on('creds.update', () => authOperation(runtime, ownsSocket, saveCreds).catch(() => {
        if (ownsSocket()) runtime.error = 'Session credential persistence failed';
    }));

    const eventError = () => { runtime.error = 'WhatsApp session event failed'; };
    onSessionEvent(sock, 'connection.update', live, async (update) => {
        const { connection, lastDisconnect, qr } = update;

        if (qr) {
            if (runtime.resuming) {
                logPoll(restaurantId, 'QR during resume — saved session expired on WhatsApp');
                runtime.error =
                    'Saved link expired. Tap Clear saved session, then Link new device (QR) and scan once.';
                runtime.status = 'disconnected';
                runtime.qrDataUrl = '';
                await stopSession(runtime);
                return;
            }
            await setQr(runtime, qr, live);
            if (!live()) return;
        }

        if (connection === 'close') {
            if (runtime.sock !== sock) {
                logPoll(restaurantId, `ignored stale close code=${lastDisconnect?.error?.output?.statusCode}`);
                return;
            }
            const statusCode = lastDisconnect?.error?.output?.statusCode;
            const loggedOut = statusCode === DisconnectReason.loggedOut;
            logPoll(restaurantId, `connection closed code=${statusCode}`);
            runtime.socketClosed = true;

            if (statusCode === DisconnectReason.restartRequired || statusCode === 515) {
                logPoll(restaurantId, 'scan accepted (515) — finishing link on server');
                const lifecycle = runtime.lifecycleEpoch;
                reopenAfterScan(restaurantId).catch(() => {
                    if (runtime.lifecycleEpoch !== lifecycle || runtime.activeStop) return;
                    runtime.error = 'WhatsApp session recovery failed';
                    runtime.status = 'disconnected';
                });
                return;
            }

            if (statusCode === DisconnectReason.connectionReplaced || statusCode === 440) {
                runtime.qrDataUrl = '';
                runtime.status = 'conflict';
                runtime.error =
                    'Another session is using this WhatsApp link (often a second gateway or an old Linked device). Tap “Clear saved session”, remove extra Linked devices on the phone, then scan QR once.';
                clearReconnectPlan(runtime);
                return;
            }

            if (loggedOut || statusCode === 401) {
                runtime.qrDataUrl = '';
                clearJidOwner(runtime);
                runtime.whatsappJid = '';
                runtime.phone = '';
                runtime.status = 'disconnected';
                await stopSession(runtime);
                return;
            }

            if (runtime.status === 'conflict') {
                runtime.qrDataUrl = '';
                return;
            }

            if (runtime.postScanLink) {
                runtime.qrDataUrl = '';
                runtime.status = 'reconnecting';
                const lifecycle = runtime.lifecycleEpoch;
                reopenAfterScan(restaurantId).catch(() => {
                    if (runtime.lifecycleEpoch !== lifecycle || runtime.activeStop) return;
                    runtime.error = 'WhatsApp session recovery failed';
                    runtime.status = 'disconnected';
                });
                return;
            }
            runtime.qrDataUrl = '';
            runtime.status = 'disconnected';
            scheduleReconnect(restaurantId, runtime, `close:${statusCode ?? 'unknown'}`);
        } else if (connection === 'connecting') {
            if (runtime.sock !== sock) return;
            if (runtime.postScanLink || canResumeSession(restaurantId)) {
                runtime.status = 'reconnecting';
                runtime.reconnectSince = runtime.reconnectSince || Date.now();
            }
        } else if (connection === 'open') {
            if (runtime.sock !== sock) return;
            runtime.qrDataUrl = '';
            runtime.reconnectAttempts = 0;
            clearReconnectPlan(runtime);
            runtime.pairingRequested = false;
            runtime.postScanLink = false;
            runtime.reconnectSince = 0;
            const jid = sock.user?.id || '';
            const conflictWith = registerJidOwner(runtime, jid);
            if (conflictWith) {
                runtime.status = 'conflict';
                runtime.error = `This WhatsApp number is already linked to restaurant #${conflictWith}. Disconnect it there first.`;
                logPoll(restaurantId, runtime.error);
                await stopSession(runtime);
                return;
            }
            runtime.status = 'connected';
            runtime.error = '';
            runtime.resuming = false;
            logPoll(restaurantId, `connected as ${jid}`);
        }
    }, eventError);

    onSessionEvent(sock, 'messages.upsert', live, async (m) => {
        try {
            const msg = m.messages[0];
            if (!msg?.message || msg.key.remoteJid?.endsWith('@g.us')) return;

            const content = normalizeMessageContent(msg.message) || msg.message;

            if (content.pollUpdateMessage) {
                const voted = await choiceFromPollUpdate(runtime, sock, { ...msg, message: content });
                if (live() && voted?.name) {
                    await applyVote(runtime, sock, content.pollUpdateMessage.pollCreationMessageKey.id, voted.name, voted.stored, msg.key.id);
                }
                return;
            }

            if (msg.key.fromMe) return;

            const incomingText =
                msg.message.conversation ||
                msg.message.extendedTextMessage?.text ||
                msg.message.imageMessage?.caption ||
                msg.message.buttonsResponseMessage?.selectedDisplayText ||
                msg.message.listResponseMessage?.title ||
                msg.message.listResponseMessage?.singleSelectReply?.selectedRowId;

            if (!incomingText) return;
            await handleIncoming(runtime, sock, msg, incomingText);
        } catch (error) {
            if (live()) console.error(`[r${restaurantId}] Error processing message`);
        }
    }, eventError);

    onSessionEvent(sock, 'messages.update', live, async (event) => {
        for (const { key, update } of event) {
            if (!live()) return;
            if (!update?.pollUpdates?.length) continue;
            const stored = runtime.pollStore.get(key.id);
            if (!stored) continue;
            try {
                const votes = votesFromUpdate(stored.message, update.pollUpdates);
                const chosen = votes.find((entry) => (entry.voters || []).length > 0);
                if (!chosen?.name) continue;
                await applyVote(runtime, sock, key.id, chosen.name, stored);
            } catch (error) {
                if (live()) console.error(`[r${restaurantId}] Poll update failed`);
            }
        }
    }, eventError);

}

function startSession(restaurantId, options = {}) {
    if (storage.retired(restaurantId)) throw new Error('Session is retired');
    const runtime = getRuntime(restaurantId);
    if (runtime.sock && runtime.status === 'connected' && !runtime.socketClosed) return Promise.resolve(runtime);
    return startGeneration(runtime, (current, epoch) => startSessionInner(runtime, options, current, epoch));
}

function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
}

async function waitForConnected(runtime, maxMs = 25000, epoch = runtime.lifecycleEpoch) {
    const steps = Math.ceil(maxMs / 300);
    for (let i = 0; i < steps && runtime.lifecycleEpoch === epoch; i++) {
        if (runtime.status === 'connected') return runtime;
        if (runtime.status === 'conflict' || runtime.error) return runtime;
        await sleep(300);
    }
    return runtime;
}

async function waitForQrOrConnected(runtime, maxMs = 45000, epoch = runtime.lifecycleEpoch) {
    const steps = Math.ceil(maxMs / 250);
    for (let i = 0; i < steps && runtime.lifecycleEpoch === epoch; i++) {
        if (runtime.qrDataUrl || runtime.status === 'connected') {
            return runtime;
        }
        if (runtime.status === 'conflict' || runtime.status === 'error') {
            return runtime;
        }
        if (runtime.status === 'reconnecting') {
            await sleep(250);
            continue;
        }
        await sleep(250);
    }
    if (runtime.lifecycleEpoch === epoch && runtime.status === 'pairing' && !runtime.qrDataUrl) {
        runtime.error = runtime.error || 'QR not ready yet. Tap Refresh status in a few seconds.';
    }
    return runtime;
}

async function beginPairing(restaurantId) {
    const runtime = getRuntime(restaurantId);
    const before = runtime.lifecycleEpoch;
    if (!await sessionEligible(restaurantId)) throw new Error('Restaurant is not eligible for a session');
    if (runtime.lifecycleEpoch !== before || storage.retired(restaurantId)) return runtime;
    const stopped = stopSession(runtime);
    const epoch = runtime.lifecycleEpoch;
    await stopped;
    if (epoch !== runtime.lifecycleEpoch || storage.retired(restaurantId)) return runtime;
    runtime.pairingRequested = true;
    runtime.status = 'pairing';
    runtime.pairingSince = Date.now();
    await startSession(restaurantId, {resume: false});
    return waitForQrOrConnected(runtime, 15000, epoch);
}

async function resumeRestaurant(restaurantId) {
    const runtime = getRuntime(restaurantId);
    const epoch = runtime.lifecycleEpoch;
    if (!await sessionEligible(restaurantId)) throw new Error('Restaurant is not eligible for a session');
    if (runtime.lifecycleEpoch !== epoch || runtime.activeStop || storage.retired(restaurantId)) return runtime;
    if (runtime.status === 'connected' && runtime.sock && !runtime.socketClosed) return runtime;
    clearReconnectPlan(runtime);
    runtime.reconnectAttempts = 0;
    runtime.qrDataUrl = '';
    runtime.pairingRequested = false;

    if (!canResumeSession(restaurantId)) {
        if (hasPartialPairingCreds(restaurantId)) {
            runtime.error = '';
            runtime.status = 'reconnecting';
            runtime.reconnectSince = Date.now();
            logPoll(restaurantId, 'resume: completing partial pairing (phone may already show linked)');
            await reopenAfterScan(restaurantId);
            await waitForConnected(runtime, 35000, epoch);
            if (runtime.lifecycleEpoch === epoch && runtime.status !== 'connected' && !runtime.error) {
                runtime.error =
                    'Still finishing the link. Wait ~30s and tap Refresh status, or Clear saved session and scan QR again.';
            }
            return runtime;
        }
        runtime.status = 'disconnected';
        runtime.error = 'No saved WhatsApp link on this server. Use Link new device (QR) to scan once.';
        return runtime;
    }

    runtime.error = '';
    runtime.status = 'reconnecting';
    runtime.reconnectSince = Date.now();
    await startSession(restaurantId, { resume: true });
    return waitForQrOrConnected(runtime, 35000, epoch);
}

async function connectRestaurant(restaurantId, force = false) {
    return force ? beginPairing(restaurantId) : resumeRestaurant(restaurantId);
}

async function restoreAllSessions() {
    await restoreEligibleSessions(storage, sessionEligible, async (restaurantId) => {
        if (!hasRestorableSession(restaurantId)) return;
        if (hasPartialPairingCreds(restaurantId) && !canResumeSession(restaurantId)) {
            await reopenAfterScan(restaurantId);
        } else {
            await startSession(restaurantId, {resume: true});
        }
    }, (id) => console.warn(`WhatsApp session restoration skipped for restaurant ${id}`),
    (id) => sessions.get(id)?.sessionEpoch ?? 0);
}

function startHttpServer() {
    const handler = createControlHandler({
        readStore: readCredentialStore,
        operations: {
            ...sessionStatusReaders(sessions, publicStatus),
            resume: async (id) => publicStatus(await resumeRestaurant(id)),
            connect: async (id, payload) => publicStatus(await connectRestaurant(id, payload.force ?? false)),
            reset: async (id) => publicStatus(await resetSession(id)),
            disconnect: async (id) => publicStatus(await resetSession(id)),
            retire: async (id) => {
                storage.retire(id);
                await resetSession(id);
                sessions.delete(id);
                return {restaurant_id: id, status: 'retired'};
            },
            send: async (id, payload) => {
                const runtime = sessions.get(id);
                if (!runtime?.sock || runtime.status !== 'connected') {
                    throw new ControlRequestError(503, 'WhatsApp not connected');
                }
                const jid = resolveJid(runtime, payload.to);
                if (!jid) throw new ControlRequestError(400, 'Invalid destination');
                const socket = runtime.sock;
                await socket.sendMessage(jid, { text: payload.message.trim() });
                if (socketIsCurrent(runtime, socket) && !runtime.socketClosed) rememberTarget(runtime, payload.to, jid);
            },
        },
    });
    http.createServer(handler).listen(8001, '127.0.0.1', () => {
        console.log('Multi-restaurant WhatsApp gateway on http://127.0.0.1:8001');
        restoreAllSessions().catch(() => console.warn('WhatsApp session restoration unavailable'));
    }).on('error', (err) => {
        console.error('Gateway HTTP failed to bind:', err.message);
        process.exit(1);
    });
}

try {
    eligibilityUrl(FASTAPI_URL);
    verifyCredentialDirectory(credentialFile);
    verifyCredentialDirectory(join(SESSIONS_ROOT, '.acl-check'), ['-RootOnly']);
    if (!activeToken(readCredentialStore().control)) throw new Error('Missing control credential');
    const release = acquireSessionWriter(SESSIONS_ROOT);
    process.once('exit', () => {
        try {
            release();
        } catch {
            console.warn('Session writer lock cleanup failed');
        }
    });
    process.once('SIGINT', () => process.exit(0));
    process.once('SIGTERM', () => process.exit(0));
} catch {
    console.error('Gateway startup refused. Verify credentials, the backend endpoint, and protected session storage.');
    process.exit(1);
}

console.log(`Starting multi-restaurant WhatsApp gateway (${POLL_SENDER})`);
startHttpServer();
