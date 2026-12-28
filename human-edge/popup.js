/** HI. popup: the company of the open tab, and a search. */
(function () {
  'use strict';
  const main = document.getElementById('main');
  const results = document.getElementById('results');
  const search = document.getElementById('search');
  const style = document.createElement('style');
  style.textContent = HICard.CSS;
  document.head.append(style);

  const ask = (message) => new Promise((resolve) => {
    chrome.runtime.sendMessage(message, (answer) => resolve(chrome.runtime.lastError ? null : answer));
  });
  const note = (text) => main.replaceChildren(HICard.el('div', 'note', text), HICard.footer());

  async function currentSite() {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    let url;
    try { url = new URL(tab.url); } catch (e) { return note('Search for a company above.'); }
    if (!/^https?:$/.test(url.protocol)) return note('Search for a company above.');
    const domain = url.hostname.replace(/^www\./, '');
    const answer = await ask({ type: 'CLOUD_LOOKUP', domain });
    if (!answer || answer.offline) return note('Could not reach the HI Grade server. Try again in a minute.');
    if (!answer.data) return note('We do not have a grade for ' + domain + ' yet. Search for a company above.');
    main.replaceChildren(HICard.build(answer.data));
  }

  let timer;
  search.addEventListener('input', () => {
    clearTimeout(timer);
    const query = search.value.trim();
    if (query.length < 2) { results.replaceChildren(); return; }
    timer = setTimeout(async () => {
      const answer = await ask({ type: 'CLOUD_SEARCH', query });
      if (search.value.trim() !== query) return;         // a slow answer to an earlier word
      const found = (answer && answer.data && answer.data.results) || [];
      if (!found.length) {
        results.replaceChildren(HICard.el('div', 'hi-muted', !answer || answer.offline ? 'Could not reach the server.' : 'No companies found.'));
        return;
      }
      results.replaceChildren(...found.map((c) => {
        const graded = HICard.isGraded(c);
        const row = HICard.el('button', 'result');
        const score = HICard.el('b', null, graded ? String(Math.round(c.composite)) : '–');
        score.style.color = graded ? HICard.color(c.composite) : '#6B7280';
        row.append(score, HICard.el('span', null, c.company + (graded ? '' : ' · ' + HICard.status(c))));
        row.addEventListener('click', () => {
          results.replaceChildren();
          search.value = '';
          main.replaceChildren(HICard.build(c));
        });
        return row;
      }));
    }, 350);
  });

  currentSite();
})();
