"""同报告期先选最新可用版本，同版本只合并不冲突的已披露字段。"""
import math
META={'ts_code','ann_date','f_ann_date','end_date','report_type','update_flag'}
class ReportConflict(ValueError):pass
def present(v):return v is not None and (not isinstance(v,float) or math.isfinite(v))
def merge_same_version(rows):
    result={}
    for row in rows:
        for key,value in row.items():
            if not present(value):continue
            if key not in META and key in result and result[key]!=value:raise ReportConflict('同一报告版本字段冲突：'+str(row.get('end_date') or row.get('period') or '')+' '+key+'，需要核验，禁止自动择优')
            result[key]=value
    return result
def select(rows,asof):
    grouped={}
    for row in rows:
        ann=row.get('f_ann_date') or row.get('ann_date') or ''
        if ann and ann<=asof and str(row.get('report_type') or '1')=='1':grouped.setdefault(row['end_date'],[]).append(row)
    out={}
    for period,items in grouped.items():
        latest=max(r.get('f_ann_date') or r.get('ann_date') or '' for r in items)
        items=[r for r in items if (r.get('f_ann_date') or r.get('ann_date') or '')==latest]
        flag=max(str(r.get('update_flag') or '') for r in items)
        items=[r for r in items if str(r.get('update_flag') or '')==flag]
        out[period]=merge_same_version(items)
    return out

def eastmoney(rows,asof):
    groups={}
    for row in rows:
        period=(row.get('REPORT_DATE') or '')[:10];ann=(row.get('NOTICE_DATE') or '')[:10];update=(row.get('UPDATE_DATE') or '')[:10]
        if period and period<=asof and ann<=asof and update<=asof:groups.setdefault(period,[]).append(row)
    out=[]
    for period,items in groups.items():
        version=max((max((r.get('NOTICE_DATE') or '')[:10],(r.get('UPDATE_DATE') or '')[:10]),(r.get('NOTICE_DATE') or '')[:10]) for r in items)
        candidates=[r for r in items if (max((r.get('NOTICE_DATE') or '')[:10],(r.get('UPDATE_DATE') or '')[:10]),(r.get('NOTICE_DATE') or '')[:10])==version]
        merged={};evidence=[]
        for row in candidates:
            if row.get('_evidence'):evidence.append(row['_evidence'])
            for key,value in row.items():
                if key.startswith('_') or not present(value):continue
                if key in merged and merged[key]!=value:raise ReportConflict('东方财富 '+period+' 同版本字段冲突：'+key)
                merged[key]=value
        if evidence:merged['_evidence']={'components':evidence,'source':'同版本原始凭证'}
        out.append(merged)
    return out
