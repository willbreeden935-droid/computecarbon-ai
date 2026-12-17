// The on-page meter. Rendered in a closed-off Shadow DOM so the AI site's styles
// cannot change it and it cannot change the site. Light theme; meaning carried by
// words and shapes, never by color alone.
import { fmt, fmtRange, type Footprint, type Range, type Suggestion } from '../engine';

export interface MeterState {
  site: string;
  paused: boolean;
  minimized: boolean;
  generating: boolean;
  last: Footprint | null;
  lastStatus: string;
  convo: { n: number; energy: Range; co2e: Range; water: Range; waterMissing: number };
  today: { n: number; energy_wh: number; co2e_g: number } | null;
  tip?: Suggestion | null;
}

const CSS = `
:host{all:initial}
*{box-sizing:border-box;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
.wrap{position:fixed;right:16px;bottom:88px;z-index:2147483646;color:#0f2530;font-size:13px;line-height:1.4}
.pill{display:flex;align-items:center;gap:8px;background:#fff;border:1.5px solid #0b5c73;border-radius:999px;padding:6px 12px;box-shadow:0 4px 18px rgba(10,40,60,.18);cursor:pointer}
.pill b{font-weight:650}
.panel{width:340px;max-height:70vh;overflow:auto;background:#fff;border:1.5px solid #0b5c73;border-radius:14px;box-shadow:0 8px 30px rgba(10,40,60,.22);padding:12px 14px}
.hd{display:flex;align-items:center;justify-content:space-between;margin-bottom:6px}
.hd .t{font-weight:700;font-size:14px}
button{font:inherit;font-size:12px;border:1px solid #9cb6c0;background:#f4f8fa;color:#0f2530;border-radius:8px;padding:3px 8px;cursor:pointer}
button:hover{background:#e3eef2}
button:focus-visible,.pill:focus-visible{outline:3px solid #0072B2;outline-offset:2px}
.row{display:grid;grid-template-columns:1fr auto;gap:2px 10px;margin:2px 0}
.k{color:#38525d}
.v{font-weight:600;text-align:right;font-variant-numeric:tabular-nums}
.sec{border-top:1px solid #dbe6ea;margin-top:8px;padding-top:8px}
.sec h4{margin:0 0 4px;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:#38525d}
.tag{display:inline-block;font-size:11px;border:1px solid #9cb6c0;border-radius:6px;padding:0 5px;margin-left:4px;color:#24414c;font-weight:500}
.note{color:#38525d;font-size:12px}
ul{margin:4px 0 0 16px;padding:0}
li{margin:2px 0;color:#24414c;font-size:12px}
.btns{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.live{font-size:12px;color:#0b5c73}
.tip{background:#f1f7fb;border:1.5px dashed #0072B2;border-radius:10px;padding:8px 10px;margin-top:8px}
.tip p{margin:4px 0}
`;

export class Meter {
  private host: HTMLElement;
  private root: ShadowRoot;
  private state: MeterState;
  onToggleMin: () => void = () => {};
  onPause: () => void = () => {};
  onHideSite: () => void = () => {};
  onOpenDashboard: () => void = () => {};
  onDismissTip: () => void = () => {};

  constructor(state: MeterState) {
    this.state = state;
    this.host = document.createElement('computecarbon-meter');
    this.host.setAttribute('data-computecarbon', '1');
    this.root = this.host.attachShadow({ mode: 'open' });
    document.documentElement.appendChild(this.host);
    this.render();
  }
  update(p: Partial<MeterState>) { this.state = { ...this.state, ...p }; this.render(); }
  destroy() { this.host.remove(); }
  text() { return this.root.textContent || ''; }

