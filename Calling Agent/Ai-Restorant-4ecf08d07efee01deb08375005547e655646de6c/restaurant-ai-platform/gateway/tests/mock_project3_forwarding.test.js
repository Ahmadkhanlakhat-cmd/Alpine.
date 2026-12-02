import assert from 'node:assert/strict';
import test from 'node:test';
import {forwardChat} from '../gateway_chat.js';

test('gateway forwarding preserves supplied provider and channel identity fields', async () => {
    const token = 'in_' + 'X'.repeat(43);
    const payload = {
        restaurant_id: 7,
        account_id: 'fixture-business-account',
        customer_key: 'fixture-sender',
        provider_message_id: 'fixture-provider-message',
        message: 'do pizza chahiye',
    };
    const readStore = () => ({tenants: {7: {token, expires_at: 4102444800}}});
    const response = await forwardChat(async (url, forwarded, options) => {
        assert.equal(url, 'https://fixture.invalid/api/chat');
        assert.deepEqual(forwarded, payload);
        assert.equal(options.headers['X-Gateway-Tenant-Token'], token);
        assert.equal(options.maxRedirects, 0);
        assert.equal(options.proxy, false);
        return {data: {reply: 'fixture reply'}};
    }, readStore, 'https://fixture.invalid/api/chat', payload);
    assert.deepEqual(response, {reply: 'fixture reply'});
});
