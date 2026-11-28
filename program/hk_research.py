"""Public Hong Kong securities lookup with separate quote and filing currencies."""

import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from unicodedata import normalize

from lookup import read_public


MARKET = {'market': 'HK', 'exchange': 'HKEX'}
FILING_URL = 'https://www.hkexnews.hk/'
FINANCE_URL = 'https://datacenter.eastmoney.com/securities/api/data/v1/get'
REPORT_SOURCE = '东方财富港股 F10'
QUOTE_SOURCE = '腾讯港股行情'
NO_VALUATION = '未核实同股类、同币种的 TTM 每股利润；市赚率和神奇公式暂不计算。'
HK_CODE = re.compile(r'(?:hk\.?([0-9]{1,5})|([0-9]{1,5})\.?hk|([0-9]{5}))', re.I)
NAMES = {
    '00700.HK': '腾讯控股',
    '01211.HK': '比亚迪股份',
    '03690.HK': '美团-W',
    '09988.HK': '阿里巴巴-W',
    '01810.HK': '小米集团-W',
    '02600.HK': '中国铝业',
    '00388.HK': '香港交易所',
    '00300.HK': '美的集团',
}
CURRENCIES = {'人民币': 'CNY', '港元': 'HKD', '港币': 'HKD', '美元': 'USD',
              'CNY': 'CNY', 'RMB': 'CNY', 'HKD': 'HKD', 'USD': 'USD'}


def canonical_code(value, *, market_selected=False):
    match = HK_CODE.fullmatch(value)
    if match:
        digits = next(value for value in match.groups() if value)
    elif market_selected and re.fullmatch(r'[0-9]{1,4}', value):
        digits = value
    else:
        return None
    if not int(digits):
        raise ValueError('请输入有效的港股代码')
    return digits.zfill(5) + '.HK'


def identity(code, name=None):
    return {'code': code, 'name': name or NAMES.get(code, code), **MARKET,
            'source_url': FILING_URL}


def suggestions(query, exact=None):
    obj = json.loads(read_public('https://searchapi.eastmoney.com/api/suggest/get',
                                 {'input': exact[:5] if exact else query, 'type': 14, 'count': 30}))
    items = (obj.get('QuotationCodeTable') or {}).get('Data') or []
    rows = {}
    for item in items:
        digits, name = item.get('Code', ''), item.get('Name')
        if (not isinstance(digits, str) or not re.fullmatch(r'[0-9]{5}', digits) or digits == '00000'
                or item.get('Classify') != 'HK' or item.get('JYS') != 'HK'
                or str(item.get('TypeUS')) != '3' or item.get('QuoteID') != '116.' + digits
                or not isinstance(name, str) or not name.strip()):
            continue
        code = canonical_code(digits)
        if exact is None or exact == code:
            rows[code] = identity(code, name.strip())
    return rows


def search(query, *, online, exact=None):
    key = normalize('NFKC', query).casefold()
    local = {code: identity(code, name) for code, name in NAMES.items()
             if (exact == code if exact else key in name.casefold())}
    if not online:
        return local, '' if local else '港股目录联网后可继续查询。'
    try:
        matches = suggestions(query, exact)
    except (OSError, ValueError, TypeError, AttributeError):
        # 直接代码仍可尝试独立的行情和财报来源。
        if exact and not local:
            local[exact] = identity(exact)
        return local, '港股目录暂不可用，数据以详情页查询为准。'
    return {**local, **matches}, '' if local or matches else '未找到港股，请试完整简称或股票代码。'


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def parse_quote(body, code, *, now=None):
    match = re.search(r'v_hk' + code[:5] + r'="([^"]+)"', body)
    if not match:
        return None
    parts = match[1].split('~')
    if len(parts) < 33 or parts[0] != '100' or parts[2] != code[:5]:
        return None
    # The Tencent Hong Kong format ends in quote currency, market status and market code.
    currency = CURRENCIES.get(parts[-3])
    price = _number(parts[3])
    try:
        timestamp = datetime.strptime(parts[30], '%Y/%m/%d %H:%M:%S')
    except ValueError:
        return None
    timestamp = timestamp.replace(tzinfo=timezone(timedelta(hours=8)))
    now = now.astimezone(timestamp.tzinfo) if now is not None else datetime.now(timestamp.tzinfo)
    if not currency or price is None or price <= 0 or timestamp > now:
        return None
    return {'name': parts[1].strip(), 'price': price, 'currency': currency,
            'time': timestamp.isoformat(timespec='seconds'), 'source': QUOTE_SOURCE,
            'stale': (now.date() - timestamp.date()).days > 7}


def _quote(code):
    return parse_quote(read_public('https://qt.gtimg.cn/', {'q': 'hk' + code[:5]}, 'gb18030'), code)


