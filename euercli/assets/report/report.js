'use strict';

const D = JSON.parse(document.querySelector('#data').textContent);
const monthNames = ['Januar','Februar','März','April','Mai','Juni','Juli','August','September','Oktober','November','Dezember'];
const shortMonths = ['Jan','Feb','Mär','Apr','Mai','Jun','Jul','Aug','Sep','Okt','Nov','Dez'];
const types = { expense:'Ausgabe', income:'Einnahme', deposit:'Privateinlage', withdrawal:'Privatentnahme' };
const val = new Intl.NumberFormat('de-DE',{style:'currency',currency:'EUR'});
const compact = new Intl.NumberFormat('de-DE',{notation:'compact',maximumFractionDigits:1});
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
const flaggedLabel = flagged.length + (flagged.length === 1 ? ' Buchung mit Hinweis' : ' Buchungen mit Hinweis');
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

function decoration() {
  return '<header class="top wrap"><span class="site-brand"><img src="__EUER_LOGO__" alt="" width="32" height="32"><b>euer</b></span></header>';
}

function meta() {
  return '<p class="header-meta">Januar–Dezember ' + D.year + ' · ' + esc(D.mode) + '</p>';
}

function summaryLabel() {
  if (D.summary.partial) return 'Vorläufiges EÜR-Ergebnis';
  return 'EÜR-Ergebnis';
}

function head(title, sub = '') {
  return '<div class="headline"><div><h2>' + title + '</h2>' + (sub ? '<p>' + sub + '</p>' : '') + '</div></div>';
}

function substats(pairs) {
  return '<div class="substats">' + pairs.map(([label, amount]) =>
    '<div><span>' + esc(label) + '</span><strong>' + money(amount) + '</strong></div>').join('') + '</div>';
}

function columns() {
  const heights = D.months.flatMap(m => [m.income, -m.expense]);
  const max = Math.max(0, ...heights);
  const min = Math.min(0, ...heights);
  const desiredStep = Math.max(100, max-min)/4;
  const magnitude = Math.pow(10, Math.floor(Math.log10(desiredStep)));
  const step = [1,2,2.5,5,10].find(n => n*magnitude >= desiredStep)*magnitude;
  const bottom = Math.floor(min/step)*step;
  const top = Math.max(bottom+step, Math.ceil(max/step)*step);
  const position = value => (top-value)/(top-bottom)*100;
  const ticks = Array.from({length:Math.round((top-bottom)/step)+1},(_,i) => top-i*step);
  const axis = ticks.map(n => '<span style="top:' + position(n) + '%">' + compact.format(n/100) + '</span>').join('');
  const grid = ticks.map(n => '<i style="top:' + position(n) + '%"></i>').join('');
  const bar = (value, css) => '<i class="' + css + '" style="top:' + position(Math.max(0,value)) +
    '%;height:' + Math.abs(value)/(top-bottom)*100 + '%"></i>';
  const labels = D.months.map((m,i) => {
    const title = monthNames[i] + ' · Einnahmen ' + cent(m.income) + ' · Ausgaben ' + cent(-m.expense) + (m.count ? '' : ' · keine Buchungen');
    return '<button type="button" class="month ' + (i+1 === D.monthNow ? 'is-current' : '') + '" data-chart-month="' + (i+1) +
      '" aria-pressed="false" aria-label="' + esc(title) + '"><span class="bars" aria-hidden="true">' +
      bar(m.income,'income') + bar(-m.expense,'expense') + '</span><span class="month-label">' + shortMonths[i] + '</span></button>';
  }).join('');
  return '<figure class="month-chart" aria-label="Erfasste Einnahmen und Ausgaben pro Monat in Euro"><div class="chart-scroll"><div class="columns"><div class="axis">' +
    axis + '</div><div class="plot-area"><div class="gridlines">' + grid + '</div><div class="months">' +
    labels + '</div></div></div></div><div class="month-popup" id="month-popup" hidden></div></figure>';
}

