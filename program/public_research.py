"""免费网页版估值与财报口径。历史、最新、排名各自验证时点。"""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from statistics import mean
from urllib.parse import urlencode
from urllib.request import urlopen

from capital_ranking import guard_roc, rank
from engine import trailing_value
from lookup import read_public
from report_selection import ReportConflict

BEIJING = timezone(timedelta(hours=8))
SOURCE = '东方财富'
BALANCE_FIELDS = {
    'assets': 'TOTAL_ASSETS', 'equity': 'TOTAL_EQUITY', 'liabilities': 'TOTAL_LIABILITIES',
    'parent_equity': 'TOTAL_PARENT_EQUITY', 'minority': 'MINORITY_EQUITY',
    'cash': 'MONETARYFUNDS', 'fixed': 'FIXED_ASSET',
    'current_assets': 'TOTAL_CURRENT_ASSETS', 'current_liabilities': 'TOTAL_CURRENT_LIAB',
}
CURRENT_DEBT = ('SHORT_LOAN', 'SHORT_BOND_PAYABLE', 'NONCURRENT_LIAB_1YEAR')
OTHER_DEBT = ('LONG_LOAN', 'BOND_PAYABLE', 'LEASE_LIAB')
NONCOMPARABLE = ('银行', '保险', '证券', '金融', '信托', '期货', '公用', '电力', '燃气', '供水', '水务')
MAGIC_BASIS = ('公开版近似口径：EBIT＝利润总额＋财务费用中的利息支出；'
               'EV＝总市值＋已披露的指定融资负债＋少数股东权益＋已披露优先股－货币资金；'
               '经营资本＝流动资产－货币资金－流动负债＋已披露的指定流动融资负债＋固定资产。'
               '未列金额的融资分项不纳入加总，可能低估实际带息债务。')


def normalize(raw, sec, fields):
    from simple_data import iso_day, number
    rows = {}
    conflicts = set()
    for item in raw:
        if item.get('SECUCODE') != sec or item.get('CURRENCY') not in ('CNY', None):
            continue
        period, ann, revised = [str(item.get(key) or '')[:10]
                                for key in ('REPORT_DATE', 'NOTICE_DATE', 'UPDATE_DATE')]
        if not iso_day(period) or not iso_day(ann) or period > ann:
            continue
        available = max(ann, revised) if iso_day(revised) else ann
        row = dict(period=period, ann=ann, available_at=available, source=SOURCE)
        row.update({key: number(item.get(field)) for key, field in fields.items()})
        key = (period, available)
        if key in rows and rows[key] != row:
            conflicts.add(key)
        rows[key] = row
    return [row if key not in conflicts else {**row, 'conflict': True} for key, row in rows.items()]


def known(rows, day, *, strict=False):
    chosen = {}
    for row in rows:
        available = row['available_at']
        if available > day or (strict and available == day):
            continue
        earlier = chosen.get(row['period'])
        if earlier is None or available > earlier['available_at']:
            chosen[row['period']] = row
    if any(row.get('conflict') for row in chosen.values()):
        raise ReportConflict('同一报告期和可用日期有冲突')
    return chosen


def five_year_roe(reports, day):
    latest_year = int(day[:4])
    periods = sorted((key for key in reports if key.endswith('-12-31')), reverse=True)[:5]
    # 距最近年报过远时，不能拿更早的五年补出看似有效的估值。
    if len(periods) != 5 or int(periods[0][:4]) < latest_year-2 or int(periods[0][:4])-int(periods[-1][:4]) != 4:
        return None
    values = [reports[key].get('roe') for key in periods]
    return mean(values) if all(value is not None for value in values) else None


def current_ratio(indicators, quote, today):
    result = dict(ratio=None, pe=None, roe=None, quote_time=quote.get('time'), quote_day=quote.get('day'),
                  quote_source=quote.get('source'), report_date=None)
    day, cap = quote.get('day'), quote.get('cap')
    if not day or not cap or not 0 <= (today-datetime.fromisoformat(day).date()).days <= 7:
        return {**result, 'reason': '缺少有效市值时点，或行情超过七个自然日'}
    reports = known(indicators, day, strict=True)
    period = max(reports, default='')
    profit = trailing_value(reports, period, 'profit') if period else None
    roe = five_year_roe(reports, day)
    result.update(roe=roe, report_date=period or None)
    if (not period or (today-datetime.fromisoformat(period).date()).days > 400
            or profit is None or profit <= max(1, cap * 1e-8)):
        return {**result, 'reason': '缺少时效有效的正TTM归母利润'}
    result['pe'] = cap / profit
    if roe is None or roe <= 0:
        return {**result, 'reason': '缺少连续五年加权ROE，或均值非正'}
    return {**result, 'ratio': result['pe']/roe, 'reason': ''}


