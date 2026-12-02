export function socketIsCurrent(runtime, socket, epoch = runtime.sessionEpoch) {
    return epoch === runtime.sessionEpoch && runtime.sock === socket && !runtime.activeStop;
}

export function generationGuard(runtime) {
    const epoch = runtime.sessionEpoch;
    return () => runtime.sessionEpoch === epoch && !runtime.activeStop;
}

export function authOperation(runtime, current, operation) {
    if (!current()) return Promise.resolve();
    const work = Promise.resolve().then(() => current() ? operation() : undefined);
    runtime.pendingAuth.add(work);
    return work.finally(() => runtime.pendingAuth.delete(work));
}

export function invalidateSocket(runtime) {
    runtime.sessionEpoch += 1;
    if (runtime.sock) runtime.closingSocket = runtime.sock;
    runtime.sock = null;
}

export async function endSocket(socket) {
    if (!socket) return;
    await socket.end(undefined);
    if (socket.ws && !socket.ws.isClosed) await socket.ws.close();
    if (socket.ws && !socket.ws.isClosed) throw new Error('Session socket did not close');
}

function drainSocket(runtime) {
    if (runtime.closingWork) return runtime.closingWork;
    const socket = runtime.closingSocket;
    if (!socket) return Promise.resolve();
    const work = endSocket(socket).then(() => {
        if (runtime.closingSocket === socket) runtime.closingSocket = null;
    }).finally(() => { runtime.closingWork = null; });
    runtime.closingWork = work;
    return work;
}

export function onSessionEvent(socket, name, current, handler, onError) {
    socket.ev.on(name, async (...args) => {
        if (!current()) return;
        try {
            await handler(...args);
        } catch {
            if (current()) onError();
        }
    });
}

export function startGeneration(runtime, start) {
    if (runtime.activeStop) return Promise.reject(new Error('Session cleanup in progress'));
    if (runtime.cleanupRequired) return Promise.reject(new Error('Retry session cleanup before starting'));
    if (runtime.activeStart) return runtime.activeStart;
    invalidateSocket(runtime);
    const epoch = runtime.sessionEpoch;
    const current = generationGuard(runtime);
    const work = Promise.resolve().then(async () => {
        await drainSocket(runtime);
        await Promise.allSettled(runtime.pendingAuth);
        if (current()) await start(current, epoch);
        return runtime;
    }).finally(() => {
        if (runtime.activeStart === work) runtime.activeStart = null;
    });
    runtime.activeStart = work;
    return work;
}

export async function openGenerationSocket(current, loadAuth, loadVersion, makeSocket, publish) {
    const auth = await loadAuth();
    if (!current()) return null;
    const version = await loadVersion();
    if (!current()) return null;
    const socket = makeSocket(auth, version);
    if (!current()) {
        await endSocket(socket);
        return null;
    }
    publish(socket);
    return {socket, auth};
}

export function stopGeneration(runtime, cleanup, beginCleanup = () => {}) {
    runtime.lifecycleEpoch += 1;
    invalidateSocket(runtime);
    if (runtime.activeStop) return runtime.activeStop;
    runtime.cleanupRequired = true;
    runtime.activeStart = null;
    const work = Promise.resolve().then(async () => {
        try {
            beginCleanup();
        } finally {
            await drainSocket(runtime);
        }
        await Promise.allSettled(runtime.pendingAuth);
        await cleanup();
        runtime.cleanupRequired = false;
    }).finally(() => {
        if (runtime.activeStop === work) runtime.activeStop = null;
    });
    runtime.activeStop = work;
    return work;
}
