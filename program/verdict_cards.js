/* D2.2 sustainability card, price anchors, Markdown decision card & Executive Verdict Hero card (zero XSS). */
function computeClientPriceAnchors(card,current,targetRatio,roeCap){
 const base=card?.price_anchors||{};
 const price=numeric(current?.price)?current.price:numeric(base.current_price)?base.current_price:null;
 const pe=numeric(current?.pe)?current.pe:null;
 const roe=numeric(current?.roe)?current.roe:null;
 const t=numeric(targetRatio)&&targetRatio>0?targetRatio:0.5;
 const cap=numeric(roeCap)&&roeCap>0&&roeCap<=100?roeCap:null;
 const effRoe=roe&&roe>0?(cap?Math.min(roe,cap):roe):null;
 const scale=(mult,useRoe)=>numeric(mult)&&mult>0&&numeric(useRoe)&&useRoe>0?price*(t*useRoe/mult):null;
 if(!price||price<=0||!pe||pe<=0||!roe||roe<=0)return {available:false,target_ratio:t,roe_cap:cap,current_price:price,disclaimer:base.disclaimer||'仅作估值刻度参考，不构成买卖建议'};
 const ttm=scale(pe,roe), ttmCap=cap?scale(pe,effRoe):null;
 const pNorm=scale(card?.parent_normal_pe,roe), pNormCap=cap?scale(card?.parent_normal_pe,effRoe):null;
 const dNorm=scale(card?.deduct_normal_pe,roe), dNormCap=cap?scale(card?.deduct_normal_pe,effRoe):null;
 const dTtm=scale(card?.deduct_pe,roe), dTtmCap=cap?scale(card?.deduct_pe,effRoe):null;
 const dualCandidates=[pNorm,dNorm].filter(numeric);
 const dualMin=dualCandidates.length===2?Math.min(...dualCandidates):(numeric(ttm)&&dualCandidates.length===1?Math.min(ttm,dualCandidates[0]):null);
 const dualCapCandidates=[pNormCap,dNormCap].filter(numeric);
 const dualMinCap=cap?(dualCapCandidates.length===2?Math.min(...dualCapCandidates):(numeric(ttmCap)&&dualCapCandidates.length===1?Math.min(ttmCap,dualCapCandidates[0]):null)):null;
 const gap=numeric(dualMin)&&dualMin>0?(price/dualMin-1)*100:null;
 return {available:true,target_ratio:t,roe_cap:cap,effective_roe:effRoe,current_price:price,ttm,ttmCap,dTtm,dTtmCap,pNorm,pNormCap,dNorm,dNormCap,dualMin,dualMinCap,gap,disclaimer:base.disclaimer||'仅作估值刻度参考，不构成买卖建议'};
}
function buildDecisionCardMd(name,code,card,current,ratio,roeCap){
 const pa=computeClientPriceAnchors(card,current,ratio,roeCap);
 const me=card.margin_expansion||{}, pd=card.profit_distribution||{}, nr=card.ttm_non_recurring||{}, qy=card.latest_quarter_yoy||{}, eq=card.parent_equity_status||{};
 const pct=v=>numeric(v)?metric(v)+'%':'—';
 const yi=v=>numeric(v)?metric(v)+' 亿':'—';
 const cycleText=card.broad_cycle_hit===true?'是（广义周期）':card.broad_cycle_hit===false?'否（非周期/保留）':'未核验';
 const roe8Text=card.all_5y_roe_ge_8===true?'通过（5/5 ≥ 8%）':card.all_5y_roe_ge_8===false?'未通过（存在 < 8%）':'数据不足';
 const lines=[
  '## D2.2 盈利持续性观察卡 · '+name+'（'+code+'）',
  '- 报告期：'+(card.report_date||'—')+' ｜ 行业：'+(card.industry||'—')+' ｜ 广义周期：'+cycleText,
  '- 5 年 ROE ≥ 8%：'+roe8Text+'（最低 '+pct(card.min_annual_roe)+'） ｜ 归母净资产：'+(eq.label||'—'),
  '- 净利率扩张：5Y 均 '+pct(me.avg_5y_margin_pct)+' → TTM '+pct(me.ttm_margin_pct)+'（绝对 '+(numeric(me.abs_pp)?metric(me.abs_pp)+'pp':'—')+'，相对 '+pct(me.rel_pct)+'）',
  '- 5 年利润分布：均 '+yi(pd.avg_yi)+' / 中位 '+yi(pd.median_yi)+' / 峰 '+yi(pd.max_yi)+'（'+(pd.max_year||'—')+'） / 谷 '+yi(pd.min_yi)+'（'+(pd.min_year||'—')+'）',
  '- 利润集中度：Top2 占比 '+pct(pd.top2_share_pct)+' ｜ 近 2 年占比 '+pct(pd.recent2_retention_pct)+' ｜ 高点在近 2 年：'+(pd.peak_in_recent2===true?'是':pd.peak_in_recent2===false?'否':'—'),
  '- 双口径常态化 PE/PR：归母 '+metric(card.parent_normal_pe)+' / '+metric(card.parent_normal_ratio)+' ｜ 扣非 '+metric(card.deduct_normal_pe)+' / '+metric(card.deduct_normal_ratio),
  '- 非经常性背离：TTM 非经常 '+yi(nr.non_recurring_yi)+'（占归母绝对值 '+pct(nr.non_recurring_share_pct)+'）',
  '- 最新单季同比（'+(qy.period||'—')+'）：归母 '+yi(qy.profit_yi)+'（'+pct(qy.profit_yoy)+'）｜ 扣非 '+yi(qy.deduct_yi)+'（'+pct(qy.deduct_yoy)+'）｜ 营收 '+yi(qy.revenue_yi)+'（'+pct(qy.revenue_yoy)+'）',
  '- 参考价刻度（目标 PR='+pa.target_ratio+(pa.roe_cap?'，ROE 封顶 '+pa.roe_cap+'%':'')+'）：现价 '+(numeric(pa.current_price)?metric(pa.current_price)+' 元':'—')+' ｜ 双口径低值 '+(numeric(pa.dualMin)?metric(pa.dualMin)+' 元':'—')+(pa.roe_cap?' ｜ 封顶后低值 '+(numeric(pa.dualMinCap)?metric(pa.dualMinCap)+' 元':'—'):'')+' ｜ 偏离 '+pct(pa.gap)+'（'+pa.disclaimer+'）'
 ];
 if(card.cninfo_url)lines.push('- 巨潮公告：'+card.cninfo_url);
 lines.push('','> 注：'+pa.disclaimer+'。本卡仅整理公开披露数据供人工复核。');
 return lines.join('\n');
}
function showSustainabilityCard(card,current,name,code){
 const box=el('section');box.id='sustainabilityCard';
 const heading=el('h3','D2.2 盈利持续性观察卡 · 只读人工复核');
 box.append(heading);
 const me=card.margin_expansion||{}, pd=card.profit_distribution||{}, nr=card.ttm_non_recurring||{}, qy=card.latest_quarter_yoy||{}, eq=card.parent_equity_status||{};
 const pill=(text,tone='muted')=>{const s=el('span',text);s.className='d2-pill '+tone;return s;};
 const pills=el('div');pills.className='d2-pills';
 pills.append(
  pill('广义周期：'+(card.broad_cycle_hit===true?'是（提示核查景气）':card.broad_cycle_hit===false?'否 / 显式保留':'行业待核验'),card.broad_cycle_hit===true?'warn':card.broad_cycle_hit===false?'ok':'muted'),
  pill('5 年 ROE ≥ 8%：'+(card.all_5y_roe_ge_8===true?'5/5 通过':card.all_5y_roe_ge_8===false?'存在 < 8%':'数据不足'),card.all_5y_roe_ge_8===true?'ok':card.all_5y_roe_ge_8===false?'warn':'muted'),
  pill('归母净资产：'+(eq.label||'—'),eq.all_positive===true?'ok':eq.all_positive===false?'warn':'muted'),
  pill('净利率扩张 +5pp：'+(me.plus_5pp_warn===true?'触发提示':me.plus_5pp_warn===false?'未触发':'数据不足'),me.plus_5pp_warn===true?'warn':me.plus_5pp_warn===false?'ok':'muted'),
  pill('单季同比：'+(qy.sharp_drop_warn===true?'盈利骤降/亏损提示':qy.sharp_drop_warn===false?'未触发骤降':'暂无单季数据'),qy.sharp_drop_warn===true?'warn':qy.sharp_drop_warn===false?'ok':'muted')
 );
 if(nr.divergence_warn!==null&&nr.divergence_warn!==undefined)pills.append(pill('非经常性背离：'+(nr.divergence_warn?'待复核（>20% 或 PR 差异≥0.10）':'未显著背离'),nr.divergence_warn?'warn':'ok'));
 box.append(pills);
 const pct=v=>numeric(v)?metric(v)+'%':'—';
 const yi=v=>numeric(v)?metric(v)+' 亿':'—';
 const summaryRows=[
  ['净利率扩张（5Y→TTM）','5Y 加权 '+pct(me.avg_5y_margin_pct)+' → TTM '+pct(me.ttm_margin_pct)+'（绝对 '+(numeric(me.abs_pp)?metric(me.abs_pp)+' pp':'—')+'，相对 '+pct(me.rel_pct)+'）'],
  ['5 年利润分布（'+(pd.years?.length?pd.years[0]+'–'+pd.years.at(-1):'—')+'）','均值 '+yi(pd.avg_yi)+' / 中位 '+yi(pd.median_yi)+' / 峰 '+yi(pd.max_yi)+'（'+(pd.max_year||'—')+'） / 谷 '+yi(pd.min_yi)+'（'+(pd.min_year||'—')+'）'],
  ['利润集中度','Top2 占比 '+pct(pd.top2_share_pct)+' · 近 2 年占比 '+pct(pd.recent2_retention_pct)+' · 高点在近 2 年：'+(pd.peak_in_recent2===true?'是':pd.peak_in_recent2===false?'否':'—')],
  ['双口径 5 年常态化 PE / PR','归母 PE '+metric(card.parent_normal_pe)+' / PR '+metric(card.parent_normal_ratio)+' · 扣非 PE '+metric(card.deduct_normal_pe)+' / PR '+metric(card.deduct_normal_ratio)],
  ['非经常性损益（TTM）','归母 '+yi(nr.ttm_profit_yi)+' · 扣非 '+yi(nr.ttm_deduct_yi)+' · 差额 '+yi(nr.non_recurring_yi)+'（占归母绝对值 '+pct(nr.non_recurring_share_pct)+'）']
 ];
 box.append(scrollTable(['观察项','只读计算结果'],summaryRows));
 if(pd.collinearity_note)box.append(el('small',pd.collinearity_note));
 box.append(el('h4','最新单季同比（'+(qy.period||'无标准季报')+'）'));
 if(qy.available){
  box.append(scrollTable(['单季指标','当季（亿）','上年同季（亿）','同比'],[
   ['归母净利润',metric(qy.profit_yi),metric(qy.profit_prior_yi),pct(qy.profit_yoy)],
   ['扣非归母净利润',metric(qy.deduct_yi),metric(qy.deduct_prior_yi),pct(qy.deduct_yoy)],
   ['营业总收入',metric(qy.revenue_yi),metric(qy.revenue_prior_yi),pct(qy.revenue_yoy)]
  ]));
  if(qy.warn_reasons?.length)box.append(el('small','预警：'+qy.warn_reasons.join('；')));
 }else box.append(el('small',qy.reason||'暂无可比单季数据。'));
 const anchorBox=el('div');
 const readAnchorInputs=()=>{
  const rEl=get('ratio'), cEl=get('roe_cap');
  const rawRatio=rEl?rEl.value:(applied.ratio||'');
  const rawCap=cEl?cEl.value:(applied.roe_cap||'');
  return [rawRatio?Number(rawRatio):0.5, rawCap?Number(rawCap):null];
 };
 const renderAnchorBlock=()=>{
  const [userRatio,userCap]=readAnchorInputs();
  const pa=computeClientPriceAnchors(card,current,userRatio,userCap);
  const parts=[el('h4','数学参考价刻度（目标 PR = '+pa.target_ratio+(pa.roe_cap?'，ROE 封顶 '+pa.roe_cap+'%':'')+' · 随筛选栏实时重算）')];
  if(pa.available){
   const priceWrap=scrollTable(['参考刻度','原始 ROE 口径（元）',...(pa.roe_cap?['ROE 封顶 '+pa.roe_cap+'%（元）']:[])],[
    ['当前参考股价',metric(pa.current_price),...(pa.roe_cap?[metric(pa.current_price)]:[])],
    ['TTM 归母利润对应价',metric(pa.ttm),...(pa.roe_cap?[metric(pa.ttmCap)]:[])],
    ['TTM 扣非利润对应价',metric(pa.dTtm),...(pa.roe_cap?[metric(pa.dTtmCap)]:[])],
    ['5Y 常态化归母对应价',metric(pa.pNorm),...(pa.roe_cap?[metric(pa.pNormCap)]:[])],
    ['5Y 常态化扣非对应价',metric(pa.dNorm),...(pa.roe_cap?[metric(pa.dNormCap)]:[])],
    ['双口径较低刻度值',metric(pa.dualMin),...(pa.roe_cap?[metric(pa.dualMinCap)]:[])]
   ]);
   priceWrap.classList.add('price-anchors-table');
   parts.push(priceWrap);
   if(numeric(pa.gap))parts.push(el('small','现价相对双口径较低刻度偏离 '+metric(pa.gap)+'%（正数表示高于该刻度）。'+pa.disclaimer+'。'));
   else parts.push(el('small',pa.disclaimer+'。'));
  }else parts.push(el('small',(card.price_anchors?.reason||'缺少有效股价、PE 或 ROE')+' · '+pa.disclaimer+'。'));
  anchorBox.replaceChildren(...parts);
 };
 renderAnchorBlock();
 refreshPriceAnchors=()=>{
  renderAnchorBlock();
  const old=get('verdictCard');
  if(old?.refreshGauge)old.refreshGauge();
 };
 box.append(anchorBox);
 const actions=el('div');actions.className='actions';
 const cninfo=safeSource(card.cninfo_url,'巨潮资讯公告核对（'+code+'）');
 if(cninfo){cninfo.target='_blank';cninfo.rel='noopener noreferrer';actions.append(cninfo);}
 const copyBtn=el('button','复制 D2.2 决策卡 Markdown');copyBtn.type='button';copyBtn.id='copyDecisionCard';
 const copyNote=el('small');copyNote.setAttribute('role','status');
 const fallbackArea=el('textarea');fallbackArea.className='d2-md-fallback';fallbackArea.readOnly=true;fallbackArea.hidden=true;
 copyBtn.onclick=async()=>{
  const [rNow,cNow]=readAnchorInputs();
  const md=buildDecisionCardMd(name,code,card,current,rNow,cNow);
  try{
   if(navigator.clipboard?.writeText){await navigator.clipboard.writeText(md);copyNote.textContent='已复制 Markdown 到剪贴板。';fallbackArea.hidden=true;return;}
  }catch{}
  fallbackArea.value=md;fallbackArea.hidden=false;fallbackArea.focus();fallbackArea.select();
  copyNote.textContent='剪贴板不可用，请在下方文本框按 Ctrl+C 复制。';
 };
 actions.append(copyBtn,copyNote);
 box.append(actions,fallbackArea);
 if(card.manual_checklist?.length){
  box.append(disclosure('Stage 3 · 10 分钟 4 门人工复核清单',scrollTable(['关口','核对要点'],card.manual_checklist.map(item=>[item.gate,item.check]))));
 }
 return box;
}

