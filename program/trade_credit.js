// Shared by the desktop and public detail pages. This view only reads the cycle response.
function tradeCreditCard(data,code='') {
 const node=(tag,text,css)=>{
  const n=document.createElement(tag);
  if(text!=null)n.textContent=String(text);
  if(css)n.style.cssText=css;
  return n;
 };
 const card=node('section',null,'min-width:0;max-width:100%;box-sizing:border-box;overflow-wrap:anywhere;margin:14px 0;padding:14px;border:1px solid #dce6e1;border-radius:12px;background:white;color:#162e25;line-height:1.6');
 card.className='trade-credit';
 card.append(node('h3','产业链上下游占款','margin:0 0 6px;font-size:1.05rem'));
 const note=text=>node('p',text,'font-size:.84rem;color:#50645c;margin:6px 0');
 const flag=text=>node('p',text,'background:#fff7e5;color:#834510;padding:8px 10px;border-radius:7px;margin:8px 0;font-size:.89rem');
 if(data?.reason)card.append(note(data.reason));
 const latest=data?.latest;
 if(!latest||['excluded','not_applicable'].includes(data.state)){
  if(!data?.reason)card.append(note('未取得可比的产业链占款数据。'));
  return card;
 }
 const fixed=new Intl.NumberFormat('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
 function fmt(v,unit='',scale=1,signed=false){
  if(!Number.isFinite(v))return '—';
  const x=v/scale;
  const sign=signed&&v>0?'+':'';
  if(x!==0&&Math.abs(x)<0.005)return sign+x.toPrecision(2)+unit;
  return sign+fixed.format(x)+unit;
 }
 const amount=(v,signed=false)=>fmt(v,' 亿元',1e8,signed);
 const pct=v=>fmt(v,'%',1,true);
 card.append(note([data.demo?'虚构演示':'',latest.period,data.structure,data.basis].filter(Boolean).join(' · ')));
 const stats=node('div',null,'display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,150px),1fr));gap:7px;margin:10px 0');
 for(const [title,value] of [['产业链净占款',amount(latest.net)],['占 TTM 营收',fmt(latest.ratio,'%')],['折合营收天数',fmt(latest.days,' 天')]]){
  const stat=node('div',null,'background:#f1f6f3;border-radius:9px;padding:8px 10px');
  stat.append(node('span',title,'font-size:.8rem;color:#475e54'),node('strong',value,'display:block;font-size:1.06rem;color:#174d3a;font-variant-numeric:tabular-nums'));
  stats.append(stat);
 }
 card.append(stats,note('较上年同期，净占款变动 '+amount(data.net_change,true)+'，占营收比例变动 '+fmt(data.ratio_change,' 个百分点',1,true)+'。'));
 for(const alert of data.alerts||[])card.append(flag(alert));
 card.append(note('正值表示这组负债余额超过相应资产余额。还需核对付款账期、逾期情况和行业惯例。仅供研究，不参与筛选。'));
 const same=data.same||[],annual=data.annual||[];
 const metrics=[
  ['上游净占款','upstream'],['下游净占款','downstream'],['净占款','net'],['占营收','ratio','%'],
  ['上游占营收','up_ratio','%'],['下游占营收','down_ratio','%'],['折合营收天数','days',' 天'],
  ['扣合同资产后','extended'],['扣存货后','after_inventory'],['六项对照','six'],
  ['应付账款及票据','payable'],['TTM 营收','revenue'],['TTM 经营现金流','ocf'],['资产负债率','debt_ratio','%']
 ];
 function matrix(rows,label,raw=false,columns=metrics){
  const wrap=node('div',null,'max-width:100%;overflow:auto;border:1px solid #e1e8e4;border-radius:9px;margin:8px 0');
  wrap.tabIndex=0;wrap.setAttribute('role','region');wrap.setAttribute('aria-label',label);
  const table=node('table',null,'width:100%;min-width:0;white-space:nowrap;font-size:.84rem;font-variant-numeric:tabular-nums;border-collapse:separate;border-spacing:0');
  table.setAttribute('aria-label',label);
  const fields=raw?[...new Set(rows.flatMap(row=>Object.keys(row.raw||{})))].map(k=>[k,k]):columns;
  const head=node('thead'),body=node('tbody');
  function line(title,values,header){
   const row=node('tr');
   const style='padding:7px 9px;border-bottom:1px solid #e7eee9;';
   const name=node('th',title,style+'position:sticky;left:0;top:auto;text-align:left;background:#f1f6f3;color:#2d5345;z-index:1');
   name.scope=header?'col':'row';row.append(name);
   for(const value of values){
    const cell=node(header?'th':'td',value,style+'position:static;text-align:right;'+(header?'background:#f1f6f3;color:#2d5345':''));
    if(header)cell.scope='col';
    row.append(cell);
   }
   (header?head:body).append(row);
  }
  line(raw?'科目（元）':'金额（亿元）',rows.map(row=>row.period),true);
  for(const [title,key,unit] of fields)line(title,rows.map(row=>{
   if(raw){
    const v=row.raw?.[key];
    return Number.isFinite(v)?v.toLocaleString('zh-CN',{maximumFractionDigits:8}):'—';
   }
   return unit?fmt(row[key],unit):fmt(row[key],'',1e8);
  }),false);
  table.append(head,body);wrap.append(table);
  return wrap;
 }
 const fold=(title,...content)=>{
  const box=node('details',null,'min-width:0;max-width:100%;box-sizing:border-box;padding:9px 12px;margin:8px 0');
  box.append(node('summary',title,'cursor:pointer;font-weight:600'),...content);return box;
 };
 const changes=data.attribution||[];
 if(changes.length){
  const top=changes[0];
  const headline=top.impact===0?'各项余额均无变化。':
   '影响最大的是'+top.label+'，余额'+(top.current>top.previous?'增加':'减少')+amount(Math.abs(top.current-top.previous))+'，对净占款的影响为 '+amount(top.impact,true)+'。';
  const lines=changes.map(r=>[r.label,r.label]);
  const parts=['previous','current','impact'].map((key,i)=>({
   period:[same[1]?.period,latest.period,'净额影响'][i],
   ...Object.fromEntries(changes.map(r=>[r.label,r[key]]))
  }));
  card.append(node('strong','占款同比变动归因'),note(headline),
   fold('逐项核对变动',matrix(parts,'净占款变动分解',false,lines),
    note('分项按未四舍五入金额合计 '+amount(data.net_change,true)+'。应收、预付及应收款项融资增加会减少净占款。任一期仅有合计时，两期均用合计。')));
 }else if(data.cash)card.append(note('本期与上年同期净额或明细不可比，暂不归因。'));
 if(data.cash&&annual.length){
  const cash=data.cash,fy=annual[0];
  const heading=node('h3','自由现金流诊断','font-size:1.04rem;margin:16px 0 6px');
  card.append(heading,note('截至 '+latest.period+' 的近十二个月（TTM）'),
   node('strong',amount(latest.fcf)+' · 收益率 '+fmt(cash.yield_pct,'%')),
   note('经营现金流 '+amount(latest.ocf)+'，减购建长期资产付现 '+amount(latest.capex)+'。'),
   note('自由现金流占合并净利润 '+fmt(latest.fcf_profit_pct,'%')+'，资本开支占经营现金流 '+fmt(latest.capex_ocf_pct,'%')+'。'),
   note('近五份年报累计 '+amount(cash.five_year_total)+'（可算 '+cash.years_available+' / 5 年，缺年不合计）。'),
   note(cash.market_cap?'收益率按 TTM 自由现金流除以 '+cash.quote_date+' 总市值 '+amount(cash.market_cap)+' 计算。':'缺少可核对的总市值或日期，收益率留空。'));
  if(latest.fcf<0)card.append(flag(latest.ocf>0?
   '经营现金流为正，资本开支超过当期经营现金流。请核对扩产计划、在建工程进度与新增产能利用率。':
   '经营现金流未能覆盖现金支出。请先核对回款、存货和付款节奏。'));
  const fields=[['经营现金流','ocf'],['购建长期资产付现','capex'],['自由现金流','fcf'],['合并净利润','net_profit'],
    ['自由现金流占净利润','fcf_profit_pct','%'],['资本开支占经营现金流','capex_ocf_pct','%'],
    ['年度现金分红','dividend'],['分红覆盖','dividend_cover',' 倍']];
  const detail=fold('五年自由现金流与分红覆盖',matrix(annual,'五年现金流',false,fields),
   note('自由现金流＝经营现金流净额－购建固定资产、无形资产和其他长期资产支付的现金。扩产期关注项目投产回报，成熟期关注维持性投入。合并报表无法直接区分两类支出。'),
   note('占比只在分母为正时计算。现金分红按对应年度归属的现金分红总额计算，含利息的混合支出不作分红。'));
  if(Number.isFinite(fy.dividend)){
   detail.append(note(fy.period+' 年报分红覆盖 '+fmt(fy.dividend_cover,' 倍')+'。'));
  }else if(Number.isFinite(fy.fcf)){
   const label=node('label',fy.period.slice(0,4)+' 年度现金分红总额（亿元）');
   const input=node('input',null,'width:100%;box-sizing:border-box;padding:8px;margin-top:4px');
   input.type='text';input.inputMode='decimal';input.autocomplete='off';input.placeholder='请按年报填写';
   const output=note('未取得单列现金分红，暂不计算覆盖倍数。');
   output.setAttribute('aria-live','polite');
   input.oninput=()=>{
    const v=input.value.trim(),div=Number(v)*1e8;
    const cover=fy.fcf/div;
    output.textContent=!v?'未取得单列现金分红，暂不计算覆盖倍数。':
     /^\d+(?:\.\d+)?$/.test(v)&&div>0&&Number.isFinite(div)&&Number.isFinite(cover)?
      '手填试算 · 年度自由现金流 '+amount(fy.fcf)+' ÷ 现金分红总额＝'+fmt(cover,' 倍')+'。':'请输入大于零的分红总额。';
   };
   label.append(input);
   detail.append(label,output,note('仅在此卡试算，输入不会上传或保存。'));
  }else detail.append(note('最近年报缺少可用自由现金流，暂不计算分红覆盖。'));
  card.append(detail);
 }
 card.append(node('strong','三个同季报告期'),note('“—”表示未取得、冲突或无法计算。可横向滚动查看各期。'));
 if(same.length)card.append(matrix(same,'三个同季报告期'));
 if(annual.length)card.append(fold('近五年年报趋势',matrix(annual,'近五年年报趋势')));
 card.append(node('strong','付款压力与现金流'),note('TTM 营收同比 '+pct(data.revenue_yoy)+'，期末应付账款及票据同比 '+pct(data.payable_yoy)+'。'),
  note('与上年同期相比，应付余额变动 '+amount(data.payable_change,true)+'，TTM 经营现金流变动 '+amount(data.ocf_change,true)+'。应付余额变动不能直接视作现金流贡献，需结合现金流量表附注核对。'));
 const periods=[...new Map([latest,...same,...annual].map(r=>[r.period,r])).values()].sort((a,b)=>String(b.period).localeCompare(String(a.period)));
 const notices=periods.flatMap(r=>r.notes?.length?[note(r.period+' · '+r.notes.join('；'))]:[]);
 if(latest.notes?.length)card.append(note('本期口径 · '+latest.notes.join('；')));
 const source=note(data.demo?'全部为虚构演示数据。':'来源为东方财富合并财报，采用本次查询可取得的版本。空缺不按零计。');
 const ticker=String(code).match(/^(\d{6})(?:\.(?:SH|SZ))?$/);
 if(ticker){
  const link=node('a','到巨潮资讯查阅 '+ticker[1]+' 公告','color:#175c42;text-decoration:underline');
  link.href='https://www.cninfo.com.cn/new/disclosure/stock?stockCode='+ticker[1];
  link.target='_blank';link.rel='noopener noreferrer';source.append(link);
 }
 card.append(fold('合并报表原值与各期缺项',source,matrix(periods,'原始报表科目',true),...notices));
 card.append(fold('公式与适用范围',
  note('上游净占款＝应付账款＋应付票据－预付款项。下游净占款＝合同负债及可比预收款项－应收账款－应收票据－应收款项融资。预收范围见卡片顶部，需核对业务性质。'),
  note('净占款＝上游＋下游。六项对照不扣应收款项融资。扣合同资产后、扣存货后分别从净占款单独扣减，不叠加。扣存货后的余额仅为简化估算。'),
  note('应收或应付分项不齐时采用对应合计。合计与可用分项冲突时暂停相关计算。资产负债率＝负债合计÷资产总计。'),
  note('占比＝期末余额÷近十二个月营业收入。折合营收天数＝净占款÷近十二个月营业收入×365，与实际收付款账期不同。TTM 取全年或上年全年加本期累计再减上年同期累计。'),
  note('当净占款为正、TTM 营收同比下降且应付余额同比增长至少 20% 时，提示核查付款压力。此阈值为研究假设，不能据此认定拖欠。金融、地产、建筑工程及港股暂不套用。')));
 return card;
}
