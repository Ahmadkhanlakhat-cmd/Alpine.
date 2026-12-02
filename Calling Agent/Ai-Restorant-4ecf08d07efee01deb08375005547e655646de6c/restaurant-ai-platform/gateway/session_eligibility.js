import {activeToken, validTenantId} from './gateway_credentials.js';

export function eligibilityUrl(chatUrl) {
    const url = new URL(chatUrl);
    const loopback = ['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname);
    if (url.username || url.password || url.search || url.hash
        || (url.protocol !== 'https:' && !(url.protocol === 'http:' && loopback))
        || !/\/api\/chat\/?$/.test(url.pathname)) {
        throw new Error('Invalid backend chat endpoint');
    }
    url.pathname = url.pathname.replace(/\/api\/chat\/?$/, '/api/internal/gateway/session-eligibility');
    return url.href;
}

export async function checkSessionEligibility(id, chatUrl, store, get) {
    if (!validTenantId(id)) return false;
    const tenant = activeToken(store.tenants[String(id)]);
    const control = activeToken(store.control);
    if (!tenant || !control) return false;
    try {
        const {data} = await get(eligibilityUrl(chatUrl), {
            timeout: 5000, maxRedirects: 0, proxy: false,
            headers: {'X-Gateway-Control-Token': control, 'X-Gateway-Tenant-Token': tenant},
        });
        return data?.restaurant_id === id && data.eligible === true;
    } catch {
        throw new Error('Session eligibility unavailable');
    }
}
