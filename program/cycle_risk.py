"""Current-report research warnings. Independent of screening and historical backtests."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from statistics import mean
from time import monotonic
import json
import re

from lookup import read_public
from simple_data import number as value

TABLES = {
    'GINCOME': ('OPERATE_INCOME', 'OPERATE_COST', 'NETPROFIT'),
    'GBALANCE': ('INVENTORY', 'ACCOUNTS_RECE', 'CONTRACT_LIAB'),
    'GCASHFLOW': ('NETCASH_OPERATE',),
}
LABELS = ('单季毛利率', '存货周转天数', '应收账款周转天数', '合同负债与存货', 'TTM 经营现金流／净利润')
ENDS = ('03-31', '06-30', '09-30', '12-31')


def shift(period, count):
    year, quarter = divmod(int(period[:4]) * 4 + ENDS.index(period[5:]) + count, 4)
    return f'{year}-{ENDS[quarter]}'


def fetch_rows(sec, table, fields):
    params = {'reportName': 'RPT_F10_FINANCE_' + table,
              'columns': ','.join(('SECUCODE', 'REPORT_DATE', 'NOTICE_DATE', 'UPDATE_DATE', *fields)),
              'filter': f'(SECUCODE="{sec}")', 'pageSize': 16, 'pageNumber': 1,
              'sortColumns': 'REPORT_DATE', 'sortTypes': -1}
    response = json.loads(read_public('https://datacenter-web.eastmoney.com/api/data/v1/get', params))
    if not response.get('success'):
        raise OSError('财报接口暂不可用')
    return [row for row in (response.get('result') or {}).get('data') or [] if row.get('SECUCODE') == sec]


def pack(rows, asof, fields):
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
    return {period: dict(zip(fields, next(iter(records)))) for period, (_, records) in versions.items()
            if len(records) == 1}


def assess(tables):
    income, balance, cash = [tables.get(name, {}) for name in TABLES]
    period = max(income, default=None)
    if not period:
        return {'period': None, 'items': [dict(label=label, warning=None, values=[], reason='缺少可核对的合并利润表')
                                          for label in LABELS]}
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

    inv, contract = (delta(balance, period, previous, field) for field in ('INVENTORY', 'CONTRACT_LIAB'))
    add(LABELS[3], inv > 0 and contract < 0 if inv is not None and contract is not None else None,
        [[f'{p} {label}', cell(balance, p, field), '元'] for p in (previous, period)
         for label, field in (('存货', 'INVENTORY'), ('合同负债', 'CONTRACT_LIAB'))],
        '同比合同负债下降且存货增加触发。')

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
    return {'period': period, 'items': items}


@lru_cache(maxsize=80)
def load(code, asof, slot):
    sec = code + ('.SH' if code.startswith('6') else '.SZ')
    def read(item):
        table, fields = item
        try:
            return table, pack(fetch_rows(sec, table, fields), asof, fields), None
        except (ValueError, OSError, TypeError, KeyError, RuntimeError):
            return table, {}, table
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(read, TABLES.items()))
    errors = [error for _, _, error in results if error]
    if len(errors) == len(TABLES):
        raise OSError('公开财报暂不可用，请稍后重试')
    return {**assess({table: data for table, data, _ in results}),
            'unavailable_tables': errors, 'source': '东方财富合并财报 · 当前可获得版本'}


def snapshot(code, industry='', *, name=''):
    from public_research import is_financial

    if not re.fullmatch(r'(?:00|30|60|68)\d{4}', code):
        raise ValueError('周期风险目前覆盖沪深 A 股')
    if is_financial(industry,name,code):
        return {'period': None, 'items': [], 'reason': '金融行业不适用这组工商业周转和现金流预警。'}
    return load(code, datetime.now(timezone(timedelta(hours=8))).date().isoformat(), int(monotonic() // 600))
