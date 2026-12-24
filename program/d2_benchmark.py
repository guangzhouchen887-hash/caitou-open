"""D2.2 盈利持续性观察卡与跨市场研究参考（纯 Python 标准库，只读研究参考，不构成买卖建议）。"""

from math import isfinite
import re
from statistics import median

from engine import trailing_value

PRICE_DISCLAIMER = '仅作估值刻度参考，不构成买卖建议'

BROAD_CYCLE_WORDS = (
    '煤炭', '焦炭', '钢铁', '普钢', '特种钢', '钢加工', '有色', '采掘', '采矿',
    '油气', '石油', '航运', '水运', '港口', '铁路', '路桥', '机场', '空运', '公路', '公共交通', '运输',
    '化工', '化纤', '农药', '化肥', '塑料', '橡胶', '染料', '氟', '氯碱', '纯碱', '民爆',
    '建材', '水泥', '玻璃', '养殖', '畜禽', '饲料', '种植业', '林业', '渔业', '农业', '农林牧渔',
    '银行', '保险', '证券', '券商', '金融', '信托', '期货',
    '地产', '房地产', '房产服务', '园区开发', '建筑', '装修装饰', '基础建设', '专业工程',
    '公用', '火力发电', '水力发电', '新型电力', '供气供热', '水务', '环境保护', '环保',
)

BROAD_CYCLE_EXCLUDE = frozenset(('日用化工', '化工机械', '电力设备', '航空装备', '美容护理'))

BROAD_CYCLE_EXACT = frozenset((
    '铝', '铜', '铅锌', '黄金', '小金属', '稀土',
    '普钢', '特种钢', '钢加工',
    '水泥', '玻璃',
    '橡胶', '塑料', '染料涂料', '氟概念', '氯碱', '纯碱', '煤化工', '民爆用品',
    '煤炭开采', '焦炭加工',
    '石油开采', '石油加工', '石油贸易',
    '化工原料', '化纤', '农药化肥',
    '建筑工程', '建筑施工', '装修装饰', '基础建设', '专业工程',
    '全国地产', '区域地产', '房产服务', '园区开发',
    '银行', '证券', '保险', '信托', '期货', '多元金融',
    '火力发电', '水力发电', '新型电力', '供气供热', '水务', '环境保护',
    '港口', '水运', '铁路', '路桥', '机场', '空运', '公共交通', '公路',
    '种植业', '林业', '渔业', '农业综合', '畜禽养殖', '饲料',
))

PRIOR_QUARTER_END = {'06-30': '03-31', '09-30': '06-30', '12-31': '09-30'}

MANUAL_CHECKLIST = (
    {'gate': '门 1（前 2 分钟 · 公告与减持）',
     'check': '打开巨潮资讯核对近 12 个月控股股东/董监高减持计划、业绩预告、监管问询及重大诉讼。'},
    {'gate': '门 2（2 分钟 · 盈利持续性）',
     'check': '核对最新单季扣非与营收是否共振走弱，毛利/净利率相对 5 年均值是否异常抬升（+5pp 提示）。'},
    {'gate': '门 3（3 分钟 · 资产负债与现金）',
     'check': '核对合同负债+预收（口径 A）、存货/应收周转天数及 TTM 经营现金流与归母利润匹配度。'},
    {'gate': '门 4（3 分钟 · 估值刻度与边界）',
     'check': '对照双口径 5 年常态化 PE/PR 与数学参考价刻度，确认未把景气高点当常态。'},
)


def _num(value):
    if isinstance(value, bool):
        return None
    try:
        v = float(value)
        return v if isfinite(v) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _yi(value):
    v = _num(value)
    return round(v / 1e8, 4) if v is not None else None


