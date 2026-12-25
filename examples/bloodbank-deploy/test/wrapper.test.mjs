// Local tests for the Vercel Node wrapper. Run with:
//   node --test examples/bloodbank-deploy/test/
// The fake backend stands in for the compiled Blood binary.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { chmod, copyFile, mkdtemp, readFile, rm, stat } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';

const run = promisify(execFile);
const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.dirname(here);
const port = 18000 + (process.pid % 2000);

let scratch;
let bundledBinary;
let app;

before(async () => {
  scratch = await mkdtemp(path.join(tmpdir(), 'bloodbank-wrapper-'));
  bundledBinary = path.join(scratch, 'bloodbank-api');
  await copyFile(path.join(here, 'fake-backend.mjs'), bundledBinary);
  const mode = (await stat(bundledBinary)).mode;
  await chmod(bundledBinary, mode & 0o666);
  assert.equal((await stat(bundledBinary)).mode & 0o111, 0, 'bundled copy should start non-executable');
  process.env.BLOODBANK_BIN = bundledBinary;
  process.env.BLOODBANK_PORT = String(port);
  process.env.BLOODBANK_DB = path.join(scratch, 'bloodbank.db');
  process.env.BLOODBANK_BOOT_TIMEOUT_MS = '10000';
  ({ default: app } = await import(path.join(root, 'api', 'bloodbank.mjs')));
});

after(async () => {
  try {
    const health = await call('?__path=/api/health');
    const { pid } = await health.json();
    process.kill(pid, 'SIGTERM');
  } catch {
    // the backend is already gone
  }
  await rm(scratch, { recursive: true, force: true });
});

function call(pathAndQuery, init) {
  return app.fetch(new Request(`http://localhost/api/bloodbank${pathAndQuery}`, init));
}

test('boots a non-executable bundled binary and proxies a GET with query', async () => {
  const response = await call('?__path=/api/donors&group=O-');
  assert.equal(response.status, 200);
  const body = await response.json();
  assert.equal(body.donors[0].name, 'Ada Lovelace');
  assert.deepEqual(body.query, { group: 'O-' });
  assert.equal(body.db, process.env.BLOODBANK_DB);
});

test('forwards method, body and status code', async () => {
  const response = await call('?__path=/api/donors', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ name: 'Grace Hopper', blood_group: 'AB+' }),
  });
  assert.equal(response.status, 201);
  const body = await response.json();
  assert.equal(body.method, 'POST');
  assert.equal(body.created.name, 'Grace Hopper');
  assert.equal(body.created.blood_group, 'AB+');
});

test('passes through backend error statuses', async () => {
  const response = await call('?__path=/api/unknown');
  assert.equal(response.status, 404);
  assert.equal((await response.json()).error, 'not_found');
});

test('restarts the backend after it dies', async () => {
  const first = await (await call('?__path=/api/health')).json();
  process.kill(first.pid, 'SIGKILL');
  let second = first;
  const deadline = Date.now() + 8000;
  while (Date.now() < deadline && second.pid === first.pid) {
    await new Promise((resolve) => setTimeout(resolve, 100));
    const response = await call('?__path=/api/health');
    assert.equal(response.status, 200);
    second = await response.json();
  }
  assert.notEqual(second.pid, first.pid);
  assert.equal(second.ok, true);
});

test('answers 503 with a diagnostic when the binary is missing', async () => {
  const script = [
    "import app from './api/bloodbank.mjs';",
    "const res = await app.fetch(new Request('http://localhost/api/bloodbank?__path=/api/health'));",
    'console.log(res.status);',
    'console.log(await res.text());',
  ].join('\n');
  const { stdout } = await run(process.execPath, ['--input-type=module', '-e', script], {
    cwd: root,
    env: { ...process.env, BLOODBANK_BIN: path.join(scratch, 'does-not-exist') },
  });
  const lines = stdout.trim().split('\n');
  const statusAt = lines.findIndex((line) => /^\d{3}$/.test(line));
  assert.ok(statusAt >= 0, `expected a status line in: ${stdout}`);
  assert.equal(lines[statusAt], '503');
  const body = JSON.parse(lines[statusAt + 1]);
  assert.equal(body.error, 'blood_backend_unavailable');
  assert.match(body.detail, /BLOODBANK_BIN/);
});

test('vercel.json is valid JSON and wires the function', async () => {
  const config = JSON.parse(await readFile(path.join(root, 'vercel.json'), 'utf8'));
  assert.ok(config.functions['api/bloodbank.mjs']);
  assert.ok(config.rewrites.some((rule) => rule.destination.includes('/api/bloodbank')));
});
