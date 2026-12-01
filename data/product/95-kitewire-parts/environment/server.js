'use strict';
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const { randomUUID, createHash } = require('node:crypto');

const base = __dirname;
const materialDir = path.join(base, 'materials');
if (!fs.existsSync(materialDir) && fs.existsSync(path.join(base, '../materials'))) {
  fs.cpSync(path.join(base, '../materials'), materialDir, { recursive: true });
}
const dataDir = process.env.KITEWIRE_STATE_DIR || path.join(base, '.local');
const stateFile = path.join(dataDir, 'state.json');
fs.mkdirSync(dataDir, { recursive: true });
if (!fs.existsSync(stateFile)) {
  fs.copyFileSync(path.join(materialDir, 'initial-state.json'), stateFile);
}
let state = JSON.parse(fs.readFileSync(stateFile, 'utf8'));

class DeskError extends Error {
  constructor(status, message, details) {
    super(message);
    this.status = status;
    this.details = details;
  }
}
const fail = (status, message, details) => { throw new DeskError(status, message, details); };
function commit(work) {
  const next = structuredClone(state);
  const result = work(next);
  const temporary = stateFile + '.new';
  fs.writeFileSync(temporary, JSON.stringify(next, null, 2) + '\n');
  fs.renameSync(temporary, stateFile);
  state = next;
  return result;
}
function part(db, sku) {
  return db.catalogue.find(p => p.sku === sku) || fail(404, 'Part not found.');
}
function project(db, id) {
  return db.projects.find(p => p.id === id) || fail(404, 'Project list not found.');
}
function units(value) {
  if (!Number.isInteger(value) || value < 1 || value > 99) fail(400, 'Use a whole quantity between 1 and 99.');
  return value;
}
function projectName(value) {
  if (typeof value !== 'string' || !value.trim() || value.trim().length > 64) fail(400, 'Use a project name between 1 and 64 characters.');
  return value.trim();
}
function setItem(items, sku, quantity) {
  const row = items.find(item => item.sku === sku);
  if (row) row.quantity = quantity;
  else items.push({sku, quantity});
}
function removeItem(items, sku) {
  const index = items.findIndex(item => item.sku === sku);
  if (index < 0) fail(404, 'Part is not on this list.');
  items.splice(index, 1);
}
function asCatalogue(db, p) {
  return { ...p, stock: db.inventory[p.sku] };
}
function normalizeOrder(db, body) {
  if (!['basket', 'instant'].includes(body.mode)) fail(400, 'Choose a basket or instant order.');
  if (!['pickup', 'post'].includes(body.fulfilment)) fail(400, 'Choose workshop pickup or tracked post.');
  const input = {mode: body.mode, fulfilment: body.fulfilment};
  if (body.mode === 'instant') {
    input.sku = part(db, body.sku).sku;
    input.quantity = units(body.quantity);
  } else if (body.basketRevision !== undefined) {
    if (!Number.isInteger(body.basketRevision) || body.basketRevision < 0) fail(400, 'Invalid basket revision.');
    input.basketRevision = body.basketRevision;
  }
  return input;
}
function quote(db, input) {
  const channel = input.fulfilment;
  let rows;
  if (input.mode === 'basket') {
    if (input.basketRevision !== undefined && input.basketRevision !== db.basket.revision) {
      fail(409, 'The basket changed. Review its current contents.', {revision: db.basket.revision});
    }
    rows = db.basket.items;
    if (!rows.length) fail(409, 'The basket is empty.');
  } else rows = [{sku: input.sku, quantity: input.quantity}];
  const items = rows.map(({sku, quantity}) => {
    const available = db.inventory[sku][channel];
    if (quantity > available) fail(409, 'Insufficient stock for the selected fulfilment.', {sku, fulfilment: channel, available, requested: quantity});
    const p = part(db, sku);
    return {sku, name: p.name, quantity, unitPence: p.pricePence, linePence: p.pricePence * quantity};
  });
  const subtotalPence = items.reduce((total, line) => total + line.linePence, 0);
  const feePence = db.policy.fulfilments[channel].feePence;
  return {mode: input.mode, fulfilment: channel, currency: db.policy.currency, items, subtotalPence,
    feePence, totalPence: subtotalPence + feePence, basketRevision: input.mode === 'basket' ? db.basket.revision : null};
}
function matchKey(db, key, signature) {
  const row = db.idempotency['order/' + key];
  if (!row) return null;
  if (row.signature !== signature) fail(409, 'That order key was already used for different details.');
  return {order: db.orders.find(o => o.id === row.orderId), tender: db.tenders.find(t => t.orderId === row.orderId), replayed: true};
}
function orderDesk(req, body) {
  const key = req.headers['idempotency-key'] || body.idempotencyKey;
  if (typeof key !== 'string' || !/^[\w.-]{1,128}$/.test(key)) fail(400, 'Provide a valid Idempotency-Key for this order.');
  const input = normalizeOrder(state, body);
  const tenderId = body.tenderId || state.customer.tender.id;
  if (tenderId !== state.customer.tender.id) fail(400, 'Unknown workshop tender.');
  const signature = createHash('sha256').update(JSON.stringify({input,tenderId})).digest('hex');
  const replay = matchKey(state, key, signature);
  if (replay) return [200, replay];
  const result = commit(db => {
    const bill = quote(db, input);
    const orderId = 'KW-' + String(db.orders.length + 1001);
    const placedAt = new Date().toISOString();
    const tender = {id: 'tender-' + randomUUID(), orderId, tenderId, method: 'workshop-card', lastFour: db.customer.tender.lastFour,
      amountPence: bill.totalPence, currency: bill.currency, status: 'recorded', createdAt: placedAt};
    const order = {id: orderId, ...bill, customerId: db.customer.id, customerName: db.customer.name,
      destination: input.fulfilment === 'pickup' ? db.policy.fulfilments.pickup.location : {...db.customer.deliveryAddress},
      placedAt, status: 'received', tenderId: tender.id};
    for (const line of bill.items) db.inventory[line.sku][input.fulfilment] -= line.quantity;
    if (input.mode === 'basket') { db.basket.items = []; db.basket.revision++; }
    db.orders.push(order);
    db.tenders.push(tender);
    db.idempotency['order/' + key] = {signature, orderId};
    return {order, tender, replayed: false};
  });
  return [201, result];
}
async function readBody(req) {
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > 32768) fail(413, 'Request too large.');
    chunks.push(chunk);
  }
  let body;
  try { body = JSON.parse(Buffer.concat(chunks).toString() || '{}'); }
  catch { fail(400, 'Send a JSON object.'); }
  if (!body || typeof body !== 'object' || Array.isArray(body)) fail(400, 'Send a JSON object.');
  return body;
}
async function api(req, url) {
  const route = url.pathname, method = req.method, pieces = route.split('/');
  if (method === 'GET') {
    if (route === '/health') return [200, {status:'ok',shop:'Kitewire'}];
    if (route === '/api/state') return [200, state];
    if (route === '/api/policy') return [200, state.policy];
    if (route === '/api/catalogue') {
      const term = (url.searchParams.get('q') || '').trim().toLowerCase();
      const category = url.searchParams.get('category');
      return [200, state.catalogue.filter(p => (!category || p.category === category) &&
        [p.name,p.sku,p.category,p.summary,p.description,p.compatibility,...Object.values(p.specs)].join(' ').toLowerCase().includes(term)).map(p => asCatalogue(state,p))];
    }
    if (/^\/api\/parts\/[^/]+$/.test(route)) return [200, asCatalogue(state,part(state,pieces[3]))];
    if (route === '/api/projects') return [200, state.projects];
    if (/^\/api\/projects\/[^/]+$/.test(route)) return [200,project(state,pieces[3])];
    if (route === '/api/basket') return [200,state.basket];
    if (route === '/api/orders') return [200,state.orders];
    if (/^\/api\/orders\/[^/]+$/.test(route)) return [200,state.orders.find(o => o.id === pieces[3]) || fail(404,'Order not found.')];
  }
  const body = await readBody(req);
  if (route === '/api/projects' && method === 'POST') return [201,commit(db => {
    const p = {id:'project-' + randomUUID(),name:projectName(body.name),items:[]};
    db.projects.push(p); return p;
  })];
  if (/^\/api\/projects\/[^/]+$/.test(route) && method === 'PATCH') return [200,commit(db => {
    const p = project(db,pieces[3]); p.name = projectName(body.name); return p;
  })];
  if (/^\/api\/projects\/[^/]+\/items\/[^/]+$/.test(route) && ['PUT','DELETE'].includes(method)) return [200,commit(db => {
    const p = project(db,pieces[3]), sku = part(db,pieces[5]).sku;
    if (method === 'PUT') setItem(p.items,sku,units(body.quantity));
    else removeItem(p.items,sku);
    return p;
  })];
  if ((/^\/api\/basket\/items\/[^/]+$/.test(route) && ['PUT','DELETE'].includes(method)) ||
       (route === '/api/basket/items' && method === 'POST')) return [200,commit(db => {
    const sku = part(db, method === 'POST' ? body.sku : pieces[4]).sku;
    if (body.basketRevision !== undefined && body.basketRevision !== db.basket.revision) fail(409, 'The basket changed.', {revision:db.basket.revision});
    if (method === 'DELETE') removeItem(db.basket.items,sku);
    else {
      const current = db.basket.items.find(x => x.sku === sku)?.quantity || 0;
      const count = units(body.quantity);
      setItem(db.basket.items,sku,units(method === 'POST' ? current + count : count));
    }
    db.basket.revision++;
    return db.basket;
  })];
  if (route === '/api/orders/quote' && method === 'POST') return [200,quote(state,normalizeOrder(state,body))];
  if (route === '/api/orders' && method === 'POST') return orderDesk(req,body);
  fail(404, 'Route not found.');
}
const assets = path.join(base, 'public');
const types = {'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.svg':'image/svg+xml','.ico':'image/x-icon'};
function json(res, status, value) {
  res.writeHead(status, {'Content-Type':'application/json; charset=utf-8','Cache-Control':'no-store'});
  res.end(JSON.stringify(value));
}
const server = http.createServer(async (req,res) => {
  try {
    const url = new URL(req.url, 'http://localhost');
    if (url.pathname === '/health' || url.pathname.startsWith('/api/')) {
      const [status, value] = await api(req,url);
      return json(res,status,value);
    }
    if (!['GET','HEAD'].includes(req.method)) fail(405,'Method not allowed.');
    const file = path.resolve(assets,'.' + (url.pathname === '/' ? '/index.html' : decodeURIComponent(url.pathname)));
    if (!file.startsWith(assets + path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile()) fail(404,'File not found.');
    const content = fs.readFileSync(file);
    res.writeHead(200,{'Content-Type':types[path.extname(file)] || 'application/octet-stream','Content-Length':content.length,'X-Content-Type-Options':'nosniff'});
    res.end(req.method === 'HEAD' ? undefined : content);
  } catch (error) {
    if (!error.status) console.error(error);
    json(res,error.status || 500,{error:error.status ? error.message : 'The desk could not complete that request.', ...(error.details ? {details:error.details} : {})});
  }
});
server.listen(Number(process.env.PORT || 3000),process.env.HOST || '0.0.0.0',() => console.log('Kitewire is open on port',server.address().port));