function categoryChart(kind, maxCount = 5) {
  const sort = Object.entries(D.categories[kind]).sort((a,b) => Math.abs(b[1][0]) - Math.abs(a[1][0]));
  const max = Math.max(1,...sort.map(item => Math.abs(item[1][0])));
  const line = ([name,[amount,count]]) => '<button class="category" data-category="' + esc(name) +
    '" data-kind="' + kind + '" title="' + esc(count + ' Buchungen') + '"><span class="category-title"><span>' +
    esc(name) + '</span><strong>' + cent(kind === 'expense' ? -amount : amount) +
    '</strong></span><span class="track" aria-hidden="true"><i class="' + kind + '" style="width:' +
    100*Math.abs(amount)/max + '%"></i></span></button>';
  return '<div class="category-list">' + sort.slice(0,maxCount).map(line).join('') +
    (sort.length > maxCount ? '<details class="tax-details"><summary>Weitere Kategorien (' +
    (sort.length-maxCount) + ')</summary>' + sort.slice(maxCount).map(line).join('') + '</details>' : '') + '</div>';
}

function categories() {
  return '<section class="block" id="kategorien">' + head('Kategorien','Erfasste Beträge nach Kategorie') +
    '<div class="amounts-grid"><div><h3>Ausgaben</h3>' + categoryChart('expense') +
    '</div><div><h3>Einnahmen</h3>' + categoryChart('income') + '</div></div></section>';
}

function privateSummary() {
  const p = D.private;
  return '<h3>Privatvorgänge</h3><div class="ruled"><div>Privateinlagen <strong>' + money(p.deposits_total) +
    '</strong></div><div><span>Davon privat bezahlte Ausgaben</span><strong>' + money(p.deposits_private_paid) +
    '</strong></div><div>Privatentnahmen <strong>' + money(p.withdrawals_total) + '</strong></div></div>' +
    '<p class="muted small" style="margin-top:8px"><button type="button" class="jump" data-kind="private">Privatvorgänge anzeigen</button></p>';
}

function compactVat() {
  const vatResult = D.vat.find(row => row.id === '83');
  const label = vatResult.amount < 0 ? 'Erstattung' : 'Zahllast';
  return '<section class="block taxgrid" id="steuern"><div><h2>UStVA</h2>' +
    '<p class="small muted">Jahresübersicht ' + D.year + '</p><div class="taxlead"><strong>' + money(Math.abs(vatResult.amount)) +
    '</strong><span class="muted small">' + label + '</span></div>' +
    (D.vatWarnings ? '<p class="small"><button class="jump" type="button" data-status="UStVA-Hinweis">Buchungen mit UStVA-Hinweis</button></p>' : '') +
    '</div><div>' + privateSummary() + '</div></section>';
}

function elster() {
  const fields = D.eurValues.map(row => '<tr><td>' + (row.line ?? '—') + '</td><td>' + (row.kz ?? '—') +
    '</td><td>' + esc(row.name) + '</td><td class="money">' + money(row.amount) + '</td></tr>').join('');
  const quarterOptions = [1,2,3,4].map(quarter => '<option value="q' + quarter + '">Quartal ' + quarter + '</option>').join('');
  const monthOptions = monthNames.map((name,index) => '<option value="m' + (index+1) + '">' + name + '</option>').join('');
  return '<section class="block" id="elster"><details class="elster-details"><summary><span><span class="elster-heading">ELSTER-Werte</span>' +
    '<small>Anlage EÜR und Umsatzsteuer-Voranmeldung</small></span><i class="chevron" aria-hidden="true"></i></summary>' +
    '<div class="elster-content"><section class="elster-section"><h3>Anlage EÜR ' + D.year + '</h3>' +
    '<p class="small muted">Beträge aus den erfassten Buchungen. Geprüfte Formularzuordnungen sind mit Zeile und verfügbarer Kennzahl angegeben.</p>' +
    (D.summary.partial ? '<p class="note">Bewirtungsprüfung offen. Die EÜR-Werte sind vorläufig.</p>' : '') +
    '<div class="table-scroll"><table class="elster-table"><thead><tr><th>Zeile</th><th>KZ</th><th>Formularfeld</th>' +
    '<th class="money">Betrag</th></tr></thead><tbody>' + (fields || '<tr><td colspan="4" class="muted">Keine erfassten Beträge.</td></tr>') +
    '</tbody></table></div></section>' +
    '<section class="elster-section"><div class="headline"><div><h3>Umsatzsteuer-Voranmeldung ' + D.year + '</h3>' +
    '<p>Werte für den gewählten Anmeldezeitraum.</p></div><select id="elster-period" aria-label="Voranmeldungszeitraum">' +
    '<option value="">Zeitraum auswählen</option><optgroup label="Quartale">' + quarterOptions +
    '</optgroup><optgroup label="Monate">' + monthOptions + '</optgroup></select></div><div id="elster-vat" aria-live="polite"></div></section>' +
    '<p class="small muted elster-sources">' +
    (D.eurSource ? '<a href="' + esc(D.eurSource) + '" target="_blank" rel="noopener noreferrer">Amtlicher EÜR-Vordruck</a>' : '') +
    (D.year === 2026 ? ' · <a href="https://www.elster.de/eportal/helpGlobal?themaGlobal=help_ustva_2026" target="_blank" rel="noopener noreferrer">ELSTER-Hilfe zur UStVA</a>' : '') +
    '</p></div></details></section>';
}

