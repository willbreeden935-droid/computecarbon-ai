// ComputeCarbon shared calculation engine (deterministic; no AI model is called).
//
// Per AI response:
//   facility energy (kWh, provider PUE included) = a + b x output tokens          (EcoLogits 0.12)
//                                                 + prefill ratio x b x input tokens
//   CO2e (g)  = facility energy x grid carbon intensity (kg/kWh) x 1000
//   water (L) = a_w + b_w x output tokens (+ the same prefill share)              (EcoLogits: onsite + generation)
// Every number carries low / central / high and a label.
import bundleJson from '../data/bundle.json';

export type Range = { low: number; central: number; high: number };
export type Label = 'measured' | 'provider-reported' | 'browser-observed' | 'modeled' | 'assumed' | 'unavailable';
export type Bundle = typeof bundleJson;
export type Platform = 'chatgpt' | 'claude' | 'dukegpt';

let BUNDLE: Bundle = bundleJson;
export const bundle = () => BUNDLE;
export function setBundle(b: Bundle) {
  if (b && b.schema === bundleJson.schema && Array.isArray(b.models) && b.models.length) BUNDLE = b;
}

export type ModelEntry = Bundle['models'][number];

const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9.]+/g, '-');

/** Map text shown on the page (a model slug or picker label) to a catalog model. */
export type Resolved = { model: ModelEntry; source: 'page' | 'assumed'; shown: string | null; note: string; method?: string };
export function resolveModel(platform: Platform, shown: string | null | undefined): Resolved {
  if (platform === 'dukegpt') return resolveDuke(shown);
  const B = BUNDLE, def = B.platform_defaults[platform] as { provider: string; model: string; note: string };
  const byId = (id: string) => B.models.find(m => m.id === id)!;
  if (shown) {
    const n = norm(shown);
    const direct = B.models.find(m => n.includes(norm(m.id)) || n.includes(norm(m.label)));
    if (direct && direct.provider === def.provider) return { model: direct, source: 'page', shown, note: `Model shown on the page: ${shown}.` };
    for (const [needle, id] of (B.aliases as Record<string, string[][]>)[def.provider] || []) {
      if (n.includes(needle)) return { model: byId(id), source: 'page', shown, note: `Page shows “${shown}”; matched to ${byId(id).label}.` };
    }
    return { model: byId(def.model), source: 'assumed', shown, note: `Page shows “${shown}”, which is not in our catalog; estimated as ${byId(def.model).label} (assumed).` };
  }
  return { model: byId(def.model), source: 'assumed', shown: null, note: def.note };
}

// ---------- DukeGPT (Open WebUI on Duke's AI Gateway) ----------
// Duke does not publish which models it runs or where. A model is matched only when the page names it:
//  1. a known model name (EcoLogits, provider PUE included)                       -> modeled
//  2. a parameter count in the name ("70B")    -> EcoLogits method, PUE 1.1-1.8 assumed -> modeled
//  3. otherwise a wide range across common gateway models                         -> assumed
type Coef = { a_low: number; b_low: number; a_high: number; b_high: number };
type DukeBlock = {
  models: { match: string; label: string; energy_kwh: Coef; water_l: Coef | null; method: string }[];
  size_table: { params_b: number; energy_kwh: Coef }[];
  nc_grid_kg_per_kwh: number; us_grid_kg_per_kwh: number;
};
const PREFIX = /^(azure_ai|azure|openai|bedrock|vertex_ai|anthropic|hosted_vllm|vllm|ollama|ollama_chat|together_ai|groq|mistral|mistralai|huggingface|meta-llama|google|gemini|litellm_proxy)\//i;
export function normModel(name: string): string {
  let n = name.trim();
  while (PREFIX.test(n)) n = n.replace(PREFIX, '');
  return n.toLowerCase().replace(/[^a-z0-9.]+/g, '-').replace(/^-+|-+$/g, '');
}
const VERSION_SUFFIX = /^-(\d{4}(-\d{2}(-\d{2})?)?|\d{2,}|latest|preview|instruct|chat|v\d+(\.\d+)*)(-.*)?$/;
const isVersionOf = (n: string, base: string) => n === base || (n.startsWith(base + '-') && VERSION_SUFFIX.test(n.slice(base.length)));

