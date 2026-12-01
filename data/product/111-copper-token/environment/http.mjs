import { createServer } from 'node:http';
import { existsSync, mkdirSync, readFileSync, renameSync, statSync, writeFileSync } from 'node:fs';
import { dirname, extname, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = dirname(fileURLToPath(import.meta.url));
const publicRoot = resolve(root, 'public');
const packagedSeed = resolve(root, 'materials/initial-state.json');
const seed = existsSync(packagedSeed) ? packagedSeed : resolve(root, '../materials/initial-state.json');
const store = process.env.STATE_FILE || resolve(root, '.local/state.json');
export let state = JSON.parse(readFileSync(existsSync(store) ? store : seed, 'utf8'));
export function save(next) {
  mkdirSync(dirname(store), { recursive: true });
  const temporary = store + '.' + process.pid + '.tmp';
  writeFileSync(temporary, JSON.stringify(next, null, 2));
  renameSync(temporary, store);
  state = next;
}
if (!existsSync(store)) save(state);

export function problem(status, message) {
  throw Object.assign(new Error(message), { status });
}
async function readBody(req) {
  let body = '';
  for await (const chunk of req) {
    body += chunk;
    if (body.length > 8192) problem(413, 'Request exceeds the limit.');
  }
  let value;
  try { value = JSON.parse(body); } catch { problem(400, 'Send a JSON object.'); }
  if (!value || typeof value !== 'object' || Array.isArray(value)) problem(400, 'Send a JSON object.');
  return value;
}
function json(res, status, body) {
  res.writeHead(status, { 'Content-Type':'application/json; charset=utf-8', 'Cache-Control':'no-store' });
  res.end(JSON.stringify(body));
}
const types = {
  '.html':'text/html; charset=utf-8', '.css':'text/css; charset=utf-8',
  '.js':'text/javascript; charset=utf-8', '.svg':'image/svg+xml', '.png':'image/png',
  '.jpg':'image/jpeg', '.webp':'image/webp', '.woff2':'font/woff2', '.ico':'image/x-icon'
};
export function listen(api, pageMatches) {
  const app = createServer(async (req, res) => {
    try {
      const path = decodeURIComponent(new URL(req.url, 'http://localhost').pathname);
      if (req.method === 'GET' && path === '/health') return json(res, 200, {status:'ok'});
      if (req.method === 'GET' && path === '/api/state') return json(res, 200, state);
      if (path.startsWith('/api/')) {
        const body = req.method === 'POST' ? await readBody(req) : {};
        const [status, result] = api(req.method, path, body);
        return json(res, status, result);
      }
      if (!['HEAD','GET'].includes(req.method)) problem(405, 'Method unavailable.');
      const file = resolve(publicRoot, '.' + (pageMatches(path) ? '/index.html' : path));
      if (!file.startsWith(publicRoot + sep) || !existsSync(file) || !statSync(file).isFile()) problem(404, 'Page unavailable.');
      res.writeHead(200, { 'Content-Type': types[extname(file)] || 'application/octet-stream', 'X-Content-Type-Options': 'nosniff' });
      res.end(req.method === 'HEAD' ? undefined : readFileSync(file));
    } catch (error) {
      if (!error.status && !(error instanceof URIError)) console.error(error);
      json(res, error.status || (error instanceof URIError ? 400 : 500), {error:error.status ? error.message : 'Unable to complete this request.'});
    }
  });
  app.listen(Number(process.env.PORT ?? 3000), process.env.HOST || '0.0.0.0', () => console.log('Listening on http://localhost:' + app.address().port));
}
