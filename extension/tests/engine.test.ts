import { describe, expect, it } from 'vitest';
import B from '../src/data/bundle.json';
import { classify, estimateTurn, fmt, resolveModel, suggest, tokensFromText, type Range } from '../src/engine';
import { adapterFor } from '../src/adapters';

const R = (x: number): Range => ({ low: x, central: x, high: x });
const base = { promptTokens: R(50), contextTokens: R(0), outputTokens: R(400), status: 'complete' as const };

describe('model resolution', () => {
  it('matches page labels to the catalog and labels the source', () => {
    expect(resolveModel('claude', 'Opus 5.5').model.id).toBe('claude-opus-5-5');
    expect(resolveModel('claude', 'Claude Sonnet 5.5').source).toBe('page');
    expect(resolveModel('chatgpt', 'gpt-6-2-astra').model.id).toBe('gpt-6-2-astra');
  });
  it('falls back to the platform default and says it is assumed', () => {
    const r = resolveModel('chatgpt', null);
    expect(r.source).toBe('assumed');
    expect(r.model.id).toBe(B.platform_defaults.chatgpt.model);
    expect(resolveModel('chatgpt', 'some-future-model').source).toBe('assumed');
  });
  it('never maps a Claude page to an OpenAI model', () => {
    expect(resolveModel('claude', 'gpt-6-2-sol').model.provider).toBe('Anthropic');
  });
});

describe('tokens', () => {
  it('uses the exact count when given', () => {
    const t = tokensFromText('hello world', 'OpenAI', 2);
    expect(t.range).toEqual({ low: 2, central: 2, high: 2 });
    expect(t.label).toBe('browser-observed');
  });
  it('estimates a range from measured chars/token otherwise', () => {
    const t = tokensFromText('x'.repeat(4000), 'Anthropic');
    expect(t.label).toBe('modeled');
    expect(t.range.low).toBeLessThan(t.range.central);
    expect(t.range.central).toBeLessThan(t.range.high);
    expect(t.range.central).toBe(Math.round(4000 / B.tokens.o200k_base.ratio));
  });
});

describe('footprint', () => {
  it('equals the EcoLogits coefficients plus a labeled prefill term (PUE applied once, inside the coefficients)', () => {
    const f = estimateTurn({ platform: 'claude', modelShown: 'Sonnet 5.5', ...base });
    const m = B.models.find(x => x.id === 'claude-sonnet-5-5')!;
    const e = m.energy_kwh, pr = B.prefill_ratio, hid = B.hidden_input_tokens;
    const lowKwh = e.a_low + e.b_low * 400 + pr.low * e.b_low * (50 + hid.low);
    expect(f.energy_wh.low).toBeCloseTo(lowKwh * 1000, 9);
    expect(f.co2e_g.low).toBeCloseTo(lowKwh * B.grid.low * 1000, 9);
    expect(f.energy_wh.low).toBeLessThan(f.energy_wh.central);
    expect(f.energy_wh.central).toBeLessThan(f.energy_wh.high);
  });
  it('grows with output and with a larger model', () => {
    const a = estimateTurn({ platform: 'claude', modelShown: 'Haiku 5.5', ...base });
    const b = estimateTurn({ platform: 'claude', modelShown: 'Opus 5.5', ...base });
    const c = estimateTurn({ platform: 'claude', modelShown: 'Haiku 5.5', ...base, outputTokens: R(800) });
    expect(b.energy_wh.central).toBeGreaterThan(a.energy_wh.central);
    expect(c.energy_wh.central).toBeGreaterThan(a.energy_wh.central);
  });
  it('widens the high end when thinking was shown, and says why', () => {
    const a = estimateTurn({ platform: 'chatgpt', ...base });
    const b = estimateTurn({ platform: 'chatgpt', ...base, thinkingShown: true });
    expect(b.energy_wh.high).toBeGreaterThan(a.energy_wh.high);
    expect(b.limitations.join(' ')).toMatch(/reasoning/);
  });
  it('reports unknown location and never a facility', () => {
    const f = estimateTurn({ platform: 'chatgpt', ...base });
    expect(f.location.level).toBe(5);
    expect(f.location.text).toMatch(/Unknown/);
    expect(JSON.stringify(f)).not.toMatch(/data center in|facility:/i);
  });
  it('labels every impact as modeled', () => {
    const f = estimateTurn({ platform: 'chatgpt', ...base });
    expect(f.labels.energy).toBe('modeled'); expect(f.labels.water).toBe('modeled'); expect(f.labels.co2e).toBe('modeled');
  });
});

describe('classify and format', () => {
  it('classifies locally with the shared rules', () => {
    expect(classify('Please write an email to my landlord').category).toBe('email');
    expect(classify('debug this python function').category).toBe('coding');
    expect(classify('hello there').category).toBe('general');
  });
  it('formats units', () => {
    expect(fmt(0.25, 'Wh')).toBe('250 mWh');
    expect(fmt(1500, 'g')).toBe('1.50 kg');
    expect(fmt(12.345, 'mL')).toBe('12.3 mL');
  });
});

