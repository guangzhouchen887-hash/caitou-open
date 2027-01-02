const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const ctx={
  numeric:Number.isFinite, online:true, demoMode:false,
  isHongKong:()=>false, reviewedAnnualLinks:{}, safeSource:()=>null,
  el:(tag,text='')=>({tag,text,children:[],append(...nodes){this.children.push(...nodes);}})
};
const html=fs.readFileSync(__dirname+'/../program/simple.html','utf8');
vm.runInNewContext(html.slice(html.indexOf('function isFinancialResearch('),html.indexOf('function showRoeDiagnosis(')),ctx);
vm.runInNewContext(fs.readFileSync(__dirname+'/../program/brief.js','utf8'),ctx);
const show=ctx.historyEvidence;
assert.match(show(null,false,false),/未加载/);
assert.match(show(null,true,false),/不适用/);
assert.match(show(null,false,true),/查询中/);
assert.match(show({state:'upstream_unavailable',points:[]}),/查询失败/);
assert.match(show({points:[]}),/暂无历史记录/);
assert.match(show({points:[{ratio:null}]}),/无法计算/);
const series={points:[{ratio:1},{ratio:null},{ratio:2}],coverage:{verified_roe_points:1,provider_roe_points:1}};
assert.match(show(series),/可计算 2 点.*五年 ROE 1 点可追溯到公告.*1 点含供应商.*PE 按供应商/);
assert.match(show(series,false,true),/更新中，沿用旧值/);
assert.match(show({...series,updateFailed:true}),/更新失败，沿用旧值/);
assert.match(show({...series,coverage:{verified_roe_points:3,provider_roe_points:0}}),/来源待核/);
assert.match(show({...series,demo:true}),/虚构演示/);
ctx.online=false;
assert.match(show(null),/暂无历史记录/);
const sheet=ctx.makeBrief({code:'000001',snapshot:{reports:[{}],stale:true,report_source:'年报档案'},
  data:{rows:[],source:'报价接口'},history:series});
assert.match(sheet.children[0].children[1].text,/财报取自档案.*旧值/);
assert.equal(sheet.children.at(-1).children[0].text,'年报档案');
assert.match(sheet.children.at(-1).children[1].text,/历史估值.*可计算 2 点/);