function renderVerdictCard(th,susCard,current,name,code){
 const box=el('section');box.id='verdictCard';
 box.refreshGauge=()=>box.replaceWith(renderVerdictCard(th,susCard,current,name,code));
 const fmtN=(v,d=2,suf='')=>numeric(v)?v.toFixed(d)+suf:'—';
 const cb=th.core_bets||{}, st=th.stress_tests||{}, mr=st.margin_reversion||{}, ex2=st.ex_top2_peak_years||{};
 const ri=(th.implied_expectations||{}).residual_income||{}, vm=th.valuation_matrix||{};
 const pid=cb.primary_bet||'insufficient_data';
 const tone=pid==='steady_compounder_low_val'||pid==='cash_return_dividend'?'good':(pid==='earnings_persistence'||pid==='capital_efficiency_balance_sheet'?'warn':(pid==='mean_reversion_turnaround'||pid==='core_earnings_verification'?'bad':''));
 const head=el('div');head.className='vc-head';
 const h3=el('h3','核心假设 · 按快照目标 PR '+(th.meta?.assumptions?.target_pr??0.5)+' 分析');
 const badge=el('span',cb.primary_label||'待补数据');badge.className='status-dot '+tone;
 head.append(h3,badge);box.append(head);
 const tbox=el('div');tbox.className='vc-thesis '+tone;
 tbox.append(el('p',cb.bet_summary_plain_zh||'关键字段不全，无法识别核心押注。'));
 const ev=(cb.bets||[])[0]?.evidence||[];
 if(ev.length){const ul=el('ul');for(const e of ev.slice(0,4))ul.append(el('li',e));tbox.append(ul);}
 box.append(tbox);
 // 可视化水平估值刻度尺 + 直连筛选栏的快捷胶囊
 if(susCard&&typeof computeClientPriceAnchors==='function'){
  const gauge=el('div');gauge.className='vc-gauge';
  const ctrl=el('div');ctrl.className='vc-gauge-controls';
  ctrl.append(el('span','目标 PR:'));
  const rEl=get('ratio'), cEl=get('roe_cap');
  const curRatio=rEl?.value?Number(rEl.value):0.5;
  const curCap=cEl?.value?Number(cEl.value):null;
  for(const rv of [0.5,0.7,1.0]){
   const btn=el('button',String(rv));btn.type='button';
   if(Math.abs(curRatio-rv)<1e-6)btn.classList.add('active');
   btn.onclick=()=>{if(rEl)rEl.value=String(rv);form.oninput?.();};
   ctrl.append(btn);
  }
  ctrl.append(el('span','｜ ROE 封顶:'));
  for(const [lbl,cv] of [['不封顶',''],['25%','25'],['30%','30']]){
   const btn=el('button',lbl);btn.type='button';
   if((cv===''&&!curCap)||(cv&&curCap===Number(cv)))btn.classList.add('active');
   btn.onclick=()=>{if(cEl)cEl.value=cv;form.oninput?.();};
   ctrl.append(btn);
  }
  gauge.append(ctrl);
  const pa=computeClientPriceAnchors(susCard,current,curRatio,curCap);
  const marks=[];
  if(numeric(pa.dualMinCap))marks.push(['封顶低值',pa.dualMinCap,'#0f766e',false]);
  if(numeric(pa.dualMin))marks.push(['锚价低值',pa.dualMin,'#175c42',false]);
  if(numeric(pa.current_price))marks.push(['现价',pa.current_price,'#0d3b2a',true]);
  if(numeric(vm.anchor_prices?.exit_price_ttm_parent_1x))marks.push(['1.0x退出',vm.anchor_prices.exit_price_ttm_parent_1x,'#be123c',false]);
  if(marks.length>=2){
   const vals=marks.map(m=>m[1]);
   const lo=Math.min(...vals)*0.82, hi=Math.max(...vals)*1.12, span=Math.max(1e-6,hi-lo);
   const track=el('div');track.className='vc-track';
   for(const [lbl,v,col,top] of marks){
    const pos=Math.max(3,Math.min(97,(v-lo)/span*100));
    const m=el('span');m.className='vc-marker';m.style.left=pos+'%';m.style.background=col;
    const t=el('span',lbl+' '+v.toFixed(1));t.className=top?'vc-marker-top':'vc-marker-label';t.style.left=pos+'%';
    track.append(m,t);
   }
   gauge.append(track);
  }
  box.append(gauge);
 }
 // 压力测试对照迷你卡片
 const srow=el('div');srow.className='vc-stress-row';
 for(const [lbl,val,sub] of [
  ['净利率回归 5Y 均值',mr.stressed_pr_mean_vs_5y_roe!=null?'PR '+fmtN(mr.stressed_pr_mean_vs_5y_roe,3):'—','压力PE '+fmtN(mr.stressed_pe_mean,1,'x')+' · 均值率 '+fmtN(mr.margin_5y_pooled_pct,1,'%')],
  ['剔除盈利最高 2 年',ex2.ex_top2_parent_pr_vs_5y_roe!=null?'PR '+fmtN(ex2.ex_top2_parent_pr_vs_5y_roe,3):'—','压力PE '+fmtN(ex2.ex_top2_parent_pe,1,'x')+' · 常态 '+fmtN(ex2.ex_top2_parent_yi,1,'亿')],
  ['残余收益 P/B 要求',ri.roe_required_zero_growth_pct!=null?'ROE ≥ '+fmtN(ri.roe_required_zero_growth_pct,1,'%'):'—',ri.g_implied_ri_pct!=null?'隐含增速 '+fmtN(ri.g_implied_ri_pct,1,'%'):(ri.note||'P/B '+fmtN(vm.pb_parent,2,'x'))]
 ]){
  const tile=el('div');tile.className='vc-stress-tile';
  tile.append(el('small',lbl),el('strong',val),el('small',sub));srow.append(tile);
 }
 box.append(srow);
 const trigs=th.falsification_triggers||[];
 if(trigs.length){
  box.append(el('small','复核条件与情景假设'));
  const ul=el('ul');ul.className='vc-triggers';
  for(const tr of trigs.slice(0,3)){
   const li=el('li');const left=el('div');
   left.append(el('strong',tr.trigger),el('div',tr.consequence));
   const now=el('span','当前 '+tr.current_value);now.style.fontWeight='600';now.style.whiteSpace='nowrap';
   li.append(left,now);ul.append(li);
  }
  box.append(ul);
 }
 box.append(el('small',th.disclaimer||'纯基于已披露快照的数学拆解，不构成买卖建议。'));
 return box;
}