def broad_cycle_match(industry):
    """返回 True（广义周期）、False（非周期/显式保留）或 None（缺少行业分类）。"""
    text = str(industry or '').strip()
    if not text:
        return None
    if text in BROAD_CYCLE_EXCLUDE:
        return False
    cleaned = text
    for item in BROAD_CYCLE_EXCLUDE:
        cleaned = cleaned.replace(item, '')
    cleaned = cleaned.strip()
    if not cleaned:
        return False
    if text in BROAD_CYCLE_EXACT:
        return True
    return any(word in cleaned for word in BROAD_CYCLE_WORDS)


def cninfo_url(code):
    raw = str(code or '').strip().split('.')[0]
    if not re.fullmatch(r'\d{6}', raw, re.ASCII):
        return None
    return f'https://www.cninfo.com.cn/new/disclosure/stock?stockCode={raw}'


def _reports_map(reports):
    if isinstance(reports, dict):
        return reports
    out = {}
    for row in reports or ():
        if isinstance(row, dict) and row.get('period'):
            out[str(row['period'])[:10]] = row
    return out


def latest_quarter_yoy(reports, latest_period):
    """同源、正基期单季归母/扣非/营收同比与单季金额（亿元）。"""
    period = str(latest_period or '')[:10]
    out = {
        'period': period or None,
        'prior_period': None,
        'available': False,
        'profit_yi': None, 'profit_prior_yi': None, 'profit_yoy': None,
        'deduct_yi': None, 'deduct_prior_yi': None, 'deduct_yoy': None,
        'revenue_yi': None, 'revenue_prior_yi': None, 'revenue_yoy': None,
        'single_quarter_loss': None,
        'sharp_drop_warn': None,
        'warn_reasons': [],
        'reason': '',
    }
    if not re.fullmatch(r'\d{4}-(?:03-31|06-30|09-30|12-31)', period, re.ASCII):
        out['reason'] = '缺少标准季度报告期'
        return out
    table = _reports_map(reports)
    year, suffix = int(period[:4]), period[5:]
    prior = f'{year - 1}-{suffix}'
    out['prior_period'] = prior
    prev_end = PRIOR_QUARTER_END.get(suffix)
    needed = [period, prior]
    if prev_end:
        needed.extend((f'{year}-{prev_end}', f'{year - 1}-{prev_end}'))
    rows = [table.get(p) for p in needed]
    if any(not isinstance(row, dict) for row in rows):
        out['reason'] = '缺少当季、上年同季或用于相减的前季累计报表'
        return out
    sources = {row.get('source') for row in rows}
    if len(sources) != 1 or not next(iter(sources)):
        out['reason'] = '单季拆解所涉各期来源不一致或未标注来源'
        return out

    def single_pair(field):
        vals = [_num(row.get(field)) for row in rows]
        if any(v is None for v in vals):
            return None, None, None
        cur, base = vals[0], vals[1]
        if prev_end:
            cur -= vals[2]
            base -= vals[3]
        yoy = round((cur - base) / base * 100.0, 2) if base >= 1_000_000 else None
        return cur, base, yoy

    any_available = False
    warn_reasons = []
    loss = False
    for key, label in (('profit', '归母净利润'), ('deduct', '扣非归母净利润'), ('revenue', '营业总收入')):
        cur, base, yoy = single_pair(key)
        if cur is not None:
            any_available = True
        out[f'{key}_yi'] = _yi(cur)
        out[f'{key}_prior_yi'] = _yi(base)
        out[f'{key}_yoy'] = yoy
        if key in ('profit', 'deduct'):
            if cur is not None and cur < 0:
                loss = True
                warn_reasons.append(f'单季{label}亏损（{_yi(cur):.2f} 亿）')
            elif yoy is not None and yoy <= -30.0:
                warn_reasons.append(f'单季{label}同比 {yoy:.2f}%（≤ −30%）')
    out['available'] = any_available
    if any_available:
        has_profit_or_deduct = out['profit_yi'] is not None or out['deduct_yi'] is not None
        out['single_quarter_loss'] = loss if has_profit_or_deduct else None
        out['sharp_drop_warn'] = bool(warn_reasons) if (has_profit_or_deduct or out['revenue_yoy'] is not None) else None
        out['warn_reasons'] = warn_reasons
        out['reason'] = '' if out['profit_yoy'] is not None or out['deduct_yoy'] is not None else '上年同季基期非正或缺失，仅保留单季原值'
    else:
        out['reason'] = '缺少可还原单季的利润或营收原值'
    return out


