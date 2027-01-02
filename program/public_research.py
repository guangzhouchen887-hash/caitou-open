"""免费网页版估值与财报口径。历史、最新、排名各自验证时点。"""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from statistics import mean, pstdev
from urllib.parse import urlencode
from urllib.request import urlopen

from capital_ranking import guard_roc, number as finite_number, rank
from disclosed_roe import disclosed_roe
from engine import trailing_value
from lookup import read_public
from report_selection import ReportConflict
from d2_benchmark import broad_cycle_match, sustainability_observation
from valuation_reference import annual_roe_reference, incremental_equity_return, scenario_returns

BEIJING = timezone(timedelta(hours=8))
SOURCE = '东方财富'
STATEMENT_REPORTS = {'zcfzb': 'GBALANCE', 'lrb': 'GINCOME', 'xjllb': 'GCASHFLOW'}
BALANCE_FIELDS = {
    'assets': 'TOTAL_ASSETS', 'equity': 'TOTAL_EQUITY', 'liabilities': 'TOTAL_LIABILITIES',
    'parent_equity': 'TOTAL_PARENT_EQUITY', 'minority': 'MINORITY_EQUITY',
    'cash': 'MONETARYFUNDS', 'fixed': 'FIXED_ASSET',
    'current_assets': 'TOTAL_CURRENT_ASSETS', 'current_liabilities': 'TOTAL_CURRENT_LIAB',
    'goodwill': 'GOODWILL', 'inventory': 'INVENTORY', 'receivables': 'ACCOUNTS_RECE',
}
CURRENT_DEBT = ('SHORT_LOAN', 'SHORT_BOND_PAYABLE', 'NONCURRENT_LIAB_1YEAR')
OTHER_DEBT = ('LONG_LOAN', 'BOND_PAYABLE', 'LEASE_LIAB')
FINANCE = ('银行', '保险', '证券', '券商', '金融', '信托', '期货')
FINANCE_RATIO_NOTICE = '金融行业单独研究，市赚率可在个股内查看，通用同日排序不纳入。'
UTILITIES = ('公用', '电力', '燃气', '供水', '水务')
MIN_ROE_PERCENT = 0.1
OPERATING_BASE_MIN = 1_000_000
OPERATING_DECLINE_PERCENT = 50
OPERATING_PERIOD_MAX_AGE = 180
PRIOR_QUARTER_END = {'06-30':'03-31','09-30':'06-30','12-31':'09-30'}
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
        updated = revised if iso_day(revised) else None
        floor = max(ann,updated) if updated else None
        # Existing current-report computations use the conservative earliest date
        # for this provider row. Historical ROE distinguishes it from a dated filing.
        available = floor or ann
        row = dict(period=period, ann=ann, available_at=available, source=SOURCE,
                   provider_updated_at=updated, snapshot_not_before=floor,
                   date_basis='provider' if floor else 'unverified')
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
    rows = annual_roe_inputs(reports, day)
    return mean(row['roe'] for row in rows) if rows and all(row['roe'] is not None for row in rows) else None


def annual_roe_inputs(reports, day, newest_annual=None):
    latest_year = int(day[:4])
    periods = sorted((key for key in reports if key.endswith('-12-31')), reverse=True)[:5]
    if (len(periods) != 5 or int(periods[0][:4]) < latest_year-2
            or int(periods[0][:4])-int(periods[-1][:4]) != 4
            or newest_annual and periods[0] != newest_annual):
        return []
    return [dict(period=period, **{key:reports[period].get(key) for key in ('roe','ann','available_at','source')})
            for period in reversed(periods)]


def last_announced(rows, day, annual=False):
    return max((row['period'] for row in rows
                if (row.get('ann') or row['available_at']) < day
                and (not annual or row['period'].endswith('-12-31'))), default=None)


def recent_operating(rows, day, industry):
    """比较归母扣非单季利润，对没有可比正基期的公司保留待复核。"""
    from simple_data import iso_day, number
    out=dict(state='review',period=None,prior_period=None,current=None,previous=None,yoy=None,
             reason='',source=SOURCE,inputs=[],as_of=day,
             rule={'minimum_base':OPERATING_BASE_MIN,'decline_percent':OPERATING_DECLINE_PERCENT})
    newest=last_announced(rows,day)
    out['period']=newest
    if industry and any(word in industry for word in FINANCE):
        return {**out,'state':'not_applicable','reason':'金融行业不纳入此通用筛选规则'}
    if not newest:
        return {**out,'period':newest,'reason':'最新已披露财报的可用版本未收录'}
    year,suffix=int(newest[:4]),newest[5:]
    prior=f'{year-1}-{suffix}'
    out.update(period=newest,prior_period=prior)
    previous_end=PRIOR_QUARTER_END.get(suffix)
    if suffix!='03-31' and not previous_end:
        return {**out,'reason':'最新报告期不是标准季度'}
    if (iso_day(day)-iso_day(newest)).days>OPERATING_PERIOD_MAX_AGE:
        return {**out,'reason':'最近报告期距核对日超过180个自然日'}
    periods=[newest,prior]
    try:
        reports=known((row for row in rows if row['period'] in periods),day,strict=True)
    except ReportConflict:
        return {**out,'reason':'同一财报版本存在冲突，单季利润待复核'}
    if newest not in reports:
        return {**out,'reason':'最新已披露财报的可用版本未收录'}
    selected=[reports.get(period,{}) for period in periods]
    if previous_end:
        periods.extend((f'{year}-{previous_end}',f'{year-1}-{previous_end}'))
        for closing,period in zip(selected[:2],periods[2:]):
            # 相减时只选对应累计终值可用当日已经存在的前季财报版本。
            matches=[row for row in rows if row['period']==period]
            try:
                earlier=known(matches,closing['available_at']).get(period,{}) if closing else {}
            except ReportConflict:
                earlier={}
            selected.append(earlier)
    out['inputs']=[dict(period=period, **{field:item.get(field) for field in ('deduct','ann','available_at','source')})
                   for period,item in zip(periods,selected)]
    values=[number(item.get('deduct')) for item in selected]
    if any(value is None for value in values):
        return {**out,'reason':'缺少当季、去年同期或用于相减的前季累计归母扣非利润'}
    sources={item.get('source') for item in selected}
    if len(sources)!=1 or not all(sources):
        return {**out,'reason':'用于还原单季的累计财报来源不一致'}
    for item,value in zip(selected,values):
        if any(row['period']==item['period'] and row['available_at']<=item['available_at']
               and (row.get('conflict') or (number(row.get('deduct')) not in (None,value))) for row in rows):
            return {**out,'reason':'累计扣非利润存在不同版本，缺少同口径重述依据'}
    current,base=values[:2]
    if previous_end:
        current-=values[2]
        base-=values[3]
    out.update(current=current,previous=base,source=next(iter(sources)))
    if base<OPERATING_BASE_MIN:
        return {**out,'reason':'去年同季归母扣非利润基数非正或低于100万元，同比待复核'}
    if not industry:
        return {**out,'reason':'行业未核验，暂不应用通用下降标签'}
    yoy=100*(current-base)/base
    out['yoy']=yoy
    if current<0:
        return {**out,'state':'severe','reason':'单季归母扣非利润由盈转亏'}
    if yoy<=-OPERATING_DECLINE_PERCENT:
        return {**out,'state':'severe','reason':'单季归母扣非利润同比下降至少50%'}
    return {**out,'state':'normal','reason':'未达到单季扣非利润大幅下降的阈值'}


