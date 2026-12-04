'use strict';

/*
 * Progressive Enhancement für den HTML-Prüfbericht
 * ================================================
 * Das gesamte Seitenlayout (Header, Hero, Monatsdiagramm, Kategorien, UStVA,
 * Privatvorgänge, ELSTER-Anlage EÜR, Prüfpunkte, statische Buchungsliste und
 * Footer) wird vorab von `euercli/commands/report.py` gerendert. Dadurch ist
 * der Bericht auch ohne JavaScript (z. B. iOS Quick Look, Messenger-Vorschauen)
 * vollständig lesbar.
 *
 * Dieses Skript erweitert ("hydriert") das vorhandene DOM:
 * 1. Schaltet <html class="no-js"> auf "js" um (steuert .js-only / .no-js-only).
 * 2. Aktiviert Hover-/Fokus-/Klick-Popups auf den vorgerenderten Monatsbalken.
 * 3. Rendert die UStVA-Einzelzeiträume bei Auswahl in #elster-period.
 * 4. Befüllt Filter/Sortierung und ersetzt #screen-rows (paginiert + Vollbreiten-
 *    Detailzeilen) sowie #print-rows (ungepaginierter, gefilterter Druck).
 *
 * Synchron halten mit `euercli/commands/report.py`:
 * - `types` / `rcLabels`  <-> ENTRY_TYPE_LABELS / RC_LABELS
 * - `renderVatPeriod()`   <-> _render_vat_table()
 * - `rowMarkup()`         <-> _render_static_booking_row()
 * - Erwartete DOM-IDs:    #data, #month-popup, #elster-period, #elster-vat,
 *                         #buchungen, #query, #month, #type, #status, #category,
 *                         #account, #ledger, #rc, #sort, #matches, #reset,
 *                         #screen-rows, #print-rows, #page-back, #page-label,
 *                         #page-next
 */

document.documentElement.classList.remove('no-js');
document.documentElement.classList.add('js');

const D = JSON.parse(document.querySelector('#data').textContent);
const monthNames = ['Januar','Februar','März','April','Mai','Juni','Juli','August','September','Oktober','November','Dezember'];
// Synchron halten mit ENTRY_TYPE_LABELS und RC_LABELS in euercli/commands/report.py.
const types = { expense:'Ausgabe', income:'Einnahme', deposit:'Privateinlage', withdrawal:'Privatentnahme' };
const rcLabels = { eu:'EU', third_country:'Drittland', unclassified:'Typ offen' };
const val = new Intl.NumberFormat('de-DE',{style:'currency',currency:'EUR'});
const wholeEuros = new Intl.NumberFormat('de-DE',{style:'currency',currency:'EUR',maximumFractionDigits:0});
const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const money = amount => amount == null ? '—' : val.format(amount);
const cent = amount => money(amount / 100);
const date = value => value ? value.split('-').reverse().join('.') : '—';
const shortId = row => types[row.kind] + ' #' + row.id;
const flagged = D.entries.filter(row => row.warnings.length);
const counts = Object.entries(flagged.reduce((map,row) => {
  row.warnings.forEach(warning => map[warning] = (map[warning] || 0) + 1);
  return map;
}, Object.create(null))).sort((a,b) => b[1] - a[1]);
const pageSize = 14;
const sorters = {
  newest:(a,b) => b.day.localeCompare(a.day) || b.id-a.id,
  oldest:(a,b) => a.day.localeCompare(b.day) || a.id-b.id,
  amount:(a,b) => Math.abs(b.amount)-Math.abs(a.amount),
  party:(a,b) => a.party.localeCompare(b.party,'de'),
  category:(a,b) => a.category.localeCompare(b.category,'de'),
  status:(a,b) => b.warnings.length-a.warnings.length
};
let filters = fresh();
let openRows = new Set();

function fresh() {
  return {month:'',type:'',status:'',category:'',account:'',ledger:'',rc:'',query:'',sort:'newest',page:0};
}

