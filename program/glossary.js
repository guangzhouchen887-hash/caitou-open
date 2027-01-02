/* Plain-Chinese glossary tooltips for key financial concepts (zero XSS: pure DOM APIs). */
const GLOSSARY_TERMS = {
  'D2.2 盈利持续性观察卡': '排查当前低估值是否来自周期景气高点的阶段性暴利，辅助 4 门人工复核。',
  '产业链上下游占款': '（应付+预收）减去（预付+应收）；正值说明企业占用上下游资金的能力更强。',
  '自由现金流诊断': '经营活动现金流净额减去购建长期资产付现，衡量真正可自由支配的现金。',
  '残余收益 P/B': '按当前市净率反推：若未来零增长，企业需要维持多高的 ROE 才能撑住现价。',
  '历史市赚率': '按历史行情日当时已公告的五年 ROE 复算估值，杜绝用未来财报倒推过去。',
  '核心假设': '按当前股价反推：买入实质上在押注什么前提成立，以及什么信号会推翻它。',
  '杜邦拆解': '把 ROE 拆成 净利率 × 总资产周转率 × 权益乘数，看高回报靠盈利能力、效率还是加杠杆。',
  '神奇公式': '格林布拉特双指标排序：综合盈利收益率（便宜）与经营资本回报率（好生意）。',
  '市赚率': 'TTM 市盈率 ÷ 五年平均加权 ROE（%）。1 以下通常偏低估，0.5 附近常作为严苛参考锚点。',
};

const _glossaryKeys = Object.keys(GLOSSARY_TERMS).sort((a, b) => b.length - a.length);

function closeGlossaryTips(exceptBtn) {
  if (typeof document === 'undefined' || !document.querySelectorAll) return;
  for (const btn of document.querySelectorAll('.term-tip[aria-expanded="true"]')) {
    if (btn === exceptBtn) continue;
    btn.setAttribute('aria-expanded', 'false');
    const pop = btn.nextElementSibling;
    if (pop && pop.classList && pop.classList.contains('term-tip-pop')) pop.hidden = true;
  }
}

function attachGlossaryTips(root) {
  if (!root || typeof document === 'undefined' || !root.querySelectorAll) return 0;
  let added = 0;
  const targets = root.querySelectorAll('h2, h3, h4, summary, strong');
  for (const node of targets) {
    if (node.dataset && node.dataset.glossaryDone === '1') continue;
    if (node.querySelector && node.querySelector('.term-tip')) {
      if (node.dataset) node.dataset.glossaryDone = '1';
      continue;
    }
    const text = String(node.textContent || '').trim();
    if (!text) continue;
    let matchedKey = null;
    for (const key of _glossaryKeys) {
      if (text.includes(key)) {
        matchedKey = key;
        break;
      }
    }
    if (!matchedKey) continue;
    const desc = GLOSSARY_TERMS[matchedKey];
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'term-tip';
    btn.textContent = '?';
    btn.setAttribute('aria-label', matchedKey + '白话解释');
    btn.setAttribute('aria-expanded', 'false');
    btn.title = matchedKey + '：' + desc;
    const pop = document.createElement('span');
    pop.className = 'term-tip-pop';
    pop.setAttribute('role', 'tooltip');
    pop.hidden = true;
    pop.textContent = desc;
    btn.addEventListener('click', (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      const willOpen = btn.getAttribute('aria-expanded') !== 'true';
      closeGlossaryTips(willOpen ? btn : null);
      btn.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
      pop.hidden = !willOpen;
    });
    node.append(btn, pop);
    if (node.dataset) node.dataset.glossaryDone = '1';
    added += 1;
  }
  return added;
}

if (typeof document !== 'undefined' && document.addEventListener) {
  document.addEventListener('click', () => closeGlossaryTips(null));
  document.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape') closeGlossaryTips(null);
  });
}

globalThis.caitouGlossary = {
  TERMS: GLOSSARY_TERMS,
  attach: attachGlossaryTips,
  closeAll: closeGlossaryTips,
};
