import {activeToken, validTenantId} from './gateway_credentials.js';

export async function forwardChat(post, readStore, url, payload) {
    let credential;
    try {
        if (validTenantId(payload.restaurant_id)) {
            credential = activeToken(readStore().tenants[String(payload.restaurant_id)]);
        }
    } catch {
        throw new Error('Gateway tenant credentials unavailable');
    }
    if (!credential) throw new Error('Gateway tenant credentials unavailable');

    try {
        const response = await post(url, payload, {
            timeout: 20000,
            maxRedirects: 0,
            proxy: false,
            headers: {'X-Gateway-Tenant-Token': credential},
        });
        return response.data;
    } catch {
        throw new Error('Backend gateway chat failed');
    }
}


// A transport-level guard only. Canonical order replay and restart recovery
// require a durable operation ledger at the order boundary.
export function createInboundDeduplicator(limit = 2048) {
    const pending = new Set();
    const completed = new Set();
    return async (account, sender, providerId, forward) => {
        if (!providerId) return forward();
        const key = JSON.stringify([account, sender, providerId]);
        if (pending.has(key) || completed.has(key)) return undefined;
        pending.add(key);
        try {
            const result = await forward();
            completed.add(key);
            if (completed.size > limit) completed.delete(completed.values().next().value);
            return result;
        } finally {
            pending.delete(key);
        }
    };
}

export function inboundChatPayload(restaurantId, customerKey, message, providerId) {
    const identity = typeof providerId === 'string' && providerId.trim() && providerId.length <= 200
        ? {provider_message_id: providerId} : {};
    return {restaurant_id: restaurantId, customer_key: customerKey, message, ...identity};
}
