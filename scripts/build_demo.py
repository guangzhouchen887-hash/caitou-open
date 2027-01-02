"""用虚构财报生成可离线打开的网页，重用公开版指标口径。"""
from datetime import date
import json
import os
from pathlib import Path
import sys
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
from statistics import pstdev
from urllib.parse import quote

from hosted import PROGRAM, configure, render_page
from d2_benchmark import sustainability_observation
from investment_thesis import from_open_source_bundle
from public_research import (current_ratio, detail_valuation, dual_roe_diagnosis, dupont_reports,
                             historical_ratio, public_magic, three_year_equity_observation)
import simple_data

ROOT = PROGRAM.parent
DAY = date(2026,5,8)
SOURCE = '菜投虚构财报'
NAMES = ('青禾制造','清泉食品','竹里电器','万青运输','石径材料','云岫医药',
         '春芽科技','暖岭服务','棠溪零售','和木家居','长乐装备','春山建材',
         '蔚蓝软件','许山能源设备','晴岚日化','麦湾农业','蒲叶纺织','云舟零部件',
         '山风出版','秋台仪器','海棠商贸','谷风设计','芦塘物流','松岚工艺')
INDUSTRIES = ('通用机械','食品加工','家用电器','航运','电子材料','医药制造',
              '软件服务','生活服务','零售','家居用品','专用设备','建材',
              'IT服务','电力设备','日用化工','畜禽养殖','纺织服装','汽车配件',
              '出版传媒','仪器仪表','贸易流通','工程设计','仓储物流','工艺制品')


def encode(data):
    return json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':'))


