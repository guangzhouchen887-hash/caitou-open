"""Export only public screening columns. Never include credentials or private records."""
import argparse, json, math, os, re, sqlite3
from collections import Counter
from datetime import date, datetime, timezone, timedelta
from pathlib import Path

TZ=timezone(timedelta(hours=8))

def extract(path):
    path=path.resolve(strict=True)
    def stamp():
        if Path(str(path)+'-wal').exists() or Path(str(path)+'-journal').exists():
            raise ValueError('请使用已关闭、完成写入的数据库副本')
        return path.stat().st_mtime_ns
    before=stamp()
    db=sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)
    try:
        for scan, in db.execute("select id from scans where kind='全市场' and finished is not null order by id desc limit 12"):
            data=[json.loads(row[0]) for row in db.execute('select payload from results where scan=?',(scan,))]
            days=[datetime.fromtimestamp(r['quote_timestamp'],TZ).date().isoformat() if r.get('quote_timestamp') else '' for r in data]
            unique=set(days)-{''}
            if len(data)<5000 or len(unique)!=1 or days.count('')>len(data)*.05:
                continue
            day=unique.pop()
            if date.fromisoformat(day)>datetime.now(TZ).date():
                continue
            rows=[]
            for r,d in zip(data,days):
                if not d or not r.get('quote_available') or r.get('roe_completeness')!='5/5':
                    continue
                code,pe,roe=r['code'],r.get('pe'),r.get('roe')
                if not re.fullmatch('[0-9]{6}',code) or not all(type(x) in (int,float) and math.isfinite(x) and x>0 for x in (pe,roe)):
                    continue
                if not r.get('ratio') or not math.isclose(pe/roe,r['ratio'],rel_tol=1e-6):
                    continue
                rows.append([code,r['name'],pe,roe,str(r.get('listing_date') or '')])
            if rows and before==stamp():
                return dict(day=day,total=len(data),rows=rows)
        raise ValueError('近12批无完整同日全市场扫描，保留旧快照')
    finally:
        db.close()

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('database',type=Path)
    ap.add_argument('output',type=Path)
    a=ap.parse_args()
    if a.output.suffix.lower()!='.json' or a.output.resolve().is_relative_to(Path(__file__).resolve().parent.parent):
        ap.error('仅输出到仓库外的 JSON 文件')
    snap=extract(a.database)
    temp=a.output.with_suffix('.json.tmp')
    temp.write_text(json.dumps(snap,ensure_ascii=False,allow_nan=False),encoding='utf8')
    temp.replace(a.output)
    print(snap['day'],snap['total'],len(snap['rows']))
