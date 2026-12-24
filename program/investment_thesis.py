"""投资押注拆解与机构级压力测试引擎（纯 Python 标准库，零副作用、零猜补）。

用于回答一个最核心的价值投资问题：「按当前价格买入，你究竟在赌哪一点？」
绝不修改冻结筛选阈值，绝不输出自动买卖建议，绝不猜补缺失字段。
"""

from datetime import date
from math import isfinite
import re
from statistics import mean, median

VERSION = 'investment-thesis-v1'
DISCLAIMER = '纯基于已披露快照的数学拆解与压力测试，仅帮助识别隐含假设与证伪条件，不构成任何证券买卖建议。'

_ANNUAL_RE = re.compile(r'^\d{4}-12-31$', re.ASCII)
_OPERATING_BASE_MIN = 1_000_000.0

BET_LABELS = {
    'unclassified': '未归类·待核',
    'earnings_persistence': '盈利持续性押注',
    'mean_reversion_turnaround': '均值回归/困境修复押注',
    'cash_return_dividend': '现金回报/高息防御押注',
    'core_earnings_verification': '真实主业核验押注',
    'capital_efficiency_balance_sheet': '资本效率与资产负债押注',
    'steady_compounder_low_val': '稳态复利低估值押注',
    'insufficient_data': '数据不足·暂不贴标签',
}


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        v = float(value)
        return v if isfinite(v) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _pos(value):
    v = _num(value)
    return v if (v is not None and v > 0) else None


def _r(value, digits=2):
    v = _num(value)
    return round(v, digits) if v is not None else None


def _yi(value):
    v = _num(value)
    return round(v / 1e8, 2) if v is not None else None


def _select_five_annual(annual_rows):
    """严格按 YYYY-12-31 去重并检查是否连续 5 个完整财年。"""
    by_period = {}
    for item in (annual_rows or ()):
        if isinstance(item, dict):
            p = str(item.get('period') or '')[:10]
            if _ANNUAL_RE.match(p):
                by_period[p] = item
    periods = sorted(by_period.keys())[-5:]
    consecutive = (len(periods) == 5 and (int(periods[-1][:4]) - int(periods[0][:4]) == 4))
    return [by_period[p] for p in periods], periods, consecutive


def _required_report_period(asof_str):
    """A 股法定披露截止日缓冲（年报 5/6、半年报 9/4、三季报 11/4）。"""
    try:
        d = date.fromisoformat(str(asof_str)[:10])
    except (ValueError, TypeError):
        return None
    y = d.year
    if (d.month, d.day) >= (11, 4):
        return f'{y}-09-30'
    if (d.month, d.day) >= (9, 4):
        return f'{y}-06-30'
    if (d.month, d.day) >= (5, 6):
        return f'{y}-03-31'
    return f'{y - 1}-09-30'