function renderVatPeriod() {
  const picker = document.querySelector('#elster-period');
  const output = document.querySelector('#elster-vat');
  const period = D.vatPeriods[picker.value];
  if (!period) { output.replaceChildren(); return; }
  const wholeEuros = new Intl.NumberFormat('de-DE',{style:'currency',currency:'EUR',maximumFractionDigits:0});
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

function tableSection() {
  return '<section class="block" id="buchungen" tabindex="-1">' + head('Buchungen') +
    '<div class="toolbar"><label>Suche<input id="query" type="search" placeholder="Name, Beleg oder #57"></label>' +
    '<label>Monat<select id="month"></select></label><label>Typ<select id="type"></select></label>' +
    '<label>Prüfhinweis<select id="status"></select></label><label>Kategorie<select id="category"></select></label>' +
    '<label>Sortieren<select id="sort"></select></label></div>' +
    '<details class="extra-filters"><summary>Weitere Filter</summary><div class="toolbar">' +
    '<label>Zahlungskonto<select id="account"></select></label><label>Buchungskonto<select id="ledger"></select></label>' +
    '<label>Reverse Charge<select id="rc"></select></label></div></details>' +
    '<div class="table-meta"><span id="matches" aria-live="polite"></span><button type="button" class="jump" id="reset">Filter zurücksetzen</button></div>' +
    '<div class="table-scroll"><table class="bookings"><thead><tr><th>Datum / ID</th><th>Buchung</th><th>Kategorie</th><th>Prüfung</th><th class="money">Betrag</th>' +
    '</tr></thead><tbody class="screen-list" id="screen-rows"></tbody><tbody class="print-list" id="print-rows"></tbody></table></div>' +
    '<div class="pagination"><button type="button" id="page-back" aria-label="Vorherige Buchungsseite">←</button><span id="page-label" class="small"></span>' +
    '<button type="button" id="page-next" aria-label="Nächste Buchungsseite">→</button></div></section>';
}

function footer() {
  return '<footer>Erzeugt am ' + esc(D.made) + '</footer>';
}

function reportView() {
  return '<div class="a">' + decoration() + '<header class="hero"><div class="wrap hero-grid"><div>' +
    '<span class="kicker">Jahresüberblick</span><h1>EÜR ' + D.year + '</h1>' +
    (D.company ? '<p class="company">' + esc(D.company) + '</p>' : '') + meta() + '</div><div class="accounting-result">' +
    '<span class="small muted">' + summaryLabel() + '</span><strong>' + money(D.summary.result) +
    '</strong>' + substats([['Einnahmen laut EÜR',D.summary.income],['Ausgaben laut EÜR',D.summary.expense]]) +
    '</div></div></header><main class="wrap"><section class="block"><div class="headline"><div>' +
    '<h2>Monatliche Buchungsbeträge</h2><p>Nach Wertstellungsdatum · EUR</p></div><div class="legend"><span><i class="income"></i>Einnahmen</span>' +
    '<span><i class="expense"></i>Ausgaben</span></div></div>' + columns() + '</section>' + categories() + compactVat() + elster() +
    '<section class="block"><h3>Offene Prüfpunkte</h3><p class="muted small">' + flaggedLabel + '</p>' +
    (flagged.length ? '<button class="jump" data-status="open">Zur gefilterten Buchungsliste</button>' : '') + '</section>' +
    tableSection() + footer() + '</main></div>';
}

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
    ['Reverse Charge',esc(({eu:'EU',third_country:'Drittland',unclassified:'Typ offen'})[row.rc] ?? '—')]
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

document.getElementById('app').innerHTML = reportView();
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
