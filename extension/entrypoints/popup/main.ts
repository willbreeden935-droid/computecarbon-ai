import { fmt } from '../../src/engine';
import type { Settings } from '../../src/store/db';

const send = <T>(m: unknown) => chrome.runtime.sendMessage(m) as Promise<T>;
const $ = (s: string) => document.querySelector(s) as HTMLElement;
async function render() {
  const [t, s] = await Promise.all([send<{ n: number; energy_wh: number; co2e_g: number }>({ type: 'usage:today' }), send<Settings>({ type: 'settings:get' })]);
  $('#today').innerHTML = `<div class="k"><span>Answers today</span><b>${t.n}</b></div><div class="k"><span>Electricity ▲</span><b>${fmt(t.energy_wh, 'Wh')}</b></div><div class="k"><span>Carbon (CO₂e) ▲</span><b>${fmt(t.co2e_g, 'g')}</b></div>`;
  $('#pause').textContent = s.paused ? '▶ Resume tracking' : '⏸ Pause tracking';
  $('#pause').onclick = async () => { await send({ type: 'settings:set', patch: { paused: !s.paused } }); render(); };
}
$('#dash').onclick = () => send({ type: 'open:dashboard' }).then(() => window.close());
render();
