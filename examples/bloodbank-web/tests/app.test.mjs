// Node checks for the SPA's API-base handling: scheme allow-list, fallback and URL cleanup.
// Run with: node --test examples/bloodbank-web/tests/app.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';

const here = dirname(fileURLToPath(import.meta.url));
const source = readFileSync(join(here, '..', 'assets', 'app.js'), 'utf8');
const DEFAULT_API = 'http://127.0.0.1:8080';

async function boot(search, windowApi) {
  const handlers = {};
  const apiEl = { textContent: '' };
  const toast = { textContent: '', dataset: {} };
  const calls = [];
  const document = {
    querySelector(selector) {
      if (selector === '[data-field="api-base"]') return apiEl;
      if (selector === '[data-field="toast"]') return toast;
      if (selector === 'main section[data-page]') return { dataset: { page: 'dashboard' } };
      return null;
    },
    addEventListener(name, fn) {
      handlers[name] = fn;
    },
    getElementById() {
      return { replaceChildren() {}, append() {} };
    },
    createElement() {
      return { append() {}, textContent: '', value: '', dataset: {}, className: '', colSpan: 0 };
    },
    createDocumentFragment() {
      return { append() {} };
    },
  };
  const fetch = async (url) => {
    calls.push(String(url));
    return { ok: true, status: 200, text: async () => '[]' };
  };
  const context = {
    window: { BLOODBANK_API: windowApi },
    document,
    location: { search, href: `http://localhost/index.html${search}` },
    URLSearchParams,
    URL,
    fetch,
    setTimeout,
    clearTimeout,
    FormData: class {},
    HTMLFormElement: class {},
  };
  vm.runInNewContext(source, context);
  handlers['bloodx:render']();
  await new Promise((resolve) => setTimeout(resolve, 10));
  return { calls, apiEl, toast };
}

test('uses the default API base when no ?api is given', async () => {
  const { calls, apiEl } = await boot('');
  assert.equal(apiEl.textContent, DEFAULT_API);
  assert.ok(calls.length > 0);
  for (const url of calls) assert.ok(url.startsWith(`${DEFAULT_API}/`), url);
});

test('accepts an http(s) ?api and strips trailing slash, query and hash', async () => {
  const { calls, apiEl } = await boot('?api=https%3A%2F%2Fapi.example.test%2Fbase%2F%3Fx%3D1%23frag');
  assert.equal(apiEl.textContent, 'https://api.example.test/base');
  assert.ok(calls.includes('https://api.example.test/base/donors'));
  assert.ok(calls.every((url) => url.startsWith('https://api.example.test/base/')));
});

test('rejects javascript:, data: and credentials in ?api', async () => {
  for (const bad of ['javascript:alert(1)', 'data:text/html,<script>alert(1)</script>', 'https://user:pass@evil.test']) {
    const { calls, apiEl, toast } = await boot(`?api=${encodeURIComponent(bad)}`);
    assert.equal(apiEl.textContent, DEFAULT_API, bad);
    assert.ok(calls.every((url) => url.startsWith(`${DEFAULT_API}/`)), bad);
    assert.match(toast.textContent, /Ignored an unsafe API base/);
  }
});

test('window.BLOODBANK_API is subject to the same scheme check', async () => {
  const { calls, apiEl } = await boot('', 'javascript:alert(1)');
  assert.equal(apiEl.textContent, DEFAULT_API);
  assert.ok(calls.every((url) => url.startsWith(`${DEFAULT_API}/`)));
});
