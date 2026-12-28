/**
 * HI. badge. On a website whose company we know, shows its HI Grade; on others, a question mark.
 * The panel lives in a shadow root, so the website's styles and ours cannot touch each other.
 */
(async function () {
  'use strict';

  const domain = location.hostname.replace(/^www\./, '');
  if (!domain.includes('.') || domain === 'thehibalance.org' || document.getElementById('hi-grade-badge')) return;

  const ask = (message) => new Promise((resolve) => {
    try {
      chrome.runtime.sendMessage(message, (answer) => resolve(chrome.runtime.lastError ? null : answer));
    } catch (e) {
      resolve(null);
    }
  });

  const answer = await ask({ type: 'CLOUD_LOOKUP', domain });
  if (!answer || answer.offline) return;               // no answer: show nothing rather than guess
  const company = answer.data;                         // null: we do not have this company
  const label = !company ? '?' : HICard.isGraded(company) ? String(Math.round(company.composite)) : '–';

  const host = document.createElement('div');
  host.id = 'hi-grade-badge';
  host.style.cssText = 'all:initial;position:fixed;right:20px;bottom:20px;z-index:2147483647';
  const root = host.attachShadow({ mode: 'closed' });
  const style = document.createElement('style');
  style.textContent = HICard.CSS + `
    .badge { all: unset; cursor: pointer; display: block; filter: drop-shadow(0 2px 5px rgba(0,0,0,.3)); touch-action: none; }
    .badge:focus-visible { outline: 3px solid #C49B20; border-radius: 12px; }
    .panel { position: fixed; right: 20px; bottom: 20px; width: 360px; max-width: calc(100vw - 24px); max-height: calc(100vh - 40px); overflow-y: auto; background: #fff; border-radius: 14px; box-shadow: 0 8px 40px rgba(0,0,0,.3); }
    .bar { position: sticky; top: 0; background: #1B3A5C; color: #fff; display: flex; justify-content: space-between; align-items: center; padding: 8px 16px; font: 700 15px -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }
    .close { all: unset; cursor: pointer; font-size: 20px; line-height: 1; padding: 6px; }
    .close:focus-visible { outline: 2px solid #C49B20; }
    [hidden] { display: none !important; }
  `;

  const button = document.createElement('button');
  button.className = 'badge';
  button.setAttribute('aria-label', !company ? 'No HI Grade for this website yet'
    : HICard.isGraded(company) ? company.company + ', HI Grade ' + label : company.company + ', ' + HICard.status(company));
  const NS = 'http://www.w3.org/2000/svg';
  const svg = (tag, attributes, text) => {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attributes)) e.setAttribute(k, v);
    if (text) e.textContent = text;
    return e;
  };
  const picture = svg('svg', { width: 56, height: 70, viewBox: '0 -4 68 88', 'aria-hidden': 'true' });
  const known = !!company;
  picture.append(
    svg('path', {
      d: 'M24,0 C30,-3 38,-3 44,0 C52,4 54,12 54,20 C54,30 46,38 34,38 C22,38 14,30 14,20 C14,12 16,4 24,0 Z M4,66 C4,48 16,40 34,40 C52,40 64,48 64,66 L64,72 C64,74 62,76 60,76 L8,76 C6,76 4,74 4,72 Z',
      fill: known ? '#1B3A5C' : '#fff', stroke: known ? '#fff' : '#1B3A5C', 'stroke-width': 2,
    }),
    svg('text', { x: 34, y: 25, 'text-anchor': 'middle', fill: known ? '#fff' : '#1B3A5C', 'font-family': 'sans-serif', 'font-size': 16, 'font-weight': 900 }, label),
    svg('text', { x: 34, y: 65, 'text-anchor': 'middle', fill: known ? '#fff' : '#1B3A5C', 'font-family': 'sans-serif', 'font-size': 18 }, '♥'),
  );
  button.append(picture);

  const panel = document.createElement('div');
  panel.className = 'panel';
  panel.hidden = true;
  panel.setAttribute('role', 'dialog');
  panel.setAttribute('aria-label', 'HI Grade');
  const bar = HICard.el('div', 'bar');
  const close = HICard.el('button', 'close', '×');
  close.setAttribute('aria-label', 'Close');
  bar.append(HICard.el('span', null, 'hi.'), close);
  panel.append(bar);
  if (company) {
    panel.append(HICard.build(company));
  } else {
    const card = HICard.el('div', 'hi-card');
    card.append(HICard.el('div', 'hi-name', domain), HICard.el('p', 'hi-text', 'We do not have a grade for this website yet.'));
    const more = HICard.el('div', 'hi-more');
    more.append(HICard.link('Search companies on thehibalance.org', 'https://thehibalance.org/'));
    card.append(more, HICard.footer());
    panel.append(card);
  }

  const show = (open) => {
    panel.hidden = !open;
    button.hidden = open;
    (open ? close : button).focus({ preventScroll: true });
  };
  close.addEventListener('click', () => show(false));
  panel.addEventListener('keydown', (e) => { if (e.key === 'Escape') show(false); });

  // The badge can be dragged. Its place is kept in the extension, not in the website's storage.
  const place = (x, y) => {
    host.style.right = host.style.bottom = 'auto';
    host.style.left = Math.max(0, Math.min(x, innerWidth - 60)) + 'px';
    host.style.top = Math.max(0, Math.min(y, innerHeight - 74)) + 'px';
  };
  let start = null;
  let moved = false;
  button.addEventListener('pointerdown', (e) => {
    const box = host.getBoundingClientRect();
    start = { x: e.clientX, y: e.clientY, left: box.left, top: box.top };
    moved = false;
    button.setPointerCapture(e.pointerId);
  });
  button.addEventListener('pointermove', (e) => {
    if (!start) return;
    const dx = e.clientX - start.x;
    const dy = e.clientY - start.y;
    if (moved || Math.hypot(dx, dy) > 5) {
      moved = true;
      place(start.left + dx, start.top + dy);
    }
  });
  button.addEventListener('pointerup', () => {
    start = null;
    if (moved) {
      const box = host.getBoundingClientRect();
      try { chrome.storage.local.set({ badgePlace: { x: box.left, y: box.top } }); } catch (e) { /* keeps its default place */ }
    }
  });
  button.addEventListener('click', () => {
    if (moved) { moved = false; return; }
    show(true);
  });
  try {
    const saved = (await chrome.storage.local.get('badgePlace')).badgePlace;
    if (saved) place(saved.x, saved.y);
  } catch (e) { /* default place */ }

  root.append(style, button, panel);
  document.documentElement.append(host);
})();