def current_ratio(indicators, quote, today, balances=None):
    from simple_data import iso_day, number
    result = dict(ratio=None, pe=None, roe=None, quote_time=quote.get('time'), quote_day=quote.get('day'),
                  quote_source=quote.get('source'), report_date=None)
    day, cap = quote.get('day'), quote.get('cap')
    quote_day = iso_day(day)
    if not quote_day or not cap or cap <= 0 or not 0 <= (today-quote_day).days <= 7:
        return {**result, 'reason': '缺少有效市值时点，或行情超过七个自然日', 'state':'upstream_unavailable'}
    quote_price = number(quote.get('price'))
    if quote_price is not None and quote_price > 0:
        result['price'] = quote_price
    reports = known(indicators, day, strict=True)
    period = max(reports, default='')
    visible = last_announced(indicators, day)
    profit = trailing_value(reports, period, 'profit') if period else None
    inputs = annual_roe_inputs(reports, day, last_announced(indicators, day, annual=True))
    roe = mean(row['roe'] for row in inputs) if inputs and all(row['roe'] is not None for row in inputs) else None
    result.update(roe=roe, report_date=period or None, latest_visible_report_date=visible,
                  roe_years=inputs, market_cap=cap, ttm_profit=profit)
    if visible and visible != period:
        return {**result,'reason':'最新已披露财报的当时版本未收录','state':'history_unavailable'}
    if not period or (quote_day-date.fromisoformat(period)).days > 400 or profit is None:
        return {**result,'reason':'缺少时效有效的TTM归母利润或拼接字段','state':'missing_inputs'}
    equity = (balances or {}).get(period, {}).get('parent_equity')
    annual_equities = [(balances or {}).get(row['period'],{}).get('parent_equity') for row in inputs]
    if profit <= max(1, cap * 1e-8) or equity is not None and equity <= 0:
        reason = '归母净资产非正，市赚率不适用' if equity is not None and equity <= 0 else 'TTM归母利润非正或接近零，市赚率不适用'
        return {**result,'reason':reason,'state':'not_applicable'}
    result['pe'] = cap / profit
    if roe is None:
        return {**result,'reason':'缺少连续五个年度可用的加权ROE','state':'missing_inputs'}
    if any(value is not None and value <= 0 for value in annual_equities):
        return {**result,'reason':'计算所涉年度存在归母净资产非正，市赚率不适用','state':'not_applicable'}
    if roe < MIN_ROE_PERCENT:
        return {**result,'reason':'五年加权ROE算术均值非正或低于0.1%，市赚率不适用','state':'not_applicable'}
    return {**result,'ratio':result['pe']/roe,'reason':'','state':'ok'}


def ttm_roe_observation(closing, profit, balances):
    if not closing:
        return {'reason': '缺少可用的 TTM 报告期'}
    opening = f'{int(closing[:4])-1}{closing[4:]}'
    first, last = (balances.get(period, {}) for period in (opening, closing))
    start_equity, end_equity = first.get('parent_equity'), last.get('parent_equity')
    result = dict(opening_period=opening, closing_period=closing, opening_equity=start_equity,
                  closing_equity=end_equity, ttm_profit=profit)
    if not all(finite_number(value) for value in (start_equity, end_equity)):
        return {**result, 'reason': '缺少与 TTM 利润对应的期初或期末归母净资产'}
    if not first.get('source') or first.get('source') != last.get('source'):
        return {**result, 'reason': '两个净资产端点的来源不能确认一致'}
    if min(start_equity, end_equity) <= 0:
        return {**result, 'state': 'not_applicable', 'reason': '期初或期末归母净资产非正'}
    if not finite_number(profit):
        return {**result, 'reason': '缺少可拼接的 TTM 归母净利润'}
    ttm_roe = 100 * profit / mean((start_equity, end_equity))
    if not finite_number(ttm_roe):
        return {**result, 'reason': 'TTM ROE 无法计算'}
    return {**result, 'ttm_roe': ttm_roe}


