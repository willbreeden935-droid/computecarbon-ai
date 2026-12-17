// Site adapters. Each AI website gets its own adapter so a layout change on one site
// cannot break the others. Adapters only read the visible conversation on the page:
// no cookies, tokens, network interception or private APIs.
import type { Platform } from '../engine';

export interface Adapter {
  platform: Platform;
  provider: 'OpenAI' | 'Anthropic';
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
};

export function adapterFor(host: string): Adapter | null {
  if (/(^|\.)chatgpt\.com$/.test(host) || /(^|\.)chat\.openai\.com$/.test(host)) return chatgpt;
  if (/(^|\.)claude\.ai$/.test(host)) return claude;
  return null;
}
