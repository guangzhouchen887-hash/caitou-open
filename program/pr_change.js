function prChange(points){
 const positive=value=>Number.isFinite(value)&&value>0;
 const valid=points.filter(p=>p.day&&positive(p.pe)&&positive(p.roe)&&positive(p.ratio)&&
  Math.abs(p.ratio/(p.pe/p.roe)-1)<0.0001).sort((a,b)=>a.day.localeCompare(b.day));
 const latest=valid.at(-1);
 const previous=latest&&valid.findLast(p=>p.day<latest.day&&p.basis===latest.basis);
 if(!previous)return null;
 const delta=key=>positive(latest[key])&&positive(previous[key])?(latest[key]/previous[key]-1)*100:null;
 const consistent=p=>positive(p.cap)&&positive(p.profit)&&Math.abs(p.pe/(p.cap/p.profit)-1)<0.005;
 const comparableProfit=consistent(latest)&&consistent(previous);
 const price=delta('price'), profit=comparableProfit?delta('profit'):null, cap=comparableProfit?delta('cap'):null;
 let note='PE 与五年 ROE 共同决定市赚率变化。';
 if(latest.ratio>previous.ratio*1.001&&price!==null&&price<0&&profit!==null&&profit<price)
  note='股价下跌、盈利降得更快，市赚率反而抬升。复核利润及股本变化。';
 else if(latest.ratio>previous.ratio*1.001&&price!==null&&price>0&&cap!==null&&cap>0)
  note='股价上涨推高了估值，结合盈利、股本与 ROE 的变动一起看。';
 if(price===null||profit===null)note+=' 缺少同口径股价或利润，无法完整拆解涨跌原因。';
 return {previous,latest,price,profit,cap,pe:delta('pe'),note};
}

function prChangeView(points){
 const change=prChange(points);
 const panel=el('section','');
 panel.append(el('h3','市赚率变化拆解'));
 if(!change){panel.append(el('p','至少需要两个不同日期、同口径且可复算的市赚率记录。'));return panel;}
 const {previous:a,latest:b,price,profit,cap,pe,note}=change;
 const pct=value=>value===null?'缺失':(value>=0?'+':'')+value.toFixed(2)+'%';
 const money=value=>Number.isFinite(value)?(value/1e8).toFixed(2)+' 亿':'缺失';
 const profitBasis=b.profitBasis===a.profitBasis&&b.profitBasis?b.profitBasis:'可比利润口径缺失';
 panel.append(el('p',a.day+' → '+b.day+' · 市赚率 '+a.ratio.toFixed(4)+' → '+b.ratio.toFixed(4)),
  el('p','股价 '+pct(price)+' · 总市值 '+pct(cap)+' · TTM PE '+pct(pe)+' · 五年平均 ROE '+a.roe.toFixed(2)+'% → '+b.roe.toFixed(2)+'%'),
  el('p','TTM 归母利润 '+(profit===null?'缺失':money(a.profit)+' → '+money(b.profit)+'（'+pct(profit)+'）')+' · '+profitBasis),
  el('p',note));
 return panel;
}
