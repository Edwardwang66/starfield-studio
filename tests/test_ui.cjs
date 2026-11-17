const test = require('node:test');
const assert = require('node:assert/strict');
const { createClient, safeAssetUrl, describeError, summarizeFrames, formatMetricNumber } = require('../starfield/static/app.js');
const { pairingAddress } = require('../starfield/static/app.js');
const { createBenchmarkLoader, benchmarkStatus, studyComparisonFields } = require('../starfield/static/app.js');
const { alignmentContext, sameAlignmentContext } = require('../starfield/static/app.js');
const { createPairScanner, pairOptions, pairGroup } = require('../starfield/static/app.js');

test('rescanning a folder preserves its custom training group', () => {
  assert.equal(pairGroup('/sky','/sky','night1','capture_hash'), 'night1');
  assert.equal(pairGroup('/sky','/sky','','capture_hash'), 'capture_hash');
  assert.equal(pairGroup('/sky','/elsewhere','night1','capture_other'), 'capture_other');
});

test('folder workbench drops a scan from an obsolete folder or connection', async () => {
  let context='a', complete;
  const scan=createPairScanner((path, options) => {
    assert.equal(path,'/api/pairs/scan'); assert.equal(options.json.folder,'/capture');
    return new Promise(resolve=>{complete=resolve;});
  },()=>context);
  const old=scan('/capture'); context='b'; complete({files:[]});
  assert.equal(await old,null);
  const current=scan('/capture'); complete({files:[]}); assert.deepEqual(await current,{files:[]});
});

test('known device labels are not assigned to the opposite training role', () => {
  const files=[{name:'p',device:'iphone'},{name:'c',device:'canon'},{name:'u',device:'unknown'}];
  assert.deepEqual(pairOptions(files,'iphone').map(f=>f.name),['p','u']);
  assert.deepEqual(pairOptions(files,'canon').map(f=>f.name),['c','u']);
});

test('alignment is bound to both the visible session and connection epoch', () => {
  const state = {session: {id:'s1'}, alignment:{session_id:'s1', epoch:'e1'}};
  const context = alignmentContext(state);
  assert.deepEqual(context, {session_id:'s1', epoch:'e1'});
  assert.equal(sameAlignmentContext(context, state), true);
  assert.equal(sameAlignmentContext(context, {...state, alignment:{session_id:'s1', epoch:'e2'}}), false);
  assert.equal(sameAlignmentContext(context, {...state, session:{id:'s2'}}), false);
  assert.throws(() => alignmentContext(null), /Connect/);
});

test('benchmark requests are explicit and obsolete session results are discarded', async () => {
  let calls = 0, context = 'session-a', complete;
  const report = { readiness: 'incomplete', parity: null };
  const load = createBenchmarkLoader(path => {
    assert.equal(path, '/api/benchmark');
    calls++;
    return new Promise(resolve => { complete = resolve; });
  }, () => context);
  assert.equal(calls, 0, 'creating the loader must not fetch or start polling');
  const obsolete = load();
  context = 'session-b';
  complete(report);
  assert.equal(await obsolete, null);
  const current = load();
  complete(report);
  assert.equal(await current, report);
  assert.equal(calls, 2);
});

test('prepared benchmark data is never presented as validated or scored', () => {
  assert.match(benchmarkStatus({readiness: 'prepared_unvalidated', group_id: 'sky-1'}), /Prepared, not validated.*sky-1.*Not scored/);
  assert.match(benchmarkStatus({readiness: 'incomplete'}), /Incomplete preparation.*not assigned.*Not scored/);
});

test('benchmark reply must match requested session even before the next status poll', async () => {
  const load = createBenchmarkLoader(async path => {
    assert.equal(path, '/api/benchmark?session_id=session-a');
    return {session_id:'session-b', group_id:'wrong-group'};
  }, () => 'unchanged-client-context', () => 'session-a');
  assert.equal(await load(), null);
});

test('optional comparison metadata preserves missing values and rejects invalid durations', () => {
  assert.deepEqual(studyComparisonFields({}), {phone_capture_seconds:null, canon_capture_seconds:null, comparison_grid_id:'', reference_set_id:''});
  assert.deepEqual(studyComparisonFields({phone_capture_seconds:' 12.5 ', canon_capture_seconds:'86400', comparison_grid_id:' grid-a ', reference_set_id:' ref-b '}), {phone_capture_seconds:12.5, canon_capture_seconds:86400, comparison_grid_id:'grid-a', reference_set_id:'ref-b'});
  for (const invalid of ['0', '-1', 'NaN', 'Infinity', '86400.1']) {
    assert.throws(() => studyComparisonFields({phone_capture_seconds:invalid}), /Capture durations/);
  }
});

test('delivered desktop UI is English, including dynamic labels and accessibility text', () => {
  const fs = require('node:fs');
  const path = require('node:path');
  for (const filename of ['index.html', 'app.js', 'style.css']) {
    const source = fs.readFileSync(path.join(__dirname, '../starfield/static', filename), 'utf8');
    assert.doesNotMatch(source, /\p{Script=Han}/u, `${filename} contains untranslated UI text`);
    if (filename === 'index.html') assert.match(source, /<html\s+lang="en">/);
    for (const call of source.matchAll(/\.toLocale(?:Date|Time)String\(([^)]*)\)/g)) {
      assert.match(call[1], /^'en-US'(?:,|$)/, 'UI dates and times must not inherit the system language');
    }
  }
  assert.equal(describeError(null), 'Request incomplete. Check the session log.');
});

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
