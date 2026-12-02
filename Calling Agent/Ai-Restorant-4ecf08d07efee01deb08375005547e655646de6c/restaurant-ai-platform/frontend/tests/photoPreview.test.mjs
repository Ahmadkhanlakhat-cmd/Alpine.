import assert from 'node:assert/strict';
import test from 'node:test';
import {dashboardRequest} from '../src/dashboardIdentity.ts';
import {replacePhotoPreview, uploadPhotoAndRefresh, watchPhotoPreview} from '../src/photoPreview.ts';

test('preview uses the bearer header and encoded tenant path, then revokes the object URL', async () => {
  const calls = [];
  const request = dashboardRequest('fixture-token', () => true, () => assert.fail('unexpected logout'),
    async (url, init) => {
      calls.push([url, init]);
      return new Response('fixture photo', {headers: {'Content-Type': 'image/png'}});
    });
  let cleanup;
  const preview = await new Promise(resolve => {
    cleanup = watchPhotoPreview(request, 'https://dashboard.test', 2, 'menu #1.png', resolve);
  });
  try {
    assert.equal(calls.length, 1);
    const [url, init] = calls[0];
    assert.equal(url, 'https://dashboard.test/media/2/menu%20%231.png');
    assert.equal(init.headers.get('Authorization'), 'Bearer fixture-token');
    assert.equal(init.cache, 'no-store');
    assert.equal(init.redirect, 'error');
    assert.equal(await (await fetch(preview)).text(), 'fixture photo');
  } finally {
    cleanup();
  }
  await assert.rejects(fetch(preview));
  assert.equal(calls[0][1].signal.aborted, true);
});

test('a superseded preview cannot publish a late object URL', async () => {
  let respond;
  let signal;
  const published = [];
  const cleanup = watchPhotoPreview((_url, init) => {
    signal = init.signal;
    return new Promise(resolve => { respond = resolve; });
  }, 'https://dashboard.test', 2, 'menu.png', url => published.push(url));
  cleanup();
  respond(new Response('late photo'));
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(signal.aborted, true);
  assert.deepEqual(published, []);
});

test('upload refreshes a same-name preview, revoking the old URL and the replacement on unmount', async () => {
  const api = 'https://dashboard.test';
  const calls = [];
  let photo = 'old photo';
  const request = dashboardRequest('fixture-token', () => true, () => assert.fail('unexpected logout'),
    async (url, init) => {
      calls.push([init.method ?? 'GET', url]);
      assert.equal(init.headers.get('Authorization'), 'Bearer fixture-token');
      if (init.method === 'POST') {
        assert.equal(init.body.get('file').name, 'menu.png');
        photo = await init.body.get('file').text();
      }
      return new Response(photo);
    });
  let cleanup;
  const preview = () => new Promise(resolve => {
    cleanup = replacePhotoPreview(request, api, 2, 'menu.png', url => { if (url) resolve(url); });
  });
  const oldUrl = await preview();
  let newUrl;
  try {
    assert.equal(await (await fetch(oldUrl)).text(), 'old photo');
    const data = new FormData();
    data.append('file', new Blob(['replacement photo']), 'menu.png');
    assert.equal(await uploadPhotoAndRefresh(request, api, 2, data, async () => {
      cleanup();
      newUrl = await preview();
    }), true);
    await assert.rejects(fetch(oldUrl));
    assert.equal(await (await fetch(newUrl)).text(), 'replacement photo');
    assert.deepEqual(calls, [
      ['GET', api + '/media/2/menu.png'],
      ['POST', api + '/api/admin/photos?restaurant_id=2'],
      ['GET', api + '/media/2/menu.png'],
    ]);
  } finally {
    cleanup();
  }
  await assert.rejects(fetch(newUrl));
});

test('failed replacement clears the prior preview and leaves the placeholder selected', async () => {
  const shown = ['old preview'];
  const cleanup = replacePhotoPreview(async () => new Response(null, {status: 404}),
    'https://dashboard.test', 2, 'missing.png', url => shown.push(url));
  try {
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(shown, ['old preview', null]);
  } finally {
    cleanup();
  }
});

test('a late earlier response cannot replace the current preview', async () => {
  let respondToOld;
  let current;
  const api = 'https://dashboard.test';
  const cleanupOld = replacePhotoPreview(
    () => new Promise(resolve => { respondToOld = resolve; }),
    api, 2, 'old.png', url => { current = url; },
  );
  cleanupOld();
  let cleanupNew;
  const currentUrl = await new Promise(resolve => {
    cleanupNew = replacePhotoPreview(async () => new Response('current photo'),
      api, 2, 'current.png', url => {
        current = url;
        if (url) resolve(url);
      });
  });
  try {
    respondToOld(new Response('late photo'));
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(current, currentUrl);
    assert.equal(await (await fetch(current)).text(), 'current photo');
  } finally {
    cleanupNew();
  }
  await assert.rejects(fetch(currentUrl));
});