def historical_ratio(indicators, values, today):
    from simple_data import iso_day, number
    quotes, conflict = {}, set()
    for item in values:
        day, pe = str(item.get('date') or ''), number(item.get('value'))
        quote_day = iso_day(day)
        if not quote_day or quote_day.weekday()>=5 or quote_day > today or pe is None or pe <= 0:
            continue
        if day in quotes and quotes[day] != pe:
            conflict.add(day)
        quotes[day] = pe
    latest_by_month = {}
    for day in sorted(quotes.keys()-conflict):
        if day[5:7] in ('03','06','09','12'):
            latest_by_month[day[:7]] = day
    points = []
    for day in list(latest_by_month.values())[-21:]:
        reports = known(indicators, day, strict=True)
        roe = five_year_roe(reports, day)
        if roe is None or roe <= 0:
            continue
        pe = quotes[day]
        point = dict(quote_date=day, report_date=max(reports), pe=pe, roe=roe, ratio=pe/roe)
        if points:
            previous = points[-1]
            point.update(pe_change=(pe-previous['pe'])/previous['roe'],
                         roe_change=pe/roe-pe/previous['roe'])
        points.append(point)
    return {'points':points,'source':'AKShare · 百度股市通历史TTM PE',
            'note':'每个季度末月份取来源最后一个有记录的工作日。ROE只用行情日前可确认可用的版本；来源未提供历史PE的修订档案。'}


def public_magic(quote, balances, income, period):
    result = dict(period=period, quote_day=quote.get('day'), basis=MAGIC_BASIS)
    industry = quote.get('industry')
    if not industry or any(word in industry for word in NONCOMPARABLE):
        return {**result,'reason':'该行业不适用，或行业未核验'}
    if not quote.get('cap') or not period or not quote.get('day'):
        return {**result,'reason':'缺少有效市值或报告期'}
    row = balances.get(period,{})
    required = ('assets','cash','fixed','current_assets','current_liabilities')
    if any(row.get(key) is None or row[key] < 0 for key in required):
        return {**result,'reason':'缺少可核验的总资产、货币资金、固定资产或流动项目'}
    minority = row.get('minority')
    if minority is None and row.get('equity') is not None and row.get('parent_equity') is not None:
        minority = row['equity']-row['parent_equity']
    disclosed_debt = {key:row[key] for key in CURRENT_DEBT+OTHER_DEBT if row.get(key) is not None}
    if minority is None or not disclosed_debt or min(disclosed_debt.values()) < 0:
        return {**result,'reason':'缺少可核验的少数股东权益或融资负债'}
    ebit = trailing_value(income, period, 'ebit')
    if ebit is None or ebit <= 0:
        return {**result,'reason':'缺少同口径正TTM EBIT'}
    ev = quote['cap'] + sum(disclosed_debt.values()) + minority + (row.get('preferred') or 0) - row['cash']
    capital = row['current_assets']-row['cash']-row['current_liabilities']+sum(
        disclosed_debt[key] for key in CURRENT_DEBT if key in disclosed_debt)+row['fixed']
    if ev <= 0:
        return {**result,'reason':'近似企业价值非正'}
    return guard_roc({**result,'ebit':ebit,'ev':ev,'capital':capital,'earnings_yield':100*ebit/ev,
                      'disclosed_debt':disclosed_debt}, row['assets'])


def dupont_reports(balances, income, disclosed):
    from simple_data import dupont
    reports = []
    for period, balance in balances.items():
        item = income.get(period,{})
        net, revenue = item.get('net'), item.get('revenue')
        reports.append({**balance,'revenue':revenue,'profit':item.get('profit'),'roe':disclosed.get(period,{}).get('roe'),
                        'net_margin':100*net/revenue if net is not None and revenue and revenue>0 else None})
    return dupont(reports)