export function paramsFromName(name: string): number | null {
  const m = name.match(/(?<![\d.])(\d+(?:\.\d+)?)\s*[bB](?![a-z])/);
  return m ? parseFloat(m[1]) : null;
}
function sizeCoef(D: DukeBlock, p: number): Coef {
  const t = D.size_table;
  if (p <= t[0].params_b) return t[0].energy_kwh;
  for (let i = 1; i < t.length; i++) {
    if (p <= t[i].params_b) {
      const a = t[i - 1], b = t[i], f = (p - a.params_b) / (b.params_b - a.params_b);
      const mix = (k: keyof Coef) => a.energy_kwh[k] + f * (b.energy_kwh[k] - a.energy_kwh[k]);
      return { a_low: mix('a_low'), b_low: mix('b_low'), a_high: mix('a_high'), b_high: mix('b_high') };
    }
  }
  return t[t.length - 1].energy_kwh;
}
function dukeEntry(id: string, label: string, e: Coef, w: Coef | null, grid: number): ModelEntry {
  return { id, label, provider: 'Duke', tier: 0, reasoning: '', energy_kwh: e, water_l: w as Coef, embodied_kg: e,
    home_grid_kg_per_kwh: grid, home_zone: 'USA', warnings: [] } as unknown as ModelEntry;
}
export function resolveDuke(shown: string | null | undefined): Resolved {
  const D = (BUNDLE as unknown as { duke: DukeBlock }).duke;
  if (shown) {
    const n = normModel(shown);
    const hit = [...D.models].sort((a, b) => b.match.length - a.match.length).find(m => isVersionOf(n, m.match));
    if (hit) return { model: dukeEntry(`duke:${hit.match}`, shown, hit.energy_kwh, hit.water_l, D.us_grid_kg_per_kwh), source: 'page', shown,
      note: `DukeGPT shows “${shown}”; energy from EcoLogits for ${hit.label} (provider PUE included).`, method: hit.method };
    const p = paramsFromName(shown);
    if (p) return { model: dukeEntry(`duke:${n}`, shown, sizeCoef(D, p), null, D.nc_grid_kg_per_kwh), source: 'page', shown,
      note: `DukeGPT shows “${shown}”. Energy uses the EcoLogits method for a ${p}-billion-parameter model with a data center overhead (PUE) of 1.1–1.8 (assumed). Water is not available for self-hosted models.`,
      method: 'size' };
  }
  // Model not shown or not recognised: span the common gateway models (8B to 123B open models and the cloud models).
  const coefs = [...D.models.map(m => m.energy_kwh), ...D.size_table.filter(s => s.params_b >= 3 && s.params_b <= 123).map(s => s.energy_kwh)];
  const e: Coef = { a_low: Math.min(...coefs.map(c => c.a_low)), b_low: Math.min(...coefs.map(c => c.b_low)),
    a_high: Math.max(...coefs.map(c => c.a_high)), b_high: Math.max(...coefs.map(c => c.b_high)) };
  return { model: dukeEntry('duke:unknown', shown || 'DukeGPT model (not shown)', e, null, D.us_grid_kg_per_kwh), source: 'assumed', shown: shown || null,
    note: shown ? `DukeGPT shows “${shown}”, which we cannot match to an energy method; the range spans common 3B–123B and cloud models (assumed).`
      : 'DukeGPT did not show which model answered; the range spans common 3B–123B and cloud models (assumed).', method: 'range' };
}

/** Token estimate from visible text. `exact` is a count from the real tokenizer when one was available. */
export function tokensFromText(text: string, provider: string, exact?: number | null): { range: Range; label: Label; note: string } {
  const B = BUNDLE;
  const fam = (B.token_family as Record<string, string>)[provider] || 'o200k_base';
  const t = (B.tokens as Record<string, { ratio: number; p10: number; p90: number }>)[fam];
  const chars = text.length;
  if (exact != null) return { range: { low: exact, central: exact, high: exact }, label: 'browser-observed', note: (B.token_note as Record<string, string>)[provider] || '' };
  if (!chars) return { range: { low: 0, central: 0, high: 0 }, label: 'browser-observed', note: 'No visible text.' };
  return {
    range: { low: Math.round(chars / t.p90), central: Math.round(chars / t.ratio), high: Math.round(chars / t.p10) },
    label: 'modeled', note: (B.token_note as Record<string, string>)[provider] || `Estimated at ${t.ratio} characters per token.`,
  };
}

export function classify(text: string): { category: string; reason: string } {
  const t = text.slice(0, 4000);
  for (const [cat, re, why] of BUNDLE.task_rules as string[][]) {
    try { if (new RegExp(re, 'i').test(t)) return { category: cat, reason: why }; } catch { /* bad pattern in a refreshed bundle: skip */ }
  }
  return { category: 'general', reason: 'no specific task keywords' };
}