  private render() {
    const s = this.state, f = s.last;
    const h = (strings: TemplateStringsArray, ...v: unknown[]) => strings.reduce((a, x, i) => a + x + (i < v.length ? String(v[i] ?? '') : ''), '');
    const tag = (l: string) => l === 'unavailable' ? '<span class="tag">○ unavailable</span>' : l === 'assumed' ? '<span class="tag">■ assumed</span>' : '<span class="tag">▲ modeled</span>';
    const tipHtml = (t: Suggestion) => `<div class="sec tip" role="note"><h4>💡 Before you send</h4>
          <p>This looks like ${t.category === 'email' ? 'a short email or message' : 'a summary'}. <b>${esc(t.alternative)}</b> (${esc(t.note)}) uses about <b>${t.ratio >= 10 ? Number(t.ratio.toPrecision(2)) : t.ratio.toFixed(1)}× less electricity</b> per word than ${esc(t.current)} <span class="tag">▲ modeled</span>.</p>
          <p class="note">In our 200-task test, small models did well on writing and summaries but worse on math and multi-step tasks, so check the result. ComputeCarbon never changes your model.</p>
          <button id="tipx">Not now</button></div>`;
    const esc = (x: string) => x.replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]!));
    let body: string;
    if (s.minimized) {
      const label = s.paused ? '⏸ ComputeCarbon paused'
        : s.tip ? `💡 A lighter model fits this request <span class="note">(open for details)</span>`
        : f ? `⚡ ${fmt(s.convo.energy.central, 'Wh')} · ${fmt(s.convo.co2e.central, 'g')} CO₂e <span class="note">(est., this chat)</span>`
          : '⚡ ComputeCarbon <span class="note">waiting for a new answer</span>';
      body = h`<div class="pill" role="button" tabindex="0" aria-label="Open ComputeCarbon meter" id="open">${label}</div>`;
    } else {
      const last = f ? h`
        <div class="sec"><h4>Last answer ${s.generating ? '<span class="live">● generating, updating…</span>' : esc(s.lastStatus)}</h4>
          <div class="row"><span class="k">Model</span><span class="v">${esc(f.model.label)}<span class="tag">${f.model.source === 'page' ? '◆ shown on page' : '■ assumed'}</span></span></div>
          <div class="row"><span class="k">Input tokens${f.tokens.label === 'provider-reported' ? ' <span class="tag">● reported by the site</span>' : ''}</span><span class="v">${f.tokens.input.low === f.tokens.input.high ? fmt(f.tokens.input.low, 'tok') : `${fmt(f.tokens.input.low, 'tok')}–${fmt(f.tokens.input.high, 'tok')}`}</span></div>
          <div class="row"><span class="k">Output tokens</span><span class="v">${f.tokens.output.low === f.tokens.output.high ? fmt(f.tokens.output.low, 'tok') : `${fmt(f.tokens.output.low, 'tok')}–${fmt(f.tokens.output.high, 'tok')}`}</span></div>
          <div class="row"><span class="k">Electricity ${tag(f.labels.energy)}</span><span class="v">${fmtRange(f.energy_wh, 'Wh')}</span></div>
          <div class="row"><span class="k">Carbon (CO₂e) ${tag(f.labels.co2e)}</span><span class="v">${fmtRange(f.co2e_g, 'g')}</span></div>
          <div class="row"><span class="k">Water ${tag(f.labels.water)}</span><span class="v">${f.water_ml ? fmtRange(f.water_ml, 'mL') : 'not available'}</span></div>
          <div class="row"><span class="k">Processing location</span><span class="v">? Level ${f.location.level}: ${esc(f.location.text)}</span></div>
        </div>` : '<div class="sec note">No answer measured yet. Ask something and the estimate appears when the answer finishes. Answers that were already on the page are not counted.</div>';
      const convo = h`<div class="sec"><h4>This conversation (${s.convo.n} answer${s.convo.n === 1 ? '' : 's'} tracked)</h4>
          <div class="row"><span class="k">Electricity</span><span class="v">${fmtRange(s.convo.energy, 'Wh')}</span></div>
          <div class="row"><span class="k">Carbon (CO₂e)</span><span class="v">${fmtRange(s.convo.co2e, 'g')}</span></div>
          <div class="row"><span class="k">Water</span><span class="v">${s.convo.waterMissing && s.convo.waterMissing === s.convo.n ? 'not available' : fmtRange(s.convo.water, 'mL')}${s.convo.waterMissing && s.convo.waterMissing < s.convo.n ? ` <span class="note">(${s.convo.waterMissing} answer${s.convo.waterMissing === 1 ? '' : 's'} without water data)</span>` : ''}</span></div>
          ${s.today ? `<div class="row"><span class="k">Today, all sites (central)</span><span class="v">${s.today.n} answers · ${fmt(s.today.energy_wh, 'Wh')} · ${fmt(s.today.co2e_g, 'g')}</span></div>` : ''}</div>`;
      const lim = f ? h`<div class="sec"><details><summary>Confidence and limitations</summary><ul>${f.limitations.map(x => `<li>${esc(x)}</li>`).join('')}<li>${esc(f.location.note)}</li></ul></details></div>` : '';
      body = h`<div class="panel" role="region" aria-label="ComputeCarbon environmental meter">
        <div class="hd"><span class="t">⚡ ComputeCarbon <span class="tag">estimate</span></span><button id="min" aria-label="Minimize meter">–</button></div>
        ${s.paused ? '<div class="note">⏸ Tracking is paused. Nothing is recorded.</div>' : ''}
        ${s.tip ? tipHtml(s.tip) : ''}${last}${convo}${lim}
        <div class="btns"><button id="pause">${s.paused ? '▶ Resume tracking' : '⏸ Pause tracking'}</button><button id="hide">Hide on ${esc(s.site)}</button><button id="dash">My footprint</button></div>
      </div>`;
    }
    this.root.innerHTML = `<style>${CSS}</style><div class="wrap">${body}</div>`;
    const on = (id: string, fn: () => void) => { const e = this.root.getElementById(id); if (e) { e.addEventListener('click', fn); e.addEventListener('keydown', ev => { if ((ev as KeyboardEvent).key === 'Enter') fn(); }); } };
    on('open', () => this.onToggleMin()); on('min', () => this.onToggleMin());
    on('pause', () => this.onPause()); on('hide', () => this.onHideSite()); on('dash', () => this.onOpenDashboard()); on('tipx', () => this.onDismissTip());
  }
}
