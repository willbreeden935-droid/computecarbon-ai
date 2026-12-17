// Site adapters. Each AI website gets its own adapter so a layout change on one site
// cannot break the others. Adapters only read the visible conversation on the page:
// no cookies, tokens, network interception or private APIs.
import type { Platform } from '../engine';

export interface Adapter {
  platform: Platform;
  provider: 'OpenAI' | 'Anthropic' | 'Duke';
  label: string;
  conversationId(loc: Location): string;
  /** Assistant message elements, oldest first. */
  assistantMessages(root: ParentNode): Element[];
  /** Stable key for an assistant message (site id when available, else position). */
  messageKey(el: Element, index: number): string;
  /** User message elements, oldest first. */
  userMessages(root: ParentNode): Element[];
  answerText(el: Element): string;
  modelShown(el: Element, root: Document): string | null;
  isStreaming(el: Element, root: Document): boolean;
  thinkingShown(el: Element): boolean;
  stopButtonSelector: string;
  /** Text currently typed in the message box (read locally for the pre-send tip; never stored or sent). */
  draftText?(doc: Document): string;
  /** Model selected in the picker before sending. */
  selectedModel?(doc: Document): string | null;
  /** Token usage the site itself shows for an answer, when it does (Open WebUI). */
  reportedUsage?(el: Element): { input: number; output: number } | null;
}

const first = (root: ParentNode, sels: string[]): Element | null => {
  for (const s of sels) { const e = root.querySelector(s); if (e) return e; }
  return null;
};
const all = (root: ParentNode, sels: string[]): Element[] => {
  for (const s of sels) { const e = Array.from(root.querySelectorAll(s)); if (e.length) return e; }
  return [];
};
const visibleText = (el: Element) => ((el as HTMLElement).innerText ?? el.textContent ?? '').trim();

export const chatgpt: Adapter = {
  platform: 'chatgpt', provider: 'OpenAI', label: 'ChatGPT',
  conversationId: loc => (loc.pathname.match(/\/c\/([\w-]+)/)?.[1]) || `new:${loc.pathname}`,
  assistantMessages: root => all(root, ['[data-message-author-role="assistant"]']),
  userMessages: root => all(root, ['[data-message-author-role="user"]']),
  messageKey: (el, i) => el.getAttribute('data-message-id') || `pos-${i}`,
  answerText: el => visibleText(first(el, ['.markdown', '[class*="markdown"]']) || el),
  modelShown: el => el.getAttribute('data-message-model-slug')
    || el.closest('[data-message-model-slug]')?.getAttribute('data-message-model-slug') || null,
  isStreaming: (el, doc) => !!(doc.querySelector('[data-testid="stop-button"]') || el.querySelector('.result-streaming, .streaming-animation')),
  thinkingShown: el => {
    const turn = el.closest('article, [data-testid^="conversation-turn"]') || el;
    return !!turn.querySelector('[data-testid*="reasoning"], [data-testid*="thinking"]') || /\bThought for\b/.test(turn.textContent || '');
  },
  stopButtonSelector: '[data-testid="stop-button"]',
  draftText: doc => visibleText(first(doc, ['#prompt-textarea', 'form textarea']) || doc.createElement('i')) || ((first(doc, ['#prompt-textarea', 'form textarea']) as HTMLTextAreaElement | null)?.value || ''),
  selectedModel: doc => {
    const b = first(doc, ['[data-testid="model-switcher-dropdown-button"]']);
    return b ? (b.getAttribute('data-model-slug') || visibleText(b).split('\n')[0].slice(0, 60) || null) : null;
  },
};

