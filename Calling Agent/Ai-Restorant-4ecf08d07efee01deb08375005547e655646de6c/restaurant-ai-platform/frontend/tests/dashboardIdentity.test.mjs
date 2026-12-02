import assert from 'node:assert/strict';
import test from 'node:test';
import {
  dashboardRequest, loadSessionToken, restoreSession, saveSessionToken, shopChatBody,
} from '../src/dashboardIdentity.ts';

const identityUrl = 'https://dashboard.test/api/auth/me';
const shop = {id: 2, name: 'Shop 2', currency: 'PKR', has_access_code: true};

function storage(initial) {
  const values = new Map(initial ? [['rap-session', JSON.stringify(initial)]] : []);
  return {
    getItem: key => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
    removeItem: key => values.delete(key),
  };
}

test('restore a shop from backend identity even when stored role and tenant are forged', async () => {
  const stored = storage({token: 'fixture-token', role: 'super', restaurant: {id: 1}});
  const token = loadSessionToken(stored);
  const session = await restoreSession(identityUrl, token, async (url, init) => {
    assert.equal(url, identityUrl);
    assert.equal(init.headers.Authorization, 'Bearer fixture-token');
    return Response.json({role: 'shop', restaurant: shop});
  });
  assert.deepEqual(session, {token, role: 'shop', restaurantId: 2, restaurant: shop});
  saveSessionToken(token, stored);
  assert.deepEqual(JSON.parse(stored.getItem('rap-session')), {token});
});

test('restore the backend super-admin role without a tenant', async () => {
  const stored = storage({token: 'fixture-token', role: 'shop', restaurant: {id: 1}});
  const token = loadSessionToken(stored);
  const session = await restoreSession(identityUrl, token, async () =>
    Response.json({role: 'super', restaurant: null}));
  assert.deepEqual(session, {token, role: 'super', restaurant: null});
});

test('a missing, deleted, disabled, or invalid identity cannot create a shop session', async () => {
  const invalid = [
    null, {}, {role: 'shop', restaurant: null}, {role: 'shop', restaurant: {...shop, id: undefined}},
    {role: 'shop', restaurant: {...shop, id: 0}}, {role: 'shop', restaurant: {...shop, id: '2'}},
    {role: 'shop', restaurant: {...shop, has_access_code: false}},
    {role: 'shop', restaurant: {...shop, name: undefined}},
    {role: 'super', restaurant: shop}, {role: 'gateway', restaurant: shop},
  ];
  for (const identity of invalid) {
    const result = await restoreSession(identityUrl, 'fixture-token', async () => Response.json(identity));
    assert.equal(result, null, JSON.stringify(identity));
  }
  assert.equal(await restoreSession(identityUrl, 'fixture-token', async () => new Response('not JSON')), null);
  assert.equal(loadSessionToken(storage({role: 'shop', restaurant: {id: 1}})), null);
});

test('stale credentials fail restoration while transient errors remain retryable', async () => {
  for (const status of [401, 403]) {
    assert.equal(await restoreSession(identityUrl, 'fixture-token', async () => new Response(null, {status})), null);
  }
  await assert.rejects(
    restoreSession(identityUrl, 'fixture-token', async () => new Response(null, {status: 503})),
    /Could not verify/,
  );
});

test('chat and authenticated requests keep the verified shop when display and storage IDs change', async () => {
  const stored = storage({token: 'fixture-token', restaurant: {id: 1}});
  const session = await restoreSession(identityUrl, loadSessionToken(stored), async () =>
    Response.json({role: 'shop', restaurant: shop}));
  session.restaurant.id = 1;
  stored.setItem('rap-session', JSON.stringify({token: 'fixture-token', role: 'super', restaurant: {id: 1}}));

  const seen = [];
  const request = dashboardRequest(session.token, () => true, () => assert.fail('unexpected logout'), async (url, init) => {
    seen.push([url, init.headers.get('Authorization'), init.body]);
    return Response.json({});
  });
  await request(`https://dashboard.test/api/menu?restaurant_id=${session.restaurantId}`);
  await request('https://dashboard.test/api/chat', {
    method: 'POST', headers: {'Content-Type': 'application/json', Authorization: 'Bearer wrong-token'},
    body: JSON.stringify(shopChatBody(session, 'menu', 'demo')),
  });
  assert.deepEqual(seen, [
    ['https://dashboard.test/api/menu?restaurant_id=2', 'Bearer fixture-token', undefined],
    ['https://dashboard.test/api/chat', 'Bearer fixture-token', '{"restaurant_id":2,"message":"menu","customer_key":"demo"}'],
  ]);
});

test('an authenticated 401 clears the active session and suppresses further requests', async () => {
  const stored = storage({token: 'fixture-token'});
  let current = true;
  let calls = 0;
  const request = dashboardRequest('fixture-token', () => current, () => {
    current = false;
    saveSessionToken(null, stored);
  }, async () => {
    calls++;
    return new Response(null, {status: 401});
  });
  assert.equal((await request('https://dashboard.test/api/orders')).status, 401);
  assert.equal(loadSessionToken(stored), null);
  assert.equal((await request('https://dashboard.test/api/orders')).status, 401);
  assert.equal(calls, 1);
});

test('a late 401 from an old session cannot sign out the current session', async () => {
  let current = true;
  let complete;
  const request = dashboardRequest('old-token', () => current, () => assert.fail('unexpected logout'),
    () => new Promise(resolve => {complete = resolve;}));
  const pending = request('https://dashboard.test/api/orders');
  current = false;
  complete(new Response(null, {status: 401}));
  assert.equal((await pending).status, 401);
});