def dual_roe_diagnosis(current, balances):
    """Use two disclosed parent-equity endpoints for an approximate TTM ROE."""
    if current.get('state') != 'ok':
        return {'state':'review','reason':current.get('reason') or '暂缺可比的 TTM PE 或五年 ROE'}
    observation = ttm_roe_observation(current['report_date'], current['ttm_profit'], balances)
    ttm_roe = observation.pop('ttm_roe', None)
    endpoints = (observation['opening_period'], observation['closing_period'])
    result=dict(**observation, quote_day=current['quote_day'],
                quote_source=current.get('quote_source'), pe=current['pe'],
                historical_roe=current['roe'], historical_ratio=current['ratio'],
                sources=[dict(period=period, **{key: balances.get(period, {}).get(key)
                                              for key in ('ann','available_at','source')})
                         for period in endpoints])
    result.setdefault('state', 'review')
    if ttm_roe is None:
        return result
    if ttm_roe<MIN_ROE_PERCENT:
        return {**result,'state':'not_applicable','reason':'TTM ROE 非正、过小或无法计算'}
    window=[r['roe'] for r in current['roe_years']]
    return {**result,'state':'ok','ttm_roe':ttm_roe,'ttm_ratio':current['pe']/ttm_roe,
            'relative':current['roe']/ttm_roe,
            'below_ttm':sum(value<ttm_roe for value in window),'annual_count':len(window),
            'roe_min':min(window),'roe_max':max(window)}


def detail_valuation(indicators, balances, income_at_quote, current, *,
                     latest_announced=None, latest_annual_announced=None, cash_dividends=None):
    """Build detail-only references. Cash dividends must be confirmed for the fiscal period."""
    annual_periods = {period for period in indicators if period.endswith('-12-31')}
    if latest_annual_announced:
        annual_periods.add(latest_annual_announced)
    roe = annual_roe_reference(annual_periods, {period: row.get('roe') for period, row in indicators.items()})
    closing = latest_announced or max(indicators, default=None)
    profit = trailing_value(indicators, closing, 'profit') if closing else None
    ttm = ttm_roe_observation(closing, profit, balances)
    annual_period = roe['annual_period']
    scenario = scenario_returns(
        current.get('market_cap'), income_at_quote.get(annual_period, {}).get('profit'),
        (cash_dividends or {}).get(annual_period), roe['median_roe'],
    )
    return dict(roe=roe, ttm=ttm, scenario=dict(**scenario, period=annual_period, quote_day=current.get('quote_day')))


def three_year_equity_observation(indicators, balances, latest_annual=None):
    end = latest_annual or max((period for period in indicators if period.endswith('-12-31')), default=None)
    if end is None:
        return None
    start = f'{int(end[:4])-3}-12-31'
    return incremental_equity_return(start, end, indicators.get(start, {}).get('deduct'),
                                     indicators.get(end, {}).get('deduct'),
                                     balances.get(start, {}).get('parent_equity'),
                                     balances.get(end, {}).get('parent_equity'))


def historical_roe_inputs(indicators, filings, day):
    newest = last_announced([*indicators, *filings], day, annual=True)
    if not newest:
        return [], [{'period':None,'reason':'未找到行情日前披露的年报'}]
    latest_year = int(newest[:4])
    if latest_year < int(day[:4])-2:
        return [], [{'period':newest,'reason':'最近收录的年报离行情日过远'}]
    inputs, missing = [], []
    for year in range(latest_year-4, latest_year+1):
        period = f'{year}-12-31'
        official = [row for row in filings if row['period'] == period]
        vendor = [row for row in indicators if row['period'] == period
                  and (row.get('ann') or row['available_at']) < day]
        # Where an original is documented, prefer its independently dated version
        # over a vendor refresh whose revision history the vendor does not supply.
        try:
            dated_vendor = [
                {**row,'available_at':row['snapshot_not_before']}
                if 'snapshot_not_before' in row else row
                for row in vendor if row.get('date_basis')!='unverified'
            ]
            candidates = official or dated_vendor
            current = known(candidates, day, strict=True).get(period)
            if current and any(row['available_at'] == current['available_at']
                               and row.get('roe') != current.get('roe') for row in candidates):
                raise ReportConflict('同一时点有不同 ROE')
        except ReportConflict:
            missing.append({'period':period,'reason':'同一版本的原值冲突'})
            continue
        if current and current.get('roe') is not None:
            inputs.append({key:current[key] for key in
                           ('period','roe','ann','available_at','source','source_url','provider_updated_at','date_basis') if key in current})
        else:
            reason = ('该期财报缺少加权 ROE' if current else
                      '供应商未给出版本日期，原公告待核对' if vendor and not dated_vendor else
                      '供应商保守时点在行情日当天或之后，原公告待核对' if vendor else
                      '未收录行情日前可核对的年报')
            missing.append({'period':period,'reason':reason})
    return inputs, missing


def historical_ratio(indicators, values, today, *, filings=()):
    from simple_data import iso_day, number
    quotes, conflict = {}, set()
    for item in values:
        day, pe = str(item.get('date') or ''), number(item.get('value'))
        quote_day = iso_day(day)
        if not quote_day or quote_day.weekday()>=5 or quote_day > today or pe is None or pe <= 0:
            continue
        quote = dict(value=pe, price=number(item.get('price')), market_cap=number(item.get('market_cap')),
                     source=item.get('source') or '百度股市通历史TTM PE')
        previous = quotes.get(day, {})
        if any(value is not None and previous.get(field) is not None and value != previous[field]
               for field, value in quote.items()):
            conflict.add(day)
        quotes[day] = {field: value if value is not None else previous.get(field)
                       for field, value in quote.items()}
    latest_by_month = {}
    for day in sorted(quotes.keys()-conflict):
        if day[5:7] in ('03','06','09','12'):
            latest_by_month[day[:7]] = day
    points = []
    for day in list(latest_by_month.values())[-21:]:
        try:
            reports = known(indicators, day, strict=True)
        except ReportConflict:
            reports = {}
        quote = quotes[day]
        pe = quote['value']
        inputs, missing = historical_roe_inputs(indicators, filings, day)
        roe = mean(row['roe'] for row in inputs) if len(inputs) == 5 else None
        visible = last_announced([*indicators,*filings], day)
        point = dict(quote_date=day,report_date=max(reports,default=None),latest_visible_report_date=visible,
                     pe_report_date=None,pe=pe,roe=roe,roe_years=inputs,roe_missing=missing,
                    pe_source=quote['source'],ratio=pe/roe if roe is not None and roe >= MIN_ROE_PERCENT else None)
        if quote['price'] is not None and quote['price'] > 0:
            point['price'] = quote['price']
        cap=quote['market_cap']
        if cap is not None and cap>0:
            point.update(market_cap=cap,ttm_profit=cap/pe,
                         profit_basis='估算：历史总市值 ÷ 同源 TTM PE')
        if point['ratio'] is None:
            point['reason']=(f'五年年报 ROE 已核对 {len(inputs)}/5，缺项详见计算依据'
                             if roe is None else '五年加权ROE算术均值非正或低于0.1%')
        if (points and points[-1]['ratio'] is not None and point['ratio'] is not None
                and points[-1]['pe_source'] == point['pe_source']):
            previous = points[-1]
            point.update(pe_change=(pe-previous['pe'])/previous['roe'],
                         roe_change=pe/roe-pe/previous['roe'])
        points.append(point)
    covered_years = sorted({row['period'][:4] for row in filings})
    verified = sum(point['ratio'] is not None and all(row.get('date_basis')=='filing'
                   for row in point['roe_years']) for point in points)
    return {'points':points,'source':points[-1]['pe_source'] if points else '',
            'coverage':{'disclosure_years':covered_years,'verified_roe_points':verified,
                        'provider_roe_points':sum(point['ratio'] is not None for point in points)-verified},
            'note':'每个季度末月份取来源最后一个有记录的工作日。ROE使用行情日前可核对的年度财报版本。已披露财报期仅说明当时可见范围；历史PE来源未提供对应利润的具体财报期。'}


