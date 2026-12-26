const test = require('node:test');
const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const { executeWorkload, isSamacharCapability, extractCapabilityId } = require('./samachar_participant');

test('extractCapabilityId and isSamacharCapability classify Samachar vs external workloads', () => {
  assert.equal(extractCapabilityId('cap-samachar-intelligence-query'), 'cap-samachar-intelligence-query');
  assert.equal(extractCapabilityId({ capability_id: 'cap-guptachar-ingest' }), 'cap-guptachar-ingest');
  assert.equal(extractCapabilityId({ foo: 'bar' }), null);

  assert.equal(isSamacharCapability('cap-samachar-intelligence-query'), true);
  assert.equal(isSamacharCapability({ capability_id: 'cap-guptachar-query' }), true);
  assert.equal(isSamacharCapability('cap-mangrove-monitoring'), false);
  assert.equal(isSamacharCapability('my-processing-task'), false);
});

test('executeWorkload rejects missing trace_id, execution_id, or Sarathi token', async () => {
  await assert.rejects(
    () => executeWorkload({ capability_id: 'cap-samachar-intelligence-query' }, '', 'exec-1', { token: 't' }),
    /trace_id and execution_id are required/
  );
  await assert.rejects(
    () => executeWorkload({ capability_id: 'cap-samachar-intelligence-query' }, 'trace-1', 'exec-1', {}),
    /Sarathi bridge_signature token is required/
  );
});

test('executeWorkload delegates non-Samachar workloads to TANTRA_DEFAULT_PARTICIPANT', async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'tnt-default-'));
  const defaultPath = path.join(tmpDir, 'default_part.js');
  fs.writeFileSync(
    defaultPath,
    'module.exports = { executeWorkload: async (w, t, e) => ({ delegated: true, workload: w, trace_id: t, execution_id: e }) };'
  );
  const prev = process.env.TANTRA_DEFAULT_PARTICIPANT;
  process.env.TANTRA_DEFAULT_PARTICIPANT = defaultPath;
  try {
    const res = await executeWorkload('cap-mangrove-monitoring', 't-123', 'e-456', {});
    assert.equal(res.delegated, true);
    assert.equal(res.workload, 'cap-mangrove-monitoring');
  } finally {
    if (prev === undefined) delete process.env.TANTRA_DEFAULT_PARTICIPANT;
    else process.env.TANTRA_DEFAULT_PARTICIPANT = prev;
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test('executeWorkload forwards Samachar request, strips guptachar_authorization from body, and propagates errors', async () => {
  let seenHeaders = null;
  let seenBody = null;
  let statusToReturn = 200;

  const server = http.createServer((req, res) => {
    seenHeaders = req.headers;
    let raw = '';
    req.on('data', chunk => { raw += chunk; });
    req.on('end', () => {
      seenBody = JSON.parse(raw);
      res.writeHead(statusToReturn, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify(statusToReturn === 200 ? { status: 'completed', trace_id: seenBody.trace_id } : { detail: 'Denied' }));
    });
  });

  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const port = server.address().port;

  // Re-require with SAMACHAR_BASE_URL set
  const prevUrl = process.env.SAMACHAR_BASE_URL;
  process.env.SAMACHAR_BASE_URL = `http://127.0.0.1:${port}`;
  delete require.cache[require.resolve('./samachar_participant')];
  const fresh = require('./samachar_participant');

  try {
    const out = await fresh.executeWorkload(
      { capability_id: 'cap-guptachar-ingest', text: 'classified', guptachar_authorization: 'Bearer gup-tok' },
      'trace-abc',
      'exec-xyz',
      { token: 'sarathi-tok' }
    );
    assert.equal(out.status, 'completed');
    assert.equal(seenHeaders['authorization'], 'Bearer sarathi-tok');
    assert.equal(seenHeaders['x-guptachar-authorization'], 'Bearer gup-tok');
    assert.equal(seenHeaders['x-sarathi-trace-id'], 'trace-abc');
    assert.equal(seenBody.workload.guptachar_authorization, undefined);

    statusToReturn = 403;
    await assert.rejects(
      () => fresh.executeWorkload({ capability_id: 'cap-guptachar-ingest' }, 'trace-abc', 'exec-xyz', { token: 'sarathi-tok' }),
      err => err.response && err.response.status === 403
    );
  } finally {
    if (prevUrl === undefined) delete process.env.SAMACHAR_BASE_URL;
    else process.env.SAMACHAR_BASE_URL = prevUrl;
    delete require.cache[require.resolve('./samachar_participant')];
    server.close();
  }
});
