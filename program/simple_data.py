"""网页版：历史文件只读；联网结果单独返回，不写入工作区。"""
import math
import os
import re
import subprocess
import sys
import json
from collections import OrderedDict
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from statistics import mean, pstdev
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from threading import BoundedSemaphore, Lock, Thread
from time import monotonic, time
from unicodedata import normalize as normalize_unicode
from daily_companies import CATALOG, LIMIT, beijing_day, rotate
from lookup import CODE, public_company_suggestions, starter_snapshot, snapshot_metadata
import d2_benchmark
import hk_research
from request_budget import Limited, charge

FIELDS = ('period','ann','roe','profit','deduct','revenue')
MAX_UPSTREAM_REQUESTS = 4
FETCH_TIMEOUT_SECONDS = 25
SLOTS = BoundedSemaphore(MAX_UPSTREAM_REQUESTS)
FETCH_WORKERS = ThreadPoolExecutor(max_workers=MAX_UPSTREAM_REQUESTS)
FILTERS = {'roe': 'min', 'ratio': 'max', 'std': 'max', 'debt': 'max', 'cash': 'min', 'positive': 'min'}
DAILY_LOCK = Lock()
DAILY_REPORTS = {'date': None, 'rows': {}, 'retries': {}, 'pending': False}
RESEARCH_LOCK = Lock()
RESEARCH_CACHE = OrderedDict()
RESEARCH_OBSERVATIONS = OrderedDict()
REQUESTS_LOCK = Lock()
REQUESTS = {}
FAILED_REQUESTS = OrderedDict()
OBSERVATION_DAYS = 7
CACHE_SECONDS = 300
DAILY_RETRY_DELAYS = (CACHE_SECONDS + 30, 900)
BEIJING = timezone(timedelta(hours=8))


class UpstreamFailure(RuntimeError):
    pass


def take_upstream_slot():
    if not SLOTS.acquire(blocking=False):
        raise Limited(3)
    try:
        charge()
    except Limited:
        SLOTS.release()
        raise


@lru_cache(maxsize=128)
def directory_lookup(query, exact, hk, bucket):
    take_upstream_slot()
    try:
        if hk:
            return hk_research.search(query, online=True, exact=exact)
        try:
            return public_company_suggestions(query), ''
        except (OSError, ValueError):
            return {}, '公司目录服务暂不可用，可用六位股票代码查询。'
    finally:
        SLOTS.release()

def number(value):
    if isinstance(value,bool):return None
    try:
        f = float(value)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError, OverflowError):
        return None

def iso_day(value):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',value):
        return None
    try:return date.fromisoformat(value)
    except ValueError:return None


def search_key(value):
    return ''.join(normalize_unicode('NFKC',value).casefold().split())


def search_query(value, *, hk_market=False):
    normalized=search_key(value)
    if len(normalized)>80:
        raise ValueError('搜索内容最多 80 字')
    hk_code=hk_research.canonical_code(normalized,market_selected=hk_market)
    if hk_code:
        return hk_code
    match=CODE.fullmatch(normalized)
    if not match:
        return normalized
    code=match[1]
    if code.startswith(('200','900','43','83','87')):
        symbol(code)
    qualifiers=normalized.split(code)
    if any(qualifiers):
        exchange=symbol(code).split('.')[1].casefold()
        if any(part.strip('.') not in ('',exchange) for part in qualifiers):
            raise ValueError('股票代码和交易所标识不一致')
    return code

def descriptive_metrics(reports, market_cap, quote_date):
    """归母市赚率独立于筛选；只使用行情日已知的报表。"""
    from engine import trailing_value
    dates = {r['period']: r for r in reports if str(r.get('ann') or '') and
             str(r['ann']) <= quote_date and r['period'] <= quote_date}
    latest=max(dates,default='')
    annual=sorted((p for p in dates if p.endswith('-12-31')),reverse=True)[:5]
    roes=[number(dates[p].get('roe')) for p in annual]
    avg=mean(roes) if len(annual)==5 and all(x is not None for x in roes) and int(annual[0][:4])-int(annual[-1][:4])==4 else None
    if latest and (date.fromisoformat(quote_date)-date.fromisoformat(latest)).days>400:
        latest=''
    profit=trailing_value(dates,latest,'profit') if latest else None
    cap=number(market_cap)
    pe=cap/profit if cap and cap>0 and profit is not None and profit>max(1,cap*1e-8) else None
    ratio=pe/avg if pe is not None and avg is not None and avg>0 else None
    reasons=[]
    if avg is None:reasons.append('缺少连续五年加权 ROE')
    elif avg<=0:reasons.append('五年平均 ROE 非正')
    if profit is None:reasons.append('缺少行情日可用的 TTM 归母利润')
    elif profit<=max(1,(cap or 0)*1e-8):reasons.append('TTM 归母利润非正或接近零')
    if cap is None or cap<=0:reasons.append('缺少有效市值')
    annual_rows=[dates[p] for p in annual] if len(annual)==5 and int(annual[0][:4])-int(annual[-1][:4])==4 else []
    def annual_values(key):
        values=[number(row.get(key)) for row in annual_rows]
        return values if values and None not in values else None
    ocf, profits, deduct=map(annual_values,('ocf','profit','deduct'))
    last=dates.get(latest,{})
    assets, liabilities=number(last.get('assets')),number(last.get('liabilities'))
    return {'roe':avg,'pe':pe,'ratio':ratio,'metric_reason':'；'.join(reasons),'metric_report_date':latest or None,
            'std':pstdev(roes) if avg is not None else None,
            'debt':liabilities/assets*100 if assets and assets>0 and liabilities is not None and liabilities>=0 else None,
            'cash':sum(ocf)/sum(profits) if ocf and profits and sum(profits)>0 else None,
            'positive':sum(x>0 for x in deduct) if deduct else None}