def analyze_thesis(
    data,
    *,
    rf_pct=2.0,
    coe_pct=10.0,
    target_pr=0.5,
    exit_pr=1.0,
    roe_cap_pct=None,
    margin_warn_pp=5.0,
    asof=None,
):
    """纯数学拆解隐含预期、压力测试、会计完整性与核心押注。"""
    src = data if isinstance(data, dict) else {}
    eff_asof = str(asof or src.get('asof') or date.today().isoformat())[:10]
    rf = _num(rf_pct) if _num(rf_pct) is not None else 2.0
    coe = _pos(coe_pct) or 10.0
    tgt_pr = _pos(target_pr) or 0.5
    ext_pr = _pos(exit_pr) or 1.0
    cap_roe = _pos(roe_cap_pct)
    if cap_roe is not None and cap_roe > 100.0:
        cap_roe = None

    data_gaps = []

    def gap(field, impact):
        data_gaps.append({'field': field, 'impact': impact})

    five_rows, five_periods, consecutive_5y = _select_five_annual(src.get('annual'))
    annual_span = f'{five_periods[0][:4]}–{five_periods[-1][:4]}' if len(five_periods) >= 2 else (five_periods[0][:4] if five_periods else None)

    if not consecutive_5y and five_rows:
        src = {**src, **dict.fromkeys(('pe_5y_parent','pe_5y_deduct','roe_5y','fcf_5y_ratio','min_annual_roe'))}
    mcap = _pos(src.get('market_cap'))
    price = _pos(src.get('price'))
    ttm = src.get('ttm') if isinstance(src.get('ttm'), dict) else {}
    div = src.get('dividend') if isinstance(src.get('dividend'), dict) else {}
    lq = src.get('latest_quarter') if isinstance(src.get('latest_quarter'), dict) else {}
    cyc = src.get('cycle_risk') if isinstance(src.get('cycle_risk'), dict) else {}

    if mcap is None:
        gap('market_cap', '缺少总市值，无法计算 PE、PR、PB 与隐含预期')
    if price is None:
        gap('price', '缺少有效股价，无法反推锚定参考价')
    if not consecutive_5y:
        gap('annual', f'缺少连续 5 个完整年报（当前 {len(five_rows)} 年），部分 5 年压力测试无法计算')

    # --- 基础 5Y 序列 ---
    profits = [_num(x.get('profit')) for x in five_rows]
    deducts = [_num(x.get('deduct')) for x in five_rows]
    revenues = [_num(x.get('revenue')) for x in five_rows]
    roes = [_num(x.get('roe')) for x in five_rows]
    ocfs = [_num(x.get('ocf')) for x in five_rows]
    capexes = [_num(x.get('capex')) for x in five_rows]
    peqs = [_num(x.get('parent_equity')) for x in five_rows]

    p_ok5 = consecutive_5y and all(v is not None for v in profits)
    d_ok5 = consecutive_5y and all(v is not None for v in deducts)
    r_ok5 = consecutive_5y and all(v is not None and v >= 0 for v in revenues) and sum(revenues) > 0
    roe_ok5 = consecutive_5y and all(v is not None for v in roes)

    avg_5y_profit = (sum(profits) / 5.0) if p_ok5 else None
    avg_5y_deduct = (sum(deducts) / 5.0) if d_ok5 else None
    avg_5y_roe = (sum(roes) / 5.0) if roe_ok5 else _pos(src.get('roe_5y'))
    min_annual_roe = min(roes) if roe_ok5 else _num(src.get('min_annual_roe'))
    all_5y_roe_ge_8 = (min_annual_roe >= 8.0) if roe_ok5 else None

    # 若 TTM 缺失且最新年报有效，仅作明确标注的回退（不冒充 TTM）
    ttm_period = ttm.get('period') or (five_periods[-1] if five_periods else None)
    ttm_profit = _num(ttm.get('profit'))
    ttm_deduct = _num(ttm.get('deduct'))
    ttm_rev = _num(ttm.get('revenue'))
    ttm_ocf = _num(ttm.get('ocf'))
    ttm_capex = _num(ttm.get('capex'))

    latest_ann = five_rows[-1] if five_rows else {}
    ttm_parent_eq = _pos(ttm.get('parent_equity'))
    if ttm_parent_eq is None:
        ttm_parent_eq = _pos(latest_ann.get('parent_equity'))
    ttm_parent_eq_start = _pos(ttm.get('parent_equity_start'))
    ttm_equity = _pos(ttm.get('equity'))
    if ttm_equity is None:
        ttm_equity = _pos(latest_ann.get('equity'))
    ttm_assets = _pos(ttm.get('assets'))
    if ttm_assets is None:
        ttm_assets = _pos(latest_ann.get('assets'))
    ttm_assets_start = _pos(ttm.get('assets_start'))
    ttm_liab = _num(ttm.get('liabilities'))
    if ttm_liab is None:
        ttm_liab = _num(latest_ann.get('liabilities'))

    ttm_roe = _num(ttm.get('roe_ttm'))
    if ttm_roe is None and ttm_profit is not None and ttm_parent_eq is not None and ttm_parent_eq_start is not None:
        ttm_roe = ttm_profit / ((ttm_parent_eq + ttm_parent_eq_start) / 2.0) * 100.0

    # --- 1. 估值矩阵（四宫格 + 封顶 + 双锚无歧义参考价） ---
    def _pe(prof):
        return (mcap / prof) if (mcap is not None and prof is not None and prof > 0) else None

    def _pr(pe_val, roe_val):
        return (pe_val / roe_val) if (pe_val is not None and pe_val > 0 and roe_val is not None and roe_val >= 0.1) else None

    pe_ttm_p = _pe(ttm_profit) if ttm_profit is not None else _pos(src.get('pe_ttm'))
    pe_ttm_d = _pe(ttm_deduct) if ttm_deduct is not None else _pos(src.get('pe_ttm_deduct'))
    pe_5y_p = _pe(avg_5y_profit) if avg_5y_profit is not None else _pos(src.get('pe_5y_parent'))
    pe_5y_d = _pe(avg_5y_deduct) if avg_5y_deduct is not None else _pos(src.get('pe_5y_deduct'))

    pr_ttm_p = _pr(pe_ttm_p, avg_5y_roe)
    pr_ttm_d = _pr(pe_ttm_d, avg_5y_roe)
    pr_5y_p = _pr(pe_5y_p, avg_5y_roe)
    pr_5y_d = _pr(pe_5y_d, avg_5y_roe)

    eff_roe_cap = min(avg_5y_roe, cap_roe) if (avg_5y_roe is not None and avg_5y_roe > 0 and cap_roe is not None) else avg_5y_roe
    cap_active = bool(cap_roe is not None and avg_5y_roe is not None and avg_5y_roe > cap_roe)
    pr_cap_ttm_p = _pr(pe_ttm_p, eff_roe_cap) if cap_roe is not None else pr_ttm_p
    pr_cap_ttm_d = _pr(pe_ttm_d, eff_roe_cap) if cap_roe is not None else pr_ttm_d
    pr_cap_5y_p = _pr(pe_5y_p, eff_roe_cap) if cap_roe is not None else pr_5y_p
    pr_cap_5y_d = _pr(pe_5y_d, eff_roe_cap) if cap_roe is not None else pr_5y_d

    pb_parent = (mcap / ttm_parent_eq) if (mcap is not None and ttm_parent_eq is not None) else None
    if pb_parent is None:
        gap('ttm.parent_equity', '缺少归母净资产（不以合并权益替代），无法计算 PB 与残余收益隐含预期')

    def _anchor(pr_val, target=tgt_pr):
        return round(price * target / pr_val, 2) if (price is not None and pr_val is not None and pr_val > 0) else None

    orig_cands = [v for v in (_anchor(pr_ttm_p), _anchor(pr_5y_p), _anchor(pr_5y_d)) if v is not None and v > 0]
    cap_cands = [v for v in (_anchor(pr_cap_ttm_p), _anchor(pr_cap_5y_p), _anchor(pr_cap_5y_d)) if v is not None and v > 0]
    orig_dual_min = min(orig_cands[-2:]) if len(orig_cands)>=2 else None
    cap_dual_min = min(cap_cands[-2:]) if len(cap_cands)>=2 else None
    ref_anchor = cap_dual_min if cap_active and cap_dual_min is not None else orig_dual_min
    drawdown_pct = _r((ref_anchor / price - 1.0) * 100.0, 2) if (ref_anchor is not None and price is not None) else None
    premium_pct = _r((price / ref_anchor - 1.0) * 100.0, 2) if (ref_anchor is not None and price is not None and ref_anchor > 0) else None
    exit_price_1x = _anchor(pr_ttm_p, ext_pr)

    # 非经常性损益核验
    nr_share = None
    deduct_to_parent = None
    nr_div_warn = None
    nr_reason = ''
    if ttm_profit is not None and ttm_deduct is not None and ttm_profit != 0:
        nr_share = (ttm_profit - ttm_deduct) / abs(ttm_profit) * 100.0
        if ttm_profit > 0:
            deduct_to_parent = ttm_deduct / ttm_profit * 100.0
        pr_gap_5y = (pr_5y_d - pr_5y_p) if (pr_5y_d is not None and pr_5y_p is not None) else None
        nr_div_warn = bool(abs(nr_share) > 20.0 or (pr_gap_5y is not None and abs(pr_gap_5y) >= 0.10))
    else:
        nr_reason = '缺少 TTM 归母或扣非净利润，暂不计算非经占比'

    val_ok_count = sum(v is not None for v in (pr_ttm_p, pr_ttm_d, pr_5y_p, pr_5y_d))
    valuation_matrix = {
        'status': 'ok' if val_ok_count == 4 else ('partial' if val_ok_count > 0 else 'missing'),
        'pe': {
            'ttm_parent': _r(pe_ttm_p, 2), 'ttm_deduct': _r(pe_ttm_d, 2),
            'norm_5y_parent': _r(pe_5y_p, 2), 'norm_5y_deduct': _r(pe_5y_d, 2),
        },
        'pr': {
            'ttm_parent': _r(pr_ttm_p, 4), 'ttm_deduct': _r(pr_ttm_d, 4),
            'norm_5y_parent': _r(pr_5y_p, 4), 'norm_5y_deduct': _r(pr_5y_d, 4),
        },
        'pr_capped': {
            'active': cap_active,
            'roe_cap_pct': _r(cap_roe, 2),
            'ttm_parent': _r(pr_cap_ttm_p, 4), 'ttm_deduct': _r(pr_cap_ttm_d, 4),
            'norm_5y_parent': _r(pr_cap_5y_p, 4), 'norm_5y_deduct': _r(pr_cap_5y_d, 4),
        },
        'pb_parent': _r(pb_parent, 2),
        'anchor_prices': {
            'status': 'ok' if len(orig_cands) >= 2 else ('partial' if orig_cands else 'missing'),
            'orig_dual_min': orig_dual_min,
            'capped_dual_min': cap_dual_min,
            'drawdown_to_anchor_pct': drawdown_pct,
            'premium_over_anchor_pct': premium_pct,
            'exit_price_ttm_parent_1x': exit_price_1x,
            'convention_note': 'drawdown 为负表示现价需下跌比例；premium 为正表示现价高出锚价比例。',
        },
        'non_recurring': {
            'deduct_to_parent_pct': _r(deduct_to_parent, 2),
            'non_recurring_share_pct': _r(nr_share, 2),
            'divergence_warn': nr_div_warn,
            'reason': nr_reason,
        },
    }

    # --- 2. 盈利收益率与利差 ---
    def _ey(pe_v):
        return (100.0 / pe_v) if (pe_v is not None and pe_v > 0) else None

    def _pvgo(ey_v):
        return ((1.0 - ey_v / coe) * 100.0) if ey_v is not None else None

    ey_ttm_p = _ey(pe_ttm_p)
    ey_ttm_d = _ey(pe_ttm_d)
    ey_5y_p = _ey(pe_5y_p)
    ey_5y_d = _ey(pe_5y_d)
    div_yield = _num(div.get('dividend_yield_pct'))
    payout_rate = _num(div.get('payout_rate_pct'))

    earnings_yield_and_spread = {
        'status': 'ok' if (ey_ttm_p is not None and ey_5y_p is not None) else ('partial' if (ey_ttm_p or ey_5y_p) else 'missing'),
        'ey_pct': {
            'ttm_parent': _r(ey_ttm_p, 2), 'ttm_deduct': _r(ey_ttm_d, 2),
            'norm_5y_parent': _r(ey_5y_p, 2), 'norm_5y_deduct': _r(ey_5y_d, 2),
        },
        'spread_vs_rf_pp': {
            'ttm_parent': _r(ey_ttm_p - rf, 2) if ey_ttm_p is not None else None,
            'ttm_deduct': _r(ey_ttm_d - rf, 2) if ey_ttm_d is not None else None,
            'norm_5y_parent': _r(ey_5y_p - rf, 2) if ey_5y_p is not None else None,
            'norm_5y_deduct': _r(ey_5y_d - rf, 2) if ey_5y_d is not None else None,
        },
        'pvgo_share_pct': {
            'ttm_parent': _r(_pvgo(ey_ttm_p), 1),
            'norm_5y_parent': _r(_pvgo(ey_5y_p), 1),
            'norm_5y_deduct': _r(_pvgo(ey_5y_d), 1),
            'formula': '(1 - EY / COE) × 100%',
        },
        'dividend_yield_pct': _r(div_yield, 2),
        'reason': '' if ey_ttm_p is not None else '缺少有效 PE，无法计算盈利收益率',
    }

    # --- 3. 隐含预期（Gordon / 残余收益 P/B 严格 4 分支守卫） ---
    g_ey = (coe - ey_ttm_p) if ey_ttm_p is not None else None
    g_ey_5y = (coe - ey_5y_p) if ey_5y_p is not None else None
    if div_yield is not None and div.get('confirmed', True):
        g_ddm = coe - div_yield
        g_ddm_reason = ''
    else:
        g_ddm = None
        g_ddm_reason = '缺少已确认现金股息率，未计算 DDM 隐含增速'

    roe_s = avg_5y_roe if avg_5y_roe is not None else _pos(ttm_roe)
    self_funded_g = ((1.0 - payout_rate / 100.0) * roe_s) if (payout_rate is not None and 0 <= payout_rate <= 100 and roe_s is not None) else None
    growth_gap = (g_ey - self_funded_g) if (g_ey is not None and self_funded_g is not None) else None

    ri = {
        'status': 'missing',
        'pb_basis': '总市值 / 最新归母净资产（不混用合并权益）',
        'roe_required_zero_growth_pct': None,
        'roe_required_sensitivity': {'8%': None, '10%': None, '12%': None},
        'g_implied_ri_pct': None,
        'roe_s_used_pct': _r(roe_s, 2),
        'value_destruction_growth_warning': False,
        'note': '',
        'reason': '',
    }
    if pb_parent is not None:
        ri['roe_required_zero_growth_pct'] = _r(pb_parent * coe, 2)
        ri['roe_required_sensitivity'] = {
            '8%': _r(pb_parent * 8.0, 2),
            '10%': _r(pb_parent * 10.0, 2),
            '12%': _r(pb_parent * 12.0, 2),
        }
        if roe_s is None:
            ri['status'] = 'missing'
            ri['reason'] = '缺少稳定 ROE 参考值，无法反推残余收益隐含增速'
        elif abs(pb_parent - 1.0) < 0.02:
            ri['status'] = 'pb_near_unity'
            ri['note'] = 'P/B 接近 1.0x（奇点区间），无法唯一反推永续增速 g。'
        elif pb_parent < 1.0 and roe_s > coe:
            ri['status'] = 'regime_mismatch_low_pb'
            ri['note'] = 'P/B < 1 且 ROE 高于要求回报率：市场定价的不是高增长，而是 ROE 将跌破 COE 或存在资产真实性/减值折价。'
        elif pb_parent > 1.0 and roe_s < coe:
            ri['status'] = 'regime_mismatch_high_pb'
            ri['note'] = 'P/B > 1 但 ROE 低于要求回报率：市场定价的是 ROE 将大幅修复超越 COE，或包含并购/清算/主题溢价。'
        else:
            raw_g = (pb_parent * coe - roe_s) / (pb_parent - 1.0)
            if pb_parent < 1.0 and roe_s < coe:
                ri['value_destruction_growth_warning'] = True
                ri['note'] = '警告：ROE 低于要求回报率时，正增长反而毁灭股东价值。'
            if -30.0 <= raw_g < coe - 0.5:
                ri['status'] = 'ok'
                ri['g_implied_ri_pct'] = _r(raw_g, 2)
                if not ri['note']:
                    ri['note'] = f'维持当前 {roe_s:.1f}% ROE 与 {coe:.1f}% 要求回报率时，当前 P/B 隐含永续增速约 {raw_g:.2f}%。'
            else:
                ri['status'] = 'ok'
                ri['g_implied_ri_pct'] = None
                ri['reason'] = f'反推增速 {raw_g:.1f}% 超出稳定模型合理区间 [-30%, COE-0.5%]，未输出失真数值。'
    else:
        ri['reason'] = '缺少归母净资产，无法计算残余收益 P/B 模型'

    implied_expectations = {
        'status': 'ok' if (g_ey is not None and ri['status'] != 'missing') else ('partial' if g_ey is not None else 'missing'),
        'g_implied_ey_pct': _r(g_ey, 2),
        'g_implied_ey_5y_parent_pct': _r(g_ey_5y, 2),
        'g_implied_ddm_pct': _r(g_ddm, 2),
        'g_implied_ddm_reason': g_ddm_reason,
        'self_funded_growth_pct': _r(self_funded_g, 2),
        'growth_funding_gap_pp': _r(growth_gap, 2),
        'residual_income': ri,
    }

    # --- 4. 机构级压力测试（净利率回归 + 剔除峰 2 年 + 股权规模匹配） ---
    m_5y_pooled = (sum(profits) / sum(revenues) * 100.0) if (p_ok5 and r_ok5) else None
    m_5y_simple = None
    if p_ok5 and r_ok5 and all(rv > 0 for rv in revenues):
        m_5y_simple = mean(pf / rv * 100.0 for pf, rv in zip(profits, revenues))
    m_5y_min = None
    if p_ok5 and r_ok5 and all(rv > 0 for rv in revenues):
        m_5y_min = min(pf / rv * 100.0 for pf, rv in zip(profits, revenues))
    m_5y_deduct_pooled = (sum(deducts) / sum(revenues) * 100.0) if (d_ok5 and r_ok5) else None
    m_ttm = (ttm_profit / ttm_rev * 100.0) if (ttm_profit is not None and ttm_rev is not None and ttm_rev > 0) else _num(src.get('margin_ttm_pct'))
    m_exp_pp = (m_ttm - m_5y_pooled) if (m_ttm is not None and m_5y_pooled is not None) else None

    def _stress_pair(profit_est, roe_denom=avg_5y_roe):
        if mcap is None or profit_est is None or profit_est <= 0:
            return None, None
        spe = mcap / profit_est
        spr = (spe / roe_denom) if (roe_denom is not None and roe_denom >= 0.1) else None
        return spe, spr

    p_mean_m = (ttm_rev * m_5y_pooled / 100.0) if (ttm_rev is not None and ttm_rev > 0 and m_5y_pooled is not None) else None
    p_min_m = (ttm_rev * m_5y_min / 100.0) if (ttm_rev is not None and ttm_rev > 0 and m_5y_min is not None) else None
    p_ded_m = (ttm_rev * m_5y_deduct_pooled / 100.0) if (ttm_rev is not None and ttm_rev > 0 and m_5y_deduct_pooled is not None) else None
    spe_mean, spr_mean = _stress_pair(p_mean_m)
    spe_min, spr_min = _stress_pair(p_min_m)
    spe_ded_m, spr_ded_m = _stress_pair(p_ded_m)
    hit_to_mean = ((p_mean_m / ttm_profit - 1.0) * 100.0) if (p_mean_m is not None and ttm_profit is not None and ttm_profit > 0) else None
    m_adj_roe = (avg_5y_roe * (m_5y_pooled / m_ttm)) if (avg_5y_roe is not None and m_5y_pooled is not None and m_ttm is not None and m_ttm > 0 and m_5y_pooled > 0) else None
    spr_double = (spe_mean / m_adj_roe) if (spe_mean is not None and m_adj_roe is not None and m_adj_roe >= 0.1 and m_exp_pp is not None and m_exp_pp > 0) else None

    margin_reversion = {
        'basis': '固定 TTM 营收，主压力 PR 分母固定为 5 年均 ROE（避免双重扣减）',
        'margin_ttm_pct': _r(m_ttm, 2),
        'margin_5y_pooled_pct': _r(m_5y_pooled, 2),
        'margin_5y_simple_pct': _r(m_5y_simple, 2),
        'margin_5y_min_pct': _r(m_5y_min, 2),
        'margin_5y_deduct_pooled_pct': _r(m_5y_deduct_pooled, 2),
        'margin_expansion_pp_pooled': _r(m_exp_pp, 2),
        'norm_profit_at_mean_margin_yi': _yi(p_mean_m),
        'stressed_pe_mean': _r(spe_mean, 2),
        'stressed_pr_mean_vs_5y_roe': _r(spr_mean, 4),
        'norm_profit_at_min_margin_yi': _yi(p_min_m),
        'stressed_pe_min': _r(spe_min, 2),
        'stressed_pr_min_vs_5y_roe': _r(spr_min, 4),
        'norm_profit_at_deduct_mean_yi': _yi(p_ded_m),
        'stressed_pe_deduct_mean': _r(spe_ded_m, 2),
        'stressed_pr_deduct_mean_vs_5y_roe': _r(spr_ded_m, 4),
        'profit_hit_to_mean_pct': _r(hit_to_mean, 1),
        'margin_adjusted_roe_pct': _r(m_adj_roe, 2),
        'stressed_pr_double_hit_upper_bound': _r(spr_double, 4),
        'reason': '' if spr_mean is not None else '缺少 TTM 营收或连续 5 年营收/利润，暂不计算净利率回归压力测试',
    }

    # 剔除最高 2 年压力测试
    ex2 = {
        'basis': '剔除 5 年归母利润最高 2 年，取其余 3 年均值',
        'kept_years': [], 'dropped_peak_years': [],
        'ex_top2_parent_yi': None, 'ex_top2_parent_pe': None,
        'ex_top2_parent_pr_vs_5y_roe': None,
        'ex_top2_parent_pr_strict_bottom3_roe': None,
        'ex_top2_deduct_yi': None, 'ex_top2_deduct_pe': None,
        'ex_top2_deduct_pr_vs_5y_roe': None,
        'drop_vs_ttm_pct': None,
        'top2_share_pct': None,
        'peak2_in_recent2': None,
        'reason': '',
    }
    if p_ok5:
        idx_sorted = sorted(range(5), key=lambda i: (profits[i], i))
        drop_idx = set(idx_sorted[-2:])
        kept_idx = [i for i in range(5) if i not in drop_idx]
        ex2['kept_years'] = [five_periods[i][:4] for i in kept_idx]
        ex2['dropped_peak_years'] = [five_periods[i][:4] for i in sorted(drop_idx)]
        p_ex2 = mean(profits[i] for i in kept_idx)
        ex2['ex_top2_parent_yi'] = _yi(p_ex2)
        pe_ex2, pr_ex2 = _stress_pair(p_ex2)
        ex2['ex_top2_parent_pe'] = _r(pe_ex2, 2)
        ex2['ex_top2_parent_pr_vs_5y_roe'] = _r(pr_ex2, 4)
        if roe_ok5:
            b3_roe = mean(roes[i] for i in kept_idx)
            _, pr_b3 = _stress_pair(p_ex2, b3_roe)
            ex2['ex_top2_parent_pr_strict_bottom3_roe'] = _r(pr_b3, 4)
        if d_ok5:
            d_sorted = sorted(range(5), key=lambda i: (deducts[i], i))
            d_drop = set(d_sorted[-2:])
            d_ex2 = mean(deducts[i] for i in range(5) if i not in d_drop)
            ex2['ex_top2_deduct_yi'] = _yi(d_ex2)
            pe_dex2, pr_dex2 = _stress_pair(d_ex2)
            ex2['ex_top2_deduct_pe'] = _r(pe_dex2, 2)
            ex2['ex_top2_deduct_pr_vs_5y_roe'] = _r(pr_dex2, 4)
        if ttm_profit is not None and ttm_profit > 0:
            ex2['drop_vs_ttm_pct'] = _r((p_ex2 / ttm_profit - 1.0) * 100.0, 1)
        p_sum = sum(profits)
        if p_sum > 0:
            ex2['top2_share_pct'] = _r(sum(profits[i] for i in drop_idx) / p_sum * 100.0, 2)
        second_max = sorted(profits)[-2]
        ex2['peak2_in_recent2'] = bool(drop_idx == {3, 4} or all(p >= second_max - 1e-6 for p in profits[-2:]))
    else:
        ex2['reason'] = '缺少连续 5 年归母利润，未计算剔除峰 2 年压力测试'

    # 股权规模归一化（区分稳态复利成长 5Y 滞后 vs 景气顶 / 定增稀释）
    norm_p_eq = (ttm_parent_eq * avg_5y_roe / 100.0) if (ttm_parent_eq is not None and avg_5y_roe is not None and avg_5y_roe > 0) else None
    ttm_to_eq_norm = (ttm_profit / norm_p_eq) if (ttm_profit is not None and norm_p_eq is not None and norm_p_eq > 0) else None
    eq_5y_mult = None
    first_peq = _pos(peqs[0]) if peqs else None
    if ttm_parent_eq is not None and first_peq is not None:
        eq_5y_mult = ttm_parent_eq / first_peq
    growth_lag_hint = None
    eq_interp = ''
    if ttm_to_eq_norm is not None:
        if ttm_to_eq_norm >= 1.25:
            eq_interp = 'TTM 利润高于当前归母净资产×5Y 均 ROE 常态值 ≥25%，需警惕景气高位或一次性脉冲。'
        elif ttm_to_eq_norm <= 0.75:
            eq_interp = 'TTM 利润低于当前归母净资产×5Y 均 ROE 常态值 ≥25%，可能处于景气低谷、刚完成融资扩股稀释或基本面走弱。'
        elif eq_5y_mult is not None and eq_5y_mult >= 1.5 and 0.85 <= ttm_to_eq_norm <= 1.15:
            growth_lag_hint = '稳态复利成长导致的 5Y 利润滞后'
            eq_interp = '净资产扩张 ≥1.5 倍且当前利润贴合股权常态值，5 年平均利润低估了当期盈利基座。'
        else:
            eq_interp = 'TTM 利润与当前股权规模×5Y 均 ROE 基本匹配。'
    eq_diag = {
        'norm_profit_by_equity_yi': _yi(norm_p_eq),
        'ttm_to_equity_norm_ratio': _r(ttm_to_eq_norm, 2),
        'equity_5y_multiple': _r(eq_5y_mult, 2),
        'growth_lag_hint': growth_lag_hint,
        'interpretation': eq_interp,
    }

    core_stress_cands = [v for v in (spr_mean, ex2['ex_top2_parent_pr_vs_5y_roe'], pr_5y_d) if v is not None]
    ext_stress_cands = [v for v in (spr_min, spr_double, ex2['ex_top2_parent_pr_strict_bottom3_roe'], ex2['ex_top2_deduct_pr_vs_5y_roe']) if v is not None]
    worst_core = max(core_stress_cands) if core_stress_cands else None
    extreme_stress = max(ext_stress_cands + core_stress_cands) if (ext_stress_cands or core_stress_cands) else None

    stress_tests = {
        'status': 'ok' if (spr_mean is not None and ex2['ex_top2_parent_pr_vs_5y_roe'] is not None) else ('partial' if core_stress_cands else 'missing'),
        'margin_reversion': margin_reversion,
        'ex_top2_peak_years': ex2,
        'equity_scale_diagnostic': eq_diag,
        'worst_core_stress_pr': _r(worst_core, 4),
        'extreme_stress_pr': _r(extreme_stress, 4),
    }

    # --- 5. 市赚率（PR）理论边界与二次方放大审计 ---
    if avg_5y_roe is None:
        roe_band = 'missing'
    elif avg_5y_roe < 8.0:
        roe_band = 'too_low'
    elif avg_5y_roe <= 30.0:
        roe_band = 'sweet_spot_8_30'
    elif avg_5y_roe <= 50.0:
        roe_band = 'high_30_50'
    else:
        roe_band = 'extreme_gt50'

    tgt_pe = (tgt_pr * avg_5y_roe) if (avg_5y_roe is not None and avg_5y_roe > 0) else None
    tgt_ey = (100.0 / tgt_pe) if (tgt_pe is not None and tgt_pe > 0) else None
    tgt_pvgo = ((1.0 - tgt_ey / coe) * 100.0) if tgt_ey is not None else None

    avg_assets = ((ttm_assets + ttm_assets_start) / 2.0) if (ttm_assets is not None and ttm_assets_start is not None) else ttm_assets
    roa_basis = '平均总资产' if (ttm_assets is not None and ttm_assets_start is not None) else ('期末总资产近似' if ttm_assets is not None else 'missing')
    parent_roa = (ttm_profit / avg_assets * 100.0) if (ttm_profit is not None and avg_assets is not None and avg_assets > 0) else None
    em_parent = (ttm_assets / ttm_parent_eq) if (ttm_assets is not None and ttm_parent_eq is not None) else None
    em_group = (ttm_assets / ttm_equity) if (ttm_assets is not None and ttm_equity is not None) else None
    pr_levered_warn = bool(em_parent is not None and em_parent >= 2.5) if em_parent is not None else None

    inc_roe_3y = _num(src.get('incremental_roe_3y_pct'))
    reinv_flag = None
    reinv_reason = ''
    if inc_roe_3y is not None and avg_5y_roe is not None:
        if payout_rate is not None and payout_rate < 30.0 and inc_roe_3y < min(coe, avg_5y_roe * 0.6):
            reinv_flag = '低分红+近3年增量ROE走弱（警惕再投资稀释）'
    else:
        reinv_reason = '缺少 3 年增量 ROE 或 5Y 均 ROE，未评估再投资风险'

    pr_boundary_audit = {
        'quadratic_trap_note': '即期 PR = TTM PE ÷ 五年平均 ROE 百分数。市值与历史 ROE 固定时，利润翻倍使 PR 减半。',
        'roe_band': roe_band,
        'at_target_pr': {
            'pe': _r(tgt_pe, 2),
            'ey_pct': _r(tgt_ey, 2),
            'pvgo_share_pct': _r(tgt_pvgo, 1),
            'note': 'ROE=20% 为 PR=0.5 零增长黄金锚点；ROE=40% 时即便 PR=0.5 仍有一半市值在赌未来增长。',
        },
        'roe_decomposition': {
            'ttm_roe_pct': _r(ttm_roe, 2),
            'parent_roa_pct': _r(parent_roa, 2),
            'roa_basis': roa_basis,
            'equity_multiplier_parent': _r(em_parent, 2),
            'equity_multiplier_group': _r(em_group, 2),
            'pr_levered_warning': pr_levered_warn,
        },
        'retention_check': {
            'payout_rate_pct': _r(payout_rate, 2),
            'incremental_roe_3y_pct': _r(inc_roe_3y, 2),
            'reinvestment_risk_flag': reinv_flag,
            'reason': reinv_reason,
        },
    }

    # --- 6. 会计完整性与排雷核验 ---
    cash = _num(ttm.get('money_cap'))
    idb = _num(ttm.get('interest_debt'))
    short_idb = _num(ttm.get('short_interest_debt'))

    dual_high = {
        'status': 'missing',
        'cash_to_assets_pct': None, 'interest_debt_to_assets_pct': None,
        'net_cash_yi': None, 'net_cash_to_mcap_pct': None, 'short_debt_to_cash': None,
        'restricted_cash_caveat': '账面货币资金未扣除受限资金（保证金/冻结款/财务公司存款），须核对附注受限明细及存贷利率差。',
        'reason': '',
    }
    if cash is not None and idb is not None and ttm_assets is not None:
        c2a = cash / ttm_assets * 100.0
        d2a = idb / ttm_assets * 100.0
        net_cash = cash - idb
        dual_high.update({
            'cash_to_assets_pct': _r(c2a, 2),
            'interest_debt_to_assets_pct': _r(d2a, 2),
            'net_cash_yi': _yi(net_cash),
            'net_cash_to_mcap_pct': _r(net_cash / mcap * 100.0, 2) if mcap is not None else None,
            'short_debt_to_cash': _r(short_idb / cash, 2) if (short_idb is not None and cash > 0) else None,
            'status': 'warn' if (c2a >= 20.0 and d2a >= 15.0) else ('watch' if (c2a >= 15.0 and d2a >= 10.0) else 'ok'),
        })
    else:
        dual_high['reason'] = '缺少货币资金或有息负债明细，暂无法执行存贷双高核验'
        gap('ttm.money_cap / interest_debt', '无法执行存贷双高与净现金核验')

    total_debt_ratio = (ttm_liab / ttm_assets * 100.0) if (ttm_liab is not None and ttm_assets is not None and ttm_liab >= 0) else None
    idb_ratio = (idb / ttm_assets * 100.0) if (idb is not None and ttm_assets is not None and idb >= 0) else _num(src.get('interest_debt_ratio_pct'))
    op_liab_ratio = (total_debt_ratio - idb_ratio) if (total_debt_ratio is not None and idb_ratio is not None and total_debt_ratio >= idb_ratio) else None
    if idb_ratio is None:
        lev_type = '待补'
    elif idb_ratio < 10.0:
        lev_type = '低有息负债'
    elif op_liab_ratio is not None and op_liab_ratio > idb_ratio:
        lev_type = '经营浮存主导'
    else:
        lev_type = '有息负债主导'
    debt_structure = {
        'status': 'ok' if total_debt_ratio is not None else 'missing',
        'total_debt_ratio_pct': _r(total_debt_ratio, 2),
        'interest_debt_ratio_pct': _r(idb_ratio, 2),
        'operating_liab_ratio_pct': _r(op_liab_ratio, 2),
        'leverage_type': lev_type,
        'reason': '' if total_debt_ratio is not None else '缺少总资产或总负债',
    }

    # 少数股东权益/利润口径错位（零新增 API 立即可用！）
    min_eq_share = None
    min_warn = None
    parent_prof_share = None
    if ttm_equity is not None and ttm_parent_eq is not None and ttm_equity >= ttm_parent_eq:
        min_eq_share = (ttm_equity - ttm_parent_eq) / ttm_equity * 100.0
        min_warn = bool(min_eq_share >= 20.0)
    np_cons = _num(ttm.get('net_profit_consolidated'))
    if np_cons is not None and np_cons > 0 and ttm_profit is not None:
        parent_prof_share = ttm_profit / np_cons * 100.0
    minority_leakage = {
        'status': 'missing' if min_eq_share is None else ('warn' if min_warn else 'ok'),
        'minority_equity_share_pct': _r(min_eq_share, 2),
        'parent_profit_share_pct': _r(parent_prof_share, 2),
        'cash_ratio_distortion_warning': ('少数股东权益占比 ≥20%，合并 OCF / 归母净利 与应计利润存在系统性美化风险。' if min_warn else None),
        'note': '合并 OCF/合并总资产 与 归母净利 口径错位；少数股东占比 ≥ 20% 时净现比与应计利润可能被放大。',
    }

    # 借钱分红检查
    cash_div = _num(div.get('cash_dividend'))
    fcf_same_fy = _num(div.get('fcf_same_fy'))
    borrow_div = None
    fcf_to_div = None
    div_fcf_reason = ''
    if cash_div is not None and cash_div > 0 and fcf_same_fy is not None:
        fcf_to_div = fcf_same_fy / cash_div
        borrow_div = bool(fcf_same_fy < cash_div)
    else:
        div_fcf_reason = '缺少同财年已实施现金分红或自由现金流（FCF），未核验是否借钱分红'
    dividend_fcf_coverage = {
        'status': 'missing' if borrow_div is None else ('warn' if borrow_div else 'ok'),
        'fiscal_year': div.get('fiscal_year'),
        'fcf_to_dividend': _r(fcf_to_div, 2),
        'borrow_to_pay_div_flag': borrow_div,
        'buyback_included': False,
        'reason': div_fcf_reason,
    }

    # 净盈余稀释核验（Δ归母净资产 / Σ归母净利润）
    dil_status = 'missing'
    delta_peq = None
    sum_p5 = sum(profits[1:]) if p_ok5 else None
    excess_ratio = None
    if p_ok5 and sum_p5 is not None and sum_p5 > 0 and _pos(peqs[0]) is not None and _pos(peqs[-1]) is not None:
        delta_peq = peqs[-1] - peqs[0]
        excess_ratio = delta_peq / sum_p5
        if excess_ratio > 1.15:
            dil_status = 'possible_dilution'
        elif excess_ratio < 0.0:
            dil_status = 'high_return_or_writeoff'
        else:
            dil_status = 'ok'
    dilution_clean_surplus = {
        'status': dil_status,
        'delta_parent_equity_4y_yi': _yi(delta_peq),
        'sum_profit_4y_yi': _yi(sum_p5),
        'excess_ratio': _r(excess_ratio, 2),
        'note': 'Δ归母净资产 / Σ归母净利润 > 1.15 提示可能存在定增/配股/转债转股/OCI 增厚（抗拆股干扰）。',
    }

    # 营运资金增速背离（Δ应收% - Δ营收%、Δ存货% - Δ营收%）
    wc_gap_rec = None
    wc_gap_inv = None
    wc_status = 'missing'
    wc_reason = ''
    rev_cur = ttm_rev
    rev_prev = _num(ttm.get('revenue_prior_yoy'))
    if rev_cur is not None and rev_prev is not None and rev_prev >= _OPERATING_BASE_MIN:
        rev_yoy = (rev_cur / rev_prev - 1.0) * 100.0
        rec_cur, rec_prev = _num(ttm.get('receivables')), _num(ttm.get('receivables_prior_yoy'))
        inv_cur, inv_prev = _num(ttm.get('inventory')), _num(ttm.get('inventory_prior_yoy'))
        if rec_cur is not None and rec_prev is not None and rec_prev >= max(_OPERATING_BASE_MIN, rev_prev * 0.05):
            wc_gap_rec = (rec_cur / rec_prev - 1.0) * 100.0 - rev_yoy
        if inv_cur is not None and inv_prev is not None and inv_prev >= max(_OPERATING_BASE_MIN, rev_prev * 0.05):
            wc_gap_inv = (inv_cur / inv_prev - 1.0) * 100.0 - rev_yoy
        if wc_gap_rec is not None or wc_gap_inv is not None:
            wc_status = 'warn' if ((wc_gap_rec is not None and wc_gap_rec >= 15.0) or (wc_gap_inv is not None and wc_gap_inv >= 15.0)) else 'ok'
        else:
            wc_reason = '缺少达到基期门槛（≥100 万且 ≥5% 营收）的应收/存货同比数据'
    else:
        wc_reason = '缺少营收同比基期数据，暂不计算营运资金增速背离'
    wc_growth_divergence = {
        'status': wc_status,
        'rec_vs_rev_gap_pp': _r(wc_gap_rec, 2),
        'inv_vs_rev_gap_pp': _r(wc_gap_inv, 2),
        'reason': wc_reason,
    }

    # 资本开支与 5Y FCF
    valid_fcf_pairs = []
    for o, cp in zip(ocfs, capexes):
        if o is not None and cp is not None and cp >= 0:
            valid_fcf_pairs.append((o, cp))
    fcf_5y_ratio = None
    capex_to_ocf_5y = None
    if consecutive_5y and len(valid_fcf_pairs) == 5 and p_ok5 and sum(profits) > 0:
        sum_ocf = sum(o for o, _ in valid_fcf_pairs)
        sum_capex = sum(cp for _, cp in valid_fcf_pairs)
        fcf_5y_ratio = (sum_ocf - sum_capex) / sum(profits)
        if sum_ocf > 0:
            capex_to_ocf_5y = sum_capex / sum_ocf * 100.0
    elif _num(src.get('fcf_5y_ratio')) is not None:
        fcf_5y_ratio = _num(src.get('fcf_5y_ratio'))
    capex_intensity = {
        'status': 'ok' if fcf_5y_ratio is not None else 'missing',
        'capex_to_ocf_5y_pct': _r(capex_to_ocf_5y, 1),
        'fcf_5y_ratio': _r(fcf_5y_ratio, 2),
        'ifrs16_caveat': 'CAS 21 下租赁本金偿还列示于筹资现金流，可能高估零售/连锁/航空/港口 OCF 与 FCF。',
    }
    if fcf_5y_ratio is None:
        gap('annual.capex', '缺少资本开支明细，无法核算 5 年自由现金流转化率')

    req_period = _required_report_period(eff_asof)
    actual_period = str(src.get('report_date') or ttm_period or '')[:10] or None
    if not req_period or not actual_period:
        fresh_status = 'missing'
    elif actual_period >= req_period:
        fresh_status = 'ok'
    else:
        fresh_status = 'stale'

    integrity_checks = {
        'dual_high_cash_debt': dual_high,
        'debt_structure': debt_structure,
        'minority_leakage': minority_leakage,
        'dividend_fcf_coverage': dividend_fcf_coverage,
        'dilution_clean_surplus': dilution_clean_surplus,
        'wc_growth_divergence': wc_growth_divergence,
        'capex_intensity': capex_intensity,
        'data_freshness': {'status': fresh_status, 'required_period': req_period, 'actual_period': actual_period},
    }

    # --- 7. 六类核心押注分类（严格可证伪谓词） ---
    bets = []

    def _add_bet(bet_id, evidence, statement, failure):
        bets.append({
            'id': bet_id,
            'label': BET_LABELS[bet_id],
            'triggered': True,
            'evidence': evidence,
            'bet_statement': statement,
            'failure_mode': failure,
        })

    # 1) 盈利持续性押注
    ep_ev = []
    if m_exp_pp is not None and m_exp_pp >= 3.0:
        ep_ev.append(f'TTM 净利率 {m_ttm:.2f}% 较 5Y 加权均值 {m_5y_pooled:.2f}% 高 +{m_exp_pp:.2f}pp')
    if ttm_to_eq_norm is not None and ttm_to_eq_norm >= 1.25:
        ep_ev.append(f'TTM 利润为归母净资产×5Y 均 ROE 常态值的 {ttm_to_eq_norm:.2f} 倍')
    if pr_ttm_p is not None and ex2['ex_top2_parent_pr_vs_5y_roe'] is not None and pr_ttm_p <= tgt_pr and ex2['ex_top2_parent_pr_vs_5y_roe'] > tgt_pr + 0.05:
        ep_ev.append(f"即期 PR {pr_ttm_p:.2f} ≤ {tgt_pr:g}，但剔除最高 2 年后升至 {ex2['ex_top2_parent_pr_vs_5y_roe']:.2f}")
    if ex2['peak2_in_recent2'] and ex2['top2_share_pct'] is not None and ex2['top2_share_pct'] >= 50.0:
        ep_ev.append(f"盈利峰值集中在近 2 年且最高 2 年占比达 {ex2['top2_share_pct']:.1f}%")
    if ttm_roe is not None and avg_5y_roe is not None and ttm_roe - avg_5y_roe >= 5.0:
        ep_ev.append(f'TTM ROE {ttm_roe:.2f}% 较 5Y 均值 {avg_5y_roe:.2f}% 高 +{ttm_roe - avg_5y_roe:.2f}pp')
    if ep_ev:
        _add_bet(
            'earnings_persistence', ep_ev,
            '买入实质在赌当前高景气/高利润率并非周期脉冲，而是可维持的新中枢。',
            '一旦利润率或景气度回归 5 年均值，将面临盈利与估值双杀。',
        )

    # 2) 均值回归 / 困境修复押注
    mr_ev = []
    if ttm_to_eq_norm is not None and ttm_to_eq_norm <= 0.75:
        mr_ev.append(f'TTM 利润仅为当前股权×5Y 均 ROE 常态值的 {ttm_to_eq_norm:.2f} 倍')
    if m_exp_pp is not None and m_exp_pp <= -3.0:
        mr_ev.append(f'TTM 净利率 {m_ttm:.2f}% 较 5Y 加权均值 {m_5y_pooled:.2f}% 低 {m_exp_pp:.2f}pp')
    if lq.get('sharp_drop_warn'):
        mr_ev.append('最新单季出现亏损或归母/扣非同比骤降（≤ −30%）')
    if ttm_roe is not None and avg_5y_roe is not None and ttm_roe <= avg_5y_roe - 5.0:
        mr_ev.append(f'TTM ROE {ttm_roe:.2f}% 低于 5Y 均值 {avg_5y_roe:.2f}% 达 {avg_5y_roe - ttm_roe:.2f}pp')
    roe_dd = _num(src.get('roe_drawdown_pct'))
    if roe_dd is not None and roe_dd <= -25.0:
        mr_ev.append(f'年报 ROE 较 5 年高点回撤 {roe_dd:.1f}%')
    if mr_ev:
        _add_bet(
            'mean_reversion_turnaround', mr_ev,
            '买入实质在赌当前业绩低谷是暂时性的，未来盈利能力会向历史中枢修复。',
            '若行业竞争格局或技术替代导致 ROE 永久性下台阶，低 PE 将演变为价值陷阱。',
        )

    # 3) 真实主业核验押注
    ce_ev = []
    if nr_share is not None and abs(nr_share) > 20.0:
        ce_ev.append(f'TTM 非经常性损益占归母净利达 {nr_share:.1f}%')
    if pr_ttm_p is not None and pr_ttm_d is not None and pr_ttm_p <= tgt_pr and pr_ttm_d > tgt_pr + 0.05:
        ce_ev.append(f'含非经 PR {pr_ttm_p:.2f} ≤ {tgt_pr:g}，但扣非 PR {pr_ttm_d:.2f} 未达标')
    if pr_5y_p is not None and pr_5y_d is not None and abs(pr_5y_d - pr_5y_p) >= 0.10:
        ce_ev.append(f'5Y 扣非 PR {pr_5y_d:.2f} 与归母 PR {pr_5y_p:.2f} 相差 {abs(pr_5y_d - pr_5y_p):.2f}')
    if ce_ev:
        _add_bet(
            'core_earnings_verification', ce_ev,
            '买入实质在赌非经常性损益或口径差异之外，核心主业盈利足够扎实。',
            '若政府补助/投资收益/处置收益退潮，真实估值将明显高于表面市赚率。',
        )

    # 4) 资本效率与资产负债押注
    cb_ev = []
    if avg_5y_roe is not None and avg_5y_roe > 30.0:
        cb_ev.append(f'5Y 平均 ROE 达 {avg_5y_roe:.2f}% (>30%)，需检验超高回报护城河可持续性')
    if ttm_roe is not None and ttm_roe > 30.0 and not any('5Y 平均 ROE' in e for e in cb_ev):
        cb_ev.append(f'TTM ROE 达 {ttm_roe:.2f}% (>30%)')
    if em_parent is not None and em_parent >= 2.5:
        cb_ev.append(f'归母权益乘数 {em_parent:.2f}x（≥2.5x），杠杆显著放大 ROE')
    if idb_ratio is not None and idb_ratio >= 25.0:
        cb_ev.append(f'有息负债占总资产 {idb_ratio:.2f}%（≥25%）')
    if dual_high['status'] == 'warn':
        cb_ev.append(f"存贷双高预警：货币资金 {dual_high['cash_to_assets_pct']:.1f}% / 有息负债 {dual_high['interest_debt_to_assets_pct']:.1f}%")
    if dil_status == 'possible_dilution':
        cb_ev.append(f'4Y 净资产增量 / 利润总和 = {excess_ratio:.2f}x (>1.15x)，存在融资稀释可能')
    if borrow_div is True:
        cb_ev.append(f'FCF/现金分红 = {fcf_to_div:.2f}x (<1x)，当年自由现金流未覆盖分红')
    if cb_ev:
        _add_bet(
            'capital_efficiency_balance_sheet', cb_ev,
            '买入实质在赌高资本回报能抵御竞争稀释，或高杠杆/高分红/资金结构经得起附注审计。',
            '若超高 ROE 向社会均值回归、发生融资摊薄或偿债压力上升，估值锚会迅速下移。',
        )

    # 5) 现金回报 / 高息防御押注（若借钱分红，则绝不赋予正面现金回报标签）
    cr_ev = []
    if fcf_5y_ratio is not None and fcf_5y_ratio >= 0.8 and borrow_div is False and div.get('confirmed') is True:
        if div_yield is not None and div_yield >= rf + 2.0:
            cr_ev.append(f'股息率 {div_yield:.2f}%（较参考无风险基准 +{div_yield - rf:.2f}pp），且 5Y FCF/利润 {fcf_5y_ratio:.2f}')
        elif payout_rate is not None and payout_rate >= 50.0:
            cr_ev.append(f'股利支付率 {payout_rate:.1f}%（≥50%），且 5Y FCF/利润 {fcf_5y_ratio:.2f}')
    if cr_ev:
        _add_bet(
            'cash_return_dividend', cr_ev,
            '买入实质在赌公司持续产出真实现金流并按高比例返还股东，赚取现金回报与安全边际。',
            '若资本开支突然膨胀、现金流恶化或削减分红，高息防御逻辑随之失效。',
        )

    # 6) 稳态复利低估值押注（仅在无任何风险/波动/脉冲触发时启用）
    if not bets:
        if consecutive_5y and (all_5y_roe_ge_8 is True) and worst_core is not None and val_ok_count == 4 and len(core_stress_cands) == 3 and pr_ttm_p <= tgt_pr and worst_core <= tgt_pr * 1.3 and not lq.get('sharp_drop_warn'):
            sc_ev = [
                f'连续 5 年年报 ROE 均 ≥8%（均值 {avg_5y_roe:.2f}%）',
                f'最严核心压力 PR 为 {worst_core:.2f}（≤ {tgt_pr * 1.3:.2f}），未见利润率脉冲或高峰依赖',
            ]
            if fcf_5y_ratio is None or idb_ratio is None:
                sc_ev.append('提示：当前暂缺 FCF 或有息负债明细，需补核现金流与负债结构')
            _add_bet(
                'steady_compounder_low_val', sc_ev,
                '买入实质在赌公司延续稳态盈利与合理再投资，市场当前并未要求激进增长。',
                '若出现无征兆护城河受损、净利率趋势性下滑或治理/资本配置失误，稳态假设将被打破。',
            )
        elif pr_ttm_p is None and pr_5y_p is None:
            _add_bet(
                'insufficient_data',
                ['缺少有效市值、利润或连续 5 年 ROE 数据'],
                '当前关键财务字段不全，无法识别定价背后的核心押注。',
                '切勿在数据缺失状态下凭单一倍数下结论。',
            )
        else:
            _add_bet('unclassified', ['未满足稳态及压力估值条件'], '现有证据不足以确认稳态低估。', '核对五年盈利与压力情景。')

    primary_id = bets[0]['id']
    secondary_ids = [b['id'] for b in bets[1:]]
    if primary_id == 'insufficient_data':
        plain_zh = '当前关键财报或估值字段不足，无法客观拆解买入隐含的核心押注，请先补全数据。'
    else:
        plain_zh = f"主押注为「{BET_LABELS[primary_id]}」：{bets[0]['bet_statement']}"
        if secondary_ids:
            sec_names = '、'.join(BET_LABELS[i] for i in secondary_ids[:2])
            plain_zh += f'（兼带：{sec_names}）'

    core_bets = {
        'primary_bet': primary_id,
        'primary_label': BET_LABELS[primary_id],
        'secondary_bets': secondary_ids,
        'bets': bets,
        'bet_summary_plain_zh': plain_zh,
    }

    # --- 8. 可量化证伪触发条件（最多 5 条，最关键排前） ---
    triggers = []
    if m_5y_pooled is not None and m_ttm is not None:
        thresh = m_5y_pooled - (0.0 if (m_exp_pp or 0) >= 2.0 else 3.0)
        triggers.append({
            'dimension': 'margin_reversion',
            'trigger': f'TTM 归母净利率跌破 {thresh:.2f}%' + ('（5Y 加权均值）' if (m_exp_pp or 0) >= 2.0 else '（5Y 均值 −3pp）'),
            'current_value': f'{m_ttm:.2f}%',
            'consequence': (f'按固定营收回归均值时，压力 PE {spr_mean and spe_mean:.2f}x、压力 PR {spr_mean:.2f}' if (spe_mean is not None and spr_mean is not None) else '盈利质量与安全边际同步下修'),
            'measurable': True,
        })
    if pr_ttm_p is not None and avg_5y_roe is not None:
        triggers.append({
            'dimension': 'valuation_exit',
            'trigger': f'市赚率（TTM 归母）升破 {ext_pr:.2f}（对应参考退出价 {exit_price_1x:.2f} 元）' if exit_price_1x is not None else f'市赚率升破 {ext_pr:.2f}',
            'current_value': f'{pr_ttm_p:.4f}',
            'consequence': '估值由低估安全边际区进入兑现纪律区（隐含增长要求显著抬升）',
            'measurable': True,
        })
    if avg_5y_roe is not None and pb_parent is not None and ri['roe_required_zero_growth_pct'] is not None:
        req_roe = ri['roe_required_zero_growth_pct']
        triggers.append({
            'dimension': 'roe_floor', 'scenario': True,
            'trigger': f'零增长情景的 ROE 要求 {req_roe:.2f}%（当前 P/B {pb_parent:.2f}x × {coe:.0f}% COE 的零增长门槛）',
            'current_value': f'{ttm_roe:.2f}%（TTM）' if ttm_roe is not None else f'{avg_5y_roe:.2f}%（5Y 均）',
            'consequence': '若低于此值，零增长假设无法解释现价，需核验增长和回报率假设',
            'measurable': True,
        })
    if ex2['ex_top2_parent_pr_vs_5y_roe'] is not None and ex2['ex_top2_parent_pr_vs_5y_roe'] > tgt_pr:
        triggers.append({
            'dimension': 'peak_dependency',
            'trigger': '年度归母利润回落至剔除最高 2 年后的常态均值以下',
            'current_value': f"常态均值 {ex2['ex_top2_parent_yi']:.2f} 亿（压力 PR {ex2['ex_top2_parent_pr_vs_5y_roe']:.2f}）",
            'consequence': f"核心逻辑从低估转为超出目标 PR {tgt_pr:g} 的盈利回归风险",
            'measurable': True,
        })
    if dual_high['status'] in ('warn', 'watch'):
        triggers.append({
            'dimension': 'cash_debt_audit',
            'trigger': '附注受限资金比例过高，或利息收入/货币资金明显低于市场存款利率',
            'current_value': f"现金 {dual_high['cash_to_assets_pct']:.1f}% / 有息债 {dual_high['interest_debt_to_assets_pct']:.1f}%",
            'consequence': '存贷双高风险兑现，账面现金无法用于抵扣有息负债',
            'measurable': True,
        })
    if borrow_div is True:
        triggers.append({
            'dimension': 'dividend_sustainability',
            'trigger': '连续 2 年自由现金流低于现金分红总额',
            'current_value': f'FCF/分红 = {fcf_to_div:.2f}x',
            'consequence': '高股息不可持续，存在削减派息或举债分红风险',
            'measurable': True,
        })

    return {
        'version': VERSION,
        'disclaimer': DISCLAIMER,
        'meta': {
            'code': str(src.get('code') or ''),
            'name': str(src.get('name') or ''),
            'industry': str(src.get('industry') or ''),
            'asof': eff_asof,
            'quote_date': src.get('quote_date'),
            'annual_span': annual_span,
            'consecutive_5y': consecutive_5y,
            'ttm_period': ttm_period,
            'is_broad_cycle': src.get('is_broad_cycle'),
            'assumptions': {
                'rf_pct': _r(rf, 2),
                'rf_label': f'参考无风险基准 {rf:.2f}%（非实时 10 年期国债收益率，用户可调）',
                'coe_pct': _r(coe, 2),
                'target_pr': _r(tgt_pr, 4),
                'exit_pr': _r(ext_pr, 4),
                'roe_cap_pct': _r(cap_roe, 2),
            },
        },
        'valuation_matrix': valuation_matrix,
        'earnings_yield_and_spread': earnings_yield_and_spread,
        'implied_expectations': implied_expectations,
        'stress_tests': stress_tests,
        'pr_boundary_audit': pr_boundary_audit,
        'integrity_checks': integrity_checks,
        'core_bets': core_bets,
        'falsification_triggers': triggers[:5],
        'data_gaps': data_gaps,
    }


