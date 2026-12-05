/**
 * HI. Grade Popup Controller
 * 
 * Manages the extension popup UI:
 *   - Current site score display
 *   - Master toggle (full view / filtered)
 *   - Dimension equalizer (threshold sliders)
 *   - Company search
 *   - Preferences persistence
 * 
 * NO AI. Pure event handlers and DOM updates.
 */

(async function() {
  'use strict';

  // ═══ INITIALIZE ═══
  await HumanDB.init();
  const prefs = await loadPrefs();

  // ═══ DISPLAY COMPANY COUNT ═══
  const localCount = HumanDB.count();
  const countEl = document.getElementById('companyCount');
  countEl.textContent = `${localCount} local companies · v1.2.0`;

  // Update with cloud count if available
  try {
    const syncResp = await new Promise((resolve) => {
      chrome.runtime.sendMessage({ type: 'GET_SYNC_STATUS' }, resolve);
    });
    if (syncResp && syncResp.serverStats && syncResp.serverStats.companies) {
      countEl.textContent = `${syncResp.serverStats.companies} companies (${localCount} local) · v1.2.0`;
    }
  } catch (e) { /* offline */ }

  // ═══ CURRENT SITE SCORE ═══
  displayCurrentSite();

  // ═══ MASTER TOGGLE ═══
  const toggleEl = document.getElementById('masterToggle');
  toggleEl.checked = prefs.masterToggle;
  updateToggleUI(prefs.masterToggle);

  toggleEl.addEventListener('change', async () => {
    prefs.masterToggle = toggleEl.checked;
    updateToggleUI(prefs.masterToggle);
    updateEqualizerState(prefs);
    await savePrefs(prefs);
  });

  // ═══ FILTER MODE ═══
  const modeBtn = document.getElementById('filterModeBtn');
  updateFilterModeUI(prefs.filterMode);

  modeBtn.addEventListener('click', async () => {
    prefs.filterMode = prefs.filterMode === 'soft' ? 'strict' : 'soft';
    updateFilterModeUI(prefs.filterMode);
    await savePrefs(prefs);
  });

  // ═══ EQUALIZER SLIDERS ═══
  const dimensions = ['h', 'u', 'm', 'a', 'n'];
  for (const dim of dimensions) {
    const slider = document.getElementById(`slider_${dim}`);
    const valueEl = document.getElementById(`value_${dim}`);

    slider.value = prefs.thresholds[dim] || 0;
    valueEl.textContent = slider.value;

    slider.addEventListener('input', async () => {
      valueEl.textContent = slider.value;
      prefs.thresholds[dim] = parseInt(slider.value);
      await savePrefs(prefs);
    });
  }

  updateEqualizerState(prefs);

  // ═══ SEARCH ═══
  const searchInput = document.getElementById('searchInput');
  const searchResults = document.getElementById('searchResults');

  searchInput.addEventListener('input', async () => {
    const query = searchInput.value.trim();
    if (query.length < 2) {
      searchResults.innerHTML = '';
      return;
    }

    // Search local seed database first
    const results = HumanDB.searchByName(query);
    
    let html = results.slice(0, 8).map(company => {
      const profile = HumanEngine.getProfile(company);
      const color = HumanEngine.getScoreColor(profile.composite);
      return `
        <div class="search-result">
          <div class="search-result__score" style="color: #999">—</div>
          <div>
            <div class="search-result__name">${profile.name}</div>
            <div class="search-result__tier" style="color: ${profile.tier.color}">
              Not yet graded · search shows the bundled list
            </div>
          </div>
        </div>
      `;
    }).join('');

    // If few local results, also search the cloud API
    if (results.length < 4 && query.length >= 3) {
      try {
        const cloudResp = await new Promise((resolve) => {
          chrome.runtime.sendMessage(
            { type: 'CLOUD_SEARCH', query: query },
            (resp) => resolve(resp)
          );
        });

        if (cloudResp && cloudResp.results && cloudResp.results.length > 0) {
          const localNames = new Set(results.map(r => r.name.toLowerCase()));
          const cloudNew = cloudResp.results.filter(r => !localNames.has(r.company.toLowerCase()));
          
          if (cloudNew.length > 0) {
            html += cloudNew.slice(0, 4).map(c => {
              const color = HumanEngine.getScoreColor(c.composite);
              const grade = c.hi_grade;
              return `
                <div class="search-result">
                  <div class="search-result__score" style="color: ${c.graded === false ? '#999' : color}">${c.graded === false ? '—' : c.composite}</div>
                  <div>
                    <div class="search-result__name">${c.company} <span style="font-size:9px;color:#2E5E8E;">☁</span></div>
                    <div class="search-result__tier">
                      ${c.graded === false ? (c.grade_status === 'not_yet_graded' ? 'Not yet graded' : 'Not enough data yet') : 'HI Grade · ' + c.composite}${c.coverage_label ? ' · ' + c.coverage_label : ''}
                    </div>
                  </div>
                </div>
              `;
            }).join('');
          }
        }
      } catch (e) { /* Cloud search unavailable */ }
    }

    searchResults.innerHTML = html || '<div class="search-result"><div class="search-result__name" style="color: #aaa">No companies found</div></div>';
  });

  // ═══ FUNCTIONS ═══

  async function displayCurrentSite() {
    const container = document.getElementById('currentSiteContent');

    try {
      // Get the active tab's URL
      const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (!tab || !tab.url) {
        container.innerHTML = '<div class="current-site__none">No active page</div>';
        return;
      }

      const url = new URL(tab.url);
      const domain = url.hostname.replace(/^www\./, '');

      // Special pages
      if (url.protocol === 'chrome:' || url.protocol === 'chrome-extension:' || url.protocol === 'about:') {
        container.innerHTML = '<div class="current-site__none">Browser page — no score</div>';
        return;
      }

      // coverage display 2026-12-04: ask the cloud first. The bundled list is hand-typed; it only names a company
      // when the cloud is unreachable, and then as "Not yet graded".
      const localSeed = HumanDB.getByDomain(domain);
      const company = null;

      // ═══ CLOUD FALLBACK ═══
      // If not in seed database, ask background for cloud score
      let companyData = company;
      let fromCloud = false;

      if (!companyData) {
        try {
          const cloudResp = await new Promise((resolve) => {
            chrome.runtime.sendMessage(
              { type: 'CLOUD_LOOKUP', domain: domain },
              (resp) => resolve(resp)
            );
          });

          if (cloudResp && cloudResp.data) {
            const d = cloudResp.data;
            companyData = {
              name: d.company,
              h: d.D_H, u: d.D_U, m: d.D_M, a: d.D_A, n: d.D_N,
              tags: d.tags || [], domains: d.domains || [domain],
              notes: d.notes || '', source: 'cloud',
              grade_status: d.grade_status || 'graded',
              measured_dimensions: Array.isArray(d.measured_dimensions) ? d.measured_dimensions : null,
              coverage_label: d.coverage_label || '', cloud_composite: d.composite,
            };
            fromCloud = true;
          }
        } catch (e) { /* Cloud unavailable */ }
      }

      if (!companyData && localSeed) {
        companyData = Object.assign({}, localSeed, { grade_status: 'not_yet_graded', measured_dimensions: [] });
      }
      if (!companyData) {
        container.innerHTML = `<div class="current-site__none">${domain} — not yet scored</div>`;
        return;
      }

      const profile = HumanEngine.getProfile(companyData);
      if (fromCloud && companyData.cloud_composite != null) profile.composite = Math.round(companyData.cloud_composite);
      const graded = (companyData.grade_status || 'graded') === 'graded';
      const statusText = companyData.grade_status === 'not_yet_graded' ? 'Not yet graded' : 'Not enough data yet';
      const scoreColor = graded ? HumanEngine.getScoreColor(profile.composite) : '#999';

      container.innerHTML = `
        <div class="score-card">
          <div class="score-card__number" style="color: ${scoreColor}">${graded ? profile.composite : '—'}</div>
          <div class="score-card__info">
            <div class="score-card__name">${profile.name}</div>
            <div class="score-card__tier" style="color: ${profile.tier.color}">
              ${graded ? 'HI Grade · ' + profile.composite : statusText}${companyData.coverage_label ? ' · ' + companyData.coverage_label : ''}
            </div>
            ${profile.confidence === 'estimated' ? '<span class="score-card__confidence">ESTIMATED</span>' : ''}
            ${fromCloud ? '<span class="score-card__confidence" style="background:#e8f4f8;color:#2E5E8E;">☁ LIVE</span>' : ''}
          </div>
        </div>
        <div class="dim-bars">
          ${buildDimBars(profile.dimensions, companyData.measured_dimensions)}
        </div>
      `;
    } catch (e) {
      container.innerHTML = '<div class="current-site__none">Unable to check current page</div>';
    }
  }

  function buildDimBars(dimensions, measured) {
    return ['h', 'u', 'm', 'a', 'n'].map(dim => {
      const score = dimensions[dim] || 0;
      const color = HumanEngine.getScoreColor(score);
      const label = HumanEngine.getDimensionLabel(dim);
      return `
        <div class="dim-bar">
          <span class="dim-bar__label">${dim.toUpperCase()}</span>
          <span class="dim-bar__name">${label}</span>
          <div class="dim-bar__track">
            <div class="dim-bar__fill" style="width: ${score}%; background: ${color}"></div>
          </div>
          <span class="dim-bar__value">${(measured && measured.indexOf(dim.toUpperCase()) < 0) ? '—' : score}</span>
        </div>
      `;
    }).join('');
  }

  function updateToggleUI(isFullView) {
    const label = document.getElementById('toggleLabel');
    const sublabel = document.getElementById('toggleSublabel');
    if (isFullView) {
      label.textContent = 'Full View';
      sublabel.textContent = 'Showing all companies with scores';
    } else {
      label.textContent = 'AI Filter Active';
      sublabel.textContent = 'Filtering by your thresholds';
    }
  }

  function updateFilterModeUI(mode) {
    const btn = document.getElementById('filterModeBtn');
    btn.textContent = mode === 'strict' ? 'Strict' : 'Soft';
    btn.className = 'equalizer__mode' + (mode === 'strict' ? ' equalizer__mode--strict' : '');
  }

  function updateEqualizerState(prefs) {
    const eq = document.getElementById('equalizer');
    if (prefs.masterToggle) {
      eq.classList.add('equalizer--disabled');
    } else {
      eq.classList.remove('equalizer--disabled');
    }
  }

  async function loadPrefs() {
    try {
      if (typeof chrome !== 'undefined' && chrome.storage) {
        const stored = await chrome.storage.local.get('userPrefs');
        if (stored.userPrefs) {
          return { ...HumanEngine.DEFAULT_PREFS, ...stored.userPrefs };
        }
      }
    } catch (e) {}
    return { ...HumanEngine.DEFAULT_PREFS };
  }

  async function savePrefs(prefs) {
    try {
      if (typeof chrome !== 'undefined' && chrome.storage) {
        await chrome.storage.local.set({ userPrefs: prefs });
      }
    } catch (e) {}
  }

  // ═══ SYNC STATUS (Phase 2 Track D) ═══
  async function updateSyncStatus() {
    const el = document.getElementById('sync-status');
    if (!el) return;

    try {
      const resp = await new Promise((resolve) => {
        chrome.runtime.sendMessage({ type: 'CHECK_CONNECTION' }, (r) => resolve(r));
      });

      if (resp && resp.connected) {
        el.textContent = `☁ Connected · ${resp.companies} companies · API live`;
      } else {
        el.textContent = '📦 Local database · 440+ companies';
      }
    } catch (e) {
      el.textContent = '📦 Local database · 440+ companies';
    }
  }

  updateSyncStatus();

})();