def dupont(reports):
    """仅用同源完整年报；缺期不以期末余额替代平均余额。"""
    annual={r['period']:r for r in reports if r['period'].endswith('-12-31')}
    result=[]
    for period,row in sorted(annual.items(),reverse=True)[:5]:
        prior=annual.get(f'{int(period[:4])-1}-12-31',{})
        if not row.get('source') or prior.get('source')!=row['source']:
            prior={}
        margin,revenue,assets,equity,start_assets,start_equity=map(number,(
            row.get('net_margin'),row.get('revenue'),row.get('assets'),row.get('equity'),prior.get('assets'),prior.get('equity')))
        def average(a,b):
            return (a+b)/2 if a is not None and b is not None and a>0 and b>0 else None
        avg_assets=average(assets,start_assets)
        avg_equity=average(equity,start_equity)
        turnover=number(revenue/avg_assets) if avg_assets and revenue is not None and revenue>0 else None
        multiplier=number(avg_assets/avg_equity) if avg_assets and avg_equity else None
        missing=[label for value,label in ((margin,'同口径净利率'),(turnover,'营收或年初年末总资产'),
                    (multiplier,'年初年末总资产或合并权益')) if value is None]
        parent_profit=number(row.get('profit'))
        reported_roe=number(row.get('roe'))
        leverage_turnover=number(turnover*multiplier) if turnover is not None and multiplier is not None else None
        # 收入／平均权益趋近零时，反推值会被极小分母放大。
        reverse_margin=(number(reported_roe/leverage_turnover) if reported_roe is not None and
                        leverage_turnover is not None and leverage_turnover>1e-8 else None)
        result.append(dict(period=period,margin=margin,turnover=turnover,multiplier=multiplier,
                           implied_roe=number(margin*leverage_turnover) if margin is not None and leverage_turnover else None,
                           reverse_margin=reverse_margin,
                           parent_margin=parent_profit/revenue*100 if parent_profit is not None and revenue and revenue>0 else None,
                           missing=missing,reported_roe=reported_roe,source=row.get('source')))
    return result

def board_of(code):
    text = str(code or '').strip().split('.')[0]
    if text.startswith(('600','601','603','605','000','001','002','003')):
        return '沪深主板'
    if text.startswith(('300','301')):
        return '创业板'
    if text.startswith(('688','689')):
        return '科创板'
    if len(text) == 6 and text.isdigit() and (text.startswith('920') or text[0] in ('8','4')):
        return '北交所'
    return '其他'


def parse_personal_filters(get, hk_search=False):
    main_board_only = not hk_search and get('main_board_only') == '1'
    max_lot_raw = '' if hk_search else get('max_lot_cost')
    roe_cap_raw = '' if hk_search else get('roe_cap')
    max_lot_cost = None
    if max_lot_raw:
        max_lot_cost = number(max_lot_raw)
        if max_lot_cost is None or max_lot_cost <= 0:
            raise ValueError('每 100 股金额上限须为正数')
    roe_cap = None
    if roe_cap_raw:
        roe_cap = number(roe_cap_raw)
        if roe_cap is None or not 0 < roe_cap <= 100:
            raise ValueError('ROE 封顶须在 0 到 100% 之间')
        if not get('ratio'):
            raise ValueError('设置 ROE 封顶时，请同时填写市赚率上限')
    return main_board_only, max_lot_cost, roe_cap


def parse_d2_filters(get, hk_search=False):
    return (not hk_search and get('exclude_cycle') == '1',
            not hk_search and get('min_roe8') == '1')


def _infer_annual_roe_flags(row, research=None):
    research = research or row.get('research') or row.get('demo_research') or {}
    current = research.get('current') or {}
    card = research.get('sustainability_card') or {}
    min_roe = number(row.get('min_annual_roe'))
    if min_roe is None:
        min_roe = number(current.get('min_annual_roe'))
    if min_roe is None:
        min_roe = number(card.get('min_annual_roe'))
    flag = row.get('all_5y_roe_ge_8')
    if flag is None and 'all_5y_roe_ge_8' in current:
        flag = current.get('all_5y_roe_ge_8')
    if flag is None and 'all_5y_roe_ge_8' in card:
        flag = card.get('all_5y_roe_ge_8')
    if flag is None:
        sources = research.get('annual') or row.get('reports') or ()
        by_period = {}
        for item in sources:
            if isinstance(item, dict):
                period = str(item.get('period') or '')[:10]
                if re.fullmatch(r'\d{4}-12-31', period, re.ASCII):
                    by_period[period] = item
        periods = sorted(by_period)[-5:]
        if len(periods) == 5 and int(periods[-1][:4]) - int(periods[0][:4]) == 4:
            roes = [number(by_period[p].get('roe')) for p in periods]
            if all(v is not None for v in roes):
                min_roe = round(min(roes), 4)
                flag = min(roes) >= 8.0
    return min_roe, flag


