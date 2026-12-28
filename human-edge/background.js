/**
 * HI. background worker.
 *
 * Downloads the list of companies and their grades about twice a day and matches websites against it here, on the
 * person's own computer. The websites they visit are never sent anywhere. Only a search they type goes to the server.
 */
const API = 'https://api.thehibalance.org/api/v1';
const FRESH = 12 * 60 * 60 * 1000;
const RETRY = 10 * 60 * 1000;

let list = null;            // { at, companies, domains }
let loading = null;
let triedAt = 0;

async function getJSON(path, seconds) {
  const response = await fetch(API + path, { headers: { Accept: 'application/json' }, signal: AbortSignal.timeout(seconds * 1000) });
  if (!response.ok) throw new Error('HTTP ' + response.status);
  return response.json();
}

async function load() {
  if (!list) list = (await chrome.storage.local.get('list')).list || null;
  if (list && Date.now() - list.at < FRESH) return list;
  if (Date.now() - triedAt < RETRY) return list;                  // an old list is better than none
  triedAt = Date.now();
  try {
    const answer = await getJSON('/extension', 30);
    if (Array.isArray(answer.companies) && answer.companies.length && answer.domains) {
      list = { at: Date.now(), companies: answer.companies, domains: answer.domains };
      await chrome.storage.local.set({ list });
    }
  } catch (e) { /* keep the list we have */ }
  return list;
}

function companies() {
  if (!loading) loading = load().catch(() => list).finally(() => { loading = null; });
  return loading;
}

async function lookup(domain) {
  const known = await companies();
  if (!known) return { offline: true };
  const name = domain.toLowerCase();
  const base = name.split('.').slice(-2).join('.');               // shop.example.com is example.com
  const place = [name, base].find((d) => Object.hasOwn(known.domains, d));
  return { data: place === undefined ? null : known.companies[known.domains[place]] };
}

async function search(words) {
  try {
    return { data: await getJSON('/search?limit=8&q=' + encodeURIComponent(words), 6) };
  } catch (e) {
    return { offline: true };
  }
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  let answer = null;
  if (message.type === 'CLOUD_LOOKUP' && message.domain) answer = lookup(message.domain);
  if (message.type === 'CLOUD_SEARCH' && message.query) answer = search(message.query);
  if (!answer) return false;
  answer.then(sendResponse);
  return true;                                                    // the answer comes later
});

chrome.runtime.onInstalled.addListener(() => { companies(); });