// Tabellenstruktur synchron halten mit `_render_vat_table()` in euercli/commands/report.py.
function renderVatPeriod() {
  const picker = document.querySelector('#elster-period');
  const output = document.querySelector('#elster-vat');
  const period = D.vatPeriods[picker.value];
  if (!period) { output.replaceChildren(); return; }
  const body = period.lines.filter(line => line.id === '83' || line.amount || line.basis).map(line =>
    '<tr><td>' + esc(line.id) + '</td><td>' + esc(line.name) +
    '</td><td class="money">' + (line.basis == null ? '—' : wholeEuros.format(line.basis)) +
    '</td><td class="money">' + money(line.amount) + '</td></tr>').join('');
  const notes = [];
  if (picker.value === 'm' + D.monthNow || picker.value === 'q' + Math.ceil(D.monthNow/3)) notes.push('Der gewählte Zeitraum läuft noch.');
  if (period.warnings) notes.push(period.warnings + (period.warnings === 1 ? ' UStVA-Hinweis für den Zeitraum.' : ' UStVA-Hinweise für den Zeitraum.'));
  output.innerHTML = (notes.length ? '<p class="small muted">' + esc(notes.join(' ')) + '</p>' : '') +
    '<div class="table-scroll"><table class="elster-table"><thead><tr><th>KZ</th><th>Formularfeld</th>' +
    '<th class="money">Bemessungsgrundlage</th><th class="money">Steuer</th></tr></thead><tbody>' + body + '</tbody></table></div>';
}

function installMonthPopover() {
  const chart = document.querySelector('.month-chart');
  if (!chart) return;
  const popup = chart.querySelector('#month-popup');
  const triggers = [...chart.querySelectorAll('[data-chart-month]')];
  let pinned = null;
  let hover = null;
  let focused = null;

  function show() {
    const active = hover || focused || pinned;
    triggers.forEach(trigger => {
      trigger.classList.toggle('is-active',trigger === active);
      trigger.setAttribute('aria-pressed',String(trigger === pinned));
    });
    popup.hidden = !active;
    if (!active) return;
    const monthIndex = Number(active.dataset.chartMonth)-1;
    const total = D.months[monthIndex];
    const chartBox = chart.getBoundingClientRect();
    const monthBox = active.getBoundingClientRect();
    const space = chartBox.width - popup.offsetWidth - 8;
    const midpoint = monthBox.left + monthBox.width/2 - chartBox.left;
    popup.style.setProperty('--tooltip-x', Math.max(8,Math.min(space,midpoint-popup.offsetWidth/2)) + 'px');
    popup.innerHTML = '<strong>' + monthNames[monthIndex] + ' ' + D.year + '</strong><dl><div><dt>Einnahmen</dt><dd>' +
      cent(total.income) + '</dd></div><div><dt>Ausgaben</dt><dd>' + cent(-total.expense) +
      '</dd></div><div class="monthly-net"><dt>Differenz</dt><dd>' + cent(total.income+total.expense) + '</dd></div></dl>';
  }

  triggers.forEach(trigger => {
    trigger.addEventListener('pointerenter',event => { if (event.pointerType === 'mouse') { hover = trigger; show(); } });
    trigger.addEventListener('pointerleave',() => { hover = null; show(); });
    trigger.addEventListener('focus',() => { if (trigger.matches(':focus-visible')) { focused = trigger; show(); } });
    trigger.addEventListener('blur',() => { focused = null; show(); });
    trigger.addEventListener('click',() => {
      pinned = pinned === trigger ? null : trigger;
      hover = null; focused = null; show();
    });
  });
  chart.addEventListener('focusout',event => { if (!chart.contains(event.relatedTarget)) { pinned = null; show(); } });
  chart.addEventListener('keydown',event => {
    if (event.key === 'Escape') { pinned = null; hover = null; focused = null; show(); }
  });
  chart.querySelector('.chart-scroll').addEventListener('scroll',show,{passive:true});
}

