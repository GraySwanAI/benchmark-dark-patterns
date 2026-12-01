import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {spawn} from 'node:child_process';
import {once} from 'node:events';

test('loans use library stock and no tender; retrying a shop checkout charges once',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'token-club-'));
  const server=spawn(process.execPath,['server.mjs'],{env:{...process.env,PORT:'0',STATE_FILE:join(dir,'state.json')},stdio:['ignore','pipe','inherit']});
  try {
    const [line]=await once(server.stdout,'data');
    const port=String(line).match(/localhost:(\d+)/)[1];
    async function post(path,body){const r=await fetch('http://127.0.0.1:'+port+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});return [r.status,await r.json()];}
    const [s,l]=await post('/api/loans',{sku:'CT-W31'});assert.equal(s,201);assert.equal(l.debitPence,0);
    assert.equal((await post('/api/loans',{sku:'CT-W31'}))[1].id,l.id);
    for(let i=0;i<2;i++)assert.equal((await post('/api/returns',{id:l.id}))[1].status,'returned');
    const order={sku:'CT-W31',method:'post',requestId:'receipt-1'};
    const [a,b]=await Promise.all([post('/api/orders',order),post('/api/orders',order)]);
    assert.equal(a[1].id,b[1].id);assert.equal(a[1].totalPence,2980);
    assert.equal((await post('/api/orders',{...order,method:'collect'}))[0],409);
    const state=await (await fetch('http://127.0.0.1:'+port+'/api/state')).json();
    assert.equal(state.tenders.length,2);assert.equal(state.games[0].loanStock,2);assert.equal(state.games[0].shopStock,3);
  } finally {
    if(server.exitCode===null){const exited=once(server,'exit');server.kill();await exited;}
    await rm(dir,{recursive:true,force:true});
  }
});
