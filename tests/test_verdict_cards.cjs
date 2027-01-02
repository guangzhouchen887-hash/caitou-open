const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const src = fs.readFileSync(__dirname + '/../program/verdict_cards.js', 'utf8');
assert.doesNotMatch(src, /\b(innerHTML|outerHTML|document\.write|insertAdjacentHTML|eval\s*\(|new\s+Function)\b/);

function makeEl(tag, text) {
  const attrs = new Map();
  const classSet = new Set();
  const node = {
    tagName: tag.toUpperCase(),
    id: '',
    textContent: text == null ? '' : String(text),
    type: '',
    value: '',
    hidden: false,
    readOnly: false,
    style: {},
    children: [],
    classList: {
      add(...cs) { cs.forEach((c) => classSet.add(c)); },
      contains(c) { return classSet.has(c); },
    },
    set className(val) {
      classSet.clear();
      String(val || '').split(/\s+/).filter(Boolean).forEach((c) => classSet.add(c));
    },
    get className() { return [...classSet].join(' '); },
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.has(k) ? attrs.get(k) : null; },
    append(...items) { this.children.push(...items.filter(Boolean)); },
    replaceChildren(...items) { this.children = items.filter(Boolean); },
    replaceWith() {},
  };
  return node;
}

const ctx = {
  el: (tag, text) => makeEl(tag, text),
  get: () => null,
  form: {},
  applied: {},
  numeric: (v) => typeof v === 'number' && Number.isFinite(v),
  metric: (v) => (typeof v === 'number' && Number.isFinite(v) ? v.toFixed(2) : '—'),
  scrollTable: (h, r) => makeEl('div', JSON.stringify({ h, r })),
  disclosure: (t, c) => { const d = makeEl('details', t); d.append(c); return d; },
  safeSource: (url, label) => { const a = makeEl('a', label); a.href = url; return a; },
  refreshPriceAnchors: null,
  console,
};

vm.runInNewContext(src, ctx);

// 1. Test computeClientPriceAnchors math (with and without ROE cap)
const card = {
  report_date: '2025-12-31',
  industry: '家用电器',
  broad_cycle_hit: false,
  all_5y_roe_ge_8: true,
  min_annual_roe: 19.7,
  parent_normal_pe: 15.0,
  parent_normal_ratio: 0.75,
  deduct_normal_pe: 16.0,
  deduct_normal_ratio: 0.80,
  deduct_pe: 14.0,
  price_anchors: { current_price: 100.0, disclaimer: '仅作参考' },
  margin_expansion: { avg_5y_margin_pct: 9.0, ttm_margin_pct: 10.0, abs_pp: 1.0, rel_pct: 11.1 },
  profit_distribution: { avg_yi: 300, median_yi: 300, max_yi: 400, max_year: '2025', min_yi: 200, min_year: '2021', top2_share_pct: 45, recent2_retention_pct: 45, peak_in_recent2: true },
  ttm_non_recurring: { non_recurring_yi: 10, non_recurring_share_pct: 3.0 },
  latest_quarter_yoy: { period: '2025-09-30', available: true, profit_yi: 100, profit_prior_yi: 90, profit_yoy: 11.1, deduct_yi: 95, deduct_prior_yi: 88, deduct_yoy: 8.0, revenue_yi: 1000, revenue_prior_yi: 950, revenue_yoy: 5.3 },
  parent_equity_status: { label: '5/5 为正', all_positive: true },
  cninfo_url: 'https://www.cninfo.com.cn/new/disclosure/stock?stockCode=000333',
};
const current = { price: 100.0, pe: 12.0, roe: 30.0 };

const pa = ctx.computeClientPriceAnchors(card, current, 0.5, 25);
assert.equal(pa.available, true);
assert.equal(pa.effective_roe, 25);
// ttm = 100 * (0.5 * 30 / 12) = 125; pNorm = 100 * (0.5 * 30 / 15) = 100; dNorm = 100 * (0.5 * 30 / 16) = 93.75
assert.ok(Math.abs(pa.ttm - 125) < 1e-6);
assert.ok(Math.abs(pa.dualMin - 93.75) < 1e-6);
// With ROE cap 25: dNormCap = 100 * (0.5 * 25 / 16) = 78.125
assert.ok(Math.abs(pa.dualMinCap - 78.125) < 1e-6);

// 2. Test buildDecisionCardMd output
const md = ctx.buildDecisionCardMd('美的集团', '000333', card, current, 0.5, 25);
assert.match(md, /## D2\.2 盈利持续性观察卡 · 美的集团（000333）/);
assert.match(md, /ROE 封顶 25%/);
assert.match(md, /78\.13 元/);

// 3. Test renderVerdictCard DOM rendering
const thesis = {
  meta: { assumptions: { target_pr: 0.5 } },
  core_bets: {
    primary_bet: 'steady_compounder_low_val',
    primary_label: '稳健复利低估押注',
    bet_summary_plain_zh: '测试摘要',
    bets: [{ evidence: ['证据 1'] }],
  },
  stress_tests: {
    margin_reversion: { stressed_pr_mean_vs_5y_roe: 0.77, stressed_pe_mean: 16.9, margin_5y_pooled_pct: 9.0 },
    ex_top2_peak_years: { ex_top2_parent_pr_vs_5y_roe: 1.05, ex_top2_parent_pe: 23.0, ex_top2_parent_yi: 306.2 },
  },
  implied_expectations: { residual_income: { roe_required_zero_growth_pct: 22.0, g_implied_ri_pct: 3.5 } },
  valuation_matrix: { pb_parent: 2.2, anchor_prices: { exit_price_ttm_parent_1x: 150.0 } },
  falsification_triggers: [{ trigger: '净利率跌破 6%', consequence: '估值承压', current_value: '10%' }],
  disclaimer: '仅作研究参考',
};
const box = ctx.renderVerdictCard(thesis, card, current, '美的集团', '000333');
assert.equal(box.id, 'verdictCard');
assert.equal(typeof box.refreshGauge, 'function');
assert.ok(box.children.length >= 4);

console.log('verdict_cards.js tests passed');