def _infer_broad_cycle(row, research=None):
    research = research or row.get('research') or row.get('demo_research') or {}
    current = research.get('current') or {}
    if 'broad_cycle' in row and row.get('broad_cycle') is not None:
        hit = row.get('broad_cycle')
    elif 'broad_cycle' in research and research.get('broad_cycle') is not None:
        hit = research.get('broad_cycle')
    else:
        industry = row.get('industry') or research.get('industry') or current.get('industry')
        hit = d2_benchmark.broad_cycle_match(industry)
    return hit, bool(hit)


def filter_result(rows,limits,scope,exclude_deterioration=False,*,main_board_only=False,max_lot_cost=None,roe_cap=None,exclude_cycle=False,min_roe8=False):
    matched, excluded = [], []
    missing = operating_review = uncached = 0
    for row in rows:
        reasons = []
        for key,target in limits.items():
            value = number(row.get(key))
            if value is None:
                state = 'missing'
            elif value < target if FILTERS[key]=='min' else value > target:
                state = 'excluded'
            else:
                continue
            reasons.append({'key':key,'state':state,'value':value,'target':target})
        signal=(row.get('research') or {}).get('recent_operating') or {}
        severe=exclude_deterioration and signal.get('state')=='severe'
        if severe:
            reasons.append({'key':'recent_operating','state':'excluded','value':signal.get('yoy'),
                            'target':None,'reason':signal.get('reason'),'period':signal.get('period')})
        current = (row.get('research') or {}).get('current') or {}
        if exclude_cycle:
            hit, _ = _infer_broad_cycle(row)
            industry = row.get('industry') or (row.get('research') or {}).get('industry') or current.get('industry') or ''
            if hit is True:
                reasons.append({'key':'exclude_cycle','state':'excluded','value':industry,'target':None,
                                'reason':f'属于广义周期行业（{industry}）'})
            elif hit is None:
                reasons.append({'key':'exclude_cycle','state':'missing','value':None,'target':None,
                                'reason':'缺少行业分类，无法核验是否为广义周期行业'})
        if min_roe8:
            min_roe_val, flag_8 = _infer_annual_roe_flags(row)
            if flag_8 is False:
                reason_txt = (f'近 5 年最低年报 ROE 为 {min_roe_val:.2f}%，低于 8% 门槛'
                              if min_roe_val is not None else '近 5 年存在年报 ROE 低于 8%')
                reasons.append({'key':'min_roe8','state':'excluded','value':min_roe_val,'target':8.0,
                                'reason':reason_txt})
            elif flag_8 is None:
                reasons.append({'key':'min_roe8','state':'missing','value':None,'target':8.0,
                                'reason':'缺少连续 5 年年报加权 ROE，无法核验每年 ≥ 8%'})
        if main_board_only:
            board = row.get('board') or board_of(row.get('code'))
            if board != '沪深主板':
                reasons.append({'key':'main_board_only','state':'excluded','value':None,'target':None,
                                'reason':f'非沪深主板（{board}）'})
        if max_lot_cost is not None:
            price = number(row.get('price'))
            if price is None:
                price = number(current.get('price'))
            if row.get('stale') or price is None or price <= 0:
                reasons.append({'key':'max_lot_cost','state':'missing','value':None,'target':max_lot_cost,
                                'reason':'行情过期或缺少有效股价，无法核算每 100 股金额'})
            elif price * 100 > max_lot_cost + 1e-9:
                lot_cost = round(price * 100, 2)
                reasons.append({'key':'max_lot_cost','state':'excluded','value':lot_cost,'target':max_lot_cost,
                                'reason':f'每 100 股约 {lot_cost:,.0f} 元，高于上限 {max_lot_cost:,.0f} 元'})
        if roe_cap is not None and 'ratio' in limits:
            roe = number(current.get('roe', row.get('roe')))
            pe = number(row.get('pe'))
            if pe is None:
                pe = number(current.get('pe'))
            if roe is None or roe <= 0:
                reasons.append({'key':'roe_cap','state':'missing','value':None,'target':limits['ratio'],
                                'reason':'缺少有效五年 ROE 均值，无法核算封顶市赚率'})
            elif roe > roe_cap:
                if pe is None or pe <= 0:
                    reasons.append({'key':'roe_cap','state':'missing','value':None,'target':limits['ratio'],
                                    'reason':'缺少有效 TTM PE，无法核算 ROE 封顶市赚率'})
                else:
                    capped = pe / roe_cap
                    if capped > limits['ratio'] + 1e-9:
                        reasons.append({'key':'roe_cap','state':'excluded','value':round(capped,4),'target':limits['ratio'],
                                        'reason':f'ROE封顶 {roe_cap:g}% 后市赚率 {capped:.2f}，高于门槛 {limits["ratio"]:g}'})
        if reasons:
            has_excluded = any(r['state']=='excluded' for r in reasons)
            state = 'missing' if not severe and not has_excluded and any(r['state']=='missing' for r in reasons) else 'excluded'
            missing += state=='missing'
            is_uncached = state=='missing' and bool(row.get('uncached'))
            uncached += is_uncached
            excluded.append({'code':row['code'],'name':row['name'],
                             'filter_state':'uncached' if is_uncached else state,
                             'filter_reasons':([{'key':'uncached','state':'missing','value':None,'target':None,
                                                 'reason':'尚未联网拉取数据，点开详情后可参与筛选'}] if is_uncached else reasons)})
        else:
            matched.append(row)
            operating_review+=exclude_deterioration and signal.get('state') in (None,'review')
    summary={'scope':scope,'before':len(rows),'matched':len(matched),
             'excluded':len(excluded)-missing,'missing':missing}
    if uncached:
        summary['uncached']=uncached
    if exclude_deterioration:
        summary['operating_review']=operating_review
    return matched, excluded, summary


