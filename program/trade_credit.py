"""Read-only trade credit diagnostics, independent of screening and valuation.

Inputs are packed current-version consolidated reports, in yuan. Keep the
balance snapshot separate from the legacy cycle checks during conflict handling.
"""
from datetime import date, datetime, timezone, timedelta
from math import isclose, isfinite
import re


FIELDS = {
    '应付账款': 'ACCOUNTS_PAYABLE', '应付票据': 'NOTE_PAYABLE',
    '应付票据及应付账款': 'NOTE_ACCOUNTS_PAYABLE', '预付款项': 'PREPAYMENT',
    '合同负债': 'CONTRACT_LIAB', '预收款项': 'ADVANCE_RECEIVABLES',
    '应收账款': 'ACCOUNTS_RECE', '应收票据': 'NOTE_RECE',
    '应收票据及应收账款': 'NOTE_ACCOUNTS_RECE', '应收款项融资': 'FINANCE_RECE',
    '合同资产': 'CONTRACT_ASSET', '存货': 'INVENTORY',
    '负债合计': 'TOTAL_LIABILITIES', '资产总计': 'TOTAL_ASSETS',
}
QUARTER = re.compile(r'[12][0-9]{3}-(?:03-31|06-30|09-30|12-31)')
PAYABLE_RISE = 20


def eligibility(industry='', name=''):
    """Non-empty text explains why the standard industrial measure is excluded."""
    sector = (industry or '').strip()
    company = (name or '').strip()
    if (re.search('银行|保险|证券|券商|金融|信托|期货|多元金', sector)
            or company.endswith(('银行', '保险', '证券', '信托', '期货'))):
        return '金融企业不适用通用产业链占款口径。'
    if re.search('地产|房产|园区开发|房地产|物业管理', sector) or company.endswith(('地产', '置业')):
        return '地产企业的预售和结算周期特殊，不适用通用产业链占款口径。'
    if (re.search('建筑工程|房屋建筑|房屋建设|建筑装饰|装修装饰|装饰装修|土木工程|基建工程|'
                  '基础建设|工程建设|专业工程|工程施工|建筑施工|园林工程|水利工程|路桥施工|^建筑业?$', sector)
            or company.endswith(('建筑', '建工', '建筑工程'))):
        return '建筑工程按项目进度结算，不适用通用产业链占款口径。'
    return ''


def _finite(x):
    return x if type(x) in (float, int) and isfinite(x) else None


def _diff(a, b):
    return _finite(a - b) if a is not None and b is not None else None


def _pct(a, b):
    return _finite(a / b * 100) if a is not None and b is not None and b > 0 else None


def _ttm(data, period, field):
    def get(p):
        return _finite(data.get(p, {}).get(field))

    current = get(period)
    if period.endswith('12-31'):
        return current
    year = int(period[:4]) - 1
    previous = get(str(year) + period[4:])
    annual = get(f'{year}-12-31')
    if None not in (current, previous, annual):
        return _finite(annual + current - previous)
    return None


def _total(raw, side, notes):
    """Do not count a combined line twice, or guess a missing component."""
    a, b = raw[side + '账款'], raw[side + '票据']
    combined = raw[side + '票据及' + side + '账款']
    if any(v is not None and v < 0 for v in (a, b, combined)):
        notes.append(side + '余额出现负值，待核对。')
        return None
    if a is not None and b is not None:
        total = _finite(a + b)
        if combined is None or (total is not None and isclose(total, combined, rel_tol=1e-12, abs_tol=.01)):
            return total
    elif combined is None:
        notes.append(side + '账款或票据缺失，且缺少合计。')
        return None
    elif all(v is None or v <= combined + .01 for v in (a, b)):
        notes.append(side + '端采用合并列示金额。')
        return combined
    notes.append(side + '合计与分项冲突，待核对。')
    return None