def _financial_data(code, report, columns, *, annual=False):
    params = {'reportName': report, 'columns': columns, 'source': 'F10', 'client': 'PC',
              'filter': f'(SECUCODE="{code}")', 'pageNumber': 1, 'pageSize': 9}
    if report == 'RPT_HKF10_FN_MAININDICATOR':
        params.update(sortTypes=-1, sortColumns='STD_REPORT_DATE')
    if annual:
        params['filter'] += '(DATE_TYPE_CODE="001")'
    obj = json.loads(read_public(FINANCE_URL, params))
    return (obj.get('result') or {}).get('data') or []


def _currency_rows(code):
    result = _financial_data(code, 'RPT_CUSTOM_HKSK_APPFN_CASHFLOW_SUMMARY',
                             'SECUCODE,SECURITY_CODE,SECURITY_NAME_ABBR,START_DATE,REPORT_DATE,FISCAL_YEAR,CURRENCY,ACCOUNT_STANDARD,REPORT_TYPE')
    return result[0].get('REPORT_LIST', []) if result else []


def _indicators(code, *, annual=False):
    return _financial_data(code, 'RPT_HKF10_FN_MAININDICATOR', 'HKF10_FN_MAININDICATOR', annual=annual)


def _day(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def parse_reports(indicators, summaries, code, today):
    """Pair report-native currency with exact security and reporting period."""
    def report_key(row):
        return (_day(row.get('START_DATE')), _day(row.get('REPORT_DATE')))

    metadata = {}
    for raw in summaries:
        start, period = key = report_key(raw)
        if raw.get('SECUCODE') != code or not start or not period or start > period or period > today:
            continue
        value = (CURRENCIES.get(raw.get('CURRENCY')), raw.get('REPORT_TYPE'))
        metadata[key] = value if metadata.get(key, value) == value else (None, None)

    reports = {}
    financial_fields = {'revenue': 'OPERATE_INCOME', 'profit': 'HOLDER_PROFIT'}
    for raw in indicators:
        start, period = key = report_key(raw)
        if raw.get('SECUCODE') != code or not start or not period or start > period or period > today:
            continue
        currency, report_type = metadata.get(key, (None, None))
        annual = raw.get('DATE_TYPE_CODE') == '001'
        row = {'period': period.isoformat(), 'start': start.isoformat(), 'ann': None,
               'annual': annual, 'report_type': report_type or ('年度' if annual else '报告期'),
               'source': REPORT_SOURCE, 'currency': currency, 'revenue_basis': '营业收入',
               'roe': _number(raw.get('ROE_AVG')), 'debt': _number(raw.get('DEBT_ASSET_RATIO')),
               'net_margin': _number(raw.get('NET_PROFIT_RATIO'))}
        row.update({key: _number(raw.get(field)) if currency else None for key, field in financial_fields.items()})
        if any(row.get(key) is not None for key in ('roe', 'debt', 'net_margin', *financial_fields)):
            reports[period] = row if reports.get(period, row) == row else None
    return [reports[period] for period in sorted(reports, reverse=True) if reports[period] is not None]


def _optional(future, fallback):
    try:
        return future.result()
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return fallback


def fetch(code):
    if canonical_code(code) != code:
        raise ValueError('请输入有效的港股代码')
    with ThreadPoolExecutor(max_workers=4) as pool:
        quote = pool.submit(_quote, code)
        metadata = pool.submit(_currency_rows, code)
        interim = pool.submit(_indicators, code)
        annual = pool.submit(_indicators, code, annual=True)
        filings = _optional(interim, []) + _optional(annual, [])
        rows = parse_reports(filings, _optional(metadata, []), code,
                             datetime.now(timezone(timedelta(hours=8))).date())
        quote = _optional(quote, None)
    if quote and not rows and code not in NAMES and not suggestions(code, code):
        # The quote protocol also lists warrants. A quote alone does not establish an equity identity.
        raise RuntimeError('港股目录未确认该代码为股票。请核对代码，或查阅港交所披露。')
    exact_names = {row['SECURITY_NAME_ABBR'].strip() for row in filings
                   if row.get('SECUCODE') == code and isinstance(row.get('SECURITY_NAME_ABBR'), str)
                   and row['SECURITY_NAME_ABBR'].strip()}
    name = (quote or {}).get('name') or (next(iter(exact_names)) if len(exact_names) == 1 else None)
    if not quote and not rows:
        raise RuntimeError('港股来源暂未返回该证券的可用行情或财报。请核对代码，或查阅港交所披露。')
    result = {**identity(code, name), 'rows': rows, 'quote': quote, 'source': REPORT_SOURCE,
              'valuation_reason': NO_VALUATION,
              'research': {'market': 'HK', 'current': {'state': 'not_applicable', 'reason': NO_VALUATION},
                           'history': {'state': 'not_applicable', 'reason': NO_VALUATION, 'points': []},
                           'magic': {'state': 'not_applicable', 'reason': NO_VALUATION}}}
    if not rows:
        result['reports_reason'] = '财报来源暂无可用数据，可查阅港交所披露。'
    if not quote:
        result['quote_reason'] = '行情来源暂无报价，或未能确认报价币种与时间。'
    return result