def public_magic(quote, balances, income, period):
    result = dict(period=period, quote_day=quote.get('day'), basis=MAGIC_BASIS)
    industry = quote.get('industry')
    if not industry:
        return {**result,'reason':'行业未核验，无法判断是否适用','state':'missing_inputs'}
    utility_label = industry.replace('电力设备', '')
    if any(word in industry for word in FINANCE) or any(word in utility_label for word in UTILITIES):
        return {**result,'reason':'金融和公用事业等行业不适用','state':'not_applicable'}
    if not quote.get('cap') or not period or not quote.get('day'):
        return {**result,'reason':'缺少有效市值或报告期','state':'missing_inputs'}
    row = balances.get(period,{})
    required = ('assets','cash','fixed','current_assets','current_liabilities')
    if any(row.get(key) is None or row[key] < 0 for key in required):
        return {**result,'reason':'缺少可核验的总资产、货币资金、固定资产或流动项目','state':'missing_inputs'}
    minority = row.get('minority')
    if minority is None and row.get('equity') is not None and row.get('parent_equity') is not None:
        minority = row['equity']-row['parent_equity']
    disclosed_debt = {key:row[key] for key in CURRENT_DEBT+OTHER_DEBT if row.get(key) is not None}
    if minority is None or not disclosed_debt or min(disclosed_debt.values()) < 0:
        return {**result,'reason':'缺少可核验的少数股东权益或融资负债','state':'missing_inputs'}
    ebit = trailing_value(income, period, 'ebit')
    if ebit is None:
        return {**result,'reason':'缺少可拼接的同口径TTM EBIT','state':'missing_inputs'}
    if ebit <= 0:
        return {**result,'reason':'TTM EBIT非正','state':'not_applicable'}
    ev = quote['cap'] + sum(disclosed_debt.values()) + minority + (row.get('preferred') or 0) - row['cash']
    capital = row['current_assets']-row['cash']-row['current_liabilities']+sum(
        disclosed_debt[key] for key in CURRENT_DEBT if key in disclosed_debt)+row['fixed']
    if ev <= 0:
        return {**result,'reason':'近似企业价值非正','state':'not_applicable'}
    result=guard_roc({**result,'ebit':ebit,'ev':ev,'capital':capital,'earnings_yield':100*ebit/ev,
                      'disclosed_debt':disclosed_debt}, row['assets'])
    return {**result,'state':'ok' if result.get('return_on_capital') is not None else
            ('missing_inputs' if row['assets']<=0 else 'not_applicable')}


def dupont_reports(balances, income, disclosed, industry=None):
    from simple_data import dupont
    if industry and any(word in industry for word in FINANCE):
        return [dict(period=period,reported_roe=row.get('roe'),source=row.get('source'),state='not_applicable',
                     implied_roe=None,reason='金融行业的资产、营收不可与非金融行业用此杜邦模型比较')
                for period,row in sorted(disclosed.items(),reverse=True) if period.endswith('-12-31')][:5]
    reports = []
    for period, balance in balances.items():
        item = income.get(period,{})
        net, revenue = item.get('net'), item.get('revenue')
        reports.append({**balance,'revenue':revenue,'profit':item.get('profit'),'roe':disclosed.get(period,{}).get('roe'),
                        'net_margin':100*net/revenue if net is not None and revenue and revenue>0 else None})
    return dupont(reports)


def annual_series(indicators, income, cashflow):
    years = sorted(key for key in indicators if key.endswith('-12-31'))[-5:]
    rows=[]
    for period in years:
        flow=cashflow.get(period,{})
        rows.append({**with_revenue(indicators[period],income.get(period,{})),
                     'ocf':flow.get('ocf'),'ocf_ann':flow.get('ann'),
                     'ocf_source':'东方财富合并现金流量表' if flow.get('ocf') is not None else None})
    return rows


def with_revenue(indicator, income):
    row=dict(indicator,revenue_label='营业总收入')
    versions=[{'label':label,'value':value,'source':source} for label,value,source in (
        ('营业总收入',indicator.get('revenue'),'东方财富财务指标'),
        ('营业总收入',income.get('revenue'),'东方财富合并利润表'),
        ('营业收入',income.get('revenue_operating'),'东方财富合并利润表'),
    ) if value is not None]
    row['revenue_sources']=versions
    first, second = indicator.get('revenue'), income.get('revenue')
    if first is not None and second is not None and abs(first-second)>max(1,abs(first)*1e-8):
        row['revenue_reason']='财务指标与合并利润表的营业总收入不同，保留各自原值'
    return row