export interface TurnInput {
  platform: Platform;
  modelShown?: string | null;
  promptTokens: Range;        // this message, visible
  contextTokens: Range;       // earlier visible turns re-sent as context
  outputTokens: Range;        // visible answer
  thinkingShown?: boolean;    // page indicates a thinking/reasoning step
  status: 'complete' | 'interrupted';
  /** Token usage the AI service itself reported for this answer (e.g. Open WebUI's usage info). Includes hidden input and reasoning. */
  reported?: { input: number; output: number } | null;
}

export interface Footprint {
  calc_version: string;
  bundle_version: string;
  model: { id: string; label: string; provider: string; source: 'page' | 'assumed'; shown: string | null; note: string };
  tokens: { input: Range; output: Range; hidden_input: Range; label: Label };
  energy_wh: Range;
  co2e_g: Range;
  water_ml: Range | null;     // null = not available (never silently zero)
  location: { level: number; text: string; note: string };
  labels: Record<string, Label>;
  limitations: string[];
}

const r = (low: number, central: number, high: number): Range => ({ low, central, high });

export function estimateTurn(t: TurnInput): Footprint {
  const B = BUNDLE;
  const res = resolveModel(t.platform, t.modelShown);
  const m = res.model, e = m.energy_kwh, w = m.water_l as typeof m.water_l | null;
  const pr = B.prefill_ratio, rep = t.reported && t.reported.output > 0 ? t.reported : null;
  // Reported usage already includes hidden system/context input and any reasoning tokens.
  const hid = rep ? { low: 0, high: 0 } : B.hidden_input_tokens;
  const inLow = rep ? rep.input : t.promptTokens.low + t.contextTokens.low + hid.low;
  const inMid = rep ? rep.input : t.promptTokens.central + t.contextTokens.central + (hid.low + hid.high) / 2;
  const inHigh = rep ? rep.input : t.promptTokens.high + t.contextTokens.high + hid.high;
  const reasonX = t.thinkingShown && !rep ? B.hidden_reasoning.multiplier_high : 1;
  const out = rep ? r(rep.output, rep.output, rep.output)
    : r(t.outputTokens.low, t.outputTokens.central * (t.thinkingShown ? (1 + reasonX) / 2 : 1), t.outputTokens.high * reasonX);
  const bMid = (e.b_low + e.b_high) / 2, aMid = (e.a_low + e.a_high) / 2;
  const kwh = r(
    e.a_low + e.b_low * out.low + pr.low * e.b_low * inLow,
    aMid + bMid * out.central + pr.central * bMid * inMid,
    e.a_high + e.b_high * out.high + pr.high * e.b_high * inHigh,
  );
  const L = w ? waterRange(w, out, pr, inLow, inMid, inHigh) : null;
  const g = r(B.grid.low, m.home_grid_kg_per_kwh, B.grid.high);
  const loc = (B.platform_location as Record<string, { level: number; note: string }>)[t.platform];
  const limitations = [
    'Energy is modeled from public research (EcoLogits), not measured: providers do not publish per-message electricity.',
    rep ? 'Token counts were reported by the AI service for this answer (they include hidden instructions and earlier turns).'
      : 'Token counts come from the text visible on the page. Hidden system instructions, memory and tool calls add input that is not shown (0–3,000 tokens assumed).',
    'Carbon is a range because the processing location is not disclosed.',
  ];
  if (!L) limitations.push('Water is not available for this model: the water use of the servers that ran it is not published.');
  if (t.thinkingShown && !rep) limitations.push('Thinking was used: hidden reasoning tokens may add up to 4× the visible answer (assumed).');
  if (res.source === 'assumed' || res.method === 'size') limitations.push(res.note);
  if (t.status === 'interrupted') limitations.push('The response was stopped early; only the part generated is counted.');
  const tokLabel: Label = rep ? 'provider-reported' : t.promptTokens.low === t.promptTokens.high ? 'browser-observed' : 'modeled';
  return {
    calc_version: B.calc_version, bundle_version: B.version,
    model: { id: m.id, label: m.label, provider: m.provider, source: res.source, shown: res.shown, note: res.note },
    tokens: { input: r(inLow, inMid, inHigh), output: out, hidden_input: r(hid.low, (hid.low + hid.high) / 2, hid.high), label: tokLabel },
    energy_wh: r(kwh.low * 1000, kwh.central * 1000, kwh.high * 1000),
    co2e_g: r(kwh.low * g.low * 1000, kwh.central * g.central * 1000, kwh.high * g.high * 1000),
    water_ml: L ? r(L.low * 1000, L.central * 1000, L.high * 1000) : null,
    location: { level: loc.level, text: (B.location_levels as Record<string, string>)[String(loc.level)], note: loc.note },
    labels: { energy: res.method === 'range' ? 'assumed' : 'modeled', co2e: res.method === 'range' ? 'assumed' : 'modeled', water: L ? 'modeled' : 'unavailable', grid: 'assumed', model: res.source === 'page' ? 'browser-observed' : 'assumed' },
    limitations,
  };
}

