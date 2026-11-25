"""公共榜单复用自用版的 ROC 校验与双名次。"""
from math import isfinite

MIN_CAPITAL_ASSET_RATIO=0.05

def number(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and isfinite(x)

def guard_roc(formula, assets):
    if not number(formula.get('capital')) or not number(formula.get('ebit')):
        return formula
    out = {**formula, 'total_assets': assets, 'return_on_capital': None}
    capital = formula['capital']
    if capital <= 0:
        out['reason'] = '经营资本非正，ROC 口径不适用'
    elif not number(assets) or assets <= 0:
        out['reason'] = '缺少同报告期的有效总资产，ROC 待核验'
    elif capital < assets * MIN_CAPITAL_ASSET_RATIO:
        out['reason'] = '经营资本过小（低于总资产的 5%），ROC 口径不适用'
    else:
        out.update(return_on_capital=100*formula['ebit']/capital,reason='')
    return out

def rank(rows):
    for row in rows:
        for key in ('magic_rank','magic_ey_rank','magic_roc_rank'):
            row.pop(key,None)
    pool = [r for r in rows if number(r.get('magic_ey')) and number(r.get('magic_roc'))]
    for key in ('magic_ey', 'magic_roc'):
        last, place = None, 0
        for index, row in enumerate(sorted(pool, key=lambda r: -r[key]), 1):
            if row[key] != last:
                last, place = row[key], index
            row[key + '_rank'] = place
    for row in pool:
        row['magic_rank'] = row['magic_ey_rank'] + row['magic_roc_rank']
    return len(pool)