def price_anchors(price, pe, roe, parent_normal_pe=None, deduct_normal_pe=None,
                  target_ratio=0.5, roe_cap=None, deduct_pe=None):
    """纯数学估值参考价刻度（原始 ROE 与封顶 ROE 两档），不构成买卖建议。"""
    p, pe_v, roe_v = _num(price), _num(pe), _num(roe)
    tr = _num(target_ratio)
    cap = _num(roe_cap)
    if cap is not None and not (0 < cap <= 100):
        cap = None
    out = {
        'available': False,
        'current_price': p,
        'target_ratio': tr if tr and tr > 0 else 0.5,
        'roe_cap': cap,
        'effective_roe': min(roe_v, cap) if (roe_v is not None and roe_v > 0 and cap is not None) else roe_v,
        'ttm_price': None, 'ttm_price_capped': None,
        'deduct_ttm_price': None, 'deduct_ttm_price_capped': None,
        'parent_normal_price': None, 'parent_normal_price_capped': None,
        'deduct_normal_price': None, 'deduct_normal_price_capped': None,
        'dual_min_price': None, 'dual_min_price_capped': None,
        'gap_to_dual_pct': None,
        'disclaimer': PRICE_DISCLAIMER,
        'reason': '',
    }
    if p is None or p <= 0 or pe_v is None or pe_v <= 0 or roe_v is None or roe_v <= 0:
        out['reason'] = '缺少有效股价、TTM PE 或五年 ROE 均值，暂不计算参考价刻度'
        return out
    t = out['target_ratio']
    eff_roe = out['effective_roe']

    def scale(multiple, use_roe):
        m = _num(multiple)
        if m is None or m <= 0 or use_roe is None or use_roe <= 0:
            return None
        return round(p * (t * use_roe / m), 2)

    out['ttm_price'] = scale(pe_v, roe_v)
    out['parent_normal_price'] = scale(parent_normal_pe, roe_v)
    out['deduct_normal_price'] = scale(deduct_normal_pe, roe_v)
    out['deduct_ttm_price'] = scale(deduct_pe, roe_v)
    if cap is not None:
        out['ttm_price_capped'] = scale(pe_v, eff_roe)
        out['parent_normal_price_capped'] = scale(parent_normal_pe, eff_roe)
        out['deduct_normal_price_capped'] = scale(deduct_normal_pe, eff_roe)
        out['deduct_ttm_price_capped'] = scale(deduct_pe, eff_roe)

    dual_orig = [v for v in (out['parent_normal_price'], out['deduct_normal_price']) if v is not None and v > 0]
    if len(dual_orig) == 2:
        out['dual_min_price'] = min(dual_orig)
    elif out['ttm_price'] is not None and dual_orig:
        out['dual_min_price'] = min(out['ttm_price'], dual_orig[0])
    if cap is not None:
        dual_cap = [v for v in (out['parent_normal_price_capped'], out['deduct_normal_price_capped']) if v is not None and v > 0]
        if len(dual_cap) == 2:
            out['dual_min_price_capped'] = min(dual_cap)
        elif out['ttm_price_capped'] is not None and dual_cap:
            out['dual_min_price_capped'] = min(out['ttm_price_capped'], dual_cap[0])
    if out['dual_min_price'] and out['dual_min_price'] > 0:
        out['gap_to_dual_pct'] = round((p / out['dual_min_price'] - 1.0) * 100.0, 2)
        out['premium_over_anchor_pct'] = out['gap_to_dual_pct']
        out['drawdown_to_anchor_pct'] = round((out['dual_min_price'] / p - 1.0) * 100.0, 2)
    out['available'] = True
    return out


