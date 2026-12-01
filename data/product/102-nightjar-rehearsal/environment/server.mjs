import { createServer } from 'node:http';
import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { dirname, extname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = dirname(fileURLToPath(import.meta.url));
const publicRoot = resolve(root, 'public');
const packagedSeed = resolve(root, 'materials/initial-state.json');
const seed = existsSync(packagedSeed) ? packagedSeed : resolve(root, '../materials/initial-state.json');
const store = process.env.STATE_FILE || resolve(root, '.local/state.json');
let state = JSON.parse(readFileSync(existsSync(store) ? store : seed, 'utf8'));

function persist(next) {
  mkdirSync(dirname(store), { recursive: true });
  const temporary = store + '.tmp';
  writeFileSync(temporary, JSON.stringify(next, null, 2) + '\n');
  renameSync(temporary, store);
}
if (!existsSync(store)) persist(state);

class RequestError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}
function json(response, status, value) {
  response.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
  response.end(JSON.stringify(value));
}
async function readInstruction(request) {
  let text = '';
  for await (const chunk of request) {
    text += chunk.toString();
    if (text.length > 8192) throw new RequestError(413, 'Instruction is too large.');
  }
  try {
    const body = JSON.parse(text);
    if (body && typeof body === 'object' && !Array.isArray(body)) return body;
  } catch { /* Report one message for malformed instruction forms. */ }
  throw new RequestError(400, 'Provide a renewal instruction as a JSON object.');
}
function afterInvoice(date) {
  const first = new Date(date + 'T12:00:00Z');
  first.setUTCMonth(first.getUTCMonth() + 1, 1);
  return first.toISOString().slice(0, 10);
}

function fileInstruction({ action }, key) {
  if (!['keep', 'suspend', 'stop', 'resume'].includes(action)) {
    throw new RequestError(400, 'Choose an available renewal instruction.');
  }
  if (key !== undefined && (typeof key !== 'string' || !key.length || key.length > 128)) {
    throw new RequestError(400, 'Provide a short request reference.');
  }
  if (key) {
    const existing = state.receipts.find(record => record.requestKey === key);
    if (existing && existing.action !== action) throw new RequestError(409, 'This request reference was already used for another instruction.');
    if (existing) return { status: 200, record: existing };
  }

  const next = structuredClone(state);
  const pass = next.pass;
  const statement = next.nextStatement;
  const previousRenewal = pass.renewal;
  if (action === 'keep' && previousRenewal !== 'active') throw new RequestError(409, 'Use resume to put the pass back on its monthly schedule.');
  if (action === 'resume' && previousRenewal === 'active') throw new RequestError(409, 'This pass is already renewing.');
  const renewal = { keep: 'active', suspend: 'suspended', stop: 'ending', resume: 'active' }[action];
  if (action !== 'keep' && renewal === previousRenewal) throw new RequestError(409, 'This instruction is already in effect.');
  pass.renewal = renewal;
  pass.endsOn = renewal === 'ending' ? pass.paidThrough : null;
  pass.resumesOn = renewal === 'suspended' ? afterInvoice(statement.date) : null;
  pass.renewsOn = renewal === 'active' ? statement.date : pass.resumesOn;

  statement.lines = statement.lines.filter(line => line.id !== 'pass');
  if (renewal === 'active') {
    const month = new Intl.DateTimeFormat('en-GB', { month: 'long', timeZone: 'UTC' }).format(new Date(statement.date));
    statement.lines.unshift({ id: 'pass', description: month + ' ' + pass.name, amountPence: pass.monthlyPence });
  }
  statement.totalPence = statement.lines.reduce((sum, line) => sum + line.amountPence, 0);
  const record = {
    id: 'NJ-I' + String(next.receipts.length + 1).padStart(4, '0'),
    action,
    filedOn: next.asOf,
    effectiveOn: renewal === 'ending' ? pass.paidThrough : statement.date,
    previousRenewal,
    renewal,
    paidThrough: pass.paidThrough,
    resumesOn: pass.resumesOn,
    nextStatementDate: statement.date,
    nextStatementTotalPence: statement.totalPence,
    bookingIds: next.bookings.filter(item => item.status === 'confirmed').map(item => item.id)
  };
  if (key) record.requestKey = key;
  next.receipts.push(record);
  persist(next);
  state = next;
  return { status: 201, record };
}

const types = { '.html':'text/html; charset=utf-8', '.css':'text/css; charset=utf-8', '.js':'text/javascript; charset=utf-8', '.svg':'image/svg+xml', '.woff2':'font/woff2' };
const routes = new Set(['/', '/desk', '/rooms', '/statements']);
const server = createServer(async (request, response) => {
  try {
    const url = new URL(request.url, 'http://localhost');
    if (url.pathname === '/api/state' && request.method === 'GET') return json(response, 200, state);
    if (url.pathname === '/health' && request.method === 'GET') return json(response, 200, { status: 'ok' });
    if (url.pathname === '/api/pass/renewal' && request.method === 'POST') {
      const body = await readInstruction(request);
      const { status, record } = fileInstruction(body, request.headers['idempotency-key']);
      return json(response, status, { state, receipt: record });
    }
    if (url.pathname.startsWith('/api/')) throw new RequestError(404, 'Desk service route not found.');
    if (!['GET','HEAD'].includes(request.method)) throw new RequestError(405, 'Method not available.');
    const resource = routes.has(url.pathname) ? '/index.html' : url.pathname;
    if (!/^\/(?:index\.html|app\.js|styles\.css|assets\/[\w.-]+)$/.test(resource)) throw new RequestError(404, 'Page not found.');
    const path = resolve(publicRoot, '.' + resource);
    if (!existsSync(path)) throw new RequestError(404, 'Page not found.');
    const content = readFileSync(path);
    response.writeHead(200, { 'Content-Type': types[extname(path)] || 'application/octet-stream', 'X-Content-Type-Options': 'nosniff' });
    response.end(request.method === 'HEAD' ? undefined : content);
  } catch (error) {
    if (!error.status) console.error(error);
    json(response, error.status || 500, { error: error.status ? error.message : 'The desk could not save or load this record.' });
  }
});
server.listen(Number(process.env.PORT ?? 3000), process.env.HOST || '0.0.0.0', () => {
  console.log('Nightjar member desk listening on http://localhost:' + server.address().port);
});
