const requests=new Map();
let retryAt=0;
function cancelDetail(nextCode){
 for(const [key,item] of requests){
  if(item.detail&&item.detail!==nextCode&&!item.shared){
   requests.delete(key);
   item.controller.abort();
  }
 }
}
function remaining(){return Math.max(0,Math.ceil((retryAt-Date.now())/1000));}
function retryMessage(seconds){
 return seconds>=3600?Math.ceil(seconds/60)+' 分钟':seconds+' 秒';
}
function cooldown(button,statusNode){
 const label=button.textContent;
 function tick(){
  if(!button.isConnected)return;
  const n=remaining();
  button.disabled=n>0;
  button.textContent=n?label+' · '+retryMessage(n)+'后可重试':label;
  if(n)setTimeout(tick,1000);
  else if(statusNode)statusNode.append(el('span',' 现在可以重试。'));
 }
 tick();
}
async function api(path,detail=null){
 const active=requests.get(path);
 if(active){
  if(!detail)active.shared=true;
  return active.promise;
 }
 const controller=new AbortController(), timer=setTimeout(()=>controller.abort(),32000);
 const entry={controller,detail,shared:!detail};
 entry.promise=(async()=>{
  const response=await fetch(path,{signal:controller.signal});
  const data=await response.json();
  if(response.status===429||data.retry_after){
   const seconds=Number(response.headers.get('Retry-After')||data.retry_after)||3;
   retryAt=Math.max(retryAt,Date.now()+1000*Math.min(86400,Math.max(1,seconds)));
  }
  if(!response.ok)throw Object.assign(Error(data.error||'暂时无法读取'),{status:response.status});
  return data;
 })();
 requests.set(path,entry);
 try{return await entry.promise;}
 finally{clearTimeout(timer);if(requests.get(path)===entry)requests.delete(path);}
}
function evidenceStrip(snapshot,main,history,loading,failed,historyLoading){
 const box=el('details');box.className='data-evidence';
 const rows=main?.rows?.length?main.rows:snapshot.reports||[];
 const r=main?.research||snapshot.demo_research||snapshot.research||{};
 const date=r.current?.quote_day||main?.quote?.time||snapshot.quote_time;
 const latest=rows.map(row=>row.period).filter(Boolean).sort().at(-1);
 const flags=[];
 if(main?.stale||main?.freshness==='stale'||main?.quote?.stale||main?.reports_stale||failed||((!main?.rows?.length||!main?.research)&&snapshot.stale))flags.push('更新未完成，留意旧值');
 if(!rows.length)flags.push('缺财报');
 if(!date)flags.push('缺行情日期');
 const source=main?.rows?.length?main.source:snapshot.report_source;
 const basis=demoMode?'虚构演示':loading?'更新中':main?.cached?'缓存':main?'联网结果':'档案';
 const label=el('summary','数据依据 · '+basis+' · '+(latest||'报告期待核对')+(flags.length?' · '+flags.join(' / '):''));
 const items=[
  ['行情日期',date||'暂无可核实日期'],
  ['财报来源',source||'来源待核实'],
  ['披露记录',rows.length?rows.length+' 条，最新 '+(latest||'日期缺失'):'未取得'],
  ['查询时间',main?.checked_at||main?.fetched||'未提供'],
  ['历史估值',historyEvidence(history,isHongKong(snapshot.code),historyLoading)]
 ];
 const grid=el('div');grid.className='data-grid';
 for(const [k,v] of items){const cell=el('div');cell.append(el('small',k),el('strong',v));grid.append(cell);}
 const jump=el('button','核对原始财报');jump.type='button';
 jump.onclick=()=>{const sec=get('detail-source');const d=sec?.querySelector('details');if(d)d.open=true;sec?.scrollIntoView({block:'start'});};
 box.append(label,grid,jump,el('small','记录条数不代表年份连续。展开「原始财报」核对公告，缺失项不按零计算。'));
 return box;
}