def rank_daily(rows):
    def compare(predicate, stamp):
        cohort = [(row,stamp(row)) for row in rows if predicate(row)]
        group = max((value for _,value in cohort),default='')
        return group, [row for row,value in cohort if value==group]

    ratio_day, ratio_rows = compare(lambda r:r.get('research',{}).get('current',{}).get('ratio') is not None,
                                   lambda r:r['research']['current']['quote_day'])
    annual, dupont_rows = compare(lambda r: bool(r.get('research',{}).get('dupont')) and
                                  r['research']['dupont'][0].get('implied_roe') is not None,
                                  lambda r:r['research']['dupont'][0]['period'])
    magic_stamp, magic_rows = compare(lambda r:r.get('research',{}).get('magic',{}).get('return_on_capital') is not None,
                                      lambda r:(r['research']['magic']['quote_day'],r['research']['magic']['period']))
    for row in magic_rows:
        values=row['research']['magic']
        row.update(magic_ey=values['earnings_yield'],magic_roc=values['return_on_capital'])
    rank(magic_rows)
    boards = {}
    for mode, group, pool, key, descending in (
        ('ratio',ratio_day,ratio_rows,lambda r:r['research']['current']['ratio'],False),
        ('dupont',annual,dupont_rows,lambda r:r['research']['dupont'][0]['implied_roe'],True),
        ('magic',magic_stamp,magic_rows,lambda r:r['magic_rank'],False),
    ):
        ordered = sorted(pool,key=lambda row:((-1 if descending else 1)*key(row),row['code']))
        values = []
        previous = None
        for index,row in enumerate(ordered,1):
            value = key(row)
            if value != previous:
                position = index
            values.append(dict(code=row['code'],place=position,value=value))
            previous = value
        boards[mode] = dict(group=group,rows=values)
    return boards


def market_quote(sec, today):
    from simple_data import number
    code, exchange = sec.split('.')
    if exchange not in ('SH','SZ'):
        return {}
    secid=('1.' if exchange=='SH' else '0.')+code
    def verified(market,dt,industry,source):
        if (market and market>0 and dt <= datetime.now(BEIJING)+timedelta(minutes=5)
                and dt.weekday()<5 and 0 <= (today-dt.date()).days <= 7):
            return {'cap':market,'day':dt.date().isoformat(),'time':dt.isoformat(),
                    'industry':str(industry or ''),'source':source}
        return {}

    def get(endpoint,params):
        with urlopen('https://push2.eastmoney.com/api/qt/'+endpoint+'?'+urlencode(params),timeout=4) as response:
            return json.load(response).get('data') or {}

    def fallback_industry():
        try:
            payload=json.loads(read_public('https://datacenter-web.eastmoney.com/api/data/v1/get',{
                'reportName':'RPT_DMSK_FN_INCOME','columns':'SECUCODE,INDUSTRY_NAME',
                'filter':f'(SECUCODE="{sec}")','pageSize':1,'pageNumber':1,'sortColumns':'REPORT_DATE','sortTypes':-1}))
            for row in (payload.get('result') or {}).get('data') or ():
                if row.get('SECUCODE') == sec:
                    return row.get('INDUSTRY_NAME')
        except (OSError,ValueError):
            return None

    try:
        rows = get('ulist.np/get',{'secids':secid,'fields':'f12,f20,f124,f100','fltt':2}).get('diff') or []
        if isinstance(rows,dict):
            rows=rows.values()
        for row in rows:
            stamp = number(row.get('f124'))
            if row.get('f12') == code and stamp and stamp > 0:
                quote=verified(number(row.get('f20')),datetime.fromtimestamp(stamp,BEIJING),row.get('f100'),SOURCE)
                if quote:return quote
    except (OSError,ValueError,OverflowError):
        pass
    try:
        with urlopen('https://qt.gtimg.cn/?'+urlencode({'q':exchange.lower()+code}),timeout=4) as response:
            values=response.read(8192).decode('gb18030').strip().split('~')
        if len(values)>45 and values[2]==code:
            cap=number(values[45])
            stamp=datetime.strptime(values[30],'%Y%m%d%H%M%S').replace(tzinfo=BEIJING)
            quote=verified(cap*1e8 if cap else None,stamp,None,'腾讯行情')
            if quote:
                quote['industry']=fallback_industry()
                return quote
    except (OSError,ValueError):
        pass
    return {}