def _ttm_from_reports(reports, period, field):
    if not isinstance(period, str) or len(period) != 10:
        return None
    by_p = {str(r.get('period'))[:10]: r for r in (reports or ()) if isinstance(r, dict) and r.get('period')}
    if period.endswith('-12-31'):
        return _num((by_p.get(period) or {}).get(field))
    try:
        y = int(period[:4])
    except ValueError:
        return None
    vals = [_num((by_p.get(k) or {}).get(field)) for k in (period, f'{y - 1}-12-31', f'{y - 1}{period[4:]}')]
    return (vals[0] + vals[1] - vals[2]) if all(v is not None for v in vals) else None


def from_self_use_row(row, limits=None, personal_cfg=None):
    """自用版 v2.70 薄适配器：把 row 及其已保存报表转为统一契约（零修改入参）。"""
    row = row if isinstance(row, dict) else {}
    limits = limits or row.get('screen_limits') or {}
    personal_cfg = personal_cfg or row.get('personal_rules') or {}
    financials = list(row.get('financials') or [])
    period_reports = list(row.get('period_reports') or [])
    from roe_diagnosis import quote_day
    from reliability import report_versions
    all_reports = period_reports + financials
    try:
        if row.get('conflicts') or row.get('data_status') in ('冲突','数据冲突'):
            raise ValueError('冲突')
        if all_reports:
            if not all(r.get('ann') for r in all_reports):
                raise ValueError('缺少公告日期')
            all_reports = list(report_versions(all_reports,row.get('asof') or date.today().isoformat()).values())
            financials = [r for r in all_reports if r['period'].endswith('-12-31')]
    except ValueError:
        result = analyze_thesis({'code':row.get('code')}, asof=row.get('asof'))
        result['data_gaps'].insert(0,dict(field='reports',impact='报表冲突或日期缺失，待核验'))
        return result
    by_p = {}
    for r in all_reports:
        if isinstance(r, dict) and r.get('period'):
            by_p.setdefault(str(r['period'])[:10], r)
    latest_period = str(row.get('report_date') or '')[:10] or max(by_p.keys(), default=None)
    latest_rep = by_p.get(latest_period, {}) if latest_period else {}
    prior_period = f'{int(latest_period[:4]) - 1}{latest_period[4:]}' if (latest_period and len(latest_period) == 10 and latest_period[:4].isdigit()) else None
    prior_rep = by_p.get(prior_period, {}) if prior_period else {}

    sus = row.get('sustainability_card') or {}
    cap_item = row.get('capital_metrics') or {}
    payout_hist = cap_item.get('payout') or []
    latest_pay = payout_hist[0] if (payout_hist and isinstance(payout_hist[0], dict)) else {}
    pay_fy = latest_pay.get('year')
    fcf_same_fy = None
    if pay_fy:
        ann_map = {str(r.get('period'))[:4]: r for r in financials if isinstance(r, dict) and r.get('period')}
        fy_rep = ann_map.get(str(pay_fy), {})
        if _num(fy_rep.get('ocf')) is not None and _num(fy_rep.get('capex')) is not None and _num(fy_rep.get('capex')) >= 0:
            fcf_same_fy = float(fy_rep['ocf']) - float(fy_rep['capex'])
    mcap = _pos(row.get('market_cap'))
    cash_div = _num(latest_pay.get('cash') if latest_pay.get('rate') is not None and not latest_pay.get('conflict') else None)
    div_yield = (cash_div / mcap * 100.0) if (cash_div is not None and cash_div > 0 and mcap is not None) else None

    val_ref = row.get('valuation_reference') or {}
    dual_roe = row.get('roe_diagnosis') or {}
    roe_tr = sus.get('roe_trajectory') or {}
    lq = sus.get('latest_quarter_yoy') or {}
    fcf_obs = sus.get('fcf_observation') or {}

    ttm_profit = _ttm_from_reports(all_reports, latest_period, 'profit')
    if ttm_profit is None:
        ttm_profit = _num((row.get('calculation_evidence') or {}).get('TTM归母利润'))
    if ttm_profit is None and _pos(row.get('pe')) and mcap is not None:
        ttm_profit = mcap / float(row['pe'])
    ttm_deduct = _ttm_from_reports(all_reports, latest_period, 'deduct')
    if ttm_deduct is None and _pos(row.get('deduct_pe')) and mcap is not None:
        ttm_deduct = mcap / float(row['deduct_pe'])
    ttm_rev = _ttm_from_reports(all_reports, latest_period, 'revenue')
    rev_prior_yoy = _ttm_from_reports(all_reports, prior_period, 'revenue') if prior_period else None

    idb_ratio_pct = _num(row.get('interest_debt_ratio'))
    latest_assets = _pos(latest_rep.get('assets'))
    idb_abs = (idb_ratio_pct / 100.0 * latest_assets) if (idb_ratio_pct is not None and latest_assets is not None) else None

    data = {
        'code': row.get('code'),
        'name': row.get('name'),
        'industry': row.get('industry'),
        'asof': row.get('asof'),
        'quote_date': str(quote_day(row.get('quote_timestamp')) or '') or None,
        'report_date': latest_period,
        'market_cap': mcap,
        'price': row.get('price'),
        'pe_ttm': row.get('pe'),
        'pe_ttm_deduct': row.get('deduct_pe'),
        'pe_5y_parent': row.get('parent_normal_pe') or (sus.get('d2_checks') or {}).get('parent_normal_pe'),
        'pe_5y_deduct': row.get('normal_pe'),
        'roe_5y': row.get('roe'),
        'min_annual_roe': row.get('min_annual_roe'),
        'margin_ttm_pct': row.get('margin_now'),
        'is_broad_cycle': row.get('broad_cycle'),
        'fcf_5y_ratio': fcf_obs.get('fcf_5y_ratio'),
        'interest_debt_ratio_pct': idb_ratio_pct,
        'roe_drawdown_pct': roe_tr.get('drawdown_pct'),
        'incremental_roe_3y_pct': _num(val_ref.get('incremental_roe_3y_pct')) if isinstance(val_ref, dict) else None,
        'annual': financials,
        'ttm': {
            'period': latest_period,
            'profit': ttm_profit,
            'deduct': ttm_deduct,
            'revenue': ttm_rev,
            'revenue_prior_yoy': rev_prior_yoy,
            'ocf': _ttm_from_reports(all_reports, latest_period, 'ocf'),
            'capex': _ttm_from_reports(all_reports, latest_period, 'capex'),
            'roe_ttm': dual_roe.get('ttm_roe'),
            'parent_equity': latest_rep.get('parent_equity'),
            'parent_equity_start': prior_rep.get('parent_equity'),
            'equity': latest_rep.get('equity'),
            'assets': latest_rep.get('assets'),
            'assets_start': prior_rep.get('assets'),
            'liabilities': latest_rep.get('liabilities'),
            'interest_debt': idb_abs,
            'receivables': latest_rep.get('receivables'),
            'receivables_prior_yoy': prior_rep.get('receivables'),
            'inventory': latest_rep.get('inventory'),
            'inventory_prior_yoy': prior_rep.get('inventory'),
        },
        'dividend': {
            'fiscal_year': pay_fy,
            'cash_dividend': cash_div,
            'confirmed': bool(latest_pay.get('confirmed_rate') is not None),
            'payout_rate_pct': row.get('payout_rate'),
            'dividend_yield_pct': div_yield,
            'fcf_same_fy': fcf_same_fy,
        },
        'latest_quarter': lq,
    }
    tgt = _pos(limits.get('ratio')) or 0.5
    roe_cap = _pos(personal_cfg.get('roe_cap')) if personal_cfg.get('enabled') else None
    return analyze_thesis(data, target_pr=tgt, roe_cap_pct=roe_cap, asof=row.get('asof'))