def _row(period, balance, income, cash, include_advance):
    source = balance.get(period, {})
    raw = {label: _finite(source.get(field)) for label, field in FIELDS.items()}
    notes = []
    if not source:
        notes.append('该期资产负债表缺失或版本冲突。')
    payable = _total(raw, '应付', notes)
    receivable = _total(raw, '应收', notes)

    def amount(label):
        val = raw[label]
        if val is not None and val >= 0:
            return val
        notes.append(label + '缺失或异常。')
        return None

    customer = amount('合同负债')
    if include_advance:
        advance = amount('预收款项')
        customer = _finite(customer + advance) if None not in (customer, advance) else None
    upstream = _diff(payable, amount('预付款项'))
    before_financing = _diff(customer, receivable)
    six = _finite(upstream + before_financing) if None not in (upstream, before_financing) else None
    downstream = _diff(before_financing, amount('应收款项融资'))
    net = _finite(upstream + downstream) if None not in (upstream, downstream) else None
    extended = _diff(net, amount('合同资产'))
    after_inventory = _diff(net, amount('存货'))
    revenue = _ttm(income, period, 'OPERATE_INCOME')
    ocf = _ttm(cash, period, 'NETCASH_OPERATE')
    ratio = _pct(net, revenue)
    if revenue is None or revenue <= 0:
        notes.append('TTM 营收缺失或非正，比例和折合天数不可用。')
    debt = raw['负债合计']
    return dict(period=period, upstream=upstream, downstream=downstream, payable=payable,
                net=net, ratio=ratio, days=_finite(ratio * 3.65) if ratio is not None else None,
                extended=extended, after_inventory=after_inventory, six=six,
                up_ratio=_pct(upstream, revenue), down_ratio=_pct(downstream, revenue),
                revenue=revenue, ocf=ocf, raw=raw, notes=notes,
                debt_ratio=_pct(debt, raw['资产总计']) if debt is not None and debt >= 0 else None)


def _structure(up, down):
    if up is None or down is None:
        return '数据不足'
    if up > 0 and down > 0:
        return '双端净占款'
    if up < 0 and down < 0:
        return '双端资金垫付'
    if up > 0:
        return '供应商信用支持'
    if down > 0:
        return '客户预收支持'
    if up < 0 or down < 0:
        return '上游垫付' if up < 0 else '下游垫付'
    return '双端净额为零'


def _attribution(now, old, include):
    """If either period only has the combined line, compare totals in both."""
    target = _diff(now['net'], old['net'])
    if target is None:
        return []
    changes = []

    def add(label, a, b, sign):
        changes.append(dict(label=label, current=a, previous=b, impact=(a-b)*sign))

    for side, sign in [('应付', 1), ('应收', -1)]:
        keys = [side+'账款', side+'票据']
        if all(r['raw'][k] is not None for k in keys for r in (now, old)):
            for k in keys:
                add(k, now['raw'][k], old['raw'][k], sign)
        else:
            add(side+'票据及'+side+'账款', _total(now['raw'], side, []),
                _total(old['raw'], side, []), sign)
    for label, sign in [('预付款项', -1), ('合同负债', 1), ('预收款项', 1), ('应收款项融资', -1)]:
        if include or label != '预收款项':
            add(label, now['raw'][label], old['raw'][label], sign)
    if not isclose(sum(r['impact'] for r in changes), target, abs_tol=.01, rel_tol=1e-12):
        return []
    return sorted(changes, key=lambda r: abs(r['impact']), reverse=True)


def _cash_metrics(row, cash, capex, income):
    period = row['period']
    key = 'CONSTRUCT_LONG_ASSET'
    spend = _ttm(capex, period, key)
    if spend is not None and spend < 0:
        spend = None
    profit = _ttm(income, period, 'NETPROFIT')
    fcf = _diff(row['ocf'], spend)
    # Only a separately identified full-year cash dividend qualifies.
    div = _finite(cash.get(period, {}).get('CASH_DIVIDEND')) if period.endswith('12-31') else None
    if div is not None and div < 0:
        div = None
    row.update(capex=spend, fcf=fcf, net_profit=profit, dividend=div,
               fcf_profit_pct=_pct(fcf, profit), capex_ocf_pct=_pct(spend, row['ocf']),
               dividend_cover=_finite(fcf / div) if fcf is not None and div and div > 0 else None)
    if spend is None:
        row['notes'].append('购建长期资产付现缺失或异常，无法计算自由现金流。')


def _cash_summary(now, annual, market_cap, quote_date):
    values = [row['fcf'] for row in annual if row['fcf'] is not None]
    cap = _finite(market_cap)
    try:
        day = date.fromisoformat(quote_date)
        today = datetime.now(timezone(timedelta(hours=8))).date()
        valid = day.isoformat() == quote_date and now['period'] <= quote_date <= today.isoformat()
    except (TypeError, ValueError):
        valid = False
    if not valid or cap is None or cap <= 0:
        cap = None
    return dict(five_year_total=_finite(sum(values)) if len(values) == 5 else None,
                years_available=len(values), market_cap=cap, quote_date=quote_date if cap else '',
                yield_pct=_pct(now['fcf'], cap))


