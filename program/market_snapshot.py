from datetime import datetime, timezone, timedelta, date
import os, json, math, re, threading
from urllib.request import urlopen
from pathlib import Path

TZ=timezone(timedelta(hours=8))
snapshot=None

def clean(raw):
    data=json.loads(raw)
    day=date.fromisoformat(data['day'])
    total=data['total']
    if day>datetime.now(TZ).date() or type(total)!=int or not 5000<=total<=20000:
        raise ValueError()
    rows=[]
    seen=set()
    for code,name,pe,roe,listed in data['rows']:
        if not re.fullmatch('[0-9]{6}',code) or code in seen or not isinstance(name,str) or len(name)>40:
            raise ValueError()
        if not all(type(x) in (float,int) and math.isfinite(x) and x>0 for x in (pe,roe)) or not math.isfinite(pe/roe):
            raise ValueError()
        seen.add(code)
        rows.append([code,name,pe,roe,listed if re.fullmatch('[0-9]{8}',listed) else ''])
    if not 1<=len(rows)<=total:
        raise ValueError()
    return dict(day=day.isoformat(),total=total,rows=rows)

def refresh():
    global snapshot
    src=os.getenv('CAITOU_MARKET_SNAPSHOT','')
    if not src and os.getenv('CAITOU_LOCAL_SCAN_DB') and not os.getenv('RENDER'):
        from scripts.export_market import extract
        src_data=extract(Path(os.environ['CAITOU_LOCAL_SCAN_DB']))
        candidate=clean(json.dumps(src_data))
        if snapshot is None or candidate['day']>=snapshot['day']:
            snapshot=candidate
        return
    if not src:
        return
    if src.startswith('https://'):
        with urlopen(src,timeout=20) as res:
            raw=res.read(4000001)
    elif Path(src).is_absolute():
        with open(src,'rb') as f:
            raw=f.read(4000001)
    else:
        raise ValueError()
    if len(raw)>4000000:
        raise ValueError()
    candidate=clean(raw)
    if snapshot is None or candidate['day']>=snapshot['day']:
        snapshot=candidate

def start():
    if not (os.getenv('CAITOU_MARKET_SNAPSHOT') or os.getenv('CAITOU_LOCAL_SCAN_DB')):
        return
    def task():
        first=True
        while True:
            now=datetime.now(TZ)
            if first or (now.weekday()<5 and 16<=now.hour<=23 and (not snapshot or snapshot['day']<now.date().isoformat())):
                try:
                    refresh()
                except Exception:
                    print('市场快照获取或校验失败，保留上次有效数据',flush=True)
            first=False
            threading.Event().wait(1800)
    threading.Thread(target=task,daemon=True).start()
