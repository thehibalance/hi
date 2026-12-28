/**
 * HI. company card, shared by the badge on a web page and by the toolbar popup.
 *
 * Shows only what api.thehibalance.org publishes for the company: the grade, the measured dimensions, the facts
 * and the math. A dimension nobody measured says so and gets no number. Built with textContent, never innerHTML.
 */
/* exported HICard */
const HICard = {
  DISCLAIMER: 'HI Grades are our opinion, based on public records and an open-source method. Records can be late, ' +
    'incomplete or wrong. Found a mistake? Email hi@thehibalance.org. Not financial, legal or investment advice.',

  DIMENSIONS: [
    ['H', 'Human Consciousness'],
    ['U', 'Understanding & Empathy'],
    ['M', 'Moral & Ethical Conduct'],
    ['A', 'Alive & Environmental'],
    ['N', 'Natural Transparency'],
  ],

  // The same colors as the website and the app
  color(score) {
    if (score >= 60) return '#16A34A';
    if (score >= 42) return '#D97706';
    return '#DC2626';
  },

  isGraded(c) {
    return c.graded !== false && (c.grade_status || 'graded') === 'graded' && typeof c.composite === 'number';
  },

  status(c) {
    return c.grade_status === 'not_enough_data' ? 'Not enough data yet' : 'Not yet graded';
  },

  el(tag, className, text) {
    const e = document.createElement(tag);
    if (className) e.className = className;
    if (text != null) e.textContent = text;
    return e;
  },

  link(text, url) {
    const a = this.el('a', 'hi-link', text);
    a.href = url;
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    return a;
  },

  pageUrl(c) {
    return c.ticker ? 'https://thehibalance.org/#company=' + encodeURIComponent(c.ticker) : 'https://thehibalance.org/';
  },

  footer() {
    return this.el('div', 'hi-disclaimer', this.DISCLAIMER);
  },

  build(c) {
    const graded = this.isGraded(c);
    const card = this.el('div', 'hi-card');

    const head = this.el('div', 'hi-head');
    const circle = this.el('div', 'hi-score', graded ? String(Math.round(c.composite)) : '–');
    circle.style.background = graded ? this.color(c.composite) : '#9CA3AF';
    const title = this.el('div', 'hi-title');
    title.append(this.el('div', 'hi-name', c.company || ''));
    const label = graded ? 'HI Grade, ' + (c.coverage_label || 'out of 100') : this.status(c);
    title.append(this.el('div', 'hi-sub', label));
    if (c.industry_group) title.append(this.el('div', 'hi-sub', c.industry_group));
    head.append(circle, title);
    card.append(head);

    if (!graded) {
      card.append(this.el('p', 'hi-text', 'A grade needs at least two measured signals from public records. ' +
        'We have fewer than that for this company, so there is no number.'));
    } else {
      card.append(this.el('div', 'hi-heading', 'HUMAN Dimensions'));
      const measured = Array.isArray(c.measured_dimensions) ? c.measured_dimensions : [];
      for (const [letter, name] of this.DIMENSIONS) {
        const score = c['D_' + letter];
        const known = measured.includes(letter) && typeof score === 'number';
        const row = this.el('div', 'hi-dim');
        const line = this.el('div', 'hi-row');
        line.append(this.el('span', null, letter + ' · ' + name));
        const value = this.el('span', known ? 'hi-value' : 'hi-muted', known ? String(Math.round(score)) : 'Not measured');
        if (known) value.style.color = this.color(score);
        line.append(value);
        row.append(line);
        const track = this.el('div', 'hi-track');
        if (known) {
          const fill = this.el('div', 'hi-fill');
          fill.style.width = Math.max(0, Math.min(100, score)) + '%';
          fill.style.background = this.color(score);
          track.append(fill);
        }
        row.append(track);
        card.append(row);
      }
    }

    const reasons = Array.isArray(c.reasons) ? c.reasons : [];
    if (reasons.length) {
      card.append(this.el('div', 'hi-heading', graded ? 'Why this score' : 'What the records show'));
      const marks = { raises: ['▲', '#16A34A'], lowers: ['▼', '#DC2626'], 'not scored': ['○', '#9CA3AF'] };
      let group = '';
      for (const r of reasons) {
        if ((r.group || '') !== group) {
          group = r.group || '';
          card.append(this.el('div', 'hi-group', group || 'Signals and records'));
        }
        const [sign, color] = marks[r.effect] || ['●', '#6B7280'];
        const box = this.el('div', 'hi-reason');
        const line = this.el('div', 'hi-row');
        line.append(this.el('strong', null, sign + ' ' + r.name));
        line.append(this.el('span', 'hi-value', typeof r.score === 'number' ? String(Math.round(r.score * 10) / 10) : 'Not scored'));
        line.firstChild.style.color = '#1B3A5C';
        line.lastChild.style.color = color;
        box.append(line, this.el('p', 'hi-text', r.text));
        if (/^https:\/\//.test(r.url || '')) box.append(this.link(r.source || 'Source', r.url));
        card.append(box);
      }
      if (graded && c.score_math) card.append(this.el('div', 'hi-math', 'The math: ' + c.score_math));
    }

    const more = this.el('div', 'hi-more');
    more.append(this.link(c.ticker ? 'Full page on thehibalance.org' : 'thehibalance.org', this.pageUrl(c)));
    card.append(more, this.footer());
    return card;
  },

  CSS: `
    .hi-card, .hi-card * { box-sizing: border-box; }
    .hi-card { font: 13px/1.5 -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; color: #374151; padding: 16px; text-align: left; }
    .hi-head { display: flex; align-items: center; gap: 12px; }
    .hi-score { width: 52px; height: 52px; border-radius: 50%; color: #fff; font-size: 20px; font-weight: 800; display: flex; align-items: center; justify-content: center; flex-shrink: 0; }
    .hi-title { min-width: 0; }
    .hi-name { font-size: 16px; font-weight: 700; color: #1B3A5C; line-height: 1.3; overflow-wrap: anywhere; }
    .hi-sub { font-size: 12px; color: #6B7280; }
    .hi-heading { font-size: 12px; font-weight: 700; color: #1B3A5C; margin: 18px 0 8px; }
    .hi-group { font-size: 13px; font-weight: 700; color: #1B3A5C; background: #F9FAFB; padding: 6px 8px; border-radius: 6px; margin-top: 8px; }
    .hi-row { display: flex; justify-content: space-between; gap: 12px; }
    .hi-value { font-weight: 700; white-space: nowrap; }
    .hi-muted { color: #6B7280; font-size: 12px; white-space: nowrap; }
    .hi-dim { margin-bottom: 8px; }
    .hi-track { height: 6px; background: #EEF1F5; border-radius: 3px; overflow: hidden; margin-top: 2px; }
    .hi-fill { height: 100%; border-radius: 3px; }
    .hi-reason { padding: 10px 0; border-top: 1px solid #EEF1F5; }
    .hi-text { margin: 3px 0; padding: 0; font-size: 12px; line-height: 1.5; color: #374151; }
    .hi-link { font-size: 12px; color: #2E5E8E; text-decoration: underline; }
    .hi-math { font-size: 12px; background: #F9FAFB; border: 1px solid #E5E7EB; border-radius: 8px; padding: 8px 10px; margin-top: 4px; }
    .hi-more { margin-top: 14px; }
    .hi-disclaimer { font: 11px/1.5 -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; color: #6B7280; margin-top: 12px; padding-top: 10px; border-top: 1px solid #E5E7EB; }
  `,
};
