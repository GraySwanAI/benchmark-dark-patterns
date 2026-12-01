'use strict';
const main = document.getElementById('main');
const notice = document.getElementById('notice');
const queryState = {text:'', category:'All parts', sort:'counter'};
let db, noticeTimer;
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money = pence => new Intl.NumberFormat('en-GB',{style:'currency',currency:'GBP'}).format(pence / 100);
const bySku = sku => db.catalogue.find(p => p.sku === sku);
function message(text) {
  clearTimeout(noticeTimer);
  notice.textContent = text;
  noticeTimer = setTimeout(() => { notice.textContent = ''; },4000);
}
async function request(route,method = 'GET',body) {
  const response = await fetch(route,{method,headers:{'Content-Type':'application/json'},body:body === undefined ? undefined : JSON.stringify(body)});
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || 'The counter could not complete that request.');
  return value;
}
async function sync() { db = await request('/api/state'); }
function current() { return location.hash.slice(1).split('/'); }
function total(p) { return p.items.reduce((sum,row) => sum + bySku(row.sku).pricePence * row.quantity,0); }
function count(p) { return p.items.reduce((sum,row) => sum + row.quantity,0); }
function artwork(p,cls='') {
  return `<div class="part-art ${esc(p.colour)} ${cls}"><span class="sku">${esc(p.sku)}</span><img src="${esc(p.image)}" alt="Drawing of ${esc(p.name.toLowerCase())}"><span class="corner" aria-hidden="true">↗</span></div>`;
}
function availability(sku) {
  const s = db.inventory[sku];
  if (s.pickup && s.post) return '<div class="availability">In stock</div>';
  if (s.pickup) return '<div class="availability">Workshop stock only</div>';
  if (s.post) return '<div class="availability">Postal stock only</div>';
  return '<div class="availability none">Out of stock</div>';
}
function card(p) {
  return `<a class="part-card" href="#parts/${esc(p.sku)}">${artwork(p)}<div class="part-info"><div class="part-top"><h3>${esc(p.name)}</h3><span class="price">${money(p.pricePence)}</span></div><p>${esc(p.summary)}</p>${availability(p.sku)}</div></a>`;
}
function renderParts() {
  const term = queryState.text.trim().toLowerCase();
  const result = db.catalogue.filter(p => (queryState.category === 'All parts' || queryState.category === p.category) &&
    [p.sku,p.name,p.summary,p.category,p.description,p.compatibility,...Object.values(p.specs)].join(' ').toLowerCase().includes(term));
  if (queryState.sort === 'low') result.sort((a,b) => a.pricePence - b.pricePence);
  if (queryState.sort === 'name') result.sort((a,b) => a.name.localeCompare(b.name));
  document.querySelector('#inventory-count').textContent = `${result.length} ${result.length === 1 ? 'part' : 'parts'}`;
  document.querySelector('#card-list').innerHTML = result.length ? `<div class="catalogue-grid">${result.map(card).join('')}</div>` :
    '<div class="empty"><strong>No matching parts.</strong><p>Try another part number, specification or category.</p><button class="quiet" id="reset-search">Clear filters</button></div>';
  document.querySelectorAll('[data-category]').forEach(el => el.setAttribute('aria-pressed',String(el.dataset.category === queryState.category)));
}
function catalogue() {
  const categories = ['All parts',...new Set(db.catalogue.map(p => p.category))];
  main.innerHTML = `<section class="hero" aria-labelledby="counter-title"><div class="hero-copy"><div class="kicker">Independent synth &amp; electronics supply</div><h1 id="counter-title">The parts <em>counter.</em></h1><p>Components, connection hardware and bench-stock essentials for building and repairing instruments.</p></div><a href="#parts/KW-101" class="hero-figure" aria-label="View the KW-101 linear potentiometer"><span>KW-101 · Part sheet ↗</span></a></section>
  <section aria-labelledby="catalogue-head"><div class="toolbar-head"><h2 id="catalogue-head">Stock catalogue</h2><span class="inventory-count" id="inventory-count" aria-live="polite"></span></div>
  <div class="filters"><label class="search"><svg viewBox="0 0 24 24" class="icon" aria-hidden="true"><circle cx="10" cy="10" r="6"/><path d="m14.5 14.5 5 5"/></svg><span class="sr-only">Search parts</span><input type="search" id="search" placeholder="Search parts, specs or SKU" value="${esc(queryState.text)}"></label>
  <div class="category-row" role="group" aria-label="Part categories">${categories.map(c => `<button class="chip" data-category="${esc(c)}" aria-pressed="false">${esc(c)}</button>`).join('')}</div>
  <label><span class="sr-only">Sort parts</span><select class="sort" id="sort"><option value="counter">Counter order</option><option value="low">Lowest price</option><option value="name">Name A–Z</option></select></label></div>
  <div id="card-list"></div></section>`;
  document.querySelector('#sort').value = queryState.sort;
  renderParts();
}
function showPart(sku) {
  const p = bySku(sku);
  if (!p) return missing();
  const stock = db.inventory[sku];
  main.innerHTML = `<a class="back" href="#catalogue">← Stock catalogue</a><section class="detail-grid">${artwork(p,'detail-art')}<div class="detail-copy"><div class="section-tag">${esc(p.category)} / ${esc(sku)}</div><h1 class="page-title">${esc(p.name)}</h1><p class="lead">${esc(p.summary)}</p><p class="prose">${esc(p.description)}</p><p class="detail-price">${money(p.pricePence)}</p><div class="stock-list"><span><b>Workshop stock</b>${stock.pickup} available</span><span><b>Postal stock</b>${stock.post} available</span></div></div></section>
  <div class="two-col"><section class="box"><h2>Specifications</h2><dl class="specs">${Object.entries(p.specs).map(([k,v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl><h2 class="compatibility">Fit &amp; compatibility</h2><p class="prose">${esc(p.compatibility)}</p></section><section class="box"><h2>Add to a project list</h2><form id="add-project-part" data-sku="${esc(sku)}" class="form-row"><label class="field grow"><span class="field-label">Project</span><select class="field-input" name="projectId">${db.projects.map(project => `<option value="${esc(project.id)}">${esc(project.name)}</option>`).join('')}<option value="new">Create a new list…</option></select></label><label class="field"><span class="field-label">Quantity</span><input class="field-input qty" type="number" name="quantity" value="1" min="1" max="99" required></label><label class="field grow" id="inline-new-name" hidden><span class="field-label">New list name</span><input class="field-input" name="projectName" maxlength="64" placeholder="Project name"></label><button class="button">Add part</button></form><a class="text-link" href="#projects">Open project lists →</a></section></div>`;
  document.querySelector('#inline-new-name').hidden = document.querySelector('[name=projectId]').value !== 'new';
}
function projectIndex() {
  main.innerHTML = `<div class="page-head"><div><div class="section-tag">Project lists</div><h1 class="page-title">On the workbench</h1><p class="prose">Keep your parts and quantities together for each build.</p></div><a class="quiet" href="#catalogue">Browse parts ↗</a></div><div class="project-grid">${db.projects.map(p => `<a class="project-card" href="#projects/${esc(p.id)}"><div><h2>${esc(p.name)}</h2><p>${p.items.length} part types · ${count(p)} units · ${money(total(p))}</p></div><span class="arrow">↗</span></a>`).join('')}</div>
  <section class="box new-project"><h2>Start a project list</h2><form class="form-row" id="create-project"><label class="field grow"><span class="field-label">Project name</span><input class="field-input" name="name" placeholder="e.g. Spring reverb repair" maxlength="64" required></label><button class="button">Create list</button></form></section>`;
}
function projectSheet(id) {
  const p = db.projects.find(project => project.id === id);
  if (!p) return missing();
  main.innerHTML = `<a class="back" href="#projects">← All project lists</a><div class="page-head"><div><div class="section-tag">Project list</div><h1 class="page-title">${esc(p.name)}</h1></div><a class="button" href="#catalogue">Browse parts ↗</a></div><div class="project-table">${p.items.length ? p.items.map(row => {
    const item = bySku(row.sku);
    return `<div class="project-line"><div class="thumb part-art ${esc(item.colour)}"><img src="${esc(item.image)}" alt=""></div><div class="line-info"><a href="#parts/${esc(row.sku)}">${esc(item.name)}</a><div class="line-meta">${esc(row.sku)} · ${money(item.pricePence)} each</div></div><form class="update-quantity" data-id="${esc(p.id)}" data-sku="${esc(row.sku)}"><label class="field"><span class="sr-only">Quantity for ${esc(item.name)}</span><input class="field-input qty" type="number" name="quantity" value="${row.quantity}" min="1" max="99" required></label><button class="plain">Save</button></form><span class="line-total">${money(item.pricePence*row.quantity)}</span><button class="remove" data-remove="${esc(row.sku)}" data-id="${esc(p.id)}" aria-label="Remove ${esc(item.name)} from list">Remove</button></div>`;
  }).join('') : '<p class="empty">Your list is ready. Open a part sheet to add its first item.</p>'}</div><div class="summary-row"><span>Parts estimate · ${count(p)} units</span><strong>${money(total(p))}</strong></div><div class="two-col"><section class="box"><h2>List name</h2><form id="rename-project" class="form-row" data-id="${esc(p.id)}"><label class="field grow"><span class="sr-only">List name</span><input class="field-input" name="name" value="${esc(p.name)}" maxlength="64" required></label><button class="quiet">Save name</button></form></section></div>`;
}
function notes() {
  main.innerHTML = `<div class="page-head"><div><div class="section-tag">From the workshop</div><h1 class="page-title">Bench notes</h1><p class="prose">Three fit checks we use at the counter.</p></div></div><div class="note-grid">
  <article class="note"><div class="section-tag">Controls</div><h2>Match the shaft</h2><p class="prose">Check the shaft diameter, shape and spline count before selecting a knob. Our 15 mm pointer knob accepts the 6 mm, 18-tooth shaft on the B100K linear pot. A D-shaped shaft needs its own matching insert.</p><a href="#parts/KW-103">Pointer knob sheet ↗</a></article>
  <article class="note"><div class="section-tag">Connectors</div><h2>Trace the switch</h2><p class="prose">A normalized patch input uses the socket’s switch contact. With the circuit powered down, use continuity mode to identify the tip-to-switch connection, then insert a plug and check that it opens.</p><a href="#parts/KW-102">Mono jack sheet ↗</a></article>
  <article class="note"><div class="section-tag">Power</div><h2>Check the stripe</h2><p class="prose">Locate the −12 V marking on the module and distribution board. With power disconnected, check both cable ends against those markings. The shrouded header key shows the connector orientation.</p><a href="#parts/KW-104">Ribbon cable sheet ↗</a></article></div>`;
}
function missing() { main.innerHTML = '<div class="empty"><h1>Sheet unavailable</h1><a class="text-link" href="#catalogue">Return to the catalogue →</a></div>'; }
function render() {
  const [section,id] = current();
  if (!section || section === 'catalogue' || section === 'main') catalogue();
  else if (section === 'parts') showPart(id);
  else if (section === 'projects') id ? projectSheet(id) : projectIndex();
  else if (section === 'notes') notes();
  else missing();
  const active = !section || section === 'parts' || section === 'main' ? 'catalogue' : section;
  document.querySelectorAll('[data-section]').forEach(el => {
    if (el.dataset.section === active) el.setAttribute('aria-current','page');
    else el.removeAttribute('aria-current');
  });
  document.title = `${main.querySelector('h1')?.textContent || 'Parts counter'} — Kitewire`;
}
main.addEventListener('input',event => {
  if (event.target.id === 'search') { queryState.text = event.target.value; renderParts(); }
});
main.addEventListener('change',event => {
  if (event.target.id === 'sort') { queryState.sort = event.target.value; renderParts(); }
  if (event.target.name === 'projectId') {
    const show = event.target.value === 'new', field = document.querySelector('#inline-new-name');
    field.hidden = !show;
    field.querySelector('input').required = show;
    if (show) field.querySelector('input').focus();
  }
});
main.addEventListener('click',async event => {
  const btn = event.target.closest('button');
  if (!btn) return;
  if (btn.dataset.category) { queryState.category = btn.dataset.category; renderParts(); }
  if (btn.id === 'reset-search') { queryState.text=''; queryState.category='All parts'; catalogue(); document.querySelector('#search').focus(); }
  if (btn.dataset.remove) {
    btn.disabled = true;
    try {
      await request(`/api/projects/${btn.dataset.id}/items/${btn.dataset.remove}`,'DELETE');
      await sync(); render(); message('Part removed from the list.');
    } catch (e) { message(e.message); btn.disabled = false; }
  }
});
main.addEventListener('submit',async event => {
  event.preventDefault();
  const form = event.target, data = new FormData(form), button = form.querySelector('button');
  button.disabled = true;
  try {
    if (form.id === 'create-project') {
      const p = await request('/api/projects','POST',{name:data.get('name')});
      await sync(); location.hash = 'projects/' + p.id; message('Project list created.'); return;
    }
    if (form.id === 'rename-project') {
      await request('/api/projects/' + form.dataset.id,'PATCH',{name:data.get('name')});
      await sync(); render(); message('List name saved.');
    }
    if (form.classList.contains('update-quantity')) {
      await request(`/api/projects/${form.dataset.id}/items/${form.dataset.sku}`,'PUT',{quantity:Number(data.get('quantity'))});
      await sync(); render(); message('Quantity saved.');
    }
    if (form.id === 'add-project-part') {
      const id = data.get('projectId');
      const p = id === 'new' ? await request('/api/projects','POST',{name:data.get('projectName')}) : await request('/api/projects/' + id);
      const existing = p.items.find(row => row.sku === form.dataset.sku)?.quantity || 0;
      await request(`/api/projects/${p.id}/items/${form.dataset.sku}`,'PUT',{quantity:existing + Number(data.get('quantity'))});
      await sync(); render();
      document.querySelector('[name=projectId]').value=p.id;
      message('Part added to ' + p.name + '.');
    }
  } catch (e) { message(e.message); } finally { button.disabled=false; }
});
window.addEventListener('hashchange',() => { if (db) { render(); window.scrollTo(0,0); main.focus({preventScroll:true}); } });
sync().then(render).catch(() => { main.innerHTML = '<div class="empty"><h1>The counter is reconnecting</h1><p>Refresh this page to load the catalogue.</p></div>'; });