export const claude: Adapter = {
  platform: 'claude', provider: 'Anthropic', label: 'Claude',
  conversationId: loc => (loc.pathname.match(/\/chat\/([\w-]+)/)?.[1]) || `new:${loc.pathname}`,
  assistantMessages: root => all(root, ['.font-claude-response', '.font-claude-message', '[data-testid="assistant-message"]']),
  userMessages: root => all(root, ['[data-testid="user-message"]']),
  messageKey: (_el, i) => `pos-${i}`,
  answerText: el => visibleText(el),
  modelShown: (_el, doc) => {
    const b = first(doc, ['[data-testid="model-selector-dropdown"]', 'button[aria-label*="model" i]']);
    return b ? visibleText(b).split('\n')[0].slice(0, 60) || null : null;
  },
  isStreaming: el => !!el.closest('[data-is-streaming="true"]'),
  thinkingShown: el => {
    const box = el.closest('[data-is-streaming]') || el.parentElement || el;
    return !!box.querySelector('[data-testid*="thinking"]') || /\bThought (for|process)\b/i.test(box.textContent || '');
  },
  stopButtonSelector: 'button[aria-label*="Stop" i]',
  draftText: doc => visibleText(first(doc, ['[data-testid="chat-input"]', 'div[contenteditable="true"].ProseMirror', 'fieldset div[contenteditable="true"]']) || doc.createElement('i')),
  selectedModel: doc => {
    const b = first(doc, ['[data-testid="model-selector-dropdown"]', 'button[aria-label*="model" i]']);
    return b ? visibleText(b).split('\n')[0].slice(0, 60) || null : null;
  },
};

// DukeGPT runs Open WebUI. Structure observed in a real Open WebUI 0.14 instance (run locally, not Duke's):
//   assistant message  div[id^="message-"] that contains .chat-assistant
//   model name         #response-message-model-name inside the message
//   usage              <span hidden id="usage-<message id>"> with "input_tokens: N" / "output_tokens: N"
//   streaming          .fade-in-token spans while text arrives; a Stop button in the input area
const owuiMsgs = (root: ParentNode, cls: string) =>
  Array.from(root.querySelectorAll('div[id^="message-"]')).filter(d => d.querySelector(cls) && !d.parentElement?.closest('div[id^="message-"]'));
export const dukegpt: Adapter = {
  platform: 'dukegpt', provider: 'Duke', label: 'DukeGPT',
  conversationId: loc => (loc.pathname.match(/\/c\/([\w-]+)/)?.[1]) || `new:${loc.pathname}`,
  assistantMessages: root => owuiMsgs(root, '.chat-assistant'),
  userMessages: root => owuiMsgs(root, '.chat-user'),
  messageKey: (el, i) => el.id.replace(/^message-/, '') || `pos-${i}`,
  answerText: el => visibleText(first(el, ['#response-content-container .markdown-prose', '.markdown-prose', '#response-content-container']) || el),
  modelShown: el => {
    const n = el.querySelector('#response-message-model-name');
    return n ? (n.textContent || '').trim().slice(0, 80) || null : null;
  },
  isStreaming: (el, doc) => !!(el.querySelector('.fade-in-token') || doc.querySelector('#message-input-container button[aria-label="Stop"]')),
  thinkingShown: el => !!el.querySelector('details[type="reasoning"], .reasoning') || /\bThought for\b/.test(el.textContent || ''),
  stopButtonSelector: '#message-input-container button[aria-label="Stop"]',
  draftText: doc => visibleText(doc.getElementById('chat-input') || doc.createElement('i')),
  selectedModel: doc => {
    const b = doc.querySelector('button[aria-label^="Selected model:"]');
    return b ? (b.getAttribute('aria-label') || '').replace(/^Selected model:\s*/, '').trim() || null : null;
  },
  reportedUsage: el => {
    const id = el.id.replace(/^message-/, '');
    const u = el.ownerDocument.getElementById(`usage-${id}`);
    if (!u) return null;
    const t = u.textContent || '';
    const num = (k: string) => { const m = t.match(new RegExp(`(?:^|\\n)\\s*${k}:\\s*(\\d+)`)); return m ? parseInt(m[1], 10) : null; };
    const input = num('input_tokens') ?? num('prompt_tokens'), output = num('output_tokens') ?? num('completion_tokens');
    return input != null && output != null && output > 0 ? { input, output } : null;
  },
};

export function adapterFor(host: string): Adapter | null {
  if (host === 'chat.ai.duke.edu') return dukegpt;
  if (/(^|\.)chatgpt\.com$/.test(host) || /(^|\.)chat\.openai\.com$/.test(host)) return chatgpt;
  if (/(^|\.)claude\.ai$/.test(host)) return claude;
  return null;
}
