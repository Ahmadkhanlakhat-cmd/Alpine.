import assert from 'node:assert/strict';
import test from 'node:test';
import {createInboundDeduplicator, inboundChatPayload} from '../gateway_chat.js';

test('live message payload keeps its provider ID and existing restaurant mapping', () => {
    assert.deepEqual(inboundChatPayload(7, 'sender', 'message', 'provider-1'), {
        restaurant_id: 7, customer_key: 'sender', message: 'message', provider_message_id: 'provider-1',
    });
    assert.deepEqual(inboundChatPayload(7, 'sender', 'message', undefined), {
        restaurant_id: 7, customer_key: 'sender', message: 'message',
    });
});

test('duplicates are suppressed during forwarding and after acknowledgement', async () => {
    const forward = createInboundDeduplicator();
    let resolve;
    const first = forward('account', 'sender', 'id', () => new Promise(done => { resolve = done; }));
    const unexpected = () => assert.fail('duplicate should not be forwarded');
    assert.equal(await forward('account', 'sender', 'id', unexpected), undefined);
    resolve('accepted');
    assert.equal(await first, 'accepted');
    assert.equal(await forward('account', 'sender', 'id', unexpected), undefined);
    assert.equal(await forward('other-account', 'sender', 'id', () => 'accepted'), 'accepted');
    assert.equal(await forward('account', 'other-sender', 'id', () => 'accepted'), 'accepted');
});

test('a failed transport attempt releases the same identity and completed history is bounded', async () => {
    const forward = createInboundDeduplicator(1);
    await assert.rejects(forward('account', 'sender', 'id', () => { throw new Error('fixture timeout'); }));
    assert.equal(await forward('account', 'sender', 'id', () => 'retry'), 'retry');
    await forward('account', 'sender', 'next', () => 'next');
    assert.equal(await forward('account', 'sender', 'id', () => 'evicted'), 'evicted');
});
