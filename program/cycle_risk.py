"""Current-report research warnings. Independent of screening and historical backtests."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from statistics import mean
from threading import Lock
from time import monotonic
import json
import re

from lookup import read_public
from simple_data import number as value

TABLES = {
    'GINCOME': ('OPERATE_INCOME', 'OPERATE_COST', 'NETPROFIT'),
    'GBALANCE': ('INVENTORY', 'ACCOUNTS_RECE', 'CONTRACT_LIAB', 'ADVANCE_RECEIVABLES'),
    'GCASHFLOW': ('NETCASH_OPERATE',),
}
CREDIT_FIELDS = TABLES['GBALANCE'] + (
    'ACCOUNTS_PAYABLE', 'NOTE_PAYABLE', 'NOTE_RECE', 'FINANCE_RECE',
    'PREPAYMENT', 'CONTRACT_ASSET', 'NOTE_ACCOUNTS_PAYABLE', 'NOTE_ACCOUNTS_RECE', 'TOTAL_ASSETS', 'TOTAL_LIABILITIES',
)
CASH_FIELDS = TABLES['GCASHFLOW'] + ('CONSTRUCT_LONG_ASSET',)
LABELS = ('单季毛利率', '存货周转天数', '应收账款周转天数', '合同负债与存货', 'TTM 经营现金流／净利润')
ENDS = ('03-31', '06-30', '09-30', '12-31')
_CACHE = {}
LOCK = Lock()
_CACHE_TTL = 600.0
_CACHE_MAX = 80


def shift(period, count):
    year, quarter = divmod(int(period[:4]) * 4 + ENDS.index(period[5:]) + count, 4)
    return f'{year}-{ENDS[quarter]}'


def fetch_rows(sec, table, fields):
    params = {'reportName': 'RPT_F10_FINANCE_' + table,
              'columns': ','.join(('SECUCODE', 'REPORT_DATE', 'NOTICE_DATE', 'UPDATE_DATE', *fields)),
              'filter': f'(SECUCODE="{sec}")', 'pageSize': 32, 'pageNumber': 1,
              'sortColumns': 'REPORT_DATE', 'sortTypes': -1}
    response = json.loads(read_public('https://datacenter-web.eastmoney.com/api/data/v1/get', params))
    if not response.get('success'):
        raise OSError('财报接口暂不可用')
    return [row for row in (response.get('result') or {}).get('data') or [] if row.get('SECUCODE') == sec]


def pack(rows, asof, fields, *, keep_conflicts=False):
    versions = {}
    for row in rows:
        period, notice, update = [str(row.get(k) or '')[:10] for k in ('REPORT_DATE','NOTICE_DATE','UPDATE_DATE')]
        if not re.fullmatch(r'\d{4}-(?:03-31|06-30|09-30|12-31)', period) or not period < notice <= asof or update > asof:
            continue
        numbers = tuple(value(row.get(field)) for field in fields)
        stamp = max(notice, update)
        old = versions.get(period)
        if old is None or stamp > old[0]:
            versions[period] = stamp, {numbers}
        elif stamp == old[0]:
            old[1].add(numbers)
    return {period: dict(zip(fields, next(iter(records)))) if len(records) == 1 else {}
            for period, (_, records) in versions.items() if len(records) == 1 or keep_conflicts}


def _tri_state(items):
    triggered = sum(item['warning'] is True for item in items)
    missing = sum(item['warning'] is None for item in items)
    clear = sum(item['warning'] is False for item in items)
    blocked = (triggered + missing) >= 3
    summary = (
        f'口径A（合同负债+预收）：触发 {triggered} / 数据不足 {missing} / 未触发 {clear}'
        + (' · 三态合计≥3，建议重点复核' if blocked else ' · 未达三态≥3提示线')
    )
    return {
        'caliber': 'A',
        'triggered_count': triggered,
        'missing_count': missing,
        'clear_count': clear,
        'tri_state_blocked': blocked,
        'tri_state_summary': summary,
    }


def assess(tables):
    income, balance, cash = [tables.get(name, {}) for name in TABLES]
    period = max(income, default=None)
    if not period:
        empty_items = [dict(label=label, warning=None, values=[], reason='缺少可核对的合并利润表')
                       for label in LABELS]
        return {'period': None, 'items': empty_items, **_tri_state(empty_items)}
    items = []

    def add(label, warning, values, reason):
        items.append(dict(label=label, warning=warning, values=values, reason=reason))

    def cell(data, p, field):
        return data.get(p, {}).get(field)

    def delta(data, p, base, field):
        a, b = cell(data, p, field), cell(data, base, field)
        return a - b if a is not None and b is not None else None

    def single(p, field):
        return cell(income, p, field) if p.endswith('03-31') else delta(income, p, shift(p, -1), field)

    def margin(p):
        revenue, cost = single(p, 'OPERATE_INCOME'), single(p, 'OPERATE_COST')
        return 100 * (1 - cost / revenue) if revenue and revenue > 0 and cost is not None and cost >= 0 else None

    periods = [shift(period, n) for n in (-2, -1, 0)]
    margins = [margin(p) for p in periods]
    ok = all(number is not None for number in margins)
    add(LABELS[0], margins[0] > margins[1] > margins[2] if ok else None,
        [[p, n, '%'] for p, n in zip(periods, margins)] + [['上年同季', margin(shift(period, -4)), '%']],
        '连续两季环比下降触发，同时看上年同季。')

    previous = shift(period, -4)
    for label, balance_field, flow_field in (
        (LABELS[1], 'INVENTORY', 'OPERATE_COST'), (LABELS[2], 'ACCOUNTS_RECE', 'OPERATE_INCOME'),
    ):
        def turnover(p):
            start = shift(p, -1)
            amounts = [cell(balance, day, balance_field) for day in (start, p)]
            flow = single(p, flow_field)
            if not flow or flow <= 0 or any(n is None or n < 0 for n in amounts):
                return None
            return mean(amounts) / flow * (date.fromisoformat(p) - date.fromisoformat(start)).days

        old, current = turnover(previous), turnover(period)
        yoy = (current / old - 1) * 100 if old and current is not None else None
        add(label, yoy >= 20 if yoy is not None else None,
            [[previous, old, '天'], [period, current, '天'], ['同比', yoy, '%']], '同比增加至少 20% 触发。')

    def contract_plus_advance(p):
        c = cell(balance, p, 'CONTRACT_LIAB')
        a = cell(balance, p, 'ADVANCE_RECEIVABLES')
        if c is None and a is None:
            return None
        return (c or 0) + (a or 0)

    inv = delta(balance, period, previous, 'INVENTORY')
    cl_now, cl_prev = contract_plus_advance(period), contract_plus_advance(previous)
    contract = cl_now - cl_prev if cl_now is not None and cl_prev is not None else None
    add(LABELS[3], inv > 0 and contract < 0 if inv is not None and contract is not None else None,
        [[f'{p} {label}', val, '元'] for p in (previous, period)
         for label, val in (('存货', cell(balance, p, 'INVENTORY')),
                            ('合同负债+预收', contract_plus_advance(p)))],
        '口径A：合同负债与预收款项合并计算；同比合计下降且存货增加触发。')

    def trailing(data, field):
        if period.endswith('12-31'):
            return cell(data, period, field)
        a, b = cell(data, f'{int(period[:4]) - 1}-12-31', field), delta(data, period, previous, field)
        return a + b if a is not None and b is not None else None

    profit, operating = trailing(income, 'NETPROFIT'), trailing(cash, 'NETCASH_OPERATE')
    ratio = operating / profit if profit is not None and profit > 0 and operating is not None else None
    add(LABELS[4], ratio < .8 if ratio is not None else None,
        [['经营现金流', operating, '元'], ['合并净利润', profit, '元'], ['比值', ratio, '倍']],
        '低于 0.8 触发，利润非正时仅核对原值。')
    return {'period': period, 'items': items, **_tri_state(items)}


def load(code, asof, slot=None, *, industry='', name='', market_cap=None, quote_date=''):
    from trade_credit import diagnosis
    payload, tables = _read_tables(code, asof)
    return {**payload, 'trade_credit': diagnosis(tables, industry, name, market_cap=market_cap, quote_date=quote_date)}


def _read_tables(code, asof):
    key = (code, asof)
    now = monotonic()
    with LOCK:
        cached = _CACHE.get(key)
        if cached is not None:
            expires, payload = cached
            if expires > now:
                return payload
            _CACHE.pop(key, None)
    sec = code + ('.SH' if code.startswith('6') else '.SZ')
    def read(item):
        table, fields = item
        try:
            requested = {'GBALANCE': CREDIT_FIELDS, 'GCASHFLOW': CASH_FIELDS}.get(table, fields)
            rows = fetch_rows(sec, table, requested)
            # Select original reports independently of new line-item conflicts.
            original = pack(rows, asof, fields)
            if table == 'GCASHFLOW':
                credit = pack(rows, asof, ('CONSTRUCT_LONG_ASSET',), keep_conflicts=True)
            elif table == 'GBALANCE':
                credit = pack(rows, asof, requested, keep_conflicts=True)
            else:
                credit = original
            return table, original, credit, None
        except (ValueError, OSError, TypeError, KeyError, RuntimeError):
            return table, {}, {}, table
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(read, TABLES.items()))
    errors = [error for _, _, _, error in results if error]
    if len(errors) == len(TABLES):
        raise OSError('公开财报暂不可用，请稍后重试')
    original = {table: data for table, data, _, _ in results}
    credit_tables = dict(original)
    for table, _, credit, _ in results:
        credit_tables['CAPEX' if table == 'GCASHFLOW' else table] = credit
    payload = ({**assess(original),
               'unavailable_tables': errors, 'source': '东方财富合并财报 · 当前可获得版本'},
               credit_tables)
    if not errors:
        with LOCK:
            expired = [k for k, (exp, _) in _CACHE.items() if exp <= now]
            for k in expired:
                _CACHE.pop(k, None)
            if len(_CACHE) >= _CACHE_MAX and key not in _CACHE:
                oldest = min(_CACHE, key=lambda k: _CACHE[k][0])
                _CACHE.pop(oldest, None)
            _CACHE[key] = (monotonic() + _CACHE_TTL, payload)
    return payload


def snapshot(code, industry='', *, name='', market_cap=None, quote_date=''):
    from public_research import is_financial

    if not re.fullmatch(r'(?:00|30|60|68)\d{4}', code, re.ASCII):
        raise ValueError('周期风险目前覆盖沪深 A 股')
    if is_financial(industry,name,code):
        return {'period': None, 'items': [], 'reason': '金融行业不适用这组工商业周转和现金流预警。'}
    today = datetime.now(timezone(timedelta(hours=8))).date()
    from simple_data import iso_day
    day = iso_day(quote_date)
    if not day or not 0 <= (today - day).days <= 7:
        market_cap, quote_date = None, ''
    return load(code, today.isoformat(), int(monotonic() // 600), industry=industry,
                name=name, market_cap=market_cap, quote_date=quote_date)