// Water scales with energy (same EcoLogits boundary), so the prefill share uses the water slope.
function waterRange(w: Coef, out: Range, pr: { low: number; central: number; high: number }, inLow: number, inMid: number, inHigh: number): Range {
  const wbMid = (w.b_low + w.b_high) / 2, waMid = (w.a_low + w.a_high) / 2;
  return r(
    w.a_low + w.b_low * out.low + pr.low * w.b_low * inLow,
    waMid + wbMid * out.central + pr.central * wbMid * inMid,
    w.a_high + w.b_high * out.high + pr.high * w.b_high * inHigh,
  );
}

export const addRange = (a: Range, b: Range): Range => r(a.low + b.low, a.central + b.central, a.high + b.high);
export const zero = (): Range => r(0, 0, 0);

/** Human formatting with sensible units; never prints false precision. */
export function fmt(v: number, unit: 'Wh' | 'g' | 'mL' | 'tok'): string {
  const sig = (x: number) => (x >= 100 ? x.toFixed(0) : x >= 10 ? x.toFixed(1) : x >= 1 ? x.toFixed(2) : x.toPrecision(2));
  if (unit === 'Wh') return v >= 1000 ? `${sig(v / 1000)} kWh` : v < 1 ? `${sig(v * 1000)} mWh` : `${sig(v)} Wh`;
  if (unit === 'g') return v >= 1000 ? `${sig(v / 1000)} kg` : v < 1 ? `${sig(v * 1000)} mg` : `${sig(v)} g`;
  if (unit === 'mL') return v >= 1000 ? `${sig(v / 1000)} L` : `${sig(v)} mL`;
  return v >= 10000 ? `${(v / 1000).toFixed(1)}k` : `${Math.round(v)}`;
}
export const fmtRange = (x: Range, unit: 'Wh' | 'g' | 'mL' | 'tok') => `${fmt(x.low, unit)} – ${fmt(x.high, unit)}`;

// ---------- Pre-send suggestion (Clean Energy AI) ----------
// Shown only for simple, short requests (emails, summaries) when a clearly lighter model from the same service
// exists. ComputeCarbon never changes the model; the person decides.
const SIMPLE = new Set(['email', 'summarize']);
export interface Suggestion { category: string; reason: string; current: string; alternative: string; ratio: number; note: string }
export function suggest(platform: Platform, modelShown: string | null | undefined, draft: string): Suggestion | null {
  const text = (draft || '').trim();
  if (text.length < 20 || text.length > 2000) return null;
  const c = classify(text);
  if (!SIMPLE.has(c.category)) return null;
  const bMid = (e: Coef) => (e.b_low + e.b_high) / 2;
  let cur: { label: string; e: Coef } | null = null, alts: { label: string; e: Coef }[] = [];
  if (platform === 'dukegpt') {
    const r = resolveDuke(modelShown);
    if (r.source !== 'page') return null;
    cur = { label: r.model.label, e: r.model.energy_kwh };
    alts = (BUNDLE as unknown as { duke: DukeBlock }).duke.models.map(m => ({ label: m.label, e: m.energy_kwh }));
  } else {
    const r = resolveModel(platform, modelShown);
    if (r.source !== 'page') return null;  // never nudge on an assumed model
    cur = { label: r.model.label, e: r.model.energy_kwh };
    alts = BUNDLE.models.filter(m => m.provider === r.model.provider).map(m => ({ label: m.label, e: m.energy_kwh }));
  }
  const best = alts.reduce((a, m) => (bMid(m.e) < bMid(a.e) ? m : a), cur);
  const ratio = bMid(cur.e) / bMid(best.e);
  if (best.label === cur.label || ratio < 3) return null;
  return {
    category: c.category, reason: c.reason, current: cur.label, alternative: best.label, ratio,
    note: platform === 'dukegpt' ? 'if DukeGPT offers it to you' : 'in the same app',
  };
}
