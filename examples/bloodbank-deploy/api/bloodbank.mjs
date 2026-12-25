// Vercel Node Function wrapper for a Blood-compiled Blood Bank API server.
//
// Vercel Functions run Node.js; a Blood program compiles to a native Linux x86_64
// executable. This function starts that executable on loopback the first time an
// instance handles a request and proxies every request to it. See README.md.
//
// Project root layout expected by Vercel:
//   api/bloodbank.mjs                        this file (copied to the repo root)
//   examples/bloodbank-deploy/bin/bloodbank-api   the compiled Linux binary
//   examples/bloodbank-web/dist              the static BloodX frontend

import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { constants as fsConstants } from 'node:fs';
import { access, chmod, copyFile, stat } from 'node:fs/promises';
import { request as httpRequest } from 'node:http';
import { connect } from 'node:net';
import path from 'node:path';

const DEFAULT_PORT = 8787;
const DEFAULT_BOOT_TIMEOUT_MS = 15000;
const DEFAULT_BINARY_CANDIDATES = [
  'examples/bloodbank-deploy/bin/bloodbank-api',
  'examples/bloodbank-hyper/bin/bloodbank-api',
  'examples/bloodbank-bloody/bin/bloodbank-api',
];
const SKIPPED_REQUEST_HEADERS = new Set([
  'host',
  'connection',
  'content-length',
  'accept-encoding',
  'transfer-encoding',
]);
const SKIPPED_RESPONSE_HEADERS = new Set(['transfer-encoding', 'connection']);

let server = null;

function positiveIntEnv(name, fallback) {
  const raw = process.env[name];
  if (!raw) return fallback;
  const value = Number.parseInt(raw, 10);
  return Number.isFinite(value) && value > 0 ? value : fallback;
}

function log(message) {
  console.log(`[bloodbank-function] ${message}`);
}

async function isExecutable(file) {
  try {
    await access(file, fsConstants.X_OK);
    return true;
  } catch {
    return false;
  }
}

async function isFile(file) {
  try {
    return (await stat(file)).isFile();
  } catch {
    return false;
  }
}

async function resolveBinary() {
  const configured = process.env.BLOODBANK_BIN;
  if (configured) {
    if (!(await isFile(configured))) {
      throw new Error(`BLOODBANK_BIN is set to ${configured}, but no file exists there`);
    }
    return path.resolve(configured);
  }
  const candidates = DEFAULT_BINARY_CANDIDATES.map((rel) => path.join(process.cwd(), rel));
  for (const candidate of candidates) {
    if (await isFile(candidate)) return candidate;
  }
  throw new Error(`no Blood API binary found; looked at: ${candidates.join(', ')}`);
}

// A bundled binary can lose its executable bit when Vercel archives the function.
// Copy it to /tmp (writable) and chmod it before the first spawn.
async function prepareBinary(binary) {
  if (await isExecutable(binary)) return binary;
  const info = await stat(binary);
  const digest = createHash('sha256')
    .update(`${binary}:${info.size}:${info.mtimeMs}`)
    .digest('hex')
    .slice(0, 12);
  const target = path.join('/tmp', `bloodbank-api-${digest}`);
  if (!(await isExecutable(target))) {
    await copyFile(binary, target);
    await chmod(target, 0o755);
    log(`copied non-executable bundled binary to ${target}`);
  }
  return target;
}

function probe(port) {
  return new Promise((resolve) => {
    const socket = connect({ host: '127.0.0.1', port });
    const done = (listening) => {
      socket.destroy();
      resolve(listening);
    };
    socket.setTimeout(250, () => done(false));
    socket.once('connect', () => done(true));
    socket.once('error', () => done(false));
  });
}

async function waitForListening(port, child, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (child.exitCode !== null) {
      throw new Error(`Blood API exited with code ${child.exitCode} during startup`);
    }
    if (await probe(port)) return;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  throw new Error(`Blood API did not listen on 127.0.0.1:${port} within ${timeoutMs} ms`);
}