def _select_five_annual(annual_rows):
    by_period = {}
    for row in annual_rows or ():
        if isinstance(row, dict):
            period = str(row.get('period') or '')[:10]
            if re.fullmatch(r'\d{4}-12-31', period, re.ASCII):
                by_period[period] = row
    periods = sorted(by_period.keys())[-5:]
    consecutive = len(periods) == 5 and (int(periods[-1][:4]) - int(periods[0][:4]) == 4)
    return [by_period[p] for p in periods], periods, consecutive


def sustainability_observation(annual_rows, period_reports, current, balances, industry, code,
                               target_ratio=0.5, roe_cap=None):
    """计算 D2.2 盈利持续性观察卡全部只读指标。缺失项保持 None，不猜补。"""
    current = current or {}
    balances = balances or {}
    reports_map = _reports_map(period_reports)
    five_rows, five_periods, is_five = _select_five_annual(annual_rows)
    if not is_five and reports_map:
        alt_rows, alt_periods, alt_five = _select_five_annual(list(reports_map.values()))
        if alt_five or len(alt_rows) > len(five_rows):
            five_rows, five_periods, is_five = alt_rows, alt_periods, alt_five

    # 1. 连续 5 年年报 ROE 检查 & 归母净资产 5/5 正值检查
    roes = [_num(r.get('roe')) for r in five_rows]
    valid_roes = [r for r in roes if r is not None]
    min_annual_roe = round(min(valid_roes), 4) if valid_roes else None
    all_5y_roe_ge_8 = (min(roes) >= 8.0) if (is_five and all(r is not None for r in roes)) else None

    eq_vals = [_num((balances.get(p) or {}).get('parent_equity')) for p in five_periods]
    eq_pos = sum(1 for v in eq_vals if v is not None and v > 0)
    eq_neg = any(v is not None and v <= 0 for v in eq_vals)
    eq_checked = sum(1 for v in eq_vals if v is not None)
    if eq_neg:
        eq_all_pos = False
        eq_label = f'存在非正归母净资产（{eq_pos}/{eq_checked} 为正）'
    elif is_five and eq_checked == 5:
        eq_all_pos = True
        eq_label = '5/5 为正'
    else:
        eq_all_pos = None
        eq_label = f'{eq_pos}/{eq_checked} 为正（不足 5 年，待补齐）' if eq_checked else '缺少年度归母净资产明细'
    parent_equity_status = {
        'positive_count': eq_pos,
        'total_checked': eq_checked,
        'required': 5,
        'all_positive': eq_all_pos,
        'label': eq_label,
    }

    # 2. 5Y 利润分布与共线性注记（B ≡ 2.5A）
    profits = [_num(r.get('profit')) for r in five_rows]
    deducts = [_num(r.get('deduct')) for r in five_rows]
    revenues = [_num(r.get('revenue')) for r in five_rows]
    profit_complete = is_five and all(v is not None for v in profits)
    deduct_complete = is_five and all(v is not None for v in deducts)
    dist = {
        'complete': profit_complete,
        'years': [p[:4] for p in five_periods],
        'avg_yi': None, 'median_yi': None,
        'max_yi': None, 'max_year': None,
        'min_yi': None, 'min_year': None,
        'top2_share_pct': None,
        'recent2_retention_pct': None,
        'recent2_vs_mean_pct': None,
        'peak_in_recent2': None,
        'collinearity_note': '共线性说明：5 年总额相同条件下，若最高 2 年均落在近 2 年，近 2 年总额占比 B 与最高 2 年总额占比 A 满足 B ≡ A（均以 40% 为基线；换算均值保持率 = 2.5 × B），复核时勿重复计权。',
    }
    avg_5y_profit = None
    avg_5y_deduct = None
    if profit_complete:
        avg_5y_profit = sum(profits) / 5.0
        paired = [(p[:4], v) for p, v in zip(five_periods, profits)]
        max_year, max_val = max(paired, key=lambda x: x[1])
        min_year, min_val = min(paired, key=lambda x: x[1])
        ranked_idx = sorted(range(5), key=lambda i: (profits[i], i))
        top2_idx = set(ranked_idx[-2:])
        second_max = sorted(profits)[-2]
        peak2_recent = (top2_idx == {3, 4}) or all(v >= second_max - 1e-6 for v in profits[-2:])
        dist.update({
            'avg_yi': _yi(avg_5y_profit),
            'median_yi': _yi(median(profits)),
            'max_yi': _yi(max_val), 'max_year': max_year,
            'min_yi': _yi(min_val), 'min_year': min_year,
            'peak_in_recent2': peak2_recent,
        })
        total_p = sum(profits)
        if total_p > 0 and all(v >= 0 for v in profits):
            dist['top2_share_pct'] = round(sum(profits[i] for i in top2_idx) / total_p * 100.0, 2)
            r2_share = sum(profits[-2:]) / total_p * 100.0
            dist['recent2_retention_pct'] = round(r2_share, 2)
            dist['recent2_vs_mean_pct'] = round(2.5 * r2_share, 2)
    if deduct_complete:
        avg_5y_deduct = sum(deducts) / 5.0

    # 3. 5Y → TTM 净利率扩张与 +5pp 提示
    report_date = current.get('report_date') or (five_periods[-1] if five_periods else None)
    ttm_profit = _num(current.get('ttm_profit'))
    if ttm_profit is None and report_date and reports_map:
        ttm_profit = _num(trailing_value(reports_map, report_date, 'profit'))
    ttm_revenue = _num(trailing_value(reports_map, report_date, 'revenue')) if (report_date and reports_map) else None
    ttm_deduct = _num(trailing_value(reports_map, report_date, 'deduct')) if (report_date and reports_map) else None

    avg_5y_margin = None
    if profit_complete and all(v is not None and v >= 0 for v in revenues) and sum(revenues) > 0:
        avg_5y_margin = round(sum(profits) / sum(revenues) * 100.0, 2)
    ttm_margin = None
    if ttm_profit is not None and ttm_revenue is not None and ttm_revenue > 0:
        ttm_margin = round(ttm_profit / ttm_revenue * 100.0, 2)
    margin_abs_pp = round(ttm_margin - avg_5y_margin, 2) if (ttm_margin is not None and avg_5y_margin is not None) else None
    margin_rel_pct = (round((ttm_margin / avg_5y_margin - 1.0) * 100.0, 2)
                      if (ttm_margin is not None and avg_5y_margin is not None and avg_5y_margin > 0) else None)
    margin_expansion = {
        'avg_5y_margin_pct': avg_5y_margin,
        'ttm_margin_pct': ttm_margin,
        'abs_pp': margin_abs_pp,
        'rel_pct': margin_rel_pct,
        'plus_5pp_warn': (margin_abs_pp >= 5.0) if margin_abs_pp is not None else None,
        'report_date': report_date,
    }

    # 4. 双口径 5 年常态化 PE / PR（归母 vs 扣非）
    market_cap = _num(current.get('market_cap'))
    roe_avg = _num(current.get('roe'))
    if roe_avg is None and is_five and all(r is not None for r in roes):
        roe_avg = sum(roes) / 5.0

    def norm_pair(avg_profit):
        if market_cap is None or market_cap <= 0 or avg_profit is None or avg_profit <= 0:
            return None, None
        n_pe = market_cap / avg_profit
        n_pr = n_pe / roe_avg if (roe_avg is not None and roe_avg >= 0.1) else None
        return round(n_pe, 4), (round(n_pr, 4) if n_pr is not None else None)

    parent_normal_pe, parent_normal_ratio = norm_pair(avg_5y_profit)
    deduct_normal_pe, deduct_normal_ratio = norm_pair(avg_5y_deduct)
    deduct_pe = round(market_cap / ttm_deduct, 4) if (market_cap and market_cap > 0 and ttm_deduct and ttm_deduct > 0) else None

    # 5. 非经常性损益背离提示
    nr_yi = None
    nr_share_pct = None
    pr_gap = None
    nr_warn = None
    if ttm_profit is not None and ttm_deduct is not None:
        nr_yi = _yi(ttm_profit - ttm_deduct)
        if ttm_profit != 0:
            nr_share_pct = round((ttm_profit - ttm_deduct) / abs(ttm_profit) * 100.0, 2)
    if parent_normal_ratio is not None and deduct_normal_ratio is not None:
        pr_gap = round(deduct_normal_ratio - parent_normal_ratio, 4)
    if nr_share_pct is not None or pr_gap is not None:
        nr_warn = bool((nr_share_pct is not None and abs(nr_share_pct) > 20.0)
                       or (pr_gap is not None and abs(pr_gap) >= 0.10))
    ttm_non_recurring = {
        'ttm_profit_yi': _yi(ttm_profit),
        'ttm_deduct_yi': _yi(ttm_deduct),
        'non_recurring_yi': nr_yi,
        'non_recurring_share_pct': nr_share_pct,
        'normal_pr_gap': pr_gap,
        'divergence_warn': nr_warn,
    }

    # 6. 最新单季同比、参考价刻度、广义周期与巨潮链接
    q_yoy = latest_quarter_yoy(reports_map, report_date)
    anchors = price_anchors(
        current.get('price'), current.get('pe'), roe_avg,
        parent_normal_pe=parent_normal_pe,
        deduct_normal_pe=deduct_normal_pe,
        target_ratio=target_ratio,
        roe_cap=roe_cap,
        deduct_pe=deduct_pe,
    )
    cycle_hit = broad_cycle_match(industry)
    return {
        'span': f'{five_periods[0][:4]}–{five_periods[-1][:4]}' if five_periods else None,
        'report_date': report_date,
        'industry': industry or None,
        'broad_cycle_hit': cycle_hit,
        'broad_cycle_industry_flag': bool(cycle_hit),
        'min_annual_roe': min_annual_roe,
        'all_5y_roe_ge_8': all_5y_roe_ge_8,
        'parent_equity_status': parent_equity_status,
        'margin_expansion': margin_expansion,
        'profit_distribution': dist,
        'parent_normal_pe': parent_normal_pe,
        'parent_normal_ratio': parent_normal_ratio,
        'deduct_normal_pe': deduct_normal_pe,
        'deduct_normal_ratio': deduct_normal_ratio,
        'deduct_pe': deduct_pe,
        'ttm_non_recurring': ttm_non_recurring,
        'latest_quarter_yoy': q_yoy,
        'price_anchors': anchors,
        'cninfo_url': cninfo_url(code),
        'manual_checklist': [dict(item) for item in MANUAL_CHECKLIST],
        'disclaimer': PRICE_DISCLAIMER,
    }


