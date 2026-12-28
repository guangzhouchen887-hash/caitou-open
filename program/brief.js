// 与详情页共享快照。只读展示，不另发请求，也不对缺失年份做插值。
function historyEvidence(history,hk,loading){
 if(hk)return '港股暂不适用';
 const points=history?.points||[];
 const failed=history?.updateFailed||history?.state==='upstream_unavailable';
 if(!points.length){
  if(loading)return '查询中';
  if(failed)return '查询失败，可在详情重试';
  if(!history&&online)return '未加载，可在详情查询';
  return '暂无历史记录';
 }
 const state=loading?'更新中，沿用旧值 · ':failed?'更新失败，沿用旧值 · ':'';
 const n=points.filter(p=>numeric(p.ratio)).length;
 if(demoMode||history.demo)return '虚构演示 · 可计算 '+n+' 点';
 if(!n)return state+points.length+' 条记录均无法计算市赚率';
 const {verified_roe_points:v,provider_roe_points:p}=history.coverage||{};
 const counts='可计算 '+n+' 点';
 if(![v,p].every(x=>Number.isInteger(x)&&x>=0)||v+p!==n)return state+counts+'，ROE 来源待核';
 return state+counts+' · 五年 ROE '+[v&&v+' 点可追溯到公告',p&&p+' 点含供应商记录'].filter(Boolean).join('，')+' · PE 按供应商口径';
}
function makeBrief({code,name,snapshot,data,history,historyLoading,loading,failed}){
 const r=data?.research||snapshot.demo_research||snapshot.research||{};
 const q=r.current||{}, overview=r.overview||{}, thesis=r.investment_thesis||{};
 const hk=isHongKong(code);
 const industry=r.industry||snapshot.industry||'行业未核实';
 const financial=isFinancialResearch(r,{code,name:name||snapshot.name},industry);
 const records=data?.rows?.length?data.rows:snapshot.reports||[];
 const annual=(r.annual?.length?r.annual:records).filter(x=>hk?x.annual===true:/^\d{4}-12-31$/.test(x.period))
  .slice().sort((a,b)=>a.period.localeCompare(b.period)).slice(-5);
 const latest=annual.at(-1);
 const sheet=el('article');sheet.className='brief-sheet';
 function whenAvailable(){return q.quote_day||data?.quote?.time||snapshot.quote_time;}
 const archived=!data?.rows?.length&&records.length>0;
 const source=demoMode?'虚构演示':!records.length&&!whenAvailable()?'待补数据':archived?'财报取自档案':data?.cached?'缓存':data?'联网快照':'内置档案';
 const stale=failed||((archived||!data?.research)&&snapshot.stale)||data?.freshness==='stale'||data?.stale||data?.reports_stale||data?.quote?.stale;
 const banner=el('div');banner.className='brief-top';
 banner.append(el('strong','菜投  /  公司研究简报'),el('span',source+(stale?' · 更新未完成，留意旧值':loading?' · 正在更新':'') ));
 const title=el('h2',(name&&name!==code?name+'  ':'')+code);title.id='briefTitle';
 const when=whenAvailable();
 const period=records.map(x=>x.period).filter(Boolean).sort().at(-1)||latest?.period;
 sheet.append(banner,title,el('p',[industry,'行情 '+(when||'待核实'),'最新报表 '+(period||'未取得')].join('  ·  ')));
 const stats=el('div');stats.className='brief-stats';
 const num=(v,unit='')=>numeric(v)?metric(v)+unit:'—';
 const add=(label,value)=>{const n=el('div');n.append(el('small',label),el('strong',value));stats.append(n);};
 if(hk){
  add('股价',num(data?.quote?.price,' '+(data?.quote?.currency||'币种待核')));
  add('年报披露 ROE',num(latest?.roe,'%'));
 }else{
  add('TTM PE',num(q.pe,' 倍'));add('行情日五年 ROE',num(q.roe,'%'));
  add('市赚率',num(q.state&&q.state!=='ok'?null:q.ratio));add('五年扣非盈利',num(overview.positive?.value,' / 5 年'));
 }
 sheet.append(stats);
 const grid=el('div');grid.className='brief-grid';
 const card=(heading,body)=>{const item=el('div');item.append(el('h3',heading),el('p',body));grid.append(item);};
 const value=(row,k)=>numeric(row?.[k])?amountWithCurrency(row[k],reportCurrency(row,code)):'—';
 const span=latest?.period||'年度待核';
 card('01　收入与利润',latest?span+' 年报 · '+(latest.revenue_label||'营收')+' '+value(latest,'revenue')+'，归母净利润 '+value(latest,'profit')+'。'+(latest.revenue_reason||'主营构成需核对分部披露。'):'缺少年报。先核对主营业务分部、收入及归母净利润。');
 const series=annual.map(x=>x.roe);
 const complete=annual.length===5&&series.every(numeric)&&annual.every((x,i)=>+x.period.slice(0,4)===+annual[0].period.slice(0,4)+i);
 card('02　盈利稳定性',!hk&&complete?'五年加权 ROE 从 '+num(series[0],'%')+' 到 '+num(series.at(-1),'%')+'，最低 '+num(Math.min(...series),'%')+'。':'年报数据或口径不足，不推算连续五年趋势。');
 const d=[...(r.dupont||[])].sort((a,b)=>String(b.period).localeCompare(String(a.period)))[0];
 card('03　ROE 从哪里来',financial?'金融企业需单独研究利差、资本充足率或承保表现，通用杜邦模型不适用。':d&&[d.margin,d.turnover,d.multiplier].every(numeric)?
  d.period+' · 合并净利率 '+num(d.margin,'%')+' × 总资产周转 '+num(d.turnover,' 次')+' × 权益乘数 '+num(d.multiplier)+'。与披露加权 ROE 口径有别。':'合并净利率、周转率或权益乘数未齐，暂不拆解。');
 card('04　利润与现金流',financial?'金融企业的经营现金流受金融资产和负债变动影响，不套用工商业现金流指标。':
  '年度经营现金流 '+value(latest,'ocf')+'。'+(numeric(overview.cash?.value)?(overview.cash.period||'五年')+' 经营现金流合计 ÷ 归母利润合计为 '+num(overview.cash.value,' 倍')+'。':overview.cash?.reason||'缺少可比的五年现金流数据。'));
 const stress=thesis.stress_tests?.ex_top2_peak_years?.ex_top2_parent_pr_vs_5y_roe;
 card('05　估值假设',hk?'港股估值口径待核实，暂不计算市赚率。':financial?'仅观察个股自身历史。跨行业排序和工商业压力测试不适用。':
  (thesis.core_bets?.bet_summary_plain_zh||q.reason||'缺少估值依据。')+(numeric(stress)?' 剔除盈利最高两年后，情景市赚率 '+num(stress)+'。':''));
 const trigger=thesis.falsification_triggers?.find(t=>t.measurable&&t.trigger);
 const warning=r.quality_checks?.items?.find(x=>x.warning===true);
 card('06　什么会推翻假设',financial?'复核资产质量、减值及资本消耗是否改变了盈利可持续性。':trigger?
  '情景触发条件 · '+trigger.trigger+'。'+(trigger.consequence||''):warning?.reason||'核对利润增长是否伴随回款。证据不足，暂不设量化阈值。');
 sheet.append(grid);
 if(annual.length){
  sheet.append(el('h3','年报原值 · 金额单位为亿'+(hk?'，币种见各行':'元')));
  sheet.append(scrollTable(['报告期','ROE','营收','归母利润','经营现金流'],annual.map(x=>[x.period+(hk?' '+(x.currency||'币种待核'):''),num(x.roe,'%'),amount(x.revenue),amount(x.profit),amount(x.ocf)])));
 }
 const foot=el('footer');
 const date=data?.checked_at||data?.fetched;
 foot.append(el('p',[(archived?null:data?.source)||latest?.source||snapshot.report_source||'财报来源待核',q.quote_source,date?'查询 '+date:''].filter(Boolean).join(' · ')),
  el('p','历史估值 · '+historyEvidence(history,hk,historyLoading)));
 const citation=!demoMode&&reviewedAnnualLinks[code];
 const link=citation?safeSource(citation.url,citation.year+' 年加权 ROE 公告依据'):safeSource(data?.source_url||snapshot.source_url,'查阅公告');
 if(link){link.target='_blank';foot.append(link);}
 foot.append(el('small',' “—” 表示缺失或不适用。'+(hk?'港股按披露币种展示。':'市赚率按行情日 TTM PE 除以五年平均 ROE 百分数计算。')+'情景测算仅供研究。'));
 sheet.append(foot);
 return sheet;
}
function briefControls(read){
 const dialog=el('dialog');dialog.id='briefDialog';dialog.setAttribute('aria-labelledby','briefTitle');
 const actions=el('div');actions.className='actions';
 const open=el('button','一页研究报告'),print=el('button','打印 / 保存 PDF'),back=el('button','回到详情');
 open.className='action-primary';
 for(const btn of [open,print,back])btn.type='button';
 const refresh=()=>{if(dialog.open)dialog.replaceChildren(actions,makeBrief(read()));};
 open.onclick=()=>{dialog.showModal();refresh();dialog.scrollTop=0;back.focus({preventScroll:true});};
 back.onclick=()=>dialog.close();
 print.onclick=()=>window.print();
 actions.append(print,back);dialog.append(actions);
 return {dialog,open,refresh};
}
