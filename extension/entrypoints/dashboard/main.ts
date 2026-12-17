import { bundle, fmt, setBundle, type Range } from '../../src/engine';
import { toCSV, type Settings, type UsageRecord } from '../../src/store/db';

const $ = (s: string) => document.querySelector(s) as HTMLElement;
const send = <T>(m: unknown) => chrome.runtime.sendMessage(m) as Promise<T>;
const esc = (x: string) => x.replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]!));
const DAY = 864e5;
let ALL: UsageRecord[] = [];
let S: Settings;

// Answers without a water estimate are left out of water sums (and counted), never added as zero.
const sum = (rows: UsageRecord[], k: 'energy_wh' | 'co2e_g' | 'water_ml'): Range =>
  rows.reduce((a, r) => { const x = r[k]; return x ? { low: a.low + x.low, central: a.central + x.central, high: a.high + x.high } : a; }, { low: 0, central: 0, high: 0 });
const noWater = (rows: UsageRecord[]) => rows.filter(r => !r.water_ml).length;
const waterCell = (rows: UsageRecord[], w: Range) => noWater(rows) === rows.length ? 'n/a' : `${fmt(w.central, 'mL')}${noWater(rows) ? '*' : ''}`;
const SITE: Record<string, string> = { chatgpt: 'ChatGPT', claude: 'Claude', dukegpt: 'DukeGPT' };

function filtered(): UsageRecord[] {
  const p = ($('#period') as HTMLSelectElement).value, now = Date.now();
  const span = { day: 0, week: 7, month: 30, year: 365, all: Infinity }[p] ?? Infinity;
  if (p === 'day') { const d = new Date(); d.setHours(0, 0, 0, 0); return ALL.filter(r => r.ts >= d.getTime()); }
  return ALL.filter(r => now - r.ts <= span * DAY);
}

function group(rows: UsageRecord[], key: (r: UsageRecord) => string, id: string) {
  const g = new Map<string, UsageRecord[]>();
  rows.forEach(r => { const k = key(r); g.set(k, [...(g.get(k) || []), r]); });
  const tot = sum(rows, 'energy_wh').central || 1;
  const list = [...g.entries()].map(([k, rs]) => ({ k, rs, n: rs.length, e: sum(rs, 'energy_wh'), c: sum(rs, 'co2e_g'), w: sum(rs, 'water_ml') })).sort((a, b) => b.e.central - a.e.central);
  $(id).innerHTML = list.length ? `<table><thead><tr><th>Name</th><th>Answers</th><th>Electricity</th><th>CO₂e</th><th>Water</th></tr></thead><tbody>${list.map(x =>
    `<tr><td>${esc(x.k)}<span class="bar"><i style="width:${(100 * x.e.central / tot).toFixed(1)}%"></i></span></td><td class="n">${x.n}</td><td class="n">${fmt(x.e.central, 'Wh')}</td><td class="n">${fmt(x.c.central, 'g')}</td><td class="n">${waterCell(x.rs, x.w)}</td></tr>`).join('')}</tbody></table>${list.some(x => noWater(x.rs)) ? '<p class="note">n/a or * = water is not available for some answers (self-hosted or unknown models); those answers are left out of the water total, not counted as zero.</p>' : ''}`
    : '<p class="note">Nothing recorded for this period.</p>';
}