def statements(sec, table, dates):
    code, exchange = sec.split('.')
    dates = list(dict.fromkeys(dates))
    base = 'https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/'
    rows = []
    for index in range(0,len(dates),5):
        piece = dates[index:index+5]
        payload = json.loads(read_public(base+table+'AjaxNew', {
            'companyType':'4','reportDateType':'0','reportType':'1',
            'code':exchange+code,'dates':','.join(piece)}))
        rows.extend(row for row in payload.get('data') or [] if str(row.get('REPORT_DATE',''))[:10] in piece)
    return rows


def fetch_analysis(sec, history=False):
    import akshare as ak
    from daily_companies import beijing_day
    today = beijing_day()
    day = today.isoformat()
    fields='SECUCODE,CURRENCY,REPORT_DATE,NOTICE_DATE,UPDATE_DATE,PARENTNETPROFIT,KCFJCXSYJLR,ROEJQ,TOTALOPERATEREVE'
    try:
        response=json.loads(read_public('https://datacenter-web.eastmoney.com/api/data/v1/get',{
            'reportName':'RPT_F10_FINANCE_MAINFINADATA','columns':fields,'filter':f'(SECUCODE="{sec}")',
            'pageSize':100,'pageNumber':1,'sortColumns':'REPORT_DATE','sortTypes':-1}))
        raw=(response.get('result') or {}).get('data') or []
    except (OSError,ValueError):
        raw=[]
    if not raw:
        raw=ak.stock_financial_analysis_indicator_em(symbol=sec,indicator='按报告期').to_dict('records')
    indicators = normalize(raw,sec,{'profit':'PARENTNETPROFIT','deduct':'KCFJCXSYJLR',
                                    'roe':'ROEJQ','revenue':'TOTALOPERATEREVE'})
    current = known(indicators,day,strict=True)
    periods = sorted(current,reverse=True)
    if not periods:
        return {'rows':[],'research':{}}
    annual = [period for period in periods if period.endswith('-12-31')][:6 if history else 2]
    latest = periods[0]
    year = int(latest[:4])
    ttm = [latest] if latest.endswith('-12-31') else [latest,f'{year-1}-12-31',str(year-1)+latest[4:]]

    def safe(func, default):
        try:
            return func()
        except Exception:
            # 免费上游独立降级，例如报表缺失不影响历史估值读取。
            return default

    with ThreadPoolExecutor(max_workers=4) as pool:
        quote_job = pool.submit(safe,lambda:market_quote(sec,today),{})
        balance_job = pool.submit(safe,lambda:statements(sec,'zcfzb',[latest,*annual]),[])
        income_job = pool.submit(safe,lambda:statements(sec,'lrb',[*ttm,*(annual[:5] if history else annual[:1])]),[])
        historical_job = pool.submit(safe,lambda:ak.stock_zh_valuation_baidu(
            symbol=sec[:6],indicator='市盈率(TTM)',period='近五年').to_dict('records'),[]) if history else None

    quote = quote_job.result()
    balance = normalize(balance_job.result(),sec,{**BALANCE_FIELDS,
        **{field:field for field in CURRENT_DEBT+OTHER_DEBT},'preferred':'PREFERRED_SHARES'})
    income = normalize(income_job.result(),sec,{'net':'NETPROFIT','revenue':'TOTAL_OPERATE_INCOME',
        'tax_before':'TOTAL_PROFIT','interest':'FE_INTEREST_EXPENSE','profit':'PARENT_NETPROFIT'})
    for item in income:
        if item['tax_before'] is not None and item['interest'] is not None and item['interest']>=0:
            item['ebit'] = item['tax_before']+item['interest']
    balances_now = safe(lambda:known(balance,day,strict=True),{})
    income_now = safe(lambda:known(income,day,strict=True),{})
    ratio = current_ratio(indicators,quote,today)
    magic_day = quote.get('day') or day
    magic_period = ratio.get('report_date')
    if not magic_period or (today-datetime.fromisoformat(magic_period).date()).days>400:
        magic_period = None
    return {'rows':[current[period] for period in periods[:12]],
            'research':{'current':ratio,
                        'dupont':dupont_reports(balances_now,income_now,current),
                        'magic':public_magic(quote,safe(lambda:known(balance,magic_day,strict=True),{}),
                                            safe(lambda:known(income,magic_day,strict=True),{}),magic_period),
                        'history':safe(lambda:historical_ratio(indicators,historical_job.result(),today),{'points':[]})
                                  if historical_job else None}}
