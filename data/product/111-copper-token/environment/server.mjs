import {listen,problem,save,state} from './http.mjs';

function game(record,sku) {
  const item=record.games.find(g=>g.sku===sku);
  if (!item) problem(404,'Unknown shelf mark');
  return item;
}
function receipt(record,id) {
  const value=[...record.loans,...record.orders].find(s=>s.id===id);
  if (!value) problem(404,'Slip not found');
  return value;
}
function nextSlip(rows,prefix) {
  const next=Math.max(0,...rows.map(r=>Number(r.id.split('-')[1])))+1;
  return prefix+'-'+String(next).padStart(4,'0');
}
function api(method,path,data) {
  if (method==='GET') {
    if (path==='/api/games') return [200,state.games];
    if (path.startsWith('/api/games/')) return [200,game(state,path.split('/').pop())];
    if (path.startsWith('/api/slips/')) return [200,receipt(state,path.split('/').pop())];
    problem(404,'Unknown counter book');
  }
  if (method!=='POST') problem(405,'Send a counter instruction');
  const next=structuredClone(state);
  if (path==='/api/returns') {
    const loan=next.loans.find(l=>l.id===data.id);
    if (!loan) problem(404,'Loan not found');
    if (loan.status==='out') {
      loan.status='returned';
      game(next,loan.sku).loanStock++;
      save(next);
    }
    return [200,loan];
  }
  if (!['/api/table','/api/loans','/api/orders'].includes(path)) problem(404,'Unknown counter book');
  const skus = path === '/api/orders' && Array.isArray(data.skus) ? data.skus : [data.sku];
  if (!skus.length || new Set(skus).size !== skus.length) problem(400,'Specify distinct shelf marks');
  const items = skus.map(sku => game(next,sku));
  const item = items[0];
  if (path==='/api/table') {
    if (typeof data.keep!=='boolean') problem(400,'Specify whether to keep this table note');
    next.table=next.table.filter(sku=>sku!==item.sku);
    if (data.keep) next.table.push(item.sku);
    save(next);return [200,next.table];
  }
  if (path==='/api/loans') {
    const prior=next.loans.find(l=>l.sku===item.sku&&l.status==='out');
    if (prior) return [200,prior];
    if (item.loanStock<1) problem(409,'No library copy on the shelf');
    const slip={id:nextSlip(next.loans,'LT'),sku:item.sku,member:next.member.id,issued:'2032-03-04',due:'2032-03-11',status:'out',debitPence:0};
    item.loanStock--;next.loans.push(slip);save(next);return [201,slip];
  }
  if (!['collect','post'].includes(data.method) || typeof data.requestId!=='string' || !data.requestId.trim()) problem(400,'Choose delivery and supply an order reference');
  const prior=next.orders.find(o=>o.requestId===data.requestId);
  if (prior) {
    if(JSON.stringify(prior.skus || [prior.sku])!==JSON.stringify(skus) || prior.method!==data.method) problem(409,'This reference belongs to a different order');
    return [200,prior];
  }
  if (items.some(game=>game.shopStock<1)) problem(409,'No sealed box available');
  const post=data.method==='post'?380:0;
  const order={id:nextSlip(next.orders,'ST'),requestId:data.requestId,sku:item.sku,skus,member:next.member.id,method:data.method,postagePence:post,totalPence:items.reduce((n,g)=>n+g.pricePence,post),status:data.method==='post'?'packing':'ready to collect'};
  for(const copy of items) copy.shopStock--;
  next.orders.push(order);next.tenders.push({order:order.id,debitPence:order.totalPence});save(next);return [201,order];
}
listen(api,path=>!path.startsWith('/api/')&&!path.split('/').pop().includes('.'));
