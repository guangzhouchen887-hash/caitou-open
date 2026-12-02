"""公开快照与只读公司搜索。"""
import json,os,re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request,urlopen

CODE=re.compile(r'(?:SH|SZ|BJ)?(\d{6})(?:\.(?:SH|SZ|BJ))?',re.I)

@lru_cache(maxsize=3)
def read_snapshot(path):
    if not path:return {}
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}

def starter_snapshot():
    data=read_snapshot(os.environ.get('CAITOU_STARTER_SNAPSHOT'))
    return data if isinstance(data,list) else data.get('rows',[])

def snapshot_metadata():
    data=read_snapshot(os.environ.get('CAITOU_STARTER_SNAPSHOT'))
    return {} if isinstance(data,list) else data.get('metadata',{})

def read_public(url, params, charset='utf-8'):
    req=Request(url+'?'+urlencode(params),headers={'User-Agent':'Mozilla/5.0'})
    with urlopen(req,timeout=7) as response:
        return response.read(1_000_001).decode(charset)

def public_company_suggestions(query):
    obj=json.loads(read_public('https://searchapi.eastmoney.com/api/suggest/get',
                               {'input':query,'type':14,'count':10}))
    table=obj.get('QuotationCodeTable') if isinstance(obj,dict) else None
    items=table.get('Data') if isinstance(table,dict) else None
    if not isinstance(items,list):
        return {}
    names={}
    for item in items:
        if not isinstance(item,dict):
            continue
        code=item.get('Code')
        name=item.get('Name')
        if not (isinstance(code,str) and re.fullmatch(r'\d{6}',code)
                and isinstance(name,str) and name.strip() and name.strip()!=code):
            continue
        market=item.get('Classify')
        quote_id=item.get('QuoteID')
        if (market=='AStock'
                or (market=='23' and code.startswith('68') and quote_id=='1.'+code)
                or (market=='NEEQ' and code.startswith('920') and quote_id=='0.'+code)):
            names.setdefault(code,set()).add(name.strip())
    return {code:{'code':code,'name':next(iter(labels)),'public':True,'status':'公开数据查询'}
            for code,labels in names.items() if len(labels)==1}

def public_lookup(query):
    rows=public_company_suggestions(query)
    symbols={('sh' if c.startswith('6') else 'sz')+c:c for c in rows if c.startswith(('6','0','3'))}
    if symbols:
        try:
            body=read_public('https://qt.gtimg.cn/',{'q':','.join(symbols)},'gb18030')
            for symbol, payload in re.findall(r'v_((?:sh|sz)\d{6})="([^"]+)"',body):
                fields=payload.split('~')
                if symbol in symbols and len(fields)>30 and fields[2]==symbols[symbol] and re.fullmatch(r'\d{14}',fields[30]):
                    price=float(fields[3])
                    if 0<price<float('inf'):
                        rows[symbols[symbol]].update(price=price,quote_time=fields[30])
        except (OSError,ValueError):
            pass
    return list(rows.values())
