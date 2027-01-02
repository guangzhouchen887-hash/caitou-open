const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const html=fs.readFileSync(__dirname+'/../program/simple.html','utf8');
const ctx={
 numeric:Number.isFinite,metric:String,amount:String,displayedDaily:null,
 isHongKong:code=>code.endsWith('.HK'),document:{createTextNode:String},
 el:(tag,text='')=>({tag,text,children:[],append(...nodes){this.children.push(...nodes);}}),
 disclosure:(label,...children)=>({...ctx.el('details',label),children}),scrollTable:()=>null,
};
vm.runInNewContext(html.slice(html.indexOf('function firstLookRoe('),html.indexOf('function showValuationReference(')),ctx);
const demo=require('../program/demo_snapshot.json').rows[0];
const r=demo.demo_research;
const summary=(research,industry='',code=demo.code,stale=false)=>JSON.stringify(
 ctx.showRoeDiagnosis(research,{code,ratio:99},industry,false,stale));
assert.match(summary(r),/经营现金流合计.*虚构行情.*程序估算/);
assert.match(summary(r,'银行'),/通用现金流比率不适用/);
assert.doesNotMatch(summary(r,'银行'),/经营现金流合计/);
assert.match(summary(r,'','01211.HK'),/暂不计算港股市赚率/);
assert.doesNotMatch(summary(r,'','01211.HK'),/经营现金流合计|五年 ROE 口径市赚率/);
assert.match(summary(r,'',demo.code,true),/含旧值/);
assert.match(summary({...r,overview:{cash:{value:0}}}),/归母利润合计为 0 倍/);
for(const state of ['missing_inputs','not_applicable']){
 const text=summary({...r,current:{state,reason:'缺项测试'}});
 assert.match(text,/缺项测试/);
 assert.doesNotMatch(text,/五年 ROE 口径市赚率|TTM ROE 为程序估算/);
}
assert.match(summary({...r,recent_operating:{state:'severe',yoy:-65}}),/优先核对最近单季扣非/);
console.log('Research summary tests passed');