def diagnosis(tables, industry='', name='', *, market_cap=None, quote_date=''):
    """Amounts in CNY, ratios in percent, changes in CNY or percentage points."""
    exclusion = eligibility(industry, name)
    result = dict(state='excluded' if exclusion else 'missing', reason=exclusion or '缺少可核对的报告期。',
                  latest=None, same=[], annual=[], basis='', alerts=[], structure='数据不足',
                  net_change=None, ratio_change=None, revenue_yoy=None, payable_yoy=None,
                  payable_change=None, ocf_change=None)
    balance, income, cash = [tables.get(k, {}) for k in ('GBALANCE', 'GINCOME', 'GCASHFLOW')]
    period = max((p for table in (balance, income, cash) for p in table
                  if isinstance(p, str) and QUARTER.fullmatch(p)), default=None)
    if exclusion or not period:
        return result
    year = int(period[:4])
    year_end = year if period.endswith('12-31') else year - 1
    peers = [str(year - i) + period[4:] for i in range(3)]
    years = [f'{year_end-i}-12-31' for i in range(5)]
    # Use a single scope for the entire window. Missing advances are never zero.
    periods = list(dict.fromkeys(peers + years))
    include = all(_finite(balance[p].get('ADVANCE_RECEIVABLES')) is not None
                  for p in periods if balance.get(p) and balance[p].get('CONTRACT_LIAB') is not None)
    result['basis'] = ('合同负债与预收款项合计，需核对预收的业务性质。' if include else
                       '部分期间缺少预收款项，全窗口只计合同负债，未纳入预收款项。')
    rows = {p: _row(p, balance, income, cash, include) for p in periods}
    capex = {p: {'CONSTRUCT_LONG_ASSET': v} for p, item in tables.get('CAPEX', cash).items()
             if (v := _finite(item.get('CONSTRUCT_LONG_ASSET'))) is not None and v >= 0}
    for row in rows.values():
        _cash_metrics(row, cash, capex, income)
    same = [rows[p] for p in peers]
    now, old, prior = same
    result.update(latest=now, same=same, annual=[rows[p] for p in years],
                  structure=_structure(now['upstream'], now['downstream']))
    result['attribution'] = _attribution(now, old, include)
    result['cash'] = _cash_summary(now, result['annual'], market_cap, quote_date)
    if now['net'] is not None:
        result.update(state='ok', reason='')
    else:
        result['reason'] = '最新期关键科目缺失或冲突，暂不计算完整净占款。'
    for key in ('net', 'ratio', 'payable', 'ocf'):
        result[key + '_change'] = _diff(now[key], old[key])
    for key in ('revenue', 'payable'):
        result[key + '_yoy'] = _pct(_diff(now[key], old[key]), old[key])
    alerts = result['alerts']
    if not industry or re.search('未知|未核|不详|缺失|暂无|待核', industry):
        alerts.append('行业待核对。金融、地产和建筑工程不适用本口径。')
    rev, pay = result['revenue_yoy'], result['payable_yoy']
    if now['net'] is not None and now['net'] > 0:
        if rev is None or pay is None:
            alerts.append('营收或应付同比不可比，付款压力待核。')
        elif rev < 0 and pay >= PAYABLE_RISE:
            alerts.append('净占款为正，TTM 营收同比下滑且应付合计同比增长至少 20%。请核查供应商账期、逾期与票据兑付情况。')
        if now['ocf'] is not None and now['ocf'] < 0:
            alerts.append('净占款为正但 TTM 经营现金流为负，需核查偿付能力。')
    if (result['ocf_change'] or 0) > 0 and (result['payable_change'] or 0) > 0:
        alerts.append('TTM 经营现金流改善伴随应付余额增加。核查付款节奏和现金流量表附注，余额变化不能直接视为现金流贡献。')
    for key, title in (('ratio', '净占款占营收比'), ('down_ratio', '下游净占款占营收比'),
                       ('after_inventory', '扣除存货后余额')):
        if all(r[key] is not None for r in same) and now[key] < old[key] < prior[key]:
            alerts.append(title + '连续两次同比下降，需核对业务结构及结算条件变化。')
    return result