def from_open_source_bundle(
    annual, period_reports, current, balances, industry, code,
    *, name='', valuation_ref=None, magic=None, inc_roe_3y=None,
    target_ratio=0.5, roe_cap=None, asof=None,
):
    """开源版 v2.38.55 薄适配器：纯只读适配 public_research / build_demo 数据结构。"""
    current = current if isinstance(current, dict) else {}
    balances = balances if isinstance(balances, dict) else {}
    if isinstance(period_reports, dict):
        rep_map = {str(k)[:10]: v for k, v in period_reports.items() if isinstance(v, dict)}
    else:
        rep_map = {str(r.get('period'))[:10]: r for r in (period_reports or ()) if isinstance(r, dict) and r.get('period')}
    latest_period = str(current.get('report_date') or '')[:10] or max(rep_map.keys(), default=None)
    prior_period = f'{int(latest_period[:4]) - 1}{latest_period[4:]}' if (latest_period and len(latest_period) == 10 and latest_period[:4].isdigit()) else None
    bal_cur = balances.get(latest_period, {}) if latest_period else {}
    bal_prev = balances.get(prior_period, {}) if prior_period else {}
    rep_cur = rep_map.get(latest_period, {}) if latest_period else {}

    enriched_annual = []
    for item in (annual or ()):
        if isinstance(item, dict) and item.get('period'):
            p = str(item['period'])[:10]
            b = balances.get(p, {}) if isinstance(balances.get(p), dict) else {}
            enriched_annual.append({
                **item,
                'assets': item.get('assets') if item.get('assets') is not None else b.get('assets'),
                'equity': item.get('equity') if item.get('equity') is not None else b.get('equity'),
                'parent_equity': item.get('parent_equity') if item.get('parent_equity') is not None else b.get('parent_equity'),
            })

    debt_keys = ('SHORT_LOAN', 'LONG_LOAN', 'BOND_PAYABLE', 'NONCURRENT_LIAB_1YEAR', 'LEASE_LIAB', 'ST_BOND')
    debt_vals = [_num(bal_cur.get(k)) for k in debt_keys if _num(bal_cur.get(k)) is not None]
    idb = sum(debt_vals) if debt_vals else None
    short_vals = [_num(bal_cur.get(k)) for k in ('SHORT_LOAN', 'NONCURRENT_LIAB_1YEAR', 'ST_BOND') if _num(bal_cur.get(k)) is not None]
    short_idb = sum(short_vals) if short_vals else None
    assets_cur = _pos(bal_cur.get('assets') or rep_cur.get('assets'))
    liab_cur = _num(bal_cur.get('liabilities') or rep_cur.get('liabilities'))
    eq_cur = _pos(bal_cur.get('equity') or rep_cur.get('equity'))
    if liab_cur is None and assets_cur is not None and eq_cur is not None and assets_cur >= eq_cur:
        liab_cur = assets_cur - eq_cur

    ttm_profit = _num(current.get('ttm_profit'))
    if ttm_profit is None and latest_period:
        ttm_profit = _ttm_from_reports(rep_map.values(), latest_period, 'profit')
    ttm_deduct = _ttm_from_reports(rep_map.values(), latest_period, 'deduct') if latest_period else None
    ttm_rev = _ttm_from_reports(rep_map.values(), latest_period, 'revenue') if latest_period else None
    rev_prior_yoy = _ttm_from_reports(rep_map.values(), prior_period, 'revenue') if prior_period else None

    val_ref = valuation_ref if isinstance(valuation_ref, dict) else {}
    div_yield = _num(val_ref.get('dividend_yield_pct'))
    payout_pct = _num(val_ref.get('payout_rate_pct'))
    inc_roe = _num(inc_roe_3y.get('rate_pct')) if isinstance(inc_roe_3y, dict) else _num(inc_roe_3y)

    data = {
        'code': code,
        'name': name,
        'industry': industry,
        'asof': asof or current.get('quote_date'),
        'quote_date': current.get('quote_date'),
        'report_date': latest_period,
        'market_cap': current.get('market_cap'),
        'price': current.get('price'),
        'pe_ttm': current.get('pe'),
        'pe_5y_parent': current.get('parent_normal_pe'),
        'pe_5y_deduct': current.get('deduct_normal_pe'),
        'roe_5y': current.get('roe'),
        'min_annual_roe': current.get('min_annual_roe'),
        'annual': enriched_annual,
        'ttm': {
            'period': latest_period,
            'profit': ttm_profit,
            'deduct': ttm_deduct,
            'revenue': ttm_rev,
            'revenue_prior_yoy': rev_prior_yoy,
            'parent_equity': bal_cur.get('parent_equity'),
            'parent_equity_start': bal_prev.get('parent_equity'),
            'equity': eq_cur,
            'assets': assets_cur,
            'assets_start': bal_prev.get('assets'),
            'liabilities': liab_cur,
            'money_cap': bal_cur.get('cash'),
            'interest_debt': idb,
            'short_interest_debt': short_idb,
            'receivables': bal_cur.get('receivables'),
            'receivables_prior_yoy': bal_prev.get('receivables'),
            'inventory': bal_cur.get('inventory'),
            'inventory_prior_yoy': bal_prev.get('inventory'),
        },
        'dividend': {
            'dividend_yield_pct': div_yield,
            'payout_rate_pct': payout_pct,
            'confirmed': div_yield is not None,
        },
        'incremental_roe_3y_pct': inc_roe,
    }
    return analyze_thesis(data, target_pr=target_ratio, roe_cap_pct=roe_cap, asof=asof)