async function startServer() {
  const binary = await prepareBinary(await resolveBinary());
  const port = positiveIntEnv('BLOODBANK_PORT', DEFAULT_PORT);
  const args = (process.env.BLOODBANK_ARGS ?? '').split(/\s+/).filter(Boolean);
  const child = spawn(binary, args, {
    env: {
      ...process.env,
      PORT: String(port),
      BLOODBANK_PORT: String(port),
      BLOODBANK_DB: process.env.BLOODBANK_DB ?? '/tmp/bloodbank.db',
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  child.stdout.on('data', (chunk) => log(`server: ${String(chunk).trimEnd()}`));
  child.stderr.on('data', (chunk) => log(`server error: ${String(chunk).trimEnd()}`));
  child.on('error', (err) => log(`spawn failed: ${err.message}`));

  const state = { child, port, binary };
  state.ready = waitForListening(port, child, positiveIntEnv('BLOODBANK_BOOT_TIMEOUT_MS', DEFAULT_BOOT_TIMEOUT_MS));
  state.ready.catch((err) => {
    log(`startup failed: ${err.message}`);
    try {
      child.kill();
    } catch {
      // already gone
    }
  });
  child.on('exit', (code, signal) => {
    log(`server exited code=${code} signal=${signal}`);
    if (server === state) server = null;
  });
  server = state;
  await state.ready;
  return state;
}

async function ensureServer() {
  if (server && server.child.exitCode === null) {
    await server.ready;
    return server;
  }
  if (server && server.child.exitCode !== null) server = null;
  return startServer();
}

function resetServer(state) {
  if (server === state) {
    try {
      state.child.kill();
    } catch {
      // already gone
    }
    server = null;
  }
}

function upstreamPath(url) {
  const override = url.searchParams.get('__path');
  if (override === null) return url.pathname + url.search;
  url.searchParams.delete('__path');
  const pathname = override.startsWith('/') ? override : `/${override}`;
  const query = url.searchParams.toString();
  return query ? `${pathname}?${query}` : pathname;
}

function forward(port, request, body, targetPath) {
  return new Promise((resolve, reject) => {
    const headers = {};
    for (const [name, value] of request.headers) {
      if (value === undefined) continue;
      const lower = name.toLowerCase();
      if (SKIPPED_REQUEST_HEADERS.has(lower)) continue;
      headers[lower] = value;
    }
    headers.host = `127.0.0.1:${port}`;
    headers.connection = 'close';
    headers['accept-encoding'] = 'identity';
    if (body) headers['content-length'] = String(body.length);

    const outgoing = httpRequest(
      { host: '127.0.0.1', port, method: request.method, path: targetPath, headers },
      (incoming) => {
        const chunks = [];
        incoming.on('data', (chunk) => chunks.push(chunk));
        incoming.on('end', () =>
          resolve({
            status: incoming.statusCode ?? 502,
            headers: incoming.headers,
            body: Buffer.concat(chunks),
          }),
        );
        incoming.on('error', reject);
      },
    );
    outgoing.on('error', reject);
    outgoing.setTimeout(positiveIntEnv('BLOODBANK_REQUEST_TIMEOUT_MS', 25000), () => {
      outgoing.destroy(new Error('Blood API request timed out'));
    });
    if (body) outgoing.write(body);
    outgoing.end();
  });
}

function responseHeaders(upstream) {
  const headers = new Headers();
  for (const [name, value] of Object.entries(upstream)) {
    if (value === undefined || SKIPPED_RESPONSE_HEADERS.has(name.toLowerCase())) continue;
    if (Array.isArray(value)) {
      for (const item of value) headers.append(name, item);
    } else {
      headers.set(name, value);
    }
  }
  return headers;
}

function jsonResponse(status, payload) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' },
  });
}

async function callBackend(state, request, body, targetPath) {
  try {
    return await forward(state.port, request, body, targetPath);
  } catch (err) {
    const dead = err && ['ECONNREFUSED', 'ECONNRESET', 'EPIPE'].includes(err.code);
    if (!dead) throw err;
    resetServer(state);
    const restarted = await ensureServer();
    return forward(restarted.port, request, body, targetPath);
  }
}

export default {
  async fetch(request) {
    let state;
    try {
      state = await ensureServer();
    } catch (err) {
      log(`backend unavailable: ${err.message}`);
      return jsonResponse(503, { error: 'blood_backend_unavailable', detail: err.message });
    }
    const url = new URL(request.url);
    const targetPath = upstreamPath(url);
    const body =
      request.method === 'GET' || request.method === 'HEAD'
        ? null
        : Buffer.from(await request.arrayBuffer());
    try {
      const upstream = await callBackend(state, request, body, targetPath);
      const responseBody = upstream.body.length > 0 ? upstream.body : null;
      return new Response(responseBody, {
        status: upstream.status,
        headers: responseHeaders(upstream.headers),
      });
    } catch (err) {
      log(`proxy error for ${targetPath}: ${err.message}`);
      return jsonResponse(502, { error: 'blood_backend_error', detail: err.message });
    }
  },
};
