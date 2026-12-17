import { adapterFor, type Adapter } from '../src/adapters';
import { addRange, classify, estimateTurn, setBundle, suggest, tokensFromText, zero, type Footprint, type Range } from '../src/engine';
import { Meter } from '../src/ui/meter';
import type { Settings, UsageRecord } from '../src/store/db';

export default defineContentScript({
  matches: ['https://chatgpt.com/*', 'https://chat.openai.com/*', 'https://claude.ai/*', 'https://chat.ai.duke.edu/*'],
  runAt: 'document_idle',
  async main() {
    const A = adapterFor(location.hostname);
    if (!A) return;
    const send = <T>(msg: unknown) => chrome.runtime.sendMessage(msg) as Promise<T>;
    let settings = await send<Settings>({ type: 'settings:get' });
    if (!settings.enabled || settings.disabledSites.includes(A.platform)) return;
    const b = await send<unknown>({ type: 'bundle:get' }).catch(() => null);
    if (b) setBundle(b as never);
    const tracker = new Tracker(A, settings, send);
    tracker.start();
    chrome.storage.onChanged.addListener(ch => {
      if (ch.settings) { settings = { ...settings, ...(ch.settings.newValue as Partial<Settings>) }; tracker.applySettings(settings); }
    });
  },
});

type Send = <T>(msg: unknown) => Promise<T>;
interface Seen { state: 'preexisting' | 'tracking' | 'done'; text: string; lastChange: number; attempt: number; interrupted: boolean; fp?: Footprint }

class Tracker {
  private seen = new Map<string, Seen>();
  private convo = '';
  private meter: Meter;
  private convoTotals = { n: 0, energy: zero(), co2e: zero(), water: zero(), waterMissing: 0 };
  private timer: number | undefined;
  private started = 0;

  constructor(private A: Adapter, private settings: Settings, private send: Send) {
    this.meter = new Meter({ site: A.label, paused: settings.paused, minimized: settings.minimized, generating: false, last: null, lastStatus: '', convo: this.convoTotals, today: null });
    this.meter.onToggleMin = () => this.send({ type: 'settings:set', patch: { minimized: !this.settings.minimized } });
    this.meter.onPause = () => this.send({ type: 'settings:set', patch: { paused: !this.settings.paused } });
    this.meter.onHideSite = () => this.send({ type: 'settings:set', patch: { disabledSites: [...this.settings.disabledSites, this.A.platform] } });
    this.meter.onOpenDashboard = () => this.send({ type: 'open:dashboard' });
    this.meter.onDismissTip = () => { this.tipDismissed = this.convo; this.meter.update({ tip: null }); };
  }

  // ---- pre-send tip: the draft is read in this page only, classified locally, never stored or sent ----
  private tipDismissed = '';
  private tipTimer: number | undefined;
  private checkDraft() {
    clearTimeout(this.tipTimer);
    this.tipTimer = window.setTimeout(() => {
      if (!this.settings.tips || this.settings.paused || this.tipDismissed === this.convo || !this.A.draftText) { this.meter.update({ tip: null }); return; }
      const msgs = this.A.assistantMessages(document);
      const model = this.A.selectedModel?.(document) || (msgs.length ? this.A.modelShown(msgs[msgs.length - 1], document) : null);
      this.meter.update({ tip: suggest(this.A.platform, model, this.A.draftText(document)) });
    }, 600);
  }

  applySettings(s: Settings) {
    this.settings = s;
    if (!s.enabled || s.disabledSites.includes(this.A.platform)) { this.meter.destroy(); this.stop(); return; }
    this.meter.update({ paused: s.paused, minimized: s.minimized });
  }