def quality_checks(indicators, balances, cashflow, industry=None, *, name='', code=''):
    """用已获取的合并报表计算财报排雷项，缺项保留为空。"""
    if is_financial(industry, name, code) or '房地产' in (industry or ''):
        return {'applicable': False, 'reason': '金融及房地产行业不适用通用工商业排雷项', 'items': []}
    annual = sorted(p for p in indicators if p.endswith('-12-31'))
    latest = max(balances, default=None)
    items = []

    # 1. 应计利润占比（最新完整年报）
    ann_p = annual[-1] if annual else None
    if ann_p:
        p_val = indicators[ann_p].get('profit')
        o_val = (cashflow.get(ann_p) or {}).get('ocf')
        a_val = (balances.get(ann_p) or {}).get('assets')
        if all(finite_number(x) for x in (p_val, o_val, a_val)) and a_val > 0:
            acc = (p_val - o_val) / a_val * 100.0
            items.append({
                'key': 'accruals', 'label': '应计利润占比', 'period': ann_p,
                'value': round(acc, 2), 'unit': '%', 'warning': acc > 10.0,
                'reason': f'{ann_p} 年报 (归母净利润-经营现金流)÷总资产 = {acc:.1f}%' + ('（高于 10% 提示线）' if acc > 10.0 else ''),
            })
        else:
            items.append({'key': 'accruals', 'label': '应计利润占比', 'period': ann_p, 'value': None, 'unit': '%', 'warning': None,
                          'reason': f'{ann_p} 缺少同年度净利润、经营现金流或总资产'})

    # 2. 商誉与风险资产占比（最新资产负债表）
    if latest:
        b = balances[latest]
        eq = b.get('parent_equity') if finite_number(b.get('parent_equity')) else b.get('equity')
        if finite_number(eq) and eq > 0:
            gw, rec, inv = b.get('goodwill'), b.get('receivables'), b.get('inventory')
            gw_pct = round(gw / eq * 100.0, 2) if finite_number(gw) and gw >= 0 else None
            missing = [n for v, n in ((gw, '商誉'), (rec, '应收账款'), (inv, '存货')) if not (finite_number(v) and v >= 0)]
            comb_pct = round((gw + rec + inv) / eq * 100.0, 2) if not missing else None
            warn = (gw_pct is not None and gw_pct > 30.0) or (comb_pct is not None and comb_pct > 80.0)
            parts = []
            if gw_pct is not None:
                parts.append(f'商誉占净资产 {gw_pct:.1f}%')
            if comb_pct is not None:
                parts.append(f'商誉+应收+存货占净资产 {comb_pct:.1f}%')
            elif missing:
                parts.append('缺 ' + '/'.join(missing) + ' 明细未合算')
            items.append({
                'key': 'risk_assets', 'label': '商誉与风险资产', 'period': latest,
                'value': comb_pct if comb_pct is not None else gw_pct, 'unit': '%',
                'warning': True if warn else (False if comb_pct is not None else None),
                'reason': f'{latest} ' + ('；'.join(parts) if parts else '缺少商誉/应收/存货明细'),
            })

    return {'applicable': True, 'reason': '', 'items': items,
            'note': '应计利润、商誉和风险资产分别使用 10%、30%、80% 作为待复核提示线。'}


def research_overview(indicators, balances, cashflow, ratio, day, newest_annual=None):
    def item(value, period, source, *, reason='', state=None):
        return dict(value=value,period=period,source=source,reason=reason,
                    state=state or ('ok' if value is not None else 'missing_inputs'))

    inputs = annual_roe_inputs(indicators,day,newest_annual)
    years = [row['period'] for row in inputs]
    span = f'{years[0][:4]}–{years[-1][:4]}' if years else None
    complete_roe = bool(inputs) and all(row['roe'] is not None for row in inputs)
    profits = [indicators[year].get('profit') for year in years]
    deductions = [indicators[year].get('deduct') for year in years]
    flows = [cashflow.get(year,{}).get('ocf') for year in years]
    cash_valid = bool(years) and all(value is not None for value in profits+flows)
    profit_total = sum(profits) if cash_valid else None
    latest = max(indicators,default=None)
    balance = balances.get(latest,{})
    assets, liabilities = balance.get('assets'),balance.get('liabilities')
    debt = liabilities/assets*100 if assets and assets>0 and liabilities is not None and liabilities>=0 else None
    return {
      'roe':item(mean(row['roe'] for row in inputs) if complete_roe else None,span,SOURCE,
                 reason='' if complete_roe else '缺少连续五年披露的年度加权ROE原值'),
      'std':item(pstdev(row['roe'] for row in inputs) if complete_roe else None,span,SOURCE,
                 reason='' if complete_roe else '缺少连续五年披露的年度加权ROE原值'),
      'ratio':item(ratio.get('ratio'),ratio.get('quote_day'),ratio.get('quote_source'),
                   reason=ratio.get('reason',''),state=ratio.get('state')),
      'debt':item(debt,latest,'东方财富合并资产负债表',reason='' if debt is not None else '最新报告期缺少有效总资产或总负债'),
      'cash':item(sum(flows)/profit_total if cash_valid and profit_total>0 else None,span,'东方财富合并现金流量表与财务指标',
                  reason=('缺少同年度经营现金流或归母净利润' if not cash_valid else '五年归母净利润合计非正'
                          if profit_total<=0 else ''),state='not_applicable' if cash_valid and profit_total<=0 else None),
      'positive':item(sum(value>0 for value in deductions) if years and None not in deductions else None,span,SOURCE,
                      reason='' if years and None not in deductions else '缺少完整五年扣非归母利润'),
    }


def is_financial(industry='', name='', code=''):
    from daily_companies import CATALOG

    catalog_name = CATALOG.get(str(code).split('.')[0], '')
    suffixes = ('银行','证券','保险','信托','期货')
    return (any(word in (industry or '') for word in FINANCE)
            or any((value or '').strip().endswith(suffixes) for value in (name,catalog_name)))


