// 股票池只接收股票代码和白名单指标，不上传文件或保存完整 CSV。
function readPoolCSV(text){
 const rows=[];
 let row=[], field='', quoted=false;
 text=text.replace(/^\uFEFF/,'');
 for(let i=0;i<text.length;i++){
  const ch=text[i];
  if(ch==='"'){
   if(quoted&&text[i+1]==='"'){field+='"';i++;}
   else quoted=!quoted;
  }else if(!quoted&&(ch===','||ch==='\t'||ch==='\r'||ch==='\n')){
   row.push(field.trim());field='';
   if(ch==='\r'||ch==='\n'){
    if(row.some(Boolean))rows.push(row);
    row=[];
    if(ch==='\r'&&text[i+1]==='\n')i++;
   }
  }else field+=ch;
  if(rows.length>10001||row.length>300||field.length>100000)throw Error('CSV 行列超出范围，请检查格式。');
 }
 if(quoted)throw Error('CSV 引号未闭合，请重新导出。');
 row.push(field.trim());if(row.some(Boolean))rows.push(row);
 const names=rows[0]||[];
 const col=(...choices)=>names.findIndex(n=>choices.includes(n.toLowerCase()));
 const id=col('代码','股票代码','证券代码','code','ts_code');
 const pos={name:col('公司','名称','股票名称','证券名称','name'),roe:col('五年平均roe(%)','roe'),
  ratio:col('市赚率','ratio'),debt:col('负债率(%)','资产负债率(%)','debt'),cash:col('现金流/利润','cash'),
  day:col('行情时间','quote_time'),period:col('最新报告期','report_date'),state:col('综合状态','status')};
 const desktop=id>=0&&['roe','ratio','debt','cash'].some(k=>pos[k]>=0);
 if(id<0&&!/^\d{6}(?:\.(SH|SZ|BJ))?$/i.test(names[0]||''))throw Error('未找到代码列。请使用含「代码」或「股票代码」表头的 UTF-8 CSV。');
 return rows.slice(id>=0?1:0).map(cells=>{
  const getCell=k=>(cells[pos[k]]||'').slice(0,80);
  const r={code:cells[id>=0?id:0],name:id>=0?getCell('name'):'',origin:desktop?'CSV 快照':'代码名单'};
  if(desktop){
   for(const key of ['roe','ratio','debt','cash']){
    const raw=getCell(key).replace(/^'(?=[+-]\d)/,'').replace(/%$/,'');
    r[key]=raw&&Number.isFinite(Number(raw))?Number(raw):null;
   }
   for(const key of ['day','period','state'])r[key]=getCell(key);
  }
  return r;
 });
}
function poolCode(raw){
 const code=String(raw||'').trim().toUpperCase().replace(/^'/,'').replace(/\.(SH|SZ|BJ)$/,'');
 return /^(?:00|30|60|68)\d{4}$|^920\d{3}$/.test(code)?code:null;
}
function initPool(){
 const entries=new Map(), keys=['roe','ratio','debt','cash'], size=40;
 const input=k=>get('pool'+k[0].toUpperCase()+k.slice(1));
 const note=get('poolNote'), saved=get('poolSaved'), box=get('poolResults');
 const library=storage.get('stockPools',[]);
 let groups=Array.isArray(library)?library.filter(g=>typeof g?.name==='string'&&Array.isArray(g.rows)):[];
 let pageNo=0,busy=false,stop=false;
 function options(){
  saved.replaceChildren(new Option('选择本机组合',''));
  groups.forEach((g,i)=>saved.add(new Option(g.name+' · '+g.rows.length+' 家',String(i))));
 }
 function limits(){return keys.map(k=>input(k).value);}
 function draw(){
  const filters=limits(), matched=[];
  let missing=0;
  for(const row of entries.values()){
   let absent=false,reject=false;
   keys.forEach((k,i)=>{
    if(!filters[i])return;
    if(!numeric(row[k]))absent=true;
    else if(k==='roe'||k==='cash'?row[k]<Number(filters[i]):row[k]>Number(filters[i]))reject=true;
   });
   if(absent)missing++;else if(!reject)matched.push(row);
  }
  get('poolCount').textContent=entries.size+' 家';
  get('poolTools').hidden=!entries.size;
  const pages=Math.ceil(matched.length/size);
  pageNo=Math.max(0,Math.min(pageNo,pages-1));
  get('poolPages').hidden=pages<=1;
  get('poolPage').textContent=(pageNo+1)+' / '+pages;
  get('poolPrev').disabled=!pageNo;get('poolNext').disabled=pageNo+1>=pages;
  box.replaceChildren();
  if(!entries.size)return;
  box.append(el('p','显示 '+matched.length+' / '+entries.size+' 家 · 缺少筛选数据 '+missing+' 家 · 条件不符 '+(entries.size-matched.length-missing)+' 家'));
  if(!matched.length)return;
  const cells=matched.slice(pageNo*size,(pageNo+1)*size).map(r=>{
   const remove=el('button','移除');remove.disabled=busy;
   remove.onclick=()=>{entries.delete(r.code);draw();};
   return [online?companyButton(r,true):[r.code,r.name].filter(Boolean).join(' '),...keys.map(k=>metric(r[k])),
    r.day||'—',r.period||'—',r.origin,r.state||'—',remove];
  });
  box.append(scrollTable(['公司','ROE %','市赚率','负债率 %','现金流 / 利润','行情日','报告期','来源','状态','操作'],cells));
 }
 function merge(rows){
  const next=new Map(entries);
  let invalid=0,updated=0;
  for(const row of rows){
   const code=poolCode(row.code);
   if(!code){invalid++;continue;}
   if(next.has(code)&&row.origin!=='CSV 快照')continue;
   if(next.has(code))updated++;
   next.set(code,{...row,code});
  }
  if(next.size>10000)throw Error('每个组合最多 10,000 家，请拆分后导入。');
  const added=next.size-entries.size;
  entries.clear();next.forEach((r,k)=>entries.set(k,r));
  note.textContent='新增 '+added+' 家，更新 '+updated+' 行，忽略重复 '+(rows.length-added-invalid-updated)+' 行，无效或不支持 '+invalid+' 行。';
  pageNo=0;draw();
 }
 get('poolAdd').onclick=()=>{
  const text=get('poolCodes').value.trim();
  if(!text){note.textContent='请先输入 A 股代码。';return;}
  try{merge(text.split(/[\s,，、;；]+/).map(code=>({code,origin:'代码名单'})));}
  catch(e){note.textContent=e.message;}
 };
 get('poolImport').onclick=()=>get('poolFile').click();
 get('poolFile').onchange=async e=>{
  const file=e.target.files[0];if(!file)return;
  try{
   if(file.size>32*1024*1024)throw Error('文件超过 32 MB，请拆分后导入。');
   const text=await file.text();
   if(busy)throw Error('请等待补数结束后导入。');
   if(text.includes('\uFFFD'))throw Error('请另存为 UTF-8 CSV 再导入。');
   merge(readPoolCSV(text));
  }catch(err){note.textContent=err.message;}
  finally{e.target.value='';}
 };
 get('poolLimits').oninput=()=>{pageNo=0;draw();};
 get('poolReset').onclick=()=>{keys.forEach(k=>input(k).value='');pageNo=0;draw();};
 get('poolNext').onclick=()=>{pageNo++;draw();};
 get('poolPrev').onclick=()=>{pageNo--;draw();};
 get('poolClear').onclick=()=>{
  if(!confirm('清空当前股票池？已保存的组合仍会保留。'))return;
  entries.clear();get('poolCodes').value='';note.textContent='';get('poolReset').click();
 };
 function persist(next){
  if(!storage.set('stockPools',next)){note.textContent='浏览器存储不足或不可用，组合未保存更改。';return false;}
  groups=next;options();return true;
 }
 get('poolSave').onclick=()=>{
  const name=get('poolName').value.trim();
  if(!entries.size||!name){note.textContent='请输入组合名称，并至少加入一家公司。';return;}
  if(groups.some(g=>g.name===name)&&!confirm('覆盖本机同名组合「'+name+'」？'))return;
  const next=groups.filter(g=>g.name!==name);
  next.push({name,rows:Array.from(entries.values()),limits:limits()});
  if(persist(next)){saved.value=String(next.length-1);note.textContent='已保存在此浏览器，清除站点数据会丢失存档。';}
 };
 get('poolDelete').onclick=()=>{
  if(saved.value===''){note.textContent='请先选择存档。';return;}
  const i=Number(saved.value);
  if(confirm('删除此浏览器中的组合「'+groups[i].name+'」？')&&persist(groups.filter((_,j)=>j!==i)))note.textContent='已删除组合存档。';
 };
 get('poolOpen').onclick=()=>{
  if(saved.value===''){note.textContent='请先选择存档。';return;}
  const group=groups[Number(saved.value)];
  if(entries.size&&!confirm('载入将替换当前池，未保存的改动会丢失。继续吗？'))return;
  entries.clear();get('poolName').value=group.name;
  keys.forEach((k,i)=>input(k).value=group.limits?.[i]||'');
  for(const r of group.rows)if(r?.code&&poolCode(r.code)===r.code)entries.set(r.code,{...r});
  note.textContent='已载入本机快照，未刷新行情。';pageNo=0;draw();
 };
 const run=get('poolFetch');
 run.onclick=async()=>{
  if(busy){stop=true;run.textContent='当前请求结束后暂停';return;}
  if(!online){note.textContent='当前模式仅支持本地筛选，补数需使用联网版。';return;}
  if(remaining()){note.textContent='请稍后重试。';cooldown(run,note);return;}
  const pending=[...entries.values()].filter(r=>r.origin==='代码名单');
  const batch=[...pending.filter(r=>!r.state),...pending.filter(r=>r.state)].slice(0,20);
  if(!batch.length){note.textContent='没有待补的代码。已导入的快照保持原值。';return;}
  const lock=['poolAdd','poolImport','poolOpen','poolClear','poolSave'];
  busy=true;stop=false;run.textContent='暂停补数';lock.forEach(k=>get(k).disabled=true);draw();
  let count=0,failed=0;
  try{
   for(const row of batch){
    if(stop||remaining())break;
    note.textContent='正在查询 '+row.code+' · '+(count+failed+1)+' / '+batch.length;
    try{
     const data=await api('/api/akshare_financials?history=0&code='+row.code+'&prefer_cache=1');
     const research=data.research||{}, values=research.overview||{};
     if(data.stale||!keys.some(k=>numeric(values[k]?.value)))throw Error(data.stale?'缓存已过期':'指标不足');
     const update={...row,name:data.name||row.name||row.code,origin:data.cached?'公开缓存':'公开查询',
      day:research.current?.quote_day,period:data.rows?.[0]?.period,state:'已读取'};
     for(const k of keys)update[k]=values[k]?.value??null;
     entries.set(row.code,update);count++;
    }catch(e){
     entries.set(row.code,{...row,state:e.message});failed++;
     if(e.status===429)break;
    }
    draw();
   }
  }finally{
   busy=false;run.textContent='联网补数';lock.forEach(k=>get(k).disabled=false);
   note.textContent=(stop?'已暂停。':'')+'已补 '+count+' 家，未取得 '+failed+' 家，仍有 '+(pending.length-count)+' 家待补。';
   if(remaining())cooldown(run,note);
   draw();
  }
 };
 options();draw();return draw;
}
const refreshPool=typeof document==='undefined'?null:initPool();
if(typeof module!=='undefined'&&module.exports)module.exports={poolCode,readPoolCSV};
