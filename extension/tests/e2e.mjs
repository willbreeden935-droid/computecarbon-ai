// End-to-end test: loads the built extension into Chromium and drives local copies of
// page structures that imitate chatgpt.com and claude.ai (tests/fixtures). No real
// AI site is contacted: every request to those hosts is answered from the fixtures.
import { createRequire } from 'node:module';
import { readFileSync, mkdtempSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
const { chromium } = createRequire(import.meta.url)('playwright');
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const ext = path.resolve(here, '../.output/chrome-mv3');
const fx = name => readFileSync(path.join(here, 'fixtures', name), 'utf8');
const shots = process.env.SHOTS || '';
let failures = 0;
const check = (ok, msg) => { console.log(`${ok ? 'PASS' : 'FAIL'} ${msg}`); if (!ok) failures++; };

const ctx = await chromium.launchPersistentContext(mkdtempSync(path.join(tmpdir(), 'cc-ext-')), {
  headless: true,
  ...((process.env.CHROMIUM || existsSync('/opt/pw-browsers/chromium')) ? { executablePath: process.env.CHROMIUM || '/opt/pw-browsers/chromium' } : { channel: 'chromium' }),
  args: [`--disable-extensions-except=${ext}`, `--load-extension=${ext}`, '--headless=new'],
  viewport: { width: 1280, height: 860 },
});
await ctx.route(/https:\/\/chatgpt\.com\/.*/, r => r.fulfill({ contentType: 'text/html', body: fx('chatgpt.html') }));
await ctx.route(/https:\/\/claude\.ai\/.*/, r => r.fulfill({ contentType: 'text/html', body: fx('claude.html') }));
await ctx.route(/https:\/\/chat\.ai\.duke\.edu\/.*/, r => r.fulfill({ contentType: 'text/html', body: fx('dukegpt.html') }));
await ctx.route(/https:\/\/willbreeden935-droid\.github\.io\/.*/, r => r.fulfill({ status: 404, body: '' }));

let [sw] = ctx.serviceWorkers();
sw ??= await ctx.waitForEvent('serviceworker');
const extId = new URL(sw.url()).host;
const meterText = page => page.evaluate(() => document.querySelector('computecarbon-meter')?.shadowRoot?.textContent || '');
const records = async () => {
  const p = await ctx.newPage(); await p.goto(`chrome-extension://${extId}/popup.html`);
  const rows = await p.evaluate(() => chrome.runtime.sendMessage({ type: 'usage:all' })); await p.close(); return rows;
};
const setSettings = async patch => {
  const p = await ctx.newPage(); await p.goto(`chrome-extension://${extId}/popup.html`);
  await p.evaluate(pt => chrome.runtime.sendMessage({ type: 'settings:set', patch: pt }), patch); await p.close();
};
const SECRET = 'PROMPT-SECRET-7731 please draft an email to my landlord about the heating';

// ---- ChatGPT
const g = await ctx.newPage();
await g.goto('https://chatgpt.com/c/test-convo-1');
await g.waitForFunction(() => !!document.querySelector('computecarbon-meter'), null, { timeout: 10000 });
await g.waitForTimeout(3000);
check((await records()).length === 0, 'answers already on the page are not recorded');
await g.evaluate(([p]) => window.__send(p, Array(120).fill('word').join(' '), { model: 'gpt-6-2-astra', ms: 20 }), [SECRET]);
await g.waitForFunction(() => /finished/.test(document.querySelector('computecarbon-meter')?.shadowRoot?.textContent || ''), null, { timeout: 15000 });
let t = await meterText(g);
check(/GPT-6\.2 Astra/.test(t) && /shown on page/.test(t), 'meter shows the model read from the page');
check(/Output tokens\s*120\b/.test(t), 'output tokens counted exactly with the OpenAI tokenizer (120)');
check(/Electricity.*Wh.*–/.test(t) && /Carbon/.test(t) && /Water/.test(t), 'meter shows electricity, carbon and water ranges');
check(/Level 5: Unknown processing location/.test(t), 'meter states the processing location is unknown');
let rows = await records();
check(rows.length === 1 && rows[0].model_id === 'gpt-6-2-astra' && rows[0].category === 'email', 'one record with model and local task category');
check(!JSON.stringify(rows).includes('PROMPT-SECRET') && !JSON.stringify(rows).includes('word word'), 'no prompt or answer text is stored');
if (shots) { await g.evaluate(() => window.scrollTo(0, 0)); await g.screenshot({ path: `${shots}/ext-chatgpt-meter.png` }); }

// pre-send tip: typed draft, read locally
await g.click('#prompt-textarea'); await g.keyboard.type('Please draft an email to my landlord about the broken heating');
await g.waitForTimeout(1200);
t = await meterText(g);
check(/Before you send/.test(t) && /GPT-6 Luna/.test(t) && /less electricity/.test(t) && /never changes your model/.test(t), 'pre-send tip suggests a lighter model for a short email');
check(!JSON.stringify(await records()).includes('landlord about the broken'), 'draft text is not stored');
await g.evaluate(() => { document.querySelector('computecarbon-meter').shadowRoot.getElementById('tipx').click(); });
await g.waitForTimeout(300);
check(!/Before you send/.test(await meterText(g)), 'tip can be dismissed');
if (shots) await g.screenshot({ path: `${shots}/ext-tip.png` });
await g.fill('#prompt-textarea', '');

// model not shown -> assumed
await g.evaluate(() => window.__send('summarize this', 'short answer here', { ms: 20 }));
await g.waitForTimeout(2600);
rows = await records();
check(rows.length === 2 && rows.some(r => r.model_source === 'assumed'), 'unknown model is recorded as assumed');

// interrupted answer
await g.evaluate(() => { window.__send('long please', Array(200).fill('w').join(' '), { ms: 25 }); });
await g.waitForTimeout(600);
await g.click('[data-testid="stop-button"]', { timeout: 3000 }).catch(e => console.log('click failed', e.message));
await g.waitForTimeout(3000);
rows = await records();
check(rows.some(r => r.status === 'interrupted'), 'stopped answer is marked interrupted');

// refresh does not double count
const before = rows.length;
await g.reload(); await g.waitForTimeout(3500);
check((await records()).length === before, 'page refresh does not add records');

// pause
await setSettings({ paused: true });
await g.waitForTimeout(300);
await g.evaluate(() => window.__send('paused question', 'paused answer text', { ms: 10 }));
await g.waitForTimeout(2800);
check((await records()).length === before, 'nothing is recorded while paused');
check(/paused/i.test(await meterText(g)), 'meter says tracking is paused');
await setSettings({ paused: false });

// ---- Claude
const c = await ctx.newPage();
await c.goto('https://claude.ai/chat/abc-123');
await c.waitForFunction(() => !!document.querySelector('computecarbon-meter'), null, { timeout: 10000 });
await c.waitForTimeout(3000);
await c.evaluate(() => window.__send('Explain the calculation of NPV for this project', Array(60).fill('token').join(' '), { ms: 20, thinking: true }));
await c.waitForFunction(() => /finished/.test(document.querySelector('computecarbon-meter')?.shadowRoot?.textContent || ''), null, { timeout: 15000 });
t = await meterText(c);
check(/Claude Opus 5\.5/.test(t), 'Claude meter reads the model picker');
check(/reasoning tokens/.test(t), 'thinking widens the range and is disclosed');
rows = await records();
const cl = rows.filter(r => r.platform === 'claude');
check(cl.length === 1 && cl[0].token_label.startsWith('modeled'), 'Claude tokens are labeled as estimated (tokenizer not public)');
await c.evaluate(() => window.__regen(Array(30).fill('again').join(' '), { ms: 20 }));
await c.waitForTimeout(3000);
rows = await records();
check(rows.filter(r => r.platform === 'claude').some(r => r.attempt === 2), 'regenerated answer is recorded as attempt 2');
if (shots) await c.screenshot({ path: `${shots}/ext-claude-meter.png` });

// minimize
await setSettings({ minimized: true }); await c.waitForTimeout(400);
check(/this chat/.test(await meterText(c)), 'meter minimizes to a pill with the chat total');
await setSettings({ minimized: false });

// ---- DukeGPT (Open WebUI structure)
const k = await ctx.newPage();
await k.goto('https://chat.ai.duke.edu/c/duke-convo-1');
await k.waitForFunction(() => !!document.querySelector('computecarbon-meter'), null, { timeout: 10000 });
await k.waitForTimeout(3000);
const nBefore = (await records()).filter(r => r.platform === 'dukegpt').length;
check(nBefore === 0, 'DukeGPT: answers already on the page are not recorded');
await k.evaluate(([p]) => window.__send(p, Array(80).fill('word').join(' '), { model: 'gpt-4o', ms: 20, usage: [640, 132] }), [SECRET]);
await k.waitForFunction(() => /finished/.test(document.querySelector('computecarbon-meter')?.shadowRoot?.textContent || ''), null, { timeout: 15000 });
t = await meterText(k);
check(/gpt-4o/.test(t) && /shown on page/.test(t), 'DukeGPT: meter reads the model name Open WebUI shows');
check(/Output tokens\s*132\b/.test(t) && /reported by the site/.test(t), 'DukeGPT: uses the token usage DukeGPT reports (132), labeled');
await k.evaluate(() => window.__send('Summarize the reading', Array(50).fill('w').join(' '), { model: 'Llama-3.3-70B-Instruct', ms: 20 }));
await k.waitForTimeout(3200);
t = await meterText(k);
check(/Llama-3\.3-70B-Instruct/.test(t) && /Water.*not available/.test(t) && /\(1 answer without water data\)/.test(t), 'DukeGPT: self-hosted model has no water estimate (not zero)');
rows = (await records()).filter(r => r.platform === 'dukegpt');
check(rows.length === 2 && rows[0].token_label.startsWith('provider-reported') && rows.some(r => r.water_ml === null), 'DukeGPT: two records, reported tokens and missing water stored as such');
check(!JSON.stringify(rows).includes('PROMPT-SECRET'), 'DukeGPT: no prompt text stored');
await k.evaluate(() => { window.__send('long please', Array(200).fill('w').join(' '), { ms: 25 }); });
await k.waitForTimeout(700);
await k.click('#message-input-container button[aria-label="Stop"]', { timeout: 3000 }).catch(e => console.log('click failed', e.message));
await k.waitForTimeout(3000);
rows = (await records()).filter(r => r.platform === 'dukegpt');
check(rows.some(r => r.status === 'interrupted' && r.model_source === 'assumed'), 'DukeGPT: stopped answer with no model shown is interrupted and assumed');
if (shots) await k.screenshot({ path: `${shots}/ext-dukegpt-meter.png` });

// ---- dashboard
const d = await ctx.newPage();
await d.goto(`chrome-extension://${extId}/dashboard.html`);
await d.waitForSelector('.kpi');
const dt = await d.textContent('body');
check(/AI answers tracked\s*\d+/.test(dt) && /By model/.test(dt) && /GPT-6\.2 Astra/.test(dt), 'dashboard shows totals and models');
check(/scenario/.test(dt), 'savings are labeled as a scenario');
check(/DukeGPT answers/.test(dt) && /reported by DukeGPT itself/.test(dt), 'dashboard has a DukeGPT section');
if (shots) await d.screenshot({ path: `${shots}/ext-dashboard.png`, fullPage: true });

// ---- disable on a site
await setSettings({ disabledSites: ['chatgpt'] });
const g2 = await ctx.newPage(); await g2.goto('https://chatgpt.com/c/other'); await g2.waitForTimeout(2500);
check(!(await g2.evaluate(() => !!document.querySelector('computecarbon-meter'))), 'meter can be turned off per site');

await ctx.close();
console.log(failures ? `${failures} FAILED` : 'ALL PASSED');
process.exit(failures ? 1 : 0);