def rank_daily(rows, observations=None):
    observations = observations or {}

    def ratio(research):
        current=research.get('current') or {}
        return current.get('quote_day'),current.get('ratio'),current

    def dupont(research):
        row=(research.get('dupont') or [{}])[0]
        return row.get('period'),row.get('implied_roe'),row

    def magic(research):
        row=research.get('magic') or {}
        day,period=row.get('quote_day'),row.get('period')
        return (day,period) if day and period else None,row.get('return_on_capital'),row

    boards = {}
    for mode, read, descending in (('ratio',ratio,False),('dupont',dupont,True),('magic',magic,False)):
        groups, latest = {}, []
        for row in rows:
            code=row['code']
            research=row.get('research') or {}
            newest=read(research)
            separate = mode=='ratio' and is_financial(
                row.get('industry') or research.get('industry') or (research.get('current') or {}).get('industry'),
                row.get('name'),code)
            seen=set()
            # 按数据日期选逐股最新，同组则以最近一次查询为准。
            for entry in (research,*observations.get(code,())):
                stamp,value,basis=read(entry)
                if not stamp or stamp in seen:
                    continue
                seen.add(stamp)
                if not newest[0] or stamp>newest[0]:
                    newest=(stamp,value,basis)
                if mode=='ratio' and (separate or is_financial(entry.get('industry') or basis.get('industry'))):
                    continue
                if finite_number(value) and (mode!='magic' or finite_number(basis.get('earnings_yield'))):
                    groups.setdefault(stamp,[]).append(dict(code=code,value=value,observation=basis))
            stamp,value,basis=newest
            latest.append(dict(code=code,value=value if finite_number(value) else None,group=stamp,
                               observation=basis,
                               comparison_notice=FINANCE_RATIO_NOTICE if separate else ''))
        eligible=len({row['code'] for group_rows in groups.values() for row in group_rows})
        required=eligible//2+1 if eligible else 0
        qualified=[stamp for stamp,pool in groups.items() if len(pool)>=required]
        group=max(qualified) if qualified else max(groups,key=lambda stamp:(len(groups[stamp]),stamp),default='')
        pool=groups.get(group,[])
        if mode=='magic':
            for row in pool:
                basis=row['observation']
                row.update(magic_ey=basis['earnings_yield'],magic_roc=basis['return_on_capital'])
            rank(pool)
            for row in pool:
                row['value']=row['magic_rank']
        ordered = sorted(pool,key=lambda row:((-1 if descending else 1)*row['value'],row['code']))
        values = []
        previous = None
        for index,row in enumerate(ordered,1):
            value = row['value']
            if value != previous:
                position = index
            values.append(dict(code=row['code'],place=position,value=value,observation=row['observation']))
            previous = value
        latest_group=max(groups,default='')
        boards[mode]=dict(group=group,rows=values,latest_rows=sorted(latest,key=lambda row:row['code']),
                          coverage=dict(eligible=eligible,required=required,qualified=bool(qualified),
                                        latest_group=latest_group,fallback=bool(group and group!=latest_group)))
    return boards


def market_quote(sec, today):
    from simple_data import number
    code, exchange = sec.split('.')
    if exchange not in ('SH','SZ'):
        return {}
    secid=('1.' if exchange=='SH' else '0.')+code
    def verified(market,dt,industry,source,name='',price=None):
        if (market and market>0 and dt <= datetime.now(BEIJING)+timedelta(minutes=5)
                and dt.weekday()<5 and 0 <= (today-dt.date()).days <= 7):
            out={'cap':market,'day':dt.date().isoformat(),'time':dt.isoformat(),
                 'industry':str(industry or ''),'source':source,'name':str(name or '').strip()}
            p=number(price)
            if p is not None and p > 0:
                out['price']=p
            return out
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

    from ths_export import quote as imported_quote
    imported = imported_quote(sec, today)
    accepted = {}
    if imported:
        accepted = verified(*imported)
        if accepted and imported[1].date() == today:
            return accepted

    try:
        rows = get('ulist.np/get',{'secids':secid,'fields':'f12,f14,f20,f124,f100,f2','fltt':2}).get('diff') or []
        if isinstance(rows,dict):
            rows=rows.values()
        for row in rows:
            stamp = number(row.get('f124'))
            if row.get('f12') == code and stamp and stamp > 0:
                quote=verified(number(row.get('f20')),datetime.fromtimestamp(stamp,BEIJING),row.get('f100'),SOURCE,row.get('f14'),row.get('f2'))
                if quote:return accepted if accepted and accepted['time'] > quote['time'] else quote
    except (OSError,ValueError,OverflowError):
        pass
    try:
        with urlopen('https://qt.gtimg.cn/?'+urlencode({'q':exchange.lower()+code}),timeout=4) as response:
            values=response.read(8192).decode('gb18030').strip().split('~')
        if len(values)>45 and values[2]==code:
            cap=number(values[45])
            stamp=datetime.strptime(values[30],'%Y%m%d%H%M%S').replace(tzinfo=BEIJING)
            quote=verified(cap*1e8 if cap else None,stamp,None,'腾讯行情',values[1],values[3])
            if quote:
                if accepted and accepted['time'] > quote['time']:
                    return accepted
                quote['industry']=fallback_industry()
                return quote
    except (OSError,ValueError):
        pass
    return accepted


