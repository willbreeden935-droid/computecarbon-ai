import { Tiktoken } from 'js-tiktoken/lite';
import o200k from 'js-tiktoken/ranks/o200k_base';
import { db, getSettings, hash, setSettings, type UsageRecord } from '../src/store/db';
import { bundle as packagedBundle } from '../src/engine';

const BUNDLE_BASE = 'https://willbreeden935-droid.github.io/computecarbon-ai/bundle/';
let enc: Tiktoken | null = null;
const tok = (s: string) => { enc ??= new Tiktoken(o200k); return enc.encode(s).length; };
const localDay = (ts: number) => { const d = new Date(ts); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };

async function currentBundle() {
  const s = await chrome.storage.local.get('bundle');
  const b = s.bundle as ReturnType<typeof packagedBundle> | undefined, p = packagedBundle();
  return b && b.schema === p.schema && b.version > p.version ? b : p;
}

/** Optional: fetch a newer public data bundle (numbers only; nothing about the user is sent). */
async function updateBundle() {
  const st = await getSettings();
  if (!st.bundleUpdates) return;
  try {
    const m = await (await fetch(BUNDLE_BASE + 'manifest.json', { cache: 'no-store', credentials: 'omit' })).json();
    const cur = await currentBundle();
    if (m.schema !== cur.schema || !(m.version > cur.version)) return;
    const b = await (await fetch(BUNDLE_BASE + m.url, { cache: 'no-store', credentials: 'omit' })).json();
    if (b.schema === cur.schema && Array.isArray(b.models) && b.models.length) await chrome.storage.local.set({ bundle: b, bundleChecked: Date.now() });
  } catch { /* offline or site down: keep the packaged numbers */ }
}

export default defineBackground(() => {
  chrome.runtime.onInstalled.addListener(() => { chrome.alarms.create('bundle', { periodInMinutes: 24 * 60 }); updateBundle(); });
  chrome.alarms.onAlarm.addListener(a => { if (a.name === 'bundle') updateBundle(); });

  chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
    (async () => {
      switch (msg?.type) {
        case 'settings:get': return getSettings();
        case 'settings:set': return setSettings(msg.patch || {});
        case 'bundle:get': return currentBundle();
        case 'tokens:count':
          // Text is counted in memory and discarded; it is never stored.
          if (msg.provider !== 'OpenAI') return { prompt: null, output: null };
          return { prompt: msg.prompt ? tok(msg.prompt) : 0, output: msg.output ? tok(msg.output) : 0 };
        case 'usage:put': {
          const st = await getSettings();
          if (st.paused) return { ok: false, paused: true };
          const { conversation, ...r } = msg.record;
          const rec: UsageRecord = { ...r, day: localDay(r.ts), conversation_hash: await hash(conversation || '') };
          await db.usage.put(rec);
          return { ok: true };
        }
        case 'usage:today': {
          const rows = await db.usage.where('day').equals(localDay(Date.now())).toArray();
          return { n: rows.length, energy_wh: rows.reduce((a, r) => a + r.energy_wh.central, 0), co2e_g: rows.reduce((a, r) => a + r.co2e_g.central, 0) };
        }
        case 'usage:all': return db.usage.orderBy('ts').toArray();
        case 'usage:clear': await db.usage.clear(); return { ok: true };
        case 'open:dashboard': await chrome.tabs.create({ url: chrome.runtime.getURL('/dashboard.html') }); return { ok: true };
        default: return null;
      }
    })().then(reply, e => reply({ error: String(e) }));
    return true;
  });
});
