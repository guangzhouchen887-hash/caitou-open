const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const ctx={document:{createElement:tag=>({
 tag,children:[],style:{},append(...nodes){this.children.push(...nodes);},setAttribute(){}
})}};
vm.runInNewContext(fs.readFileSync(__dirname+'/../program/trade_credit.js','utf8'),ctx);
const walk=n=>[n,...n.children.flatMap(walk)];
const latest={period:'2024-12-31',net:1e8,fcf:3e8,ocf:5e8,capex:2e8,raw:{}};
const data={latest,same:[latest,{...latest,period:'2023-12-31'}],annual:[latest],
 attribution:[{label:'应收账款',previous:0,current:1e8,impact:-1e8}],net_change:-1e8,
 cash:{five_year_total:null,years_available:1,market_cap:3e9,quote_date:'2025-05-01',yield_pct:10}};
const nodes=walk(ctx.tradeCreditCard(data));
const content=()=>nodes.map(n=>n.textContent).join(' ');
assert.match(content(),/应收账款，余额增加1.00 亿元，对净占款的影响为 -1.00 亿元/);
assert.match(content(),/收益率 10.00%/);
const input=nodes.find(n=>n.tag==='input');
for(const [value,re] of [['2',/1.50 倍/],['0',/请输入/],['2x',/请输入/],['',/未取得单列/]]){
 input.value=value;input.oninput();assert.match(content(),re);
}
latest.dividend=2e8;latest.dividend_cover=1.5;
assert(!walk(ctx.tradeCreditCard(data)).some(n=>n.tag==='input'));
console.log('Cash panel tests passed');