def statements(sec, table, dates):
    code, exchange = sec.split('.')
    dates = list(dict.fromkeys(dates))
    base = 'https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/'
    rows = []

    def usable(items, periods):
        from simple_data import iso_day
        return [row for row in items if isinstance(row, dict) and row.get('SECUCODE') == sec
                and row.get('CURRENCY') in ('CNY', None)
                and str(row.get('REPORT_DATE') or '')[:10] in periods
                and iso_day(str(row.get('NOTICE_DATE') or '')[:10])
                and str(row.get('NOTICE_DATE') or '')[:10] >= str(row.get('REPORT_DATE') or '')[:10]]

    for index in range(0,len(dates),5):
        piece = dates[index:index+5]
        try:
            payload = json.loads(read_public(base+table+'AjaxNew', {
                'companyType':'4','reportDateType':'0','reportType':'1',
                'code':exchange+code,'dates':','.join(piece)}))
            rows.extend(usable(payload.get('data') or [], piece))
        except (OSError, ValueError, AttributeError, TypeError):
            continue
    seen = {str(row['REPORT_DATE'])[:10] for row in rows}
    missing = [period for period in dates if period not in seen]
    if missing:
        # Same provider, different endpoint. Keep each reporting period from a single endpoint.
        period_filter = ','.join(f"'{period}'" for period in missing)
        try:
            payload = json.loads(read_public('https://datacenter-web.eastmoney.com/api/data/v1/get', {
                'reportName':f'RPT_F10_FINANCE_{STATEMENT_REPORTS[table]}','columns':'ALL',
                'filter':f'(SECUCODE="{sec}")(REPORT_DATE in ({period_filter}))',
                'pageSize':max(30,len(missing)),'pageNumber':1,
                'sortColumns':'REPORT_DATE','sortTypes':-1}))
            rows.extend(usable((payload.get('result') or {}).get('data') or [], missing))
        except (OSError, ValueError, AttributeError, TypeError):
            pass
    return rows


def fetch_indicators(sec, *, use_akshare=True, page_size=50, pages=2):
    fields='SECUCODE,CURRENCY,REPORT_DATE,NOTICE_DATE,UPDATE_DATE,PARENTNETPROFIT,KCFJCXSYJLR,ROEJQ,TOTALOPERATEREVE'
    raw=[]
    # The upstream can reject a larger page even when the records are available.
    for page in range(1,pages+1):
        try:
            response=json.loads(read_public('https://datacenter-web.eastmoney.com/api/data/v1/get',{
                'reportName':'RPT_F10_FINANCE_MAINFINADATA','columns':fields,'filter':f'(SECUCODE="{sec}")',
                'pageSize':page_size,'pageNumber':page,'sortColumns':'REPORT_DATE','sortTypes':-1}))
            result=response.get('result') or {}
            rows=result.get('data') or []
            if not isinstance(rows,list) or not rows:
                break
            raw.extend(row for row in rows if isinstance(row,dict))
            if page>=int(result.get('pages') or 1):
                break
        except (OSError, ValueError, TypeError, AttributeError):
            break
    if not raw and use_akshare:
        import akshare as ak
        raw=ak.stock_financial_analysis_indicator_em(symbol=sec,indicator='按报告期').to_dict('records')
    return normalize(raw,sec,{'profit':'PARENTNETPROFIT','deduct':'KCFJCXSYJLR',
                              'roe':'ROEJQ','revenue':'TOTALOPERATEREVE'})


def fetch_filings(sec):
    from daily_companies import beijing_day
    from cycle_risk import fetch_rows
    day=beijing_day().isoformat()
    indicators=fetch_indicators(sec,use_akshare=False,page_size=20,pages=1)
    try:
        rows=known(indicators,day,strict=True)
    except ReportConflict:
        rows={}
    source='东方财富主要财务指标'
    if not rows:
        fields={'revenue':'OPERATE_INCOME','profit':'PARENT_NETPROFIT'}
        raw=fetch_rows(sec,'GINCOME',tuple(fields.values()))
        rows=known(normalize(raw,sec,fields),day,strict=True)
        source='东方财富合并利润表'
    return {'rows':[rows[period] for period in sorted(rows,reverse=True)[:12]],
            'research':{},'source':source,'filings_only':True}


def fetch_history_values(sec):
    # Keep price, market cap and PE paired to the same provider and trading date.
    try:
        rows=[]
        for page in range(1,4):
            response=json.loads(read_public('https://datacenter-web.eastmoney.com/api/data/v1/get',{
                'reportName':'RPT_VALUEANALYSIS_DET','columns':'SECUCODE,TRADE_DATE,CLOSE_PRICE,TOTAL_MARKET_CAP,PE_TTM',
                'filter':f'(SECUCODE="{sec}")','pageSize':500,'pageNumber':page,
                'sortColumns':'TRADE_DATE','sortTypes':-1,'source':'WEB','client':'WEB'}))
            result=response.get('result') or {}
            part=result.get('data') or []
            if not part:
                break
            rows.extend(dict(date=str(r['TRADE_DATE'])[:10],value=r['PE_TTM'],price=r.get('CLOSE_PRICE'),
                             market_cap=r.get('TOTAL_MARKET_CAP'),source='东方财富历史TTM PE')
                        for r in part if r.get('SECUCODE')==sec)
            if page>=int(result.get('pages') or 1):
                break
        if any(row['value'] is not None for row in rows):
            return rows
    except (OSError,ValueError,TypeError,KeyError):
        pass
    import akshare as ak
    return ak.stock_zh_valuation_baidu(symbol=sec[:6],indicator='市盈率(TTM)',period='近五年').to_dict('records')


def unavailable_history(sec=None):
    years = sorted({row['period'][:4] for row in disclosed_roe(sec)})
    return {'points':[],'reason':'上游未返回历史估值，可以重试此模块','state':'upstream_unavailable',
            'coverage':{'disclosure_years':years,'verified_roe_points':0,'provider_roe_points':0}}


def fetch_history(sec):
    from daily_companies import beijing_day
    with ThreadPoolExecutor(max_workers=2) as pool:
        indicators=pool.submit(fetch_indicators,sec)
        prices=pool.submit(fetch_history_values,sec)
        try:
            try:
                reports=indicators.result()
            except (OSError,ValueError,TypeError,ImportError):
                reports=[]
            result=historical_ratio(reports,prices.result(),beijing_day(),filings=disclosed_roe(sec))
        except (OSError,ValueError,TypeError,KeyError,IndexError,ImportError):
            result=unavailable_history(sec)
    if not result['points'] and 'reason' not in result:
        result.update(reason='历史行情源未收录可用于比较的正TTM PE观测值',state='history_unavailable')
    return {'rows':[],'research':{'history':result}}


