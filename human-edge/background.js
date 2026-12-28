/**
 * HI. background worker. Asks api.thehibalance.org for a website's company, or searches by name.
 * Keeps answers for 30 minutes, in memory only.
 */
const API = 'https://api.thehibalance.org/api/v1';
const KEEP = 30 * 60 * 1000;

async function get(path) {
  const key = 'get:' + path;
  try {
    const kept = (await chrome.storage.session.get(key))[key];
    if (kept && Date.now() - kept.at < KEEP) return kept.answer;
  } catch (e) { /* no store: ask again */ }
  let answer;
  try {
    const response = await fetch(API + path, { headers: { Accept: 'application/json' }, signal: AbortSignal.timeout(6000) });
    if (response.status === 404) answer = { data: null };
    else if (!response.ok) return { offline: true };
    else answer = { data: await response.json() };
  } catch (e) {
    return { offline: true };
  }
  try {
    await chrome.storage.session.set({ [key]: { at: Date.now(), answer } });
  } catch (e) {
    try { await chrome.storage.session.clear(); } catch (e2) { /* answers are simply not kept */ }
  }
  return answer;
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  let path = null;
  if (message.type === 'CLOUD_LOOKUP' && message.domain) path = '/score/' + encodeURIComponent(message.domain);
  if (message.type === 'CLOUD_SEARCH' && message.query) path = '/search?limit=8&q=' + encodeURIComponent(message.query);
  if (!path) return false;
  get(path).then(sendResponse);
  return true;                                          // the answer comes later
});