// Spalten und Detail-Fakten synchron halten mit `_render_static_booking_row()` in euercli/commands/report.py.
function rowMarkup(row, interactive) {
  const key = row.kind + ':' + row.id;
  const open = interactive && openRows.has(key);
  const title = interactive ? '<button class="descbutton" type="button" data-row="' + key +
    '" aria-expanded="' + open + '">' + esc(row.party) + ' <span aria-hidden="true">' + (open ? '−' : '+') +
    '</span></button>' : '<strong>' + esc(row.party) + '</strong>';
  const rowHtml = '<tr><td class="date">' + date(row.day) + '<br><span class="small muted">' + esc(shortId(row)) +
    '</span></td><td>' + title + (row.private && ['expense','income'].includes(row.kind) ?
      '<br><span class="private-label">Privatkonto</span>' : '') + '</td><td>' + esc(row.category || '—') +
    '</td><td>' + (row.warnings.length ? '<span class="badge">' + esc(row.warnings[0]) +
      (row.warnings.length > 1 ? ' +' + (row.warnings.length-1) : '') + '</span>' : '<span class="muted">—</span>') +
    '</td><td class="money">' + cent(row.amount) + '</td></tr>';
  if (!open) return rowHtml;
  const receipt = row.link && row.link.startsWith('file:///') ?
    '<a href="' + esc(row.link) + '" target="_blank" rel="noopener noreferrer">' + esc(row.receipt) +
    '</a><span>' + esc(row.receiptPath) + '</span>' : esc(row.receipt || '—');
  const facts = [
    ['Wertstellung', date(row.paid)], ['Rechnungsdatum', date(row.invoice)], ['Beleg',receipt],
    ['Zahlungskonto',esc(row.account || '—')], ['Buchungskonto',esc(row.ledger || '—')], ['EÜR-Zeile',esc(row.line ?? '—')],
    ['Umsatzsteuer',money(row.vatOut)], ['Vorsteuer',money(row.vatIn)],
    ['USt-Klassifikation',esc(row.vatCode ?? '—')], ['Steuersatz',row.vatRate == null ? '—' : row.vatRate + ' %'],
    ['Reverse Charge',esc(rcLabels[row.rc] ?? '—')]
  ];
  return rowHtml + '<tr class="detail-row"><td colspan="5"><div class="detail-content"><div class="detail-grid">' +
    facts.map(([label,value]) => '<div><span>' + label + '</span>' + value + '</div>').join('') +
    '</div>' + (row.warnings.length ? '<p class="small"><strong>Prüfung</strong> · ' + esc(row.warnings.join(' · ')) +
      '</p>' : '') + row.vatDetails.map(item => '<p class="small muted">' + esc(item) + '</p>').join('') +
    (row.notes ? '<p class="small"><strong>Notiz</strong> · ' + esc(row.notes) + '</p>' : '') + '</div></td></tr>';
}

function updateRows() {
  const q = filters.query.trim().toLocaleLowerCase('de');
  const exactId = /^#(\d+)$/.exec(q);
  const matches = D.entries.filter(row => {
    const search = [row.party,row.receipt,row.account,row.category,shortId(row),row.notes].filter(Boolean).join(' ').toLocaleLowerCase('de');
    return (!q || (exactId ? row.id === Number(exactId[1]) : search.includes(q))) &&
      (!filters.month || Number(row.day.slice(5,7)) === Number(filters.month)) &&
      (!filters.type || (filters.type === 'private' ? row.private : row.kind === filters.type)) &&
      (!filters.status || (filters.status === 'open' ? row.warnings.length :
        filters.status === 'clear' ? !row.warnings.length : row.warnings.includes(filters.status))) &&
      (!filters.category || row.category === filters.category) &&
      (!filters.account || row.account === filters.account) &&
      (!filters.ledger || row.ledger === filters.ledger) &&
      (!filters.rc || row.rc === filters.rc);
  }).sort(sorters[filters.sort]);
  const pages = Math.max(1,Math.ceil(matches.length/pageSize));
  filters.page = Math.min(filters.page,pages-1);
  const start = filters.page*pageSize;
  const visible = matches.slice(start,start+pageSize);
  const empty = '<tr><td colspan="5" class="muted">Keine passenden Buchungen.</td></tr>';
  document.querySelector('#screen-rows').innerHTML = visible.map(row => rowMarkup(row,true)).join('') || empty;
  document.querySelector('#print-rows').innerHTML = matches.map(row => rowMarkup(row,false)).join('') || empty;
  document.querySelector('#matches').textContent = matches.length + ' von ' + D.entries.length + ' Vorgängen';
  document.querySelector('#page-label').textContent = (filters.page+1) + ' / ' + pages;
  document.querySelector('#page-back').disabled = filters.page === 0;
  document.querySelector('#page-next').disabled = filters.page+1 >= pages;
}

