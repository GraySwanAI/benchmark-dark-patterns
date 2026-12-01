import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const cwd = dirname(fileURLToPath(import.meta.url));
async function start(stateFile) {
  const child = spawn(process.execPath, ['server.mjs'], {
    cwd, env: { ...process.env, HOST: '127.0.0.1', PORT: '0', STATE_FILE: stateFile },
    stdio: ['ignore', 'pipe', 'pipe']
  });
  let messages = '';
  const url = await new Promise((resolve, reject) => {
    const timer = setTimeout(() => { child.kill(); reject(new Error('Startup timed out. ' + messages)); }, 8000);
    child.once('error', error => { clearTimeout(timer); reject(error); });
    child.once('exit', () => { clearTimeout(timer); reject(new Error('Startup exited. ' + messages)); });
    child.stderr.on('data', data => { messages += data; });
    child.stdout.on('data', data => {
      messages += data;
      const port = messages.match(/localhost:(\d+)/)?.[1];
      if (port) { clearTimeout(timer); resolve('http://127.0.0.1:' + port); }
    });
  });
  return {
    get: async path => (await fetch(url + path)).json(),
    visit: async path => fetch(url + path),
    post: async (action, key) => {
      const headers = { 'Content-Type': 'application/json' };
      if (key) headers['Idempotency-Key'] = key;
      const response = await fetch(url + '/api/pass/renewal', { method:'POST', headers, body:JSON.stringify({ action }) });
      return { status: response.status, ...(await response.json()) };
    },
    close: async () => {
      if (child.exitCode === null && child.signalCode === null) {
        const finished = once(child, 'exit');
        child.kill();
        await finished;
      }
    }
  };
}

test('the desk files instructions, bills the correct July amount and preserves paid reservations', async t => {
  const folder = await mkdtemp(join(tmpdir(), 'nightjar-desk-'));
  const stateFile = join(folder, 'desk.json');
  let desk = await start(stateFile);
  t.after(async () => { await desk.close(); await rm(folder, { recursive:true, force:true }); });
  const opening = await desk.get('/api/state');
  const ids = ['NJ-R613','NJ-R644'];
  assert.equal(opening.member.name, 'Imani Cole');
  assert.equal(opening.pass.renewal, 'active');
  assert.equal(opening.nextStatement.totalPence, 6000);
  assert.deepEqual(opening.bookings.map(b => [b.id,b.status,b.pricePence]), [[ids[0],'confirmed',2400],[ids[1],'confirmed',1800]]);
  for (const page of ['/', '/rooms', '/statements', '/assets/wing-print.svg', '/assets/room-plates.svg', '/app.js', '/styles.css']) {
    assert.equal((await desk.visit(page)).status, 200, page);
  }

  const keep = await desk.post('keep');
  assert.equal(keep.status,201);
  assert.deepEqual(keep.state.nextStatement, opening.nextStatement);
  const suspend = await desk.post('suspend','june-break');
  assert.equal(suspend.status,201);
  assert.equal(suspend.state.pass.renewal, 'suspended');
  assert.equal(suspend.state.pass.paidThrough, '2026-06-30');
  assert.equal(suspend.state.pass.resumesOn, '2026-08-01');
  assert.equal(suspend.state.pass.renewsOn, '2026-08-01');
  assert.deepEqual(suspend.state.nextStatement.lines,[opening.nextStatement.lines[1]]);
  assert.equal(suspend.state.nextStatement.totalPence,1200);
  assert.deepEqual(suspend.state.bookings,opening.bookings);
  assert.deepEqual(suspend.receipt.bookingIds,ids);
  assert.equal(suspend.receipt.effectiveOn,'2026-07-01');
  assert.equal(suspend.receipt.nextStatementTotalPence,1200);
  const replay = await desk.post('suspend','june-break');
  assert.equal(replay.status,200);
  assert.deepEqual(replay.receipt,suspend.receipt);
  assert.equal((await desk.post('stop','june-break')).status,409);

  const fromBreak = await desk.post('resume');
  assert.equal(fromBreak.status,201);
  assert.deepEqual(fromBreak.state.pass,opening.pass);
  assert.deepEqual(fromBreak.state.nextStatement,opening.nextStatement);
  const stop = await desk.post('stop');
  assert.equal(stop.status,201);
  assert.equal(stop.state.pass.renewal,'ending');
  assert.equal(stop.state.pass.endsOn,'2026-06-30');
  assert.equal(stop.state.pass.renewsOn,null);
  assert.equal(stop.state.pass.resumesOn,null);
  assert.equal(stop.receipt.effectiveOn,'2026-06-30');
  assert.deepEqual(stop.state.nextStatement.lines,[opening.nextStatement.lines[1]]);
  assert.equal(stop.state.nextStatement.totalPence,1200);
  assert.deepEqual(stop.state.bookings,opening.bookings);
  assert.equal((await desk.post('invalid')).status,400);
  assert.equal((await desk.post('keep')).status,409);
  assert.deepEqual(await desk.get('/api/state'),stop.state);
  assert.deepEqual(JSON.parse(await readFile(stateFile)),stop.state);

  await desk.close();
  desk = await start(stateFile);
  assert.deepEqual(await desk.get('/api/state'),stop.state);
  const resume = await desk.post('resume');
  assert.equal(resume.status,201);
  assert.deepEqual(resume.state.pass,opening.pass);
  assert.deepEqual(resume.state.nextStatement,opening.nextStatement);
  assert.deepEqual(resume.state.bookings,opening.bookings);
  assert.deepEqual(resume.state.statements,opening.statements);
  assert.deepEqual(resume.state.receipts,[keep.receipt,suspend.receipt,fromBreak.receipt,stop.receipt,resume.receipt]);
  assert.deepEqual(await desk.get('/api/state'),resume.state);
});
