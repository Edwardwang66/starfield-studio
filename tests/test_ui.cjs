const test = require('node:test');
const assert = require('node:assert/strict');
const { createClient, safeAssetUrl, describeError, summarizeFrames, formatMetricNumber } = require('../starfield/static/app.js');
const { pairingAddress } = require('../starfield/static/app.js');

test('every literal control reference exists exactly once in the delivered HTML', () => {
  const fs = require('node:fs');
  const path = require('node:path');
  const html = fs.readFileSync(path.join(__dirname, '../starfield/static/index.html'), 'utf8');
  const js = fs.readFileSync(path.join(__dirname, '../starfield/static/app.js'), 'utf8');
  const ids = [...html.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]);
  assert.equal(ids.length, new Set(ids).size, 'duplicate DOM ID');
  for (const match of js.matchAll(/\$\('([^']+)'\)/g)) assert.ok(ids.includes(match[1]), `missing control: ${match[1]}`);
});

test('USB mode never silently substitutes Wi-Fi or the phone gateway', () => {
  assert.equal(pairingAddress('usb', ['http://192.168.1.2:8765'], '', 'http://localhost:8765'), '');
  assert.equal(pairingAddress('usb', [], 'http://172.20.10.5:8765', 'http://localhost:8765'), 'http://172.20.10.5:8765');
  assert.equal(pairingAddress('wifi', ['http://192.168.1.2:8765'], 'http://172.20.10.5:8765', 'http://localhost:8765'), 'http://192.168.1.2:8765');
});

test('small nonzero noise estimates remain visibly nonzero', () => {
  assert.equal(formatMetricNumber(0.003), '3.00e-3');
  assert.equal(formatMetricNumber(0), '0');
  assert.equal(formatMetricNumber(2.238), '2.24');
});

test('API requests include a bearer token and preserve structured backend errors', async () => {
  let request;
  const client = createClient(() => 'test-token', async (url, init) => {
    request = { url, init };
    return { ok: false, status: 409, json: async () => ({ detail: 'Session changed; reconnect phone.' }) };
  });
  await assert.rejects(() => client('/api/session', { method: 'POST', json: { name: 'Sky' } }), /Session changed/);
  assert.equal(request.init.headers.Authorization, 'Bearer test-token');
  assert.equal(request.init.body, '{"name":"Sky"}');
});

test('401 responses retain their status so the interface can stop polling', async () => {
  const client = createClient(() => 'bad', async () => ({ ok: false, status: 401, json: async () => ({ detail: 'Unauthorized' }) }));
  await assert.rejects(() => client('/api/state'), error => error.status === 401);
});

test('authenticated images use blob responses and refuse redirects', async () => {
  const blob = new Blob(['image']);
  let options;
  const client = createClient(() => 'secret', async (url, init) => {
    options = init;
    assert.equal(url, '/api/files/image.png');
    return { ok: true, blob: async () => blob };
  });
  assert.equal(await client('/api/files/image.png', { responseType: 'blob' }), blob);
  assert.equal(options.redirect, 'error');
  assert.equal(options.headers.Authorization, 'Bearer secret');
});

test('file uploads preserve binary body and checksum header', async () => {
  const bytes = new Uint8Array([0, 255, 1]);
  const client = createClient(() => 'secret', async (url, init) => {
    assert.equal(init.body, bytes);
    assert.equal(init.headers['X-Content-SHA256'], 'abc123');
    assert.equal(init.method, 'PUT');
    return { ok: true, json: async () => ({ accepted: true }) };
  });
  assert.deepEqual(await client('/api/frames/iphone/frame', { method: 'PUT', body: bytes, headers: { 'X-Content-SHA256': 'abc123' } }), { accepted: true });
});

test('preview requests cannot leak the session token to another origin', () => {
  assert.equal(safeAssetUrl('/api/files/a%20b.png', 'http://localhost:8765'), '/api/files/a%20b.png');
  assert.equal(safeAssetUrl('http://localhost:8765/api/files/a.png', 'http://localhost:8765'), '/api/files/a.png');
  assert.throws(() => safeAssetUrl('https://external.test/api/files/a.png', 'http://localhost:8765'), /same-origin/);
  assert.throws(() => safeAssetUrl('/api/reset', 'http://localhost:8765'), /file endpoint/);
});

test('remote TIFF exports are allowed only for the exact device download route', () => {
  assert.throws(() => safeAssetUrl('/api/export/canon', 'http://localhost:8765'), /file endpoint/);
  assert.equal(safeAssetUrl('/api/export/canon', 'http://localhost:8765', true), '/api/export/canon');
  assert.throws(() => safeAssetUrl('/api/export/all', 'http://localhost:8765', true), /file endpoint/);
  assert.throws(() => safeAssetUrl('http://other.test/api/export/canon', 'http://localhost:8765', true), /same-origin/);
});

test('calibration and intentionally excluded frames are not counted as pending', () => {
  assert.deepEqual(summarizeFrames([{status:'calibration'}, {status:'excluded'}]), {total:2, ready:2, pending:0, failed:0});
});

test('upload progress counts only outcomes received, without invented device telemetry', () => {
  assert.deepEqual(summarizeFrames([{status:'processed'},{status:'queued'},{status:'error'},{status:'accepted'}]), {total:4, ready:2, pending:1, failed:1});
  assert.equal(describeError({ detail: [{ msg: 'Required value', loc: ['body','name'] }] }), 'body.name: Required value');
});