  start() {
    this.resetConversation();
    this.started = Date.now();
    const obs = new MutationObserver(() => this.schedule());
    obs.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['data-is-streaming', 'data-message-id', 'data-testid'] });
    this.stopObs = () => obs.disconnect();
    // Mark answers interrupted when the user presses the site's stop button.
    document.addEventListener('click', e => {
      const t = e.target as Element | null;
      if (t?.closest?.(this.A.stopButtonSelector)) for (const s of this.seen.values()) if (s.state === 'tracking') s.interrupted = true;
    }, true);
    this.interval = window.setInterval(() => this.scan(), 1000);
    document.addEventListener('input', () => this.checkDraft(), true);
    document.addEventListener('keyup', () => this.checkDraft(), true);
    this.refreshToday();
  }
  private stopObs = () => {};
  private interval: number | undefined;
  stop() { this.stopObs(); clearInterval(this.interval); }

  private schedule() { if (this.timer) return; this.timer = window.setTimeout(() => { this.timer = undefined; this.scan(); }, 300); }

  /** Answers already on the page when we start (or when the user opens another chat) are context only. */
  private resetConversation() {
    this.convo = this.A.conversationId(location);
    this.seen.clear();
    this.A.assistantMessages(document).forEach((el, i) => this.seen.set(this.A.messageKey(el, i), { state: 'preexisting', text: this.A.answerText(el), lastChange: 0, attempt: 1, interrupted: false }));
    this.convoTotals = { n: 0, energy: zero(), co2e: zero(), water: zero(), waterMissing: 0 };
    this.meter.update({ convo: this.convoTotals, last: null, lastStatus: '', generating: false });
  }

  private scan() {
    const id = this.A.conversationId(location);
    if (id !== this.convo) {
      // A brand-new chat gets its real id after the first answer starts: keep tracking it.
      if (this.convo.startsWith('new:') && !id.startsWith('new:')) this.convo = id; else this.resetConversation();
    }
    const now = Date.now();
    const msgs = this.A.assistantMessages(document);
    let generating = false;
    msgs.forEach((el, i) => {
      const key = this.A.messageKey(el, i), text = this.A.answerText(el);
      let s = this.seen.get(key);
      if (!s) { s = { state: 'tracking', text: '', lastChange: now, attempt: 1, interrupted: false }; this.seen.set(key, s); this.meter.update({ tip: null }); }
      if (text !== s.text) {
        if (s.state === 'preexisting' || s.state === 'done') {
          // Same slot, new text: a regenerated or edited answer (counted as a new attempt).
          if (now - this.started < 2500 && s.state === 'preexisting') { s.text = text; return; } // page still rendering on load
          s.attempt += 1; s.state = 'tracking'; s.interrupted = false;
        }
        s.text = text; s.lastChange = now;
      }
      if (s.state !== 'tracking') return;
      const streaming = this.A.isStreaming(el, document);
      if (streaming || now - s.lastChange < 1500 || !text) {
        generating = true;
        if (text && !this.settings.paused) this.meter.update({ generating: true, last: this.estimate(el, i, msgs, text), lastStatus: '' });
        return;
      }
      s.state = 'done';
      this.finish(el, i, msgs, key, s);
    });
    if (!generating && this.meter) this.meter.update({ generating: false });
  }

  private contextFor(el: Element, i: number, msgs: Element[]) {
    const users = this.A.userMessages(document).filter(u => u.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING);
    const prompt = users.length ? ((users[users.length - 1] as HTMLElement).innerText || '') : '';
    const earlierUsers = users.slice(0, -1).map(u => (u as HTMLElement).innerText || '').join('\n');
    const earlierAnswers = msgs.slice(0, i).map(m => this.A.answerText(m)).join('\n');
    return { prompt, context: earlierUsers + '\n' + earlierAnswers };
  }

  /** Live estimate while the answer is still being written (visible text so far). */
  private estimate(el: Element, i: number, msgs: Element[], text: string): Footprint {
    return estimateTurn(this.turnInput(el, i, msgs, text, { prompt: null, output: null }));
  }

  private async finish(el: Element, i: number, msgs: Element[], key: string, s: Seen) {
    if (this.settings.paused) return;
    const { prompt } = this.contextFor(el, i, msgs);
    // Exact token counts for the visible text where the real tokenizer is public (OpenAI).
    const reported = this.A.reportedUsage?.(el) ?? null;
    const counts = reported ? { prompt: null, output: null }
      : await this.send<{ prompt: number | null; output: number | null }>({ type: 'tokens:count', provider: this.A.provider, prompt, output: s.text }).catch(() => ({ prompt: null, output: null }));
    const fp = estimateTurn({ ...this.turnInput(el, i, msgs, s.text, counts), status: s.interrupted ? 'interrupted' : 'complete' });
    s.fp = fp;
    const cat = classify(prompt);
    const rec: Omit<UsageRecord, 'conversation_hash' | 'day'> & { conversation: string } = {
      id: `${this.A.platform}:${this.convo}:${key}${s.attempt > 1 ? `#${s.attempt}` : ''}`,
      conversation: this.convo, ts: Date.now(), platform: this.A.platform, provider: fp.model.provider,
      model_id: fp.model.id, model_label: fp.model.label, model_source: fp.model.source, category: cat.category,
      status: s.interrupted ? 'interrupted' : 'complete', attempt: s.attempt,
      input_tokens: fp.tokens.input, output_tokens: fp.tokens.output, token_label: fp.tokens.label === 'provider-reported' ? 'provider-reported (usage shown by the site)' : counts.output != null ? 'browser-observed (exact tokenizer, visible text)' : 'modeled (visible text, measured chars/token)',
      thinking: this.A.thinkingShown(el), energy_wh: fp.energy_wh, co2e_g: fp.co2e_g, water_ml: fp.water_ml,
      location_level: fp.location.level, calc_version: fp.calc_version, bundle_version: fp.bundle_version,
    };
    await this.send({ type: 'usage:put', record: rec });
    const t = this.convoTotals;
    this.convoTotals = { n: t.n + 1, energy: addRange(t.energy, fp.energy_wh), co2e: addRange(t.co2e, fp.co2e_g), water: fp.water_ml ? addRange(t.water, fp.water_ml) : t.water, waterMissing: t.waterMissing + (fp.water_ml ? 0 : 1) };
    this.meter.update({ last: fp, generating: false, lastStatus: s.interrupted ? '(stopped early)' : s.attempt > 1 ? `(attempt ${s.attempt})` : '(finished)', convo: this.convoTotals });
    this.refreshToday();
  }

  private turnInput(el: Element, i: number, msgs: Element[], text: string, exact: { prompt: number | null; output: number | null }) {
    const { prompt, context } = this.contextFor(el, i, msgs);
    const P = this.A.provider;
    return {
      platform: this.A.platform, modelShown: this.A.modelShown(el, document),
      promptTokens: tokensFromText(prompt, P, exact.prompt).range as Range, contextTokens: tokensFromText(context, P).range as Range,
      outputTokens: tokensFromText(text, P, exact.output).range as Range, thinkingShown: this.A.thinkingShown(el), status: 'complete' as const,
      reported: this.A.reportedUsage?.(el) ?? null,
    };
  }

  private async refreshToday() {
    const t = await this.send<{ n: number; energy_wh: number; co2e_g: number }>({ type: 'usage:today' }).catch(() => null);
    if (t) this.meter.update({ today: t });
  }
}