def demonstration():
    rows=[]
    for index,(name,industry) in enumerate(zip(NAMES,INDUSTRIES),1):
        code=f'{997000+index:06d}'
        assets=(100+index%6*6)*1e6
        settings=[(year,assets*(.75+.035*(year-2017))) for year in range(2017,2026)]
        reports, income, balances = {}, {}, {}
        for year,asset in settings:
            period=f'{year}-12-31'
            ann=f'{year+1}-04-22'
            leverage=.50+index%4*.055
            equity=asset*leverage
            prior_equity=(asset-assets*.035)*leverage
            roe=10+index%10 + (year-2017)*(index%3-1)*.6
            if index in (5,17) and year == 2022:
                roe=6.2
            profit=(equity+prior_equity)*roe/200
            net=profit*1.07
            revenue=asset*(.7+index%5*.14)
            base=dict(period=period,ann=ann,available_at=ann,source=SOURCE)
            reports[period]=dict(**base,roe=roe,profit=profit,deduct=profit*.95,revenue=revenue,
                revenue_label='虚构营业总收入',ocf=profit*(.95+index%7*.055),
                assets=asset,equity=equity,net_margin=100*net/revenue)
            balances[period]=dict(**base,assets=asset,equity=equity,parent_equity=.97*equity,cash=.1*asset,minority=.03*equity,
                current_assets=.46*asset,current_liabilities=.25*asset,fixed=.16*asset,
                SHORT_LOAN=.06*asset,LONG_LOAN=.1*asset,preferred=0)
            income[period]=dict(**base,profit=profit,net=net,revenue=revenue,ebit=net*1.28)
        period='2025-12-31'
        latest=reports[period]
        latest_quote=dict(day=DAY.isoformat(),time=f'{DAY.isoformat()}T15:00:00+08:00',
            source='虚构行情',industry=industry,cap=latest['profit']*(10+index%11),price=round(18+index*5.5,2))
        current=current_ratio(list(reports.values()),latest_quote,DAY,balances)
        history=historical_ratio(list(reports.values()),[
            {'date':day,'value':12+index%10+offset*((index%4)-1)}
            for offset,day in enumerate(('2024-06-28','2024-09-30','2024-12-31','2025-03-31',
                                        '2025-06-30','2025-09-30','2025-12-31','2026-03-31'))],DAY)
        history.update(demo=True,source='菜投虚构 TTM PE',note='仅展示样本财报和估值的计算过程。')
        window=[reports[f'{year}-12-31'] for year in range(2021,2026)]
        values=dict(roe=current['roe'],std=pstdev(r['roe'] for r in window),ratio=current['ratio'],
                    debt=100*(1-latest['equity']/latest['assets']),
                    cash=sum(r['ocf'] for r in window)/sum(r['profit'] for r in window),positive=5)
        overview={k:dict(value=v,period=period if k in ('ratio','debt') else '2021–2025',
                         source=SOURCE,state='available',reason='') for k,v in values.items()}
        d2_card=sustainability_observation(window,reports,current,balances,industry,code)
        for key in ('parent_normal_ratio','deduct_normal_ratio','min_annual_roe','all_5y_roe_ge_8'):
            if d2_card.get(key) is not None and key not in current:
                current[key]=d2_card[key]
        val_ref=detail_valuation(reports,balances,income,current,
                                 cash_dividends={period: latest['profit'] * (index % 5 + 2) / 10})
        inc_roe=three_year_equity_observation(reports,balances)
        magic_info=public_magic(latest_quote,balances,income,period)
        thesis=from_open_source_bundle(window,reports,current,balances,industry,code,
                                       name='示例·'+name,valuation_ref=val_ref,magic=magic_info,
                                       inc_roe_3y=inc_roe,asof=DAY.isoformat())
        detail=dict(current=current,dual_roe=dual_roe_diagnosis(current,balances),history=history,dupont=dupont_reports(balances,income,reports),
                    overview=overview,annual=window,industry=industry,
                    broad_cycle=d2_card['broad_cycle_hit'],
                    broad_cycle_flag=d2_card['broad_cycle_industry_flag'],
                    sustainability_card=d2_card,
                    investment_thesis=thesis,
                    valuation_reference=val_ref,
                    incremental_equity_return_3y=inc_roe,
                    magic=magic_info)
        if index == 1:
            from trade_credit import diagnosis
            ledger = {}
            for p, row in reports.items():
                a = row['assets']
                ledger[p] = dict(ACCOUNTS_PAYABLE=.09*a, NOTE_PAYABLE=.02*a, PREPAYMENT=.01*a,
                                 CONTRACT_LIAB=.04*a, ADVANCE_RECEIVABLES=0, NOTE_RECE=.01*a,
                                 ACCOUNTS_RECE=(.04+.005*(int(p[:4])-2017))*a, FINANCE_RECE=.01*a,
                                 CONTRACT_ASSET=.005*a, INVENTORY=.10*a, TOTAL_ASSETS=a,
                                 TOTAL_LIABILITIES=a-row['equity'])
            detail['trade_credit'] = dict(diagnosis(dict(
                GBALANCE=ledger,
                CAPEX={p: dict(CONSTRUCT_LONG_ASSET=.04*r['assets']) for p,r in reports.items()},
                GINCOME={p: dict(OPERATE_INCOME=r['revenue'],NETPROFIT=income[p]['net']) for p,r in reports.items()},
                GCASHFLOW={p: dict(NETCASH_OPERATE=r['ocf']) for p,r in reports.items()}),industry, market_cap=latest_quote['cap'], quote_date=DAY.isoformat()),demo=True)
        rows.append(dict(code=code,name='示例·'+name,industry=industry,
            broad_cycle=d2_card['broad_cycle_hit'],broad_cycle_flag=d2_card['broad_cycle_industry_flag'],
            min_annual_roe=d2_card['min_annual_roe'],all_5y_roe_ge_8=d2_card['all_5y_roe_ge_8'],
            report_date=period,reports=list(reversed(list(reports.values()))),
            report_source=SOURCE,quote_time=latest_quote['time'],pe=current['pe'],price=latest_quote['price'],**values,demo_research=detail))
    return dict(metadata={'demo':True,'demo_day':DAY.isoformat(),'cutoff':'2025-12-31',
                          'source':'菜投虚构演示数据'},rows=rows)