def list_rows(params, *, daily=False, defer_filters=False):
    def get(key):
        return params.get(key,[''])[0].strip()
    market = get('market').upper()
    q = search_query(get('q'),hk_market=market=='HK')
    hk_exact = q if hk_research.HK_CODE.fullmatch(q) else None
    hk_search = bool(hk_exact or market=='HK')
    if market=='HK' and re.fullmatch(r'[0-9]{6}',q):
        raise ValueError('港股股票代码最多五位，请切换到 A 股搜索六位代码。')
    exclude_deterioration=not hk_search and get('exclude_deterioration')=='1'
    main_board_only, max_lot_cost, roe_cap = parse_personal_filters(get, hk_search)
    exclude_cycle, min_roe8 = parse_d2_filters(get, hk_search)
    limits={key:number(get(key)) for key in FILTERS if not hk_search and get(key)}
    if any(v is None or (k in ('std','ratio','debt') and v<0) or
           (k=='positive' and (not v.is_integer() or not 0<=v<=5)) for k,v in limits.items()):
        raise ValueError('筛选条件无效；上限不得为负，扣非盈利年数为 0 至 5 的整数')
    page = get('page') or '1'
    if not re.fullmatch(r'[0-9]{1,5}',page):raise ValueError('页码无效')
    data = starter_snapshot()
    meta = snapshot_metadata()
    online_enabled = not meta.get('demo') and os.getenv('CAITOU_AKSHARE')=='1'
    day = (iso_day(meta.get('demo_day')) or beijing_day()) if daily and not q and not hk_search else None
    coverage = len(data)
    lookup_notice = ''
    if hk_search:
        if q:
            if online_enabled:
                matches, lookup_notice = directory_lookup(q if hk_exact else get('q'),hk_exact,True,int(time()//CACHE_SECONDS))
            else:
                matches, lookup_notice = hk_research.search(get('q'),online=False,exact=hk_exact)
            data = list(matches.values())
        else:
            data = []
    elif daily:
        saved = {row['code']:row for row in data}
        with_reports = {code for code, row in saved.items() if row.get('reports') or row.get('market_review',{}).get('metrics')}
        directory = CATALOG if online_enabled else {}
        if day:
            codes = rotate(with_reports, day)
            if len(codes)<LIMIT:
                codes += rotate((set(saved)|set(directory))-with_reports, day, LIMIT-len(codes))
            data = [saved.get(code) or {'code':code,'name':directory[code]} for code in codes]
        else:
            data = list(saved.values())
            if not limits or online_enabled:
                data += [{'code':code,'name':name} for code,name in directory.items() if code not in saved]
                found = any(q in row['code'] or q in search_key(row['name']) for row in data)
                if online_enabled and not found and not re.fullmatch(r'[0-9]{6}',q):
                    try:
                        matches, lookup_notice = directory_lookup(q,None,False,int(time()//CACHE_SECONDS))
                        data += list(matches.values())
                        if not lookup_notice and not any(q in row['code'] or q in search_key(row['name']) for row in data):
                            lookup_notice='未找到匹配的公司，可再试完整简称或六位股票代码。'
                    except (OSError, ValueError):
                        lookup_notice='公司目录服务暂不可用，可用六位股票代码查询。'
    rows = []
    for r in data:
        if not hk_search and q and q not in r['code'] and q not in search_key(r['name']):continue
        summary={k:r.get(k) for k in ('code','name','report_date','quote_time','roe','ratio','pe','price',*limits)}
        if not hk_search:
            summary['board']=board_of(r['code'])
        p_val=number(summary.get('price'))
        if p_val is not None and p_val>0:
            summary['lot_cost']=round(p_val*100,2)
        if hk_search:
            summary.update(market='HK',exchange='HKEX',source_url=r['source_url'])
        summary['has_reports']=bool(r.get('reports') or r.get('market_review',{}).get('metrics'))
        latest=next((p for p in (r.get('reports') or []) if p.get('period')==r.get('report_date')), {})
        annual=str(latest.get('period','')).endswith('-12-31')
        summary['latest_annual_roe']=number(latest.get('roe')) if annual else None
        summary['latest_annual_profit']=number(latest.get('profit')) if annual else None
        if day:
            summary['period_roe']=number(latest.get('roe'))
            summary['period_profit']=number(latest.get('profit'))
        if 'market_review' in r:
            summary.update(market_review=r['market_review'],report_count=len(r.get('reports',[])))
        if online_enabled and q:
            saved_research=cached_research(r['code'])
            if saved_research:
                attach_research(summary,saved_research)
            elif not summary['has_reports']:
                summary['uncached']=True
        if meta.get('demo') and r.get('demo_research'):
            summary['research']=r['demo_research']
            if not summary.get('industry'):
                summary['industry']=r.get('industry') or r['demo_research'].get('industry')
        if not hk_search:
            hit, flag = _infer_broad_cycle(r, summary.get('research'))
            if hit is not None:
                summary['broad_cycle']=hit
                summary['broad_cycle_flag']=flag
            if 'industry' not in summary and (r.get('industry') or (summary.get('research') or {}).get('industry')):
                summary['industry']=r.get('industry') or (summary.get('research') or {}).get('industry')
            min_roe_val, flag_8 = _infer_annual_roe_flags(r, summary.get('research'))
            if min_roe_val is not None:
                summary['min_annual_roe']=min_roe_val
            if flag_8 is not None:
                summary['all_5y_roe_ge_8']=flag_8
        rows.append(summary)
    scope=('港股搜索结果' if hk_search else ('今日 '+str(len(rows))+' 家轮换样本') if day and online_enabled else
           '当前已收录样本' if not q else '本次公司搜索结果')
    excluded, filter_summary = [], None
    if (limits or exclude_deterioration or main_board_only or max_lot_cost is not None or roe_cap is not None or exclude_cycle or min_roe8) and not defer_filters:
        rows, excluded, filter_summary=filter_result(
            rows,limits,scope,exclude_deterioration,
            main_board_only=main_board_only,max_lot_cost=max_lot_cost,roe_cap=roe_cap,
            exclude_cycle=exclude_cycle,min_roe8=min_roe8)
    page_size=LIMIT if day else 25
    page=max(1,min(int(page),max(1,(len(rows)+page_size-1)//page_size)))
    cutoff=meta.get('cutoff') or max((r.get('report_date') or '' for r in starter_snapshot()),default='') or None
    return {'rows':rows[(page-1)*page_size:page*page_size],'total':len(rows),'coverage':coverage,'page':page,
            'cutoff':cutoff,'source':meta.get('source'),'demo':bool(meta.get('demo')),
            'market_preview':bool(meta.get('market_preview')),'with_data':meta.get('with_data'),
            'multi_period':meta.get('multi_period'),'with_ratio':meta.get('with_ratio'),
            'online':online_enabled,'daily_date':day.isoformat() if day else None,
            'lookup_notice':lookup_notice,'query':q,'filter_summary':filter_summary,
            'excluded_rows':excluded[:100],'scope':scope}

def ratio_history(row):
    metadata=snapshot_metadata()
    points={}
    conflicts=set()
    cutoff=iso_day(metadata.get('cutoff'))
    for item in (row.get('valuation_history') or [])[:25]:
        pe,roe=number(item.get('pe')),number(item.get('roe'))
        quote,period,available=(iso_day(item.get(key)) for key in ('quote_date','report_date','available_at'))
        if (pe is None or roe is None or pe<=0 or roe<=0 or not quote or not period or
            period>quote or (cutoff and period>cutoff) or (available and not period<=available<=quote)):
            continue
        if not metadata.get('demo') and (not available or not item.get('source') or item.get('pe_basis')!='TTM'):
            continue
        ratio=number(pe/roe)
        if ratio is not None:
            point={**item,'pe':pe,'roe':roe,'ratio':ratio}
            if quote in points and points[quote]!=point:conflicts.add(quote)
            points[quote]=point
    points=[points[day] for day in sorted(points.keys()-conflicts)]
    for old,new in zip(points,points[1:]):
        if not old.get('source') or (old['source'],old.get('pe_basis'))!=(new.get('source'),new.get('pe_basis')):
            continue
        # 固定旧 ROE 看 PE，再用新 PE 看 ROE；两项合计等于总变化。
        at_old_roe=new['pe']/old['roe']
        new['pe_change']=number(at_old_roe-old['ratio'])
        new['roe_change']=number(new['ratio']-at_old_roe)
    return {'points':points,'demo':bool(metadata.get('demo'))}

def roe_history(row):
    quote_date=iso_day((row.get('quote_time') or '')[:10])
    known={}
    for report in row.get('reports') or []:
        period=report.get('period') or ''
        if not re.fullmatch(r'[0-9]{4}-12-31',period):continue
        available=max((report.get(key) or '' for key in ('ann','available_at','update_date','revision_date')))
        if not quote_date or not iso_day(available) or not iso_day(period) or not period<=available<=quote_date.isoformat():continue
        value=number(report.get('roe'))
        known[period]=value if period not in known or known[period]==value else None
    if not known:return {'points':[]}
    year=int(max(known)[:4])
    points=[{'year':y,'roe':known.get(f'{y}-12-31')} for y in range(year-4,year+1)]
    avg,std=number(row.get('roe')),number(row.get('std'))
    values=[p['roe'] for p in points]
    # 只有逐年原值与筛选快照一致，才画筛选统计线。
    matches=(None not in values and avg is not None and std is not None and
             math.isclose(mean(values),avg,abs_tol=1e-8) and math.isclose(pstdev(values),std,abs_tol=1e-8))
    return {'points':points,'mean':avg if matches else None,'std':std if matches else None}

def exact_company_name(code, *, hk=False):
    if os.getenv('CAITOU_AKSHARE')!='1' or snapshot_metadata().get('demo'):
        return None
    try:
        symbol(code)
        matches,_=directory_lookup(code,code if hk else None,hk,int(time()//CACHE_SECONDS))
    except (Limited, ValueError):
        return None
    name=matches.get(code,{}).get('name')
    return name.strip() if isinstance(name,str) and name.strip()!=code else None


def company(code):
    hk_code=hk_research.canonical_code(search_key(code))
    if hk_code:
        name=hk_research.NAMES.get(hk_code) or exact_company_name(hk_code,hk=True)
        return {**hk_research.identity(hk_code,name), 'reports':[], 'valuation_reason':hk_research.NO_VALUATION}
    if not re.fullmatch(r'[0-9]{6}',code):raise ValueError('请输入六位股票代码')
    for row in starter_snapshot():
        if row['code']==code:
            name=row.get('name')
            if not name or name==code:
                name=CATALOG.get(code) or exact_company_name(code) or code
            return {**row,'name':name,'dupont':dupont(row.get('reports') or []),'ratio_history':ratio_history(row),
                    'roe_history':roe_history(row)}
    return {'code':code,'name':CATALOG.get(code) or exact_company_name(code) or code,'reports':[]}


def symbol(code):
    hk_code=hk_research.canonical_code(search_key(code))
    if hk_code:
        return hk_code
    if not re.fullmatch(r'[0-9]{6}',code):raise ValueError('请输入六位股票代码')
    if code.startswith(('200','900')):raise ValueError('公开版暂不支持 B 股')
    if code.startswith(('43','83','87')):raise ValueError('请输入北交所现行 920 代码或按公司名查询')
    market='SH' if code.startswith(('60','68')) else 'SZ' if code.startswith(('00','30')) else 'BJ' if code.startswith('920') else None
    if not market:raise ValueError('暂不支持该股票代码')
    return code+'.'+market

def _run_inprocess(sec, mode):
    if sec.endswith('.HK'):
        return hk_research.fetch(sec)
    from public_research import fetch_analysis, fetch_filings, fetch_history
    if mode == 'filings-only':
        return fetch_filings(sec)
    if mode == 'history-only':
        return fetch_history(sec)
    return fetch_analysis(sec, history=mode == 'history', overview=True)


@lru_cache(maxsize=64)
def _execute_query(sec,bucket,history=False):
    take_upstream_slot()
    release_slot = SLOTS.release
    try:
        mode=history if isinstance(history,str) else 'history' if history else ''
        if os.getenv('CAITOU_INPROCESS_FETCH')=='1':
            worker = FETCH_WORKERS.submit(_run_inprocess, sec, mode)
            # A timed-out HTTP request must leave the slot with its running worker.
            worker.add_done_callback(lambda _, release=release_slot: release())
            release_slot = None
            try:
                data = worker.result(timeout=FETCH_TIMEOUT_SECONDS)
            except (TimeoutError, ValueError):
                raise
            except Exception as error:
                if sec.endswith('.HK'):
                    raise UpstreamFailure('港股来源暂未取得可核实行情或财报，可查阅港交所披露。') from error
                raise UpstreamFailure('AKShare 暂未取得财报。历史财报仍可查看。') from error
        else:
            proc=subprocess.run([sys.executable,'-X','utf8','-B',__file__,sec,*([mode] if mode else [])],
                                capture_output=True,timeout=FETCH_TIMEOUT_SECONDS,encoding='utf-8')
            if proc.returncode:
                if sec.endswith('.HK'):
                    raise UpstreamFailure('港股来源暂未取得可核实行情或财报，可查阅港交所披露。')
                raise UpstreamFailure('AKShare 暂未取得财报。历史财报仍可查看。')
            data=json.loads(proc.stdout)
        if not isinstance(data,dict) or not isinstance(data.get('rows'),list):
            raise ValueError('invalid financial data response')
        if not data.get('rows') and not (sec.endswith('.HK') and data.get('quote')) and history!='history-only':
            raise UpstreamFailure('上游未返回该公司的可用财报。')
        if history=='history-only':
            research=data.get('research')
            history_result=research.get('history') if isinstance(research,dict) else None
            if not isinstance(history_result,dict):
                raise ValueError('invalid historical data response')
            if history_result.get('state')=='upstream_unavailable':
                raise UpstreamFailure('历史估值来源暂不可用，可稍后重试。')
        data['checked_at']=datetime.now(BEIJING).isoformat(timespec='seconds')
        return data
    except (subprocess.TimeoutExpired, TimeoutError):
        if sec.endswith('.HK'):
            raise UpstreamFailure('港股数据请求超时，可稍后重试或查阅港交所披露。') from None
        raise UpstreamFailure('AKShare 请求超时，请稍后重试。') from None
    except ValueError:
        raise UpstreamFailure('上游返回的数据格式不可用，可稍后重试。') from None
    finally:
        if release_slot is not None:
            release_slot()


def query(sec,bucket,history=False):
    key=(sec,bucket,history)
    failure_key=(sec,history)
    with REQUESTS_LOCK:
        failure=FAILED_REQUESTS.get(failure_key)
        if failure:
            expires,message=failure
            if expires>monotonic():
                raise UpstreamFailure(message)
            FAILED_REQUESTS.pop(failure_key)
        future=REQUESTS.get(key)
        leader=future is None
        if leader:
            future=REQUESTS[key]=Future()
    if not leader:
        return future.result(timeout=FETCH_TIMEOUT_SECONDS + 1)
    try:
        data=_execute_query(sec,bucket,history)
        future.set_result(data)
        return data
    except BaseException as error:
        if isinstance(error,UpstreamFailure):
            with REQUESTS_LOCK:
                FAILED_REQUESTS[failure_key]=(monotonic()+CACHE_SECONDS,str(error))
                FAILED_REQUESTS.move_to_end(failure_key)
                if len(FAILED_REQUESTS)>256:
                    FAILED_REQUESTS.popitem(last=False)
        future.set_exception(error)
        raise
    finally:
        with REQUESTS_LOCK:
            REQUESTS.pop(key,None)


def cached_research(code, history=False):
    with RESEARCH_LOCK:
        # 完整详情可满足快查，反过来不会冒充历史曲线。
        keys = [(code, history)] if history else [(code, False),(code, True)]
        results = [RESEARCH_CACHE[key] for key in keys if key in RESEARCH_CACHE]
        return max(results,key=lambda d:d['checked_at']) if results else None


def record_research(code, mode, data):
    key=(code,mode)
    research=data.get('research') or {}
    ratio=research.get('current') or {}
    magic=research.get('magic') or {}
    day=iso_day(ratio.get('quote_day') or magic.get('quote_day'))
    with RESEARCH_LOCK:
        previous=RESEARCH_CACHE.get(key)
        if previous and previous['checked_at']>data['checked_at']:
            return {**previous,'cached':True}
        RESEARCH_CACHE[key]=data
        RESEARCH_CACHE.move_to_end(key)
        if len(RESEARCH_CACHE)>96:
            RESEARCH_CACHE.popitem(last=False)
        if day:
            stamp=(code,day,magic.get('period'))
            observation=RESEARCH_OBSERVATIONS.get(stamp)
            if not observation or observation['checked_at'] <= data['checked_at']:
                RESEARCH_OBSERVATIONS[stamp]=data
                RESEARCH_OBSERVATIONS.move_to_end(stamp)
                if len(RESEARCH_OBSERVATIONS)>480:
                    RESEARCH_OBSERVATIONS.popitem(last=False)
    return data


def board_observations(codes, day):
    day=iso_day(day)
    by_code={code:[] for code in codes}
    with RESEARCH_LOCK:
        entries=[(code,value) for (code,stamp,_),value in RESEARCH_OBSERVATIONS.items()
                 if code in by_code and 0<=(day-stamp).days<=OBSERVATION_DAYS]
    for code,data in sorted(entries,key=lambda item:item[1]['checked_at'],reverse=True):
        by_code[code].append(data['research'])
    return by_code


def attach_research(row,data):
    research=data.get('research') or {}
    row['research']=research
    row['industry']=research.get('industry') or research.get('current',{}).get('industry')
    if data.get('stale'):
        row['stale']=True
    if data.get('refresh_error'):
        row['refresh_error']=data['refresh_error']
    for key,metric in research.get('overview',{}).items():
        if key in FILTERS:
            row[key]=metric.get('value')
    current = research.get('current') or {}
    if current:
        for key in ('pe', 'price', 'lot_cost'):
            row.pop(key, None)
    pe_val = number(current.get('pe'))
    if pe_val is not None and pe_val > 0:
        row['pe'] = pe_val
    price_val = number(current.get('price'))
    if price_val is not None and price_val > 0:
        row['price'] = price_val
        row['lot_cost'] = round(price_val * 100, 2)
    hit, flag = _infer_broad_cycle(row, research)
    if hit is not None:
        row['broad_cycle'] = hit
        row['broad_cycle_flag'] = flag
    min_roe_val, flag_8 = _infer_annual_roe_flags(row, research)
    if min_roe_val is not None:
        row['min_annual_roe'] = min_roe_val
    if flag_8 is not None:
        row['all_5y_roe_ge_8'] = flag_8
    row.setdefault('board', board_of(row.get('code')))


def online(code, history=False, cache_only=False, prefer_cache=False):
    if snapshot_metadata().get('demo'):raise RuntimeError('虚构演示公司没有可联网查询的财报。')
    if os.getenv('CAITOU_AKSHARE')!='1':raise RuntimeError('本站未开启联网财报。')
    sec=symbol(code)
    hk = sec.endswith('.HK')
    if hk:
        code=sec
        history=False
    saved=cached_research(code,history)
    if saved and (cache_only or prefer_cache):
        checked=datetime.fromisoformat(saved['checked_at'])
        age=(datetime.now(BEIJING)-checked).total_seconds()
        if cache_only or 0<=age<=CACHE_SECONDS:
            return {**saved,'cached':True,'stale':not 0<=age<=CACHE_SECONDS}
    if cache_only:
        return {'cached':False}
    try:
        data=query(sec,int(time()//CACHE_SECONDS),history)
        if not data.get('rows') and not (hk and data.get('quote')) and history!='history-only':
            raise RuntimeError('上游未返回该公司的可用财报。')
        if history=='history-only' and saved:
            history_result=data.get('research',{}).get('history') or {}
            old_history=saved.get('research',{}).get('history') or {}
            if history_result.get('state')=='upstream_unavailable' and old_history.get('points'):
                raise RuntimeError(history_result.get('reason') or '历史估值来源暂不可用。')
    except Limited as error:
        if saved:
            return {**saved,'cached':True,'stale':True,'refresh_error':str(error),'retry_after':error.retry_after}
        raise
    except (RuntimeError,ValueError,OSError) as error:
        if saved:
            return {**saved,'cached':True,'stale':True,'refresh_error':str(error)}
        raise
    data={**data,'source':data.get('source') or 'AKShare · 东方财富','fetched':data['checked_at'][:10],
          'stale':False,'cached':False}
    if hk and saved:
        if not data.get('quote') and saved.get('quote'):
            data['quote']={**saved['quote'],'stale':True}
        if not data.get('rows') and saved.get('rows'):
            data.update(rows=saved['rows'],reports_stale=True)
    return record_research(code,history,data)


def load_daily_reports(day, codes):
    """只更新当日展示的公司，给个股概览及历史估值保留并发名额。"""
    def fetch(code):
        started = int(time())
        try:
            return online(code), 0, started
        except Limited as error:
            return None, error.retry_after, started
        except (RuntimeError, ValueError, OSError):
            return None, 0, started
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = {pool.submit(fetch,code):code for code in codes}
            for future in as_completed(jobs):
                with DAILY_LOCK:
                    if DAILY_REPORTS['date'] != day:
                        for job in jobs:
                            job.cancel()
                        break
                    code = jobs[future]
                    data, retry_after, started = future.result()
                    retries = DAILY_REPORTS['retries']
                    rows = DAILY_REPORTS['rows']
                    previous = retries[code][0] if code in retries else 0
                    if data and data.get('rows') and not data.get('stale'):
                        rows[code] = data
                        retries.pop(code, None)
                    else:
                        rows.setdefault(code, data)
                        if rows[code] is None and data:
                            rows[code] = data
                        due = (monotonic()+max(DAILY_RETRY_DELAYS[previous],retry_after)
                               if previous < len(DAILY_RETRY_DELAYS) else None)
                        retries[code] = (previous+1, due, started)
    finally:
        with DAILY_LOCK:
            if DAILY_REPORTS['date'] == day:
                DAILY_REPORTS['pending'] = False


def public_list(params):
    from public_research import rank_daily
    filters={key:params[key] for key in FILTERS if params.get(key,[''])[0].strip()}
    exclude_deterioration=params.get('exclude_deterioration',[''])[0].strip()=='1'
    live_daily=not params.get('q',[''])[0].strip() and not snapshot_metadata().get('demo') and os.getenv('CAITOU_AKSHARE')=='1'
    result = list_rows(params, daily=True, defer_filters=live_daily)
    day = result['daily_date']
    if not day or not result['online']:
        return result
    main_board_only, max_lot_cost, roe_cap = parse_personal_filters(lambda k: params.get(k,[''])[0].strip())
    exclude_cycle, min_roe8 = parse_d2_filters(lambda k: params.get(k,[''])[0].strip())
    codes = [row['code'] for row in result['rows']]
    saved_reports = {code: cached_research(code) for code in codes}
    with DAILY_LOCK:
        if day != DAILY_REPORTS['date']:
            DAILY_REPORTS.update(date=day, rows={}, retries={}, pending=False)
        retries = DAILY_REPORTS['retries']
        for code in set(codes).intersection(retries):
            saved = saved_reports[code]
            if saved and saved.get('rows') and not saved.get('stale'):
                if datetime.fromisoformat(saved['checked_at']).timestamp() > retries[code][2]:
                    DAILY_REPORTS['rows'][code] = saved
                    del retries[code]
        now = monotonic()
        if not DAILY_REPORTS['pending']:
            due_codes = [code for code in codes if code not in DAILY_REPORTS['rows']
                         or (code in retries and retries[code][1] is not None and now >= retries[code][1])]
            if due_codes:
                DAILY_REPORTS['pending'] = True
                Thread(target=load_daily_reports, args=(day, due_codes), daemon=True).start()
        pending = DAILY_REPORTS['pending']
        reports = dict(DAILY_REPORTS['rows'])
        failed = set(codes).intersection(retries)
        next_retry = min((retries[code][1] for code in failed if retries[code][1] is not None),default=None)
    for row in result['rows']:
        code=row['code']
        daily=reports.get(code) or {}
        saved=saved_reports[code]
        if saved and (not daily or saved['checked_at']>=daily.get('checked_at','')):
            reports[code]=saved
        if code in reports:
            data = reports[code] or {}
            rows = data.get('rows') or []
            row['daily_report'] = rows[0] if rows else None
            attach_research(row,data)
    result['daily_pending'] = pending
    result['daily_reports'] = sum(bool(report and report.get('rows')) for report in reports.values())
    result['daily_failed'] = len(failed)
    result['daily_retry_seconds'] = max(1,math.ceil(next_retry-now)) if next_retry is not None else None
    if filters or exclude_deterioration or main_board_only or max_lot_cost is not None or roe_cap is not None or exclude_cycle or min_roe8:
        rows, excluded, summary=filter_result(result['rows'],{key:number(value[0]) for key,value in filters.items()},
                                             result['scope'],exclude_deterioration,
                                             main_board_only=main_board_only,max_lot_cost=max_lot_cost,roe_cap=roe_cap,
                                             exclude_cycle=exclude_cycle,min_roe8=min_roe8)
        result.update(rows=rows,total=len(rows),excluded_rows=excluded,filter_summary=summary)
    boards=rank_daily(result['rows'],board_observations(codes,day))
    result['boards']=boards
    return result

if __name__=='__main__':
    sec=sys.argv[1]
    mode=sys.argv[2:]
    if sec.endswith('.HK'):
        result=hk_research.fetch(sec)
    else:
        from public_research import fetch_analysis, fetch_filings, fetch_history
        if 'filings-only' in mode:
            result=fetch_filings(sec)
        elif 'history-only' in mode:
            result=fetch_history(sec)
        else:
            result=fetch_analysis(sec,history='history' in mode,overview=True)
    print(json.dumps(result,allow_nan=False))