def fetch_analysis(sec, history=False, overview=False):
    from daily_companies import beijing_day
    today = beijing_day()
    day = today.isoformat()

    def safe(func, default):
        try:
            return func()
        except Exception:
            # 免费上游独立降级，例如报表缺失不影响历史估值读取。
            return default

    with ThreadPoolExecutor(max_workers=5) as pool:
        quote_job = pool.submit(safe,lambda:market_quote(sec,today),{})
        indicators=fetch_indicators(sec,pages=2 if history else 1)
        current = known(indicators,day,strict=True)
        periods = sorted(current,reverse=True)
        if not periods:
            return {'rows':[],'research':{'recent_operating':recent_operating(indicators,day,None)}}
        annual = [period for period in periods if period.endswith('-12-31')][:6 if history or overview else 2]
        latest = periods[0]
        year = int(latest[:4])
        ttm = [latest] if latest.endswith('-12-31') else [latest,f'{year-1}-12-31',str(year-1)+latest[4:]]
        oldest_quote=(today-timedelta(days=7)).isoformat()
        older_period=max((row['period'] for row in indicators if row['available_at']<oldest_quote),default=latest)
        equity_periods=set(period for period in periods if period>=older_period)
        equity_periods.update(f'{int(period[:4])-1}{period[4:]}' for period in tuple(equity_periods))
        balance_job = pool.submit(safe,lambda:statements(sec,'zcfzb',[*sorted(equity_periods,reverse=True),*annual]),[])
        income_job = pool.submit(safe,lambda:statements(sec,'lrb',[*ttm,*(annual[:5] if history or overview else annual[:1])]),[])
        historical_job = pool.submit(safe,lambda:fetch_history_values(sec),None) if history else None
        cash_job = pool.submit(safe,lambda:statements(sec,'xjllb',annual[:5]),[]) if history or overview else None

    quote = quote_job.result()
    balance = normalize(balance_job.result(),sec,{**BALANCE_FIELDS,
        **{field:field for field in CURRENT_DEBT+OTHER_DEBT},'preferred':'PREFERRED_SHARES'})
    income = normalize(income_job.result(),sec,{'net':'NETPROFIT','revenue':'TOTAL_OPERATE_INCOME',
        'revenue_operating':'OPERATE_INCOME','tax_before':'TOTAL_PROFIT',
        'interest':'FE_INTEREST_EXPENSE','profit':'PARENT_NETPROFIT'})
    cash = normalize(cash_job.result(),sec,{'ocf':'NETCASH_OPERATE'}) if cash_job else []
    for item in income:
        if item['tax_before'] is not None and item['interest'] is not None and item['interest']>=0:
            item['ebit'] = item['tax_before']+item['interest']
    balances_now = safe(lambda:known(balance,day,strict=True),{})
    income_now = safe(lambda:known(income,day,strict=True),{})
    magic_day = quote.get('day') or day
    balances_at_quote=safe(lambda:known(balance,magic_day,strict=True),{})
    income_at_quote=safe(lambda:known(income,magic_day,strict=True),{})
    ratio = current_ratio(indicators,quote,today,balances_at_quote)
    magic_period = ratio.get('report_date')
    if not magic_period or (date.fromisoformat(magic_day)-date.fromisoformat(magic_period)).days>400:
        magic_period = None
    bc_hit = broad_cycle_match(quote.get('industry'))
    research={'current':ratio,'dual_roe':dual_roe_diagnosis(ratio,balances_at_quote),
              'industry':quote.get('industry'),'broad_cycle':bc_hit,'broad_cycle_flag':bool(bc_hit),
              'recent_operating':recent_operating(indicators,day,quote.get('industry')),
              'dupont':dupont_reports(balances_now,income_now,current,quote.get('industry')),
              'magic':public_magic(quote,balances_at_quote,income_at_quote,magic_period),
              'history':None}
    if is_financial(quote.get('industry'), quote.get('name'), sec):
        research['comparison_notice']=FINANCE_RATIO_NOTICE
    if historical_job:
        values=historical_job.result()
        research['history']=historical_ratio(indicators,values,today,filings=disclosed_roe(sec)) if values is not None else unavailable_history(sec)
    if history or overview:
        cash_now=safe(lambda:known(cash,day,strict=True),{})
        latest_annual = last_announced(indicators,day,annual=True)
        research['overview']=research_overview(current,balances_now,cash_now,ratio,day,latest_annual)
        research['annual']=annual_series(current,income_now,cash_now)
        research['quality_checks']=quality_checks(current,balances_now,cash_now,quote.get('industry'),
                                                 name=quote.get('name'),code=sec)
        research['valuation_reference']=detail_valuation(
            current, balances_now, income_at_quote, ratio,
            latest_announced=last_announced(indicators,day), latest_annual_announced=latest_annual)
        research['incremental_equity_return_3y']=three_year_equity_observation(current,balances_now,latest_annual)
        d2_card = sustainability_observation(
            research['annual'], current, ratio, balances_now, quote.get('industry'), sec)
        research['sustainability_card'] = d2_card
        research['broad_cycle'] = d2_card['broad_cycle_hit']
        research['broad_cycle_flag'] = d2_card['broad_cycle_industry_flag']
        for key in ('parent_normal_ratio', 'deduct_normal_ratio', 'min_annual_roe', 'all_5y_roe_ge_8'):
            if d2_card.get(key) is not None and key not in ratio:
                ratio[key] = d2_card[key]
        try:
            from investment_thesis import from_open_source_bundle
            research['investment_thesis'] = from_open_source_bundle(
                research['annual'], current, ratio, balances_now, quote.get('industry'), sec,
                name=quote.get('name') or '',
                valuation_ref=research.get('valuation_reference'),
                magic=research.get('magic'),
                inc_roe_3y=research.get('incremental_equity_return_3y'),
                asof=day,
            )
        except Exception:
            research['investment_thesis'] = None
    return {'rows':[with_revenue(current[period],income_now.get(period,{})) for period in periods[:12]],
            'research':research}
