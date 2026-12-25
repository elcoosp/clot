#!/usr/bin/env node
// Stand-in for the compiled Blood Bank API binary. Speaks the same JSON shapes
// the Node wrapper expects to proxy, so the wrapper can be tested without Blood.
import { createServer } from 'node:http';

const port = Number(process.env.PORT ?? process.env.BLOODBANK_PORT ?? 8787);
const db = process.env.BLOODBANK_DB ?? null;

const server = createServer((req, res) => {
  const url = new URL(req.url, `http://127.0.0.1:${port}`);
  const chunks = [];
  req.on('data', (chunk) => chunks.push(chunk));
  req.on('end', () => {
    const body = Buffer.concat(chunks).toString('utf8');
    const send = (status, payload) => {
      const text = JSON.stringify(payload);
      res.writeHead(status, { 'content-type': 'application/json', 'content-length': Buffer.byteLength(text) });
      res.end(text);
    };
    if (url.pathname === '/api/health') {
      return send(200, { ok: true, backend: 'fake-blood', pid: process.pid, db });
    }
    if (url.pathname === '/api/donors' && req.method === 'GET') {
      return send(200, {
        donors: [{ id: 1, name: 'Ada Lovelace', blood_group: 'O-' }],
        query: Object.fromEntries(url.searchParams),
        db,
      });
    }
    if (url.pathname === '/api/donors' && req.method === 'POST') {
      return send(201, { created: JSON.parse(body || '{}'), method: req.method });
    }
    send(404, { error: 'not_found', path: url.pathname });
  });
});

server.listen(port, '127.0.0.1', () => console.log(`fake blood backend listening on ${port}`));
process.on('SIGTERM', () => server.close(() => process.exit(0)));
