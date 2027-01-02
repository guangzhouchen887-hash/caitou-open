const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');

function el(tag,textContent=''){
 return {tag,textContent,value:tag==='option'?textContent:'',style:{},children:[],
  append(...nodes){this.children.push(...nodes);},
  replaceChildren(...nodes){this.children=nodes;if(tag==='select')this.value=nodes[0]?.value||'';},
  addEventListener(){},setAttribute(){},click(){}};
}
const walk=node=>[node,...node.children.flatMap(walk)];
const saved=new Map();
let backup;
let table;
const context={el,Blob,URL:{createObjectURL(blob){backup=blob;return 'blob:test';}},
 setTimeout(){},reportCurrency:row=>row.currency||'CNY',amount:value=>String(value/1e8),
 disclosure:(title,body)=>{const node=el('details',title);node.append(body);return node;},
 scrollTable:(titles,rows)=>{table=rows;return el('table');},
 localStorage:{getItem:key=>saved.get(key),setItem:(key,value)=>saved.set(key,value)}};
const html=fs.readFileSync(__dirname+'/../program/simple.html','utf8');
vm.runInNewContext(html.slice(html.indexOf('function researchNotes('),html.indexOf('function cycleRiskControls(')),context);
const old={period:'2025-03-31',profit:2e8,ocf:0};
const next={period:'2026-03-31',profit:3e8,ocf:1e8};
const occupation=(period,net,basis='含预收')=>({latest:{period,net},basis});
const open=(code='000333',demo=false)=>context.researchNotes(code,demo);
const ui=open();
ui.update([old],'来源',false);
ui.setOccupation(occupation(old.period,10e8));
const [reason,question]=walk(ui.panel).filter(node=>node.tag==='textarea');
const form=walk(ui.panel).find(node=>node.tag==='form');
reason.value=' <b>实际文本</b> ';
question.value='复核回款';
form.onsubmit({preventDefault(){}});
assert.equal(saved.size,1);
const records=JSON.parse([...saved.values()][0]);
assert.equal(records[0].reason,'<b>实际文本</b>');
assert.equal(records[0].snapshot.net,10e8);
assert.equal(records[0].snapshot.ocf,0);
assert.equal(reason.value,'');
ui.update([old,next],'来源',true);
const buttons=walk(ui.panel).filter(node=>node.tag==='button');
assert.equal(buttons[0].disabled,true);
ui.update([old,next],'来源',false);
ui.setOccupation(occupation(next.period,12e8));
assert.deepEqual(Array.from(table,row=>row.at(-1)),['1','1','2']);
ui.setOccupation(occupation(next.period,12e8,'仅合同负债'));
assert.equal(table[2].at(-1),'—');
ui.update([old,{...next,period:'2026-06-30',ocf:null}],'来源',false);
assert.deepEqual(Array.from(table,row=>row.at(-1)),['—','—','—']);
const restored=open();
restored.update([old,next],'来源',false);
assert.ok(walk(restored.panel).some(node=>node.textContent==='待核问题 复核回款'));
for(const isolated of [open('000333',true),open('000651')]){
 isolated.update([old,next],'来源',false);
 assert.ok(!walk(isolated.panel).some(node=>node.textContent==='待核问题 复核回款'));
}
buttons[1].onclick();
(async()=>{
 const exported=JSON.parse(await backup.text());
 assert.deepEqual(exported,{version:1,code:'000333',demo:false,records});
 console.log('Research notes persistence, export, isolation and period comparison passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