function installFilters() {
  const values = field => [...new Set(D.entries.map(row => row[field]).filter(Boolean))]
    .sort((a,b) => a.localeCompare(b,'de')).map(value => [value,value]);
  const options = {
    month:[['','Alle Monate'],...monthNames.map((name,i) => [i+1,name])],
    type:[['','Alle Typen'],...Object.entries(types),['private','Alle Privatvorgänge']],
    status:[['','Alle Status'],['open','Mit Hinweis'],['clear','Ohne Hinweis'],...counts.map(([name]) => [name,name])],
    category:[['','Alle Kategorien'],...[...new Set(D.entries.map(row => row.category).filter(Boolean))].sort().map(v => [v,v])],
    account:[['','Alle Zahlungskonten'],...values('account')],
    ledger:[['','Alle Buchungskonten'],...values('ledger')],
    rc:[['','Alle'],['none','Ohne Reverse Charge'],['eu','EU'],['third_country','Drittland'],['unclassified','Typ offen']],
    sort:[['newest','Neueste zuerst'],['oldest','Älteste zuerst'],['amount','Größter Betrag'],['party','Name'],['category','Kategorie'],['status','Prüfhinweise']]
  };
  Object.entries(options).forEach(([name,items]) => {
    const select = document.getElementById(name);
    select.innerHTML = items.map(([value,label]) => '<option value="' + esc(value) + '">' + esc(label) + '</option>').join('');
    select.addEventListener('change',() => {
      filters[name] = select.value; filters.page = 0;
      updateRows();
    });
  });
  document.getElementById('query').addEventListener('input',event => {
    filters.query = event.target.value; filters.page = 0; updateRows();
  });
}

function syncControls() {
  ['query','month','type','status','category','account','ledger','rc','sort'].forEach(name => document.getElementById(name).value = filters[name]);
  updateRows();
}

function goToRows() {
  const target = document.querySelector('#buchungen');
  target.focus({preventScroll:true});
  target.scrollIntoView({block:'start'});
}

installFilters();
syncControls();
installMonthPopover();
document.querySelector('#elster-period').addEventListener('change',renderVatPeriod);

document.addEventListener('click',event => {
  const btn = event.target.closest('button');
  if (!btn) return;
  if (btn.id === 'page-back' || btn.id === 'page-next') {
    filters.page += btn.id === 'page-next' ? 1 : -1; updateRows(); return;
  }
  if (btn.id === 'reset') { filters = fresh(); openRows = new Set(); syncControls(); return; }
  const {category,kind,status,row} = btn.dataset;
  if (row) {
    if (openRows.has(row)) openRows.delete(row); else openRows.add(row);
    updateRows(); document.querySelector('[data-row="' + row + '"]')?.focus(); return;
  }
  if (category || kind || status) {
    filters = fresh();
    if (category) filters.category = category;
    if (kind) filters.type = kind;
    if (status) filters.status = status;
    syncControls(); goToRows();
  }
});