def main():
    target=PROGRAM/'demo_snapshot.json'
    target.write_text(encode(demonstration())+'\n','utf-8',newline='\n')
    os.environ.update(CAITOU_ENABLE_AKSHARE='0',CAITOU_PUBLIC_SNAPSHOT=str(target))
    configure()
    from hosted import history_list
    daily=history_list({})
    offline={'daily':daily,'companies':{r['code']:simple_data.company(r['code']) for r in simple_data.starter_snapshot()}}
    script="""
const OFFLINE_DEMO=true;
const offline=__DATA__;
async function api(path){
 const url=new URL(path,'https://demo.example'), q=(url.searchParams.get('q')||'').normalize('NFKC').toLowerCase().replace(/\\s/g,'');
 if(url.pathname==='/api/history_company')return structuredClone(offline.companies[url.searchParams.get('code')]);
 if(url.pathname!=='/api/history_list')throw Error('离线演示只使用虚构快照');
 const data=structuredClone(offline.daily);
 if(url.searchParams.get('market')==='HK'||isHongKong(companyCode(q))){
  delete data.boards;
  return {...data,rows:[],total:0,query:q,daily_date:null,lookup_notice:'离线演示只包含虚构 A 股样本，查询港股请打开网页版。'};
 }
 const limits=Object.entries(Object.fromEntries(url.searchParams)).filter(([k,v])=>v!==''&&Object.hasOwn(filterLabels,k));
 const limitMap=Object.fromEntries(limits.map(([k,v])=>[k,Number(v)]));
 const checkOperating=url.searchParams.get('exclude_deterioration')==='1';
 const excludeCycle=url.searchParams.get('exclude_cycle')==='1';
 const minRoe8=url.searchParams.get('min_roe8')==='1';
 const mainBoardOnly=url.searchParams.get('main_board_only')==='1';
 const maxLotRaw=url.searchParams.get('max_lot_cost')||'';
 const roeCapRaw=url.searchParams.get('roe_cap')||'';
 const maxLot=maxLotRaw?Number(maxLotRaw):null;
 const roeCap=roeCapRaw?Number(roeCapRaw):null;
 if(roeCap!=null&&limitMap.ratio==null)throw Error('设置 ROE 封顶时，请同时填写市赚率上限');
 if(roeCap!=null&&!(roeCap>0&&roeCap<=100))throw Error('ROE 封顶须大于 0 且不超过 100%');
 if(maxLot!=null&&!(Number.isFinite(maxLot)&&maxLot>0))throw Error('每 100 股金额上限须为正数');
 const hasPersonal=mainBoardOnly||maxLot!=null||roeCap!=null||excludeCycle||minRoe8;
 if(q||limits.length||checkOperating||hasPersonal){
  const pool=q?Object.values(offline.companies).filter(r=>r.code.includes(q)||r.name.toLowerCase().includes(q)):data.rows;
  data.excluded_rows=[];
  data.rows=pool.filter(r=>{
   const reasons=limits.flatMap(([k,v])=>r[k]==null?[{key:k,state:'missing',value:null,target:Number(v)}]:
    (['roe','cash','positive'].includes(k)?r[k]<Number(v):r[k]>Number(v))?[{key:k,state:'excluded',value:r[k],target:Number(v)}]:[]);
   if(excludeCycle){
    const hit=r.broad_cycle??r.research?.broad_cycle??r.demo_research?.broad_cycle??null;
    const ind=r.industry||r.research?.industry||r.demo_research?.industry||'';
    if(hit===true)reasons.push({key:'exclude_cycle',state:'excluded',value:ind,target:null,reason:'属于广义周期行业（'+ind+'）'});
    else if(hit==null)reasons.push({key:'exclude_cycle',state:'missing',value:null,target:null,reason:'缺少行业分类，无法核验是否为广义周期行业'});
   }
   if(minRoe8){
    const flag=r.all_5y_roe_ge_8??r.research?.current?.all_5y_roe_ge_8??r.demo_research?.current?.all_5y_roe_ge_8??null;
    const minVal=r.min_annual_roe??r.research?.current?.min_annual_roe??r.demo_research?.current?.min_annual_roe??null;
    if(flag===false)reasons.push({key:'min_roe8',state:'excluded',value:minVal,target:8,reason:numeric(minVal)?'近 5 年最低年报 ROE 为 '+minVal.toFixed(2)+'%，低于 8% 门槛':'近 5 年存在年报 ROE 低于 8%'});
    else if(flag==null)reasons.push({key:'min_roe8',state:'missing',value:null,target:8,reason:'缺少连续 5 年年报加权 ROE，无法核验每年 ≥ 8%'});
   }
   if(mainBoardOnly){
    const b=r.board||boardOf(r.code);
    if(b!=='沪深主板')reasons.push({key:'main_board_only',state:'excluded',value:null,target:null,reason:'非沪深主板（'+b+'）'});
   }
   if(maxLot!=null&&Number.isFinite(maxLot)){
    const pv=numeric(r.price)?r.price:numeric(r.research?.current?.price)?r.research.current.price:null;
    if(!pv||pv<=0)reasons.push({key:'max_lot_cost',state:'missing',value:null,target:maxLot,reason:'缺少有效股价，无法核算每 100 股金额'});
    else if(pv*100>maxLot+1e-9){
     const lc=Math.round(pv*100);
     reasons.push({key:'max_lot_cost',state:'excluded',value:lc,target:maxLot,reason:'每 100 股约 '+lc.toLocaleString('zh-CN')+' 元，高于上限 '+Math.round(maxLot).toLocaleString('zh-CN')+' 元'});
    }
   }
   if(roeCap!=null&&Number.isFinite(roeCap)&&limitMap.ratio!=null){
    const rv=numeric(r.roe)?r.roe:null;
    const pv=numeric(r.pe)?r.pe:numeric(r.research?.current?.pe)?r.research.current.pe:null;
    if(rv==null||rv<=0)reasons.push({key:'roe_cap',state:'missing',value:null,target:limitMap.ratio,reason:'缺少有效五年 ROE 均值，无法核算封顶市赚率'});
    else if(rv>roeCap){
     if(!pv||pv<=0)reasons.push({key:'roe_cap',state:'missing',value:null,target:limitMap.ratio,reason:'缺少有效 TTM PE，无法核算 ROE 封顶市赚率'});
     else{
      const capped=pv/roeCap;
      if(capped>limitMap.ratio+1e-9)reasons.push({key:'roe_cap',state:'excluded',value:Number(capped.toFixed(4)),target:limitMap.ratio,reason:'ROE封顶 '+roeCap+'% 后市赚率 '+capped.toFixed(2)+'，高于门槛 '+limitMap.ratio});
     }
    }
   }
   if(!reasons.length)return true;
   const hasEx=reasons.some(e=>e.state==='excluded');
   data.excluded_rows.push({code:r.code,name:r.name,filter_state:!hasEx&&reasons.some(e=>e.state==='missing')?'missing':'excluded',filter_reasons:reasons});
   return false;
  });
  data.rows=data.rows.map(r=>({...r,has_reports:true}));
  data.total=data.rows.length;delete data.boards;
  data.query=q;
  data.scope=q?'本次公司搜索结果':'今日演示样本';
  if(limits.length||checkOperating||hasPersonal){
   const missing=data.excluded_rows.filter(r=>r.filter_state==='missing').length;
   data.filter_summary={scope:data.scope,before:pool.length,matched:data.rows.length,excluded:data.excluded_rows.length-missing,missing};
   if(checkOperating)data.filter_summary.operating_review=data.rows.length;
  }
  if(q)data.daily_date=null;
 }
 return data;
}
""".replace('__DATA__',encode(offline).replace('<','\\u003c'))
    page=render_page(standalone=True)
    start=page.index('async function api(')
    end=page.index('function evidenceStrip(',start)
    page=page[:start]+script+page[end:]
    icon=quote((PROGRAM/'caitou-logo.svg').read_text('utf-8'),safe='')
    (ROOT/'index.html').write_text(page.replace('/api/caitou-logo.svg','data:image/svg+xml,'+icon),'utf-8',newline='\n')


if __name__=='__main__':
    main()