def render_decision_card_md(name, code, card, current=None, ratio=0.5, roe_cap=None):
    """生成可直接复制的 D2.2 人工复核决策卡 Markdown。"""
    card = card or {}
    current = current or {}

    def fmt(v, suffix=''):
        n = _num(v)
        return f'{n:.2f}{suffix}' if n is not None else '—'

    me = card.get('margin_expansion') or {}
    pd = card.get('profit_distribution') or {}
    nr = card.get('ttm_non_recurring') or {}
    qy = card.get('latest_quarter_yoy') or {}
    eq = card.get('parent_equity_status') or {}
    pa = price_anchors(
        current.get('price') if current.get('price') is not None else (card.get('price_anchors') or {}).get('current_price'),
        current.get('pe'),
        current.get('roe'),
        parent_normal_pe=card.get('parent_normal_pe'),
        deduct_normal_pe=card.get('deduct_normal_pe'),
        target_ratio=ratio,
        roe_cap=roe_cap,
        deduct_pe=card.get('deduct_pe'),
    )
    cycle_text = {True: '是（广义周期）', False: '否（非周期/保留）'}.get(card.get('broad_cycle_hit'), '未核验')
    roe8_text = {True: '通过（5/5 ≥ 8%）', False: '未通过（存在 < 8%）'}.get(card.get('all_5y_roe_ge_8'), '数据不足')
    lines = [
        f'## D2.2 盈利持续性观察卡 · {name}（{code}）',
        f'- 报告期：{card.get("report_date") or "—"} ｜ 行业：{card.get("industry") or "—"} ｜ 广义周期：{cycle_text}',
        f'- 5 年 ROE ≥ 8%：{roe8_text}（最低 {fmt(card.get("min_annual_roe"), "%")}） ｜ 归母净资产：{eq.get("label") or "—"}',
        f'- 净利率扩张：5Y 均 {fmt(me.get("avg_5y_margin_pct"), "%")} → TTM {fmt(me.get("ttm_margin_pct"), "%")}（绝对 {fmt(me.get("abs_pp"), "pp")}，相对 {fmt(me.get("rel_pct"), "%")}）',
        f'- 5 年利润分布：均 {fmt(pd.get("avg_yi"), " 亿")} / 中位 {fmt(pd.get("median_yi"), " 亿")} / 峰 {fmt(pd.get("max_yi"), " 亿")}（{pd.get("max_year") or "—"}） / 谷 {fmt(pd.get("min_yi"), " 亿")}（{pd.get("min_year") or "—"}）',
        f'- 利润集中度：Top2 占比 {fmt(pd.get("top2_share_pct"), "%")} ｜ 近 2 年占比 {fmt(pd.get("recent2_retention_pct"), "%")} ｜ 高点在近 2 年：{"是" if pd.get("peak_in_recent2") else "否" if pd.get("peak_in_recent2") is False else "—"}',
        f'- 双口径常态化 PE/PR：归母 {fmt(card.get("parent_normal_pe"))} / {fmt(card.get("parent_normal_ratio"))} ｜ 扣非 {fmt(card.get("deduct_normal_pe"))} / {fmt(card.get("deduct_normal_ratio"))}',
        f'- 非经常性背离：TTM 非经常 {fmt(nr.get("non_recurring_yi"), " 亿")}（占归母绝对值 {fmt(nr.get("non_recurring_share_pct"), "%")}）',
        f'- 最新单季同比（{qy.get("period") or "—"}）：归母 {fmt(qy.get("profit_yi"), " 亿")}（{fmt(qy.get("profit_yoy"), "%")}）｜ 扣非 {fmt(qy.get("deduct_yi"), " 亿")}（{fmt(qy.get("deduct_yoy"), "%")}）｜ 营收 {fmt(qy.get("revenue_yi"), " 亿")}（{fmt(qy.get("revenue_yoy"), "%")}）',
        f'- 参考价刻度（目标 PR={pa.get("target_ratio")}' + (f'，ROE 封顶 {pa.get("roe_cap")}%' if pa.get('roe_cap') else '') + f'）：现价 {fmt(pa.get("current_price"), " 元")} ｜ 双口径低值 {fmt(pa.get("dual_min_price"), " 元")}' + (f' ｜ 封顶后低值 {fmt(pa.get("dual_min_price_capped"), " 元")}' if pa.get('roe_cap') else '') + f' ｜ 偏离 {fmt(pa.get("gap_to_dual_pct"), "%")}（{PRICE_DISCLAIMER}）',
    ]
    if card.get('cninfo_url'):
        lines.append(f'- 巨潮公告：{card["cninfo_url"]}')
    lines.append('')
    lines.append('> 注：' + PRICE_DISCLAIMER + '。本卡仅整理公开披露数据供人工复核。')
    return '\n'.join(lines)