describe('adapters', () => {
  it('pick the right adapter per site and nothing else', () => {
    expect(adapterFor('chatgpt.com')?.platform).toBe('chatgpt');
    expect(adapterFor('claude.ai')?.platform).toBe('claude');
    expect(adapterFor('evil-claude.ai.example.com')).toBeNull();
    expect(adapterFor('gemini.google.com')).toBeNull();
  });
});

describe('DukeGPT', () => {
  it('only the exact DukeGPT host gets the Duke adapter', () => {
    expect(adapterFor('chat.ai.duke.edu')?.platform).toBe('dukegpt');
    expect(adapterFor('chat.ai.duke.edu.evil.com')).toBeNull();
    expect(adapterFor('dashboard.ai.duke.edu')).toBeNull();
  });
  it('matches known model names (with gateway prefixes and versions) but not look-alikes', () => {
    expect(resolveModel('dukegpt', 'gpt-4o').source).toBe('page');
    expect(resolveModel('dukegpt', 'azure/gpt-4o-2024-08-06').method).not.toBe('range');
    const nano = resolveModel('dukegpt', 'gpt-4.1-nano');
    expect(nano.model.energy_kwh).not.toEqual(resolveModel('dukegpt', 'gpt-4.1').model.energy_kwh);
  });
  it('uses the parameter count for self-hosted models; water unavailable, not zero', () => {
    const r = resolveModel('dukegpt', 'Llama-3.3-70B-Instruct');
    expect(r.method).toBe('size');
    const f = estimateTurn({ ...base, platform: 'dukegpt', modelShown: 'Llama-3.3-70B-Instruct' });
    expect(f.water_ml).toBeNull();
    expect(f.labels.water).toBe('unavailable');
    expect(f.limitations.join(' ')).toMatch(/1\.1–1\.8 \(assumed\)/);
    const small = estimateTurn({ ...base, platform: 'dukegpt', modelShown: 'Llama-3.1-8B-Instruct' });
    expect(small.energy_wh.central).toBeLessThan(f.energy_wh.central);
  });
  it('an unknown or hidden model gives a wide range labeled assumed', () => {
    const f = estimateTurn({ ...base, platform: 'dukegpt', modelShown: null });
    expect(f.model.source).toBe('assumed');
    expect(f.labels.energy).toBe('assumed');
    expect(f.energy_wh.high / f.energy_wh.low).toBeGreaterThan(5);
  });
  it('provider-reported usage replaces visible-text guesses and hidden-input padding', () => {
    const f = estimateTurn({ ...base, platform: 'dukegpt', modelShown: 'gpt-4o', reported: { input: 900, output: 132 } });
    expect(f.tokens.label).toBe('provider-reported');
    expect(f.tokens.input).toEqual(R(900));
    expect(f.tokens.output).toEqual(R(132));
    expect(f.tokens.hidden_input).toEqual(R(0));
    const thinking = estimateTurn({ ...base, platform: 'dukegpt', modelShown: 'gpt-4o', thinkingShown: true, reported: { input: 900, output: 132 } });
    expect(thinking.tokens.output).toEqual(R(132)); // reported output already includes reasoning
  });
  it('location stays level 5 (unknown)', () => {
    expect(estimateTurn({ ...base, platform: 'dukegpt', modelShown: 'gpt-4o' }).location.level).toBe(5);
  });
});

describe('pre-send suggestion', () => {
  it('suggests a lighter model for a short email on a large model', () => {
    const s = suggest('chatgpt', 'gpt-6-2-astra', 'Please draft an email to my landlord about the broken heating');
    expect(s).not.toBeNull();
    expect(s!.category).toBe('email');
    expect(s!.ratio).toBeGreaterThanOrEqual(3);
    expect(s!.alternative).not.toBe(s!.current);
  });
  it('stays quiet for hard tasks, assumed models, and very short or long drafts', () => {
    expect(suggest('chatgpt', 'gpt-6-2-astra', 'Prove this theorem about prime numbers and compute the integral')).toBeNull();
    expect(suggest('chatgpt', null, 'Please draft an email to my landlord about the heating')).toBeNull();
    expect(suggest('chatgpt', 'gpt-6-2-astra', 'email')).toBeNull();
    expect(suggest('chatgpt', 'gpt-6-2-astra', 'draft an email ' + 'x'.repeat(3000))).toBeNull();
  });
  it('stays quiet when already on the lightest model', () => {
    const s = suggest('chatgpt', 'gpt-6-2-astra', 'Please draft an email to my landlord about the heating')!;
    const id = B.models.find(m => m.label === s.alternative)!.id;
    expect(suggest('chatgpt', id, 'Please draft an email to my landlord about the heating')).toBeNull();
  });
  it('DukeGPT: only between models DukeGPT could offer', () => {
    const s = suggest('dukegpt', 'gpt-4o', 'Summarize this article in three bullet points for my class');
    expect(s?.note).toMatch(/DukeGPT/);
  });
});
