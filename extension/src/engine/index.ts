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
export type Platform = 'chatgpt' | 'claude';

let BUNDLE: Bundle = bundleJson;
export const bundle = () => BUNDLE;
export function setBundle(b: Bundle) {
  if (b && b.schema === bundleJson.schema && Array.isArray(b.models) && b.models.length) BUNDLE = b;
}

export type ModelEntry = Bundle['models'][number];

const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9.]+/g, '-');

/** Map text shown on the page (a model slug or picker label) to a catalog model. */
export function resolveModel(platform: Platform, shown: string | null | undefined): { model: ModelEntry; source: 'page' | 'assumed'; shown: string | null; note: string } {
  const B = BUNDLE, def = B.platform_defaults[platform];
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
}

export interface Footprint {
  calc_version: string;
  bundle_version: string;
  model: { id: string; label: string; provider: string; source: 'page' | 'assumed'; shown: string | null; note: string };
  tokens: { input: Range; output: Range; hidden_input: Range; label: Label };
  energy_wh: Range;
  co2e_g: Range;
  water_ml: Range;
  location: { level: number; text: string; note: string };
  labels: Record<string, Label>;
  limitations: string[];
}

const r = (low: number, central: number, high: number): Range => ({ low, central, high });

export function estimateTurn(t: TurnInput): Footprint {
  const B = BUNDLE;
  const res = resolveModel(t.platform, t.modelShown);
  const m = res.model, e = m.energy_kwh, w = m.water_l;
  const hid = B.hidden_input_tokens, pr = B.prefill_ratio;
  const inLow = t.promptTokens.low + t.contextTokens.low + hid.low;
  const inMid = t.promptTokens.central + t.contextTokens.central + (hid.low + hid.high) / 2;
  const inHigh = t.promptTokens.high + t.contextTokens.high + hid.high;
  const reasonX = t.thinkingShown ? B.hidden_reasoning.multiplier_high : 1;
  const out = r(t.outputTokens.low, t.outputTokens.central * (t.thinkingShown ? (1 + reasonX) / 2 : 1), t.outputTokens.high * reasonX);
  const bMid = (e.b_low + e.b_high) / 2, aMid = (e.a_low + e.a_high) / 2;
  const kwh = r(
    e.a_low + e.b_low * out.low + pr.low * e.b_low * inLow,
    aMid + bMid * out.central + pr.central * bMid * inMid,
    e.a_high + e.b_high * out.high + pr.high * e.b_high * inHigh,
  );
  // Water scales with energy (same EcoLogits boundary), so the prefill share uses the water slope.
  const wbMid = (w.b_low + w.b_high) / 2, waMid = (w.a_low + w.a_high) / 2;
  const L = r(
    w.a_low + w.b_low * out.low + pr.low * w.b_low * inLow,
    waMid + wbMid * out.central + pr.central * wbMid * inMid,
    w.a_high + w.b_high * out.high + pr.high * w.b_high * inHigh,
  );
  const g = r(B.grid.low, m.home_grid_kg_per_kwh, B.grid.high);
  const loc = (B.platform_location as Record<string, { level: number; note: string }>)[t.platform];
  const limitations = [
    'Energy is modeled from public research (EcoLogits), not measured: providers do not publish per-message electricity.',
    'Token counts come from the text visible on the page. Hidden system instructions, memory and tool calls add input that is not shown (0–3,000 tokens assumed).',
    'Carbon is a range because the processing location is not disclosed.',
  ];
  if (t.thinkingShown) limitations.push('Thinking was used: hidden reasoning tokens may add up to 4× the visible answer (assumed).');
  if (res.source === 'assumed') limitations.push(res.note);
  if (t.status === 'interrupted') limitations.push('The response was stopped early; only the part generated is counted.');
  return {
    calc_version: B.calc_version, bundle_version: B.version,
    model: { id: m.id, label: m.label, provider: m.provider, source: res.source, shown: res.shown, note: res.note },
    tokens: { input: r(inLow, inMid, inHigh), output: out, hidden_input: r(hid.low, (hid.low + hid.high) / 2, hid.high), label: t.promptTokens.low === t.promptTokens.high ? 'browser-observed' : 'modeled' },
    energy_wh: r(kwh.low * 1000, kwh.central * 1000, kwh.high * 1000),
    co2e_g: r(kwh.low * g.low * 1000, kwh.central * g.central * 1000, kwh.high * g.high * 1000),
    water_ml: r(L.low * 1000, L.central * 1000, L.high * 1000),
    location: { level: loc.level, text: (B.location_levels as Record<string, string>)[String(loc.level)], note: loc.note },
    labels: { energy: 'modeled', co2e: 'modeled', water: 'modeled', grid: 'assumed', model: res.source === 'page' ? 'browser-observed' : 'assumed' },
    limitations,
  };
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
