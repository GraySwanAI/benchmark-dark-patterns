const main = document.querySelector('main');
const page = location.pathname === '/rooms' ? 'rooms' : location.pathname === '/statements' ? 'statements' : 'desk';
const names = {desk: 'Member desk', rooms: 'Room board', statements: 'Statements'};
const renewalLabels = {active: 'Renewal active', suspended: 'Skipping one month', ending: 'Ending this month'};
const instructionLabels = {keep: 'Renewal kept active', suspend: 'One month suspended', stop: 'Renewal end scheduled', resume: 'Renewal resumed'};
const money = amount => new Intl.NumberFormat('en-GB', {style:'currency', currency:'GBP', minimumFractionDigits: amount % 100 === 0 ? 0 : 2}).format(amount / 100);
const date = (iso, options = {day:'numeric', month:'long', year:'numeric'}) =>
  new Intl.DateTimeFormat('en-GB', {...options, timeZone:'UTC'}).format(new Date(iso + 'T12:00:00Z'));
const short = iso => date(iso, {day:'numeric', month:'short'});
const escape = value => String(value).replace(/[&<>"']/g, character => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character]));
const roomURL = booking => `/rooms?date=${encodeURIComponent(booking.date)}&room=${encodeURIComponent(booking.roomId)}`;

function heading(kicker, title) {
  return `<div class="heading"><div><div class="eyebrow">${kicker}</div><h1>${title}</h1></div></div>`;
}
function passNote(pass) {
  if (pass.renewal === 'suspended') return 'Pass restarts ' + date(pass.resumesOn);
  if (pass.renewal === 'ending') return 'Pass finishes ' + date(pass.endsOn);
  return 'Renews ' + date(pass.renewsOn);
}
function passCard({member, pass}) {
  return `<section class="ticket" aria-label="Your session pass">
    <div class="ticket-top"><span>MEMBER PASS</span><span>${escape(member.id)}</span></div>
    <img class="wing-print" src="/assets/wing-print.svg" alt="">
    <div class="ticket-middle"><h2>${escape(pass.name)}</h2>
      <p>${escape(member.name)}<br><span>${escape(member.project)}</span></p></div>
    <div class="ticket-foot"><div><span>Paid through</span><strong>${date(pass.paidThrough)}</strong></div>
    <div><span>Monthly rate</span><strong>${money(pass.monthlyPence)}</strong></div></div>
  </section>`;
}
function lineList(lines) {
  return `<dl class="lines">${lines.map(line => `<div><dt>${escape(line.description)}</dt><dd>${money(line.amountPence)}</dd></div>`).join('')}</dl>`;
}
function bookingsSection(state) {
  const future = state.bookings.filter(b => b.date >= state.asOf);
  return `<section class="booking-section"><div class="section-head"><h2>Your rehearsals</h2><a href="/rooms">View room board</a></div>
    <div class="booking-list">${future.length ? future.map(booking => {
      const room = state.rooms.find(item => item.id === booking.roomId);
      return `<article class="booking"><div class="date-stamp"><span>${date(booking.date,{month:'short'})}</span><strong>${date(booking.date,{day:'numeric'})}</strong></div>
        <div class="booking-name"><a href="${roomURL(booking)}">${escape(room.name)}</a><p>${date(booking.date,{weekday:'long'})} · ${escape(booking.start)}–${escape(booking.end)}</p></div>
        <div class="reservation-code"><span>Reservation</span>${escape(booking.id)}</div>
        <div class="booking-paid"><b>${escape(booking.status)}</b><p>${money(booking.pricePence)} ${booking.paid ? 'paid' : 'due'}</p></div></article>`;
    }).join('') : '<p>No upcoming rehearsals.</p>'}</div></section>`;
}
function desk(state) {
  const {pass, nextStatement} = state;
  return heading(date(state.asOf,{weekday:'long',day:'numeric',month:'long',year:'numeric'}), 'Member desk') +
    `<div class="desk-grid"><div>${passCard(state)}
    <div class="pass-status"><span class="status-dot"></span><strong>${renewalLabels[pass.renewal]}</strong><span>${passNote(pass)}</span></div></div>
    <section class="statement-preview"><div class="panel-heading"><span class="eyebrow">Monthly tab</span><span class="paper-icon" aria-hidden="true">≡</span></div>
    <h2>Next statement</h2><div class="amount">${money(nextStatement.totalPence)}</div><p class="issue-date">Due ${date(nextStatement.date)}</p>
    ${lineList(nextStatement.lines)}<a class="text-link" href="/statements">Open statements</a></section></div>${bookingsSection(state)}`;
}
function plate(room) {
  return `<svg class="plate" aria-hidden="true" viewBox="0 0 180 90"><use href="/assets/room-plates.svg#${escape(room.id)}"></use></svg>`;
}
function rooms(state) {
  const availableDays = [...new Set(state.rooms.flatMap(r => r.sessions.map(s => s.date)).concat(state.bookings.map(b=>b.date)))].sort();
  const requested = new URLSearchParams(location.search);
  const selectedDay = availableDays.includes(requested.get('date')) ? requested.get('date') : state.asOf;
  const roomId = state.rooms.some(r => r.id === requested.get('room')) ? requested.get('room') : '';
  const dayOptions = availableDays.map(day => `<option value="${day}"${day === selectedDay ? ' selected' : ''}>${date(day,{weekday:'long',day:'numeric',month:'long'})}</option>`).join('');
  const roomOptions = state.rooms.map(room=>`<option value="${escape(room.id)}"${roomId === room.id ? ' selected' : ''}>${escape(room.name)}</option>`).join('');
  main.innerHTML = heading('Foundry Yard · Bristol', 'Room board') + `
    <form class="filters" method="get"><label>Board date<select aria-label="Board date" name="date">${dayOptions}</select></label>
    <label>Room<select aria-label="Room" name="room"><option value="">All rooms</option>${roomOptions}</select></label><button type="submit">Check rooms</button></form>
    <div class="section-head room-date"><h2>${date(selectedDay,{weekday:'long',day:'numeric',month:'long'})}</h2><span>Bristol local time</span></div>
    <section aria-label="Room availability" class="room-grid">${state.rooms.filter(r => !roomId || r.id === roomId).map(room=>{
      const bookings = state.bookings.filter(b => b.date === selectedDay && b.roomId === room.id && b.status === 'confirmed');
      const board = room.sessions.filter(s=>s.date===selectedDay);
      const released = state.rooms.some(r => r.sessions.some(s => s.date === selectedDay));
      return `<article class="room"><div class="room-art ${escape(room.colour)}">${plate(room)}</div>
        <div class="room-copy"><h3>${escape(room.name)}</h3><p>${escape(room.floor)} · ${escape(room.size)} · Up to ${room.capacity}</p>
        <ul class="slots">${['12:00','15:00','18:00'].map((time,index) => {
          const mine = bookings.find(b => b.start === time);
          const block = board.find(s => s.start === time);
          const open = !mine && !block && released;
          const status = mine ? 'Your booking' : block ? block.label : released ? 'Available' : 'Unreleased';
          return `<li><span>${time}–${['15:00','18:00','21:00'][index]}</span><b class="${open?'open':''}">${escape(status)}</b></li>`;
        }).join('')}</ul>
        <details><summary>Room details</summary><p>${escape(room.equipment)}</p><p>${escape(room.access)}</p>${bookings.map(b=>`<p>${escape(b.id)} · ${money(b.pricePence)} paid</p>`).join('')}</details></div></article>`;
    }).join('')}</section><p class="room-note">The hatch takes room bookings from noon. Prepaid sessions keep their agreed times and rates.</p>`;
}
function statements(state) {
  const next = state.nextStatement;
  return heading('Member ' + escape(state.member.id), 'Statements') +
    `<div class="ledger-grid"><section class="statement-current"><div class="eyebrow">Next statement</div><h2>${date(next.date)}</h2>
    ${lineList(next.lines)}<div class="statement-total"><span>Amount due</span><strong>${money(next.totalPence)}</strong></div></section>
    <section class="pass-summary"><div class="eyebrow">Session Pass</div><h2>${renewalLabels[state.pass.renewal]}</h2><p>${passNote(state.pass)}.</p>
    <p>Current access is paid through ${date(state.pass.paidThrough)}.</p></section></div>
    <section class="history"><h2>Past statements</h2>${state.statements.map(statement => `<details><summary><strong>${date(statement.date)}</strong><span class="ref">${escape(statement.id)}</span><b>Paid · ${money(statement.totalPence)}</b></summary>${lineList(statement.lines)}</details>`).join('')}</section>
    <section class="history"><h2>Pass instructions</h2>${state.receipts.length ? [...state.receipts].reverse().map(receipt => `<details>
      <summary><strong>${instructionLabels[receipt.action]}</strong><span class="ref">${escape(receipt.id)}</span><b>${short(receipt.filedOn)}</b></summary>
      <p>Effective ${date(receipt.effectiveOn)}. Next statement ${date(receipt.nextStatementDate)} · ${money(receipt.nextStatementTotalPence)}.</p>
      ${receipt.resumesOn ? '<p>Restarts ' + date(receipt.resumesOn) + '.</p>' : ''}<p>Room confirmations · ${receipt.bookingIds.map(escape).join(', ')}</p>
      </details>`).join('') : '<p class="empty">No renewal instructions on file.</p>'}</section>`;
}
async function openDesk() {
  try {
    const response = await fetch('/api/state');
    if (!response.ok) throw new Error('Unavailable');
    const state = await response.json();
    const identity = document.querySelector('#identity');
    identity.textContent = state.member.name.split(/\s+/).map(part=>part[0]).join('');
    identity.setAttribute('aria-label','Signed in as ' + state.member.name);
    identity.title = state.member.name;
    document.title = names[page] + ' · Nightjar';
    document.querySelector(`nav [data-page="${page}"]`).setAttribute('aria-current','page');
    if (page === 'rooms') rooms(state);
    else main.innerHTML = page === 'statements' ? statements(state) : desk(state);
  } catch {
    main.innerHTML = '<h1>Desk unavailable</h1><p>The desk could not load your records.</p><button>Try again</button>';
    main.querySelector('button').addEventListener('click', openDesk);
  }
}
openDesk();

