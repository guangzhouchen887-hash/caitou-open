const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');

function el(tag,text=''){
 return {tag,textContent:text,style:{},children:[],attrs:{},
  append(...nodes){this.children.push(...nodes);},
  replaceChildren(...nodes){this.children=nodes;},
  setAttribute(k,v){this.attrs[k]=v;}
 };
}
const walk=n=>[n,...n.children.flatMap(walk)];
const content=n=>walk(n).map(x=>x.textContent).join(' ');
const ctx={document:{createElement:el},URLSearchParams,el,detailSerial:1,remaining:()=>0};
vm.runInNewContext(fs.readFileSync(__dirname+'/../program/trade_credit.js','utf8'),ctx);
const html=fs.readFileSync(__dirname+'/../program/simple.html','utf8');
assert.equal(html.split('__TRADE_CREDIT_JS__').length,2);
assert.match(html,/港股的票据/);
vm.runInNewContext(html.slice(html.indexOf('function cycleRiskControls('),html.indexOf('function companyQueryTrail(')),ctx);
const latest={
 period:'2025-12-31',net:12860000000,ratio:12.8,days:46.72,downstream:-5790000000,upstream:18650000000,
 extended:null,after_inventory:0,debt_ratio:42.35,raw:{应收票据:0,合同资产:null,预付款项:12345.67},notes:['合同资产缺失']
};
const data={
 latest,state:'ok',structure:'供应商信用支持',basis:'含预收',alerts:['核查账期'],
 net_change:-450000000,ratio_change:-1.7,payable_yoy:20,revenue_yoy:-1,
 same:[latest,{period:'2024-12-31'},{period:'2023-12-31'}],
 annual:[latest,{period:'2024-12-31'},{period:'2023-12-31'},{period:'2022-12-31'},{period:'2021-12-31'}]
};
const card=ctx.tradeCreditCard(data);
const text=content(card);
for(const phrase of ['128.60 亿元','-57.90','186.50','12.80%','46.72 天','0.00','合同资产缺失','12,345.67',
 '供应商信用支持','含预收','核查账期','-4.50 亿元','-1.70 个百分点','+20.00%','-1.00%','42.35%','—','2021-12-31']){
 assert.ok(text.includes(phrase),phrase);
}
assert.doesNotMatch(text,/NaN|undefined|null/);
const tables=walk(card).filter(n=>n.tag==='table');
assert.deepEqual(tables.map(n=>n.children[0].children[0].children.length),[4,6,6]);
assert.match(content(ctx.tradeCreditCard(null)),/未取得/);
assert.doesNotMatch(content(ctx.tradeCreditCard({...data,state:'excluded',reason:'金融行业不适用'})),/128.60/);
assert.match(content(ctx.tradeCreditCard({state:'missing',reason:'无法计算'})),/无法计算/);
assert.doesNotMatch(content(ctx.tradeCreditCard({...data,latest:{...latest,net:null}})).split('三个同季')[0],/128.60/);

(async()=>{
 const calls=[];
 ctx.api=async path=>{calls.push(path);return {items:[],trade_credit:data};};
 let industry='家电';
 const panel=ctx.cycleRiskControls('000651',1,()=>industry);
 const button=walk(panel).find(n=>n.tag==='button');
 assert.equal(calls.length,0);
 await button.onclick();
 assert.equal(calls.length,1);
 assert.equal(new URL(calls[0],'https://example.org').searchParams.get('industry'),'家电');
 assert.match(content(panel),/128.60 亿元/);
 assert.equal(walk(panel).find(n=>n.tag==='a').href,'https://www.cninfo.com.cn/new/disclosure/stock?stockCode=000651');
 industry='房地产';panel.checkIndustry();
 assert.doesNotMatch(content(panel),/128.60/);
 ctx.api=async()=>{industry='建筑工程';return {items:[],trade_credit:data};};
 await button.onclick();
 assert.match(content(panel),/行业信息已更新/);
 assert.doesNotMatch(content(panel),/128.60/);
 ctx.api=async()=>{throw Error('重试');};
 await button.onclick();
 assert.match(content(panel),/未能刷新/);
 assert.doesNotMatch(content(panel),/128.60/);
 ctx.api=async()=>{ctx.detailSerial++;return {items:[],trade_credit:data};};
 await button.onclick();
 assert.doesNotMatch(content(panel),/128.60/);
 console.log('Trade credit card and on-demand integration passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
