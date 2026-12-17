// Optional end-to-end test against a REAL Open WebUI (the software DukeGPT runs), on this machine.
// It never contacts Duke: the browser maps chat.ai.duke.edu to a local TLS forwarder in front of
// a local Open WebUI (default 127.0.0.1:8080), whose model backend should be a stub or local model.
//
//   OWUI_PORT=8080 node tests/e2e_openwebui.mjs
//
// Needs: a running Open WebUI with WEBUI_AUTH=False and at least one model; openssl on PATH.
import { createRequire } from 'node:module';
import { mkdtempSync, readFileSync, existsSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import path from 'node:path';
import net from 'node:net';
import tls from 'node:tls';
import { fileURLToPath } from 'node:url';
const { chromium } = createRequire(import.meta.url)('playwright');

const here = path.dirname(fileURLToPath(import.meta.url));
const ext = path.resolve(here, '../.output/chrome-mv3');
const OWUI = Number(process.env.OWUI_PORT || 8080);
const shots = process.env.SHOTS || '';
let failures = 0;
const check = (ok, msg) => { console.log(`${ok ? 'PASS' : 'FAIL'} ${msg}`); if (!ok) failures++; };

// Self-signed certificate for the local forwarder only.
const tmp = mkdtempSync(path.join(tmpdir(), 'cc-owui-'));
execFileSync('openssl', ['req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1', '-subj', '/CN=chat.ai.duke.edu',
  '-keyout', `${tmp}/k.pem`, '-out', `${tmp}/c.pem`], { stdio: 'ignore' });
const fwd = tls.createServer({ key: readFileSync(`${tmp}/k.pem`), cert: readFileSync(`${tmp}/c.pem`) },
  s => { const u = net.connect(OWUI, '127.0.0.1'); s.pipe(u).pipe(s); u.on('error', () => s.destroy()); s.on('error', () => u.destroy()); });
await new Promise(r => fwd.listen(0, '127.0.0.1', r));
const port = fwd.address().port;

const ctx = await chromium.launchPersistentContext(path.join(tmp, 'profile'), {
  headless: true,
  ...((process.env.CHROMIUM || existsSync('/opt/pw-browsers/chromium')) ? { executablePath: process.env.CHROMIUM || '/opt/pw-browsers/chromium' } : { channel: 'chromium' }),
  args: [`--disable-extensions-except=${ext}`, `--load-extension=${ext}`, '--headless=new', '--no-proxy-server',
    `--host-resolver-rules=MAP chat.ai.duke.edu 127.0.0.1:${port}`, '--ignore-certificate-errors'],
  viewport: { width: 1280, height: 860 },
});
await ctx.route(/https:\/\/willbreeden935-droid\.github\.io\/.*/, r => r.fulfill({ status: 404, body: '' }));
let [sw] = ctx.serviceWorkers();
sw ??= await ctx.waitForEvent('serviceworker');
const extId = new URL(sw.url()).host;
const records = async () => {
  const p = await ctx.newPage(); await p.goto(`chrome-extension://${extId}/popup.html`);
  const rows = await p.evaluate(() => chrome.runtime.sendMessage({ type: 'usage:all' })); await p.close(); return rows;
};
const meterText = page => page.evaluate(() => document.querySelector('computecarbon-meter')?.shadowRoot?.textContent || '');

const pg = await ctx.newPage();
await pg.goto('https://chat.ai.duke.edu/', { waitUntil: 'domcontentloaded' });
await pg.waitForSelector('#chat-input', { timeout: 60000 });
await pg.waitForFunction(() => !!document.querySelector('computecarbon-meter'), null, { timeout: 15000 });
check(true, 'meter appears on a real Open WebUI page served as chat.ai.duke.edu (local)');
await pg.click('#chat-input');
await pg.keyboard.type('Write a short email to my team about the Friday meeting');
await pg.keyboard.press('Enter');
await pg.waitForFunction(() => /finished/.test(document.querySelector('computecarbon-meter')?.shadowRoot?.textContent || ''), null, { timeout: 60000 });
const t = await meterText(pg);
const shownModel = await pg.textContent('#response-message-model-name').catch(() => null);
check(!!shownModel && t.includes(shownModel.trim()), `meter shows the model Open WebUI displays (${shownModel?.trim()})`);
const usage = await pg.evaluate(() => document.querySelector('span[hidden][id^="usage-"]')?.textContent || '');
const out = usage.match(/output_tokens:\s*(\d+)/)?.[1];
check(!!out && new RegExp(`Output tokens\\s*${out}\\b`).test(t) && /reported by the site/.test(t), `output tokens equal Open WebUI's reported usage (${out})`);
const rows = await records();
check(rows.length === 1 && rows[0].platform === 'dukegpt' && rows[0].category === 'email', 'one DukeGPT record with a local task category');
check(!JSON.stringify(rows).includes('Friday meeting'), 'no prompt text stored');
if (shots) await pg.screenshot({ path: `${shots}/ext-openwebui-real.png` });

await ctx.close(); fwd.close();
console.log(failures ? `${failures} FAILED` : 'ALL PASSED');
process.exit(failures ? 1 : 0);
