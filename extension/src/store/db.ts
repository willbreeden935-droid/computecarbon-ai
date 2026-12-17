// Local usage history (IndexedDB via Dexie). Lives in the extension's own storage on this
// device. Holds numbers and labels only: never prompt or answer text.
import Dexie, { type Table } from 'dexie';
import type { Range } from '../engine';

export interface UsageRecord {
  id: string;               // platform:conversation:message
  ts: number;               // when the response finished (ms)
  day: string;              // YYYY-MM-DD local
  platform: string;
  provider: string;
  model_id: string;
  model_label: string;
  model_source: 'page' | 'assumed';
  category: string;
  status: 'complete' | 'interrupted';
  attempt: number;          // 1 = first answer; >1 = regenerated
  input_tokens: Range;
  output_tokens: Range;
  token_label: string;
  thinking: boolean;
  energy_wh: Range;
  co2e_g: Range;
  water_ml: Range | null;      // null = not available
  location_level: number;
  calc_version: string;
  bundle_version: string;
  conversation_hash: string; // short hash of the conversation id (not reversible to content)
}

class CCDB extends Dexie {
  usage!: Table<UsageRecord, string>;
  constructor() {
    super('computecarbon');
    this.version(1).stores({ usage: 'id, ts, day, platform, provider, model_id, category' });
  }
}
export const db = new CCDB();

export async function hash(s: string): Promise<string> {
  const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(s));
  return Array.from(new Uint8Array(d)).slice(0, 8).map(b => b.toString(16).padStart(2, '0')).join('');
}

export interface Settings { enabled: boolean; paused: boolean; minimized: boolean; disabledSites: string[]; bundleUpdates: boolean; tips: boolean }
export const DEFAULTS: Settings = { enabled: true, paused: false, minimized: false, disabledSites: [], bundleUpdates: true, tips: true };
export async function getSettings(): Promise<Settings> {
  const s = await chrome.storage.local.get('settings');
  return { ...DEFAULTS, ...(s.settings || {}) };
}
export async function setSettings(p: Partial<Settings>): Promise<Settings> {
  const s = { ...(await getSettings()), ...p };
  await chrome.storage.local.set({ settings: s });
  return s;
}

export function toCSV(rows: UsageRecord[]): string {
  const cols = ['id', 'ts', 'day', 'platform', 'provider', 'model_id', 'model_source', 'category', 'status', 'attempt', 'thinking',
    'input_tokens_low', 'input_tokens_high', 'output_tokens_low', 'output_tokens_high', 'token_label',
    'energy_wh_low', 'energy_wh_central', 'energy_wh_high', 'co2e_g_low', 'co2e_g_central', 'co2e_g_high',
    'water_ml_low', 'water_ml_central', 'water_ml_high', 'location_level', 'calc_version', 'bundle_version'];
  const v = (r: UsageRecord, c: string): unknown => {
    const m = c.match(/^(.*)_(low|central|high)$/);
    if (m && (r as unknown as Record<string, Range>)[m[1]]) return (r as unknown as Record<string, Range>)[m[1]][m[2] as keyof Range];
    return (r as unknown as Record<string, unknown>)[c];
  };
  const q = (x: unknown) => { const s = x == null ? '' : typeof x === 'number' ? String(+x.toPrecision(6)) : String(x); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
  return [cols.join(','), ...rows.map(r => cols.map(c => q(v(r, c))).join(','))].join('\n');
}