function trend(rows: UsageRecord[]) {
  const by = new Map<string, number>();
  rows.forEach(r => by.set(r.day, (by.get(r.day) || 0) + r.energy_wh.central));
  const days = [...by.keys()].sort().slice(-60);
  if (!days.length) { $('#trend').innerHTML = '<p class="note">No answers recorded yet. Open ChatGPT, Claude or DukeGPT and ask something.</p>'; return; }
  const W = 960, H = 180, pad = 34, max = Math.max(...days.map(d => by.get(d)!)), bw = Math.min(48, (W - pad * 2) / days.length);
  const bars = days.map((d, i) => { const v = by.get(d)!, h = (H - 40) * v / max; return `<rect x="${pad + i * bw + 1}" y="${H - 20 - h}" width="${Math.max(2, bw - 2)}" height="${h}" fill="#0072B2"><title>${d}: ${fmt(v, 'Wh')}</title></rect>`; }).join('');
  $('#trend').innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Electricity per day, central estimate">${bars}
    <text x="${pad}" y="12">Electricity per day (central estimate), max ${fmt(max, 'Wh')}</text>
    <text x="${pad}" y="${H - 4}">${days[0]}</text><text x="${W - pad}" y="${H - 4}" text-anchor="end">${days[days.length - 1]}</text></svg>`;
}

/** Hypothetical: the same tokens on the provider's lowest-energy model. Not a claim it would do the task as well. */
function savings(rows: UsageRecord[]) {
  const B = bundle();
  let now = 0, alt = 0;
  const names = new Set<string>();
  for (const r of rows) {
    const cur = B.models.find(m => m.id === r.model_id);
    const same = B.models.filter(m => m.provider === r.provider);
    if (!cur || !same.length) continue;
    const best = same.reduce((a, m) => (m.energy_kwh.b_low + m.energy_kwh.b_high < a.energy_kwh.b_low + a.energy_kwh.b_high ? m : a));
    const e = (m: typeof cur) => ((m.energy_kwh.a_low + m.energy_kwh.a_high) / 2 + (m.energy_kwh.b_low + m.energy_kwh.b_high) / 2 * r.output_tokens.central) * 1000;
    // Scale the recorded estimate (which includes reading the input) by the models' energy ratio.
    now += r.energy_wh.central; alt += r.energy_wh.central * e(best) / e(cur); if (best.id !== cur.id) names.add(best.label);
  }
  if (!rows.length || now <= 0) { $('#savings').innerHTML = '<p class="note">Appears once answers are recorded.</p>'; return; }
  const d = now - alt;
  $('#savings').innerHTML = d > 0
    ? `<p>If the same answers had come from each service’s smallest model (${esc([...names].join(', '))}), modeled electricity would fall from about <b>${fmt(now, 'Wh')}</b> to <b>${fmt(alt, 'Wh')}</b> (${Math.round(100 * d / now)}% less) <span class="tag">▲ scenario</span>.</p>
       <p class="note">Smaller models fail more often on hard tasks (in our 200-task benchmark the smallest model got 25% fully correct vs 64% for the largest), and a retry costs energy too. Use a smaller model for simple tasks such as short emails and summaries; keep larger ones for hard reasoning. ComputeCarbon never switches your model for you.</p>`
    : '<p class="note">You already used each service’s lowest-energy model for these answers.</p>';
}

/** DukeGPT: which models answered, how tokens were known, and what Duke has not published. */
function duke(rows: UsageRecord[]) {
  const d = rows.filter(r => r.platform === 'dukegpt');
  ($('#dukeCard') as HTMLElement).hidden = !d.length;
  if (!d.length) return;
  const rep = d.filter(r => r.token_label.startsWith('provider-reported')).length;
  const e = sum(d, 'energy_wh'), c = sum(d, 'co2e_g');
  $('#duke').innerHTML = `<p><b>${d.length}</b> DukeGPT answers: electricity ${fmt(e.low, 'Wh')} – ${fmt(e.high, 'Wh')}, carbon ${fmt(c.low, 'g')} – ${fmt(c.high, 'g')} CO₂e <span class="tag">▲ modeled</span>.</p>
    <p>Token counts: <b>${rep}</b> of ${d.length} were reported by DukeGPT itself (including hidden instructions and earlier turns); the rest were estimated from visible text.</p>
    <div id="dukeModels"></div>
    <p class="note">Duke has not published which models run on Duke’s own servers or in the cloud, or their energy and water use. Processing location: Level 5, unknown. Self-hosted models (named with a size such as “70B”) use a data center overhead of 1.1–1.8 (assumed) and North Carolina’s average grid as the central carbon value (assumed); their water is not available. Duke OIT could replace these assumptions with measured data.</p>`;
  group(d, r => `${r.model_label}${r.model_source === 'assumed' ? ' (assumed)' : ''}`, '#dukeModels');
}

/** EPA equivalency for the central carbon value: a size comparison only. */
function equiv(g: number): string {
  const E = (bundle() as unknown as { equiv?: Record<string, { t_per_unit: number; label: string }> }).equiv;
  if (!E || g <= 0) return '';
  const phones = g / 1e6 / E.smartphones_charged.t_per_unit, miles = g / 1e6 / E.miles_driven.t_per_unit;
  return miles >= 1 ? ` · about ${miles.toFixed(miles >= 10 ? 0 : 1)} ${E.miles_driven.label} (EPA)` : ` · about ${phones >= 10 ? Math.round(phones) : phones.toFixed(1)} ${E.smartphones_charged.label} (EPA)`;
}

function render() {
  const rows = filtered();
  const e = sum(rows, 'energy_wh'), c = sum(rows, 'co2e_g'), w = sum(rows, 'water_ml');
  const assumed = rows.filter(r => r.model_source === 'assumed').length;
  $('#kpis').innerHTML = [
    ['AI answers tracked', `${rows.length}`, `${rows.filter(r => r.attempt > 1).length} regenerated · ${rows.filter(r => r.status === 'interrupted').length} stopped early`],
    ['Electricity ▲', fmt(e.central, 'Wh'), `range ${fmt(e.low, 'Wh')} – ${fmt(e.high, 'Wh')}`],
    ['Carbon (CO₂e) ▲', fmt(c.central, 'g'), `range ${fmt(c.low, 'g')} – ${fmt(c.high, 'g')}${equiv(c.central)}`],
    ['Water ▲', noWater(rows) === rows.length && rows.length ? 'n/a' : fmt(w.central, 'mL'), `range ${fmt(w.low, 'mL')} – ${fmt(w.high, 'mL')}${noWater(rows) ? ` · ${noWater(rows)} answers without water data` : ''}`],
    ['Model identified', `${rows.length - assumed} of ${rows.length}`, assumed ? `${assumed} assumed (site did not show the model)` : 'shown on the page'],
  ].map(([k, v, s]) => `<div class="kpi"><span>${k}</span><b>${v}</b><span>${s}</span></div>`).join('');
  trend(rows);
  group(rows, r => SITE[r.platform] || r.platform, '#byProvider');
  group(rows, r => `${r.model_label}${r.model_source === 'assumed' ? ' (assumed)' : ''}`, '#byModel');
  group(rows, r => r.category, '#byCategory');
  savings(rows);
  duke(rows);
  $('#pause').textContent = S.paused ? '▶ Resume tracking' : '⏸ Pause tracking';
  ($('#upd') as HTMLInputElement).checked = S.bundleUpdates;
  ($('#tips') as HTMLInputElement).checked = S.tips !== false;
  $('#sites').innerHTML = Object.keys(SITE).map(p => `<label><input type="checkbox" data-site="${p}" ${S.disabledSites.includes(p) ? '' : 'checked'}> Show the meter on ${SITE[p]}</label>`).join(' ');
  document.querySelectorAll<HTMLInputElement>('[data-site]').forEach(i => i.onchange = async () => {
    const p = i.dataset.site!; S = await send<Settings>({ type: 'settings:set', patch: { disabledSites: i.checked ? S.disabledSites.filter(x => x !== p) : [...new Set([...S.disabledSites, p])] } }); render();
  });
  const B = bundle();
  $('#bundle').textContent = `Public data version ${B.version} (calculation ${B.calc_version}). ${ALL.length} records on this device.`;
}

function download(name: string, text: string, type: string) {
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

async function load() {
  S = await send<Settings>({ type: 'settings:get' });
  const b = await send<unknown>({ type: 'bundle:get' }); if (b) setBundle(b as never);
  ALL = await send<UsageRecord[]>({ type: 'usage:all' });
  render();
}

$('#period').addEventListener('change', render);
$('#pause').addEventListener('click', async () => { S = await send<Settings>({ type: 'settings:set', patch: { paused: !S.paused } }); render(); });
$('#tips').addEventListener('change', async e => { S = await send<Settings>({ type: 'settings:set', patch: { tips: (e.target as HTMLInputElement).checked } }); });
$('#upd').addEventListener('change', async e => { S = await send<Settings>({ type: 'settings:set', patch: { bundleUpdates: (e.target as HTMLInputElement).checked } }); });
$('#csv').addEventListener('click', () => download('computecarbon-usage.csv', toCSV(ALL), 'text/csv'));
$('#json').addEventListener('click', () => download('computecarbon-usage.json', JSON.stringify(ALL, null, 1), 'application/json'));
$('#clear').addEventListener('click', async () => {
  if (!confirm(`Delete all ${ALL.length} records from this device? This cannot be undone.`)) return;
  await send({ type: 'usage:clear' }); await load();
});
load();
