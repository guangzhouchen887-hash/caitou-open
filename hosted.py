"""菜投公开候选。默认离线演示，可选只读联网查询。"""
import json
import importlib.util
import os
from ipaddress import ip_address
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
from urllib.parse import parse_qs, urlsplit

PROGRAM = Path(__file__).resolve().parent / 'program'
sys.path.insert(0,str(PROGRAM))
import simple_data
import market_snapshot
from request_budget import Limited, client
from public_research import rank_daily
from version_info import VERSION_LABEL
from disclosed_roe import latest_citations


def configure():
    snapshot = os.getenv('CAITOU_PUBLIC_SNAPSHOT')
    requested = os.getenv('CAITOU_ENABLE_AKSHARE') == '1'
    real = requested or os.getenv('CAITOU_REAL_SAMPLE') == '1'
    online = requested and importlib.util.find_spec('akshare') is not None
    os.environ['CAITOU_STARTER_SNAPSHOT'] = snapshot or str(PROGRAM/('filing_sample.json' if real else 'demo_snapshot.json'))
    os.environ['CAITOU_AKSHARE'] = '1' if online else '0'


def render_page(standalone=False):
    citations = latest_citations()
    return (PROGRAM/'simple.html').read_text('utf-8').replace('__LATEST_FILINGS__',json.dumps(citations).replace('<',r'\u003c')).replace('__POOL_JS__',(PROGRAM/'pool.js').read_text('utf-8')).replace('__STYLES_CSS__',(PROGRAM/'styles.css').read_text('utf-8')).replace('__GLOSSARY_JS__',(PROGRAM/'glossary.js').read_text('utf-8')).replace('__VERDICT_CARDS_JS__',(PROGRAM/'verdict_cards.js').read_text('utf-8')).replace('__TRADE_CREDIT_JS__',(PROGRAM/'trade_credit.js').read_text('utf-8')).replace('__BRIEF_JS__',(PROGRAM/'brief.js').read_text('utf-8')).replace('__QUERY_JS__',(PROGRAM/'query.js').read_text('utf-8')).replace('__VERSION_LABEL__','公开研究版 '+VERSION_LABEL).replace(
        '__PR_CHANGE_JS__',(PROGRAM/'pr_change.js').read_text('utf-8')).replace(
        '__PR_BACKTEST__',(PROGRAM/'research_backtest.html').read_text('utf-8')).replace(
        '__WORKSPACE_NOTICE__','演示模式使用虚构数据。可选联网模式由服务器向上游提交股票代码。').replace(
        '__ENTRY_LINK__','' if standalone else '<p><a href="/demo">打开完整离线演示</a></p>')


def history_list(params):
    result = simple_data.public_list(params)
    if result['daily_date'] and not result['demo']:
        result['featured'] = [
            {key:row.get(key) for key in ('code','name','report_date','source_url')}
            for row in simple_data.starter_snapshot() if row.get('source_url') and row.get('reports')
        ][:4]
    if result['demo'] and result['daily_date']:
        analyses = {row['code']:row.get('demo_research',{}) for row in simple_data.starter_snapshot()}
        for row in result['rows']:
            row['research']=analyses.get(row['code'],{})
        result['boards']=rank_daily(result['rows'])
    return result


class Gateway(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def response(self,status,data,kind='application/json; charset=utf-8',retry_after=None):
        payload=data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False,allow_nan=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type',kind)
        self.send_header('Content-Length',str(len(payload)))
        self.send_header('Cache-Control','no-store')
        if retry_after is not None:
            self.send_header('Retry-After',str(retry_after))
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            # 切换公司时浏览器会取消未完成的请求。
            return

    def do_POST(self):
        self.response(404,{'error':'公开版提供只读查询。'})

    def do_GET(self):
        path=urlsplit(self.path)
        params=parse_qs(path.query)
        code=params.get('code',[''])[0]
        address=self.client_address[0]
        if os.getenv('RENDER')=='true':
            # Render appends a verified client address on the right of the incoming chain.
            forwarded=','.join(self.headers.get_all('X-Forwarded-For',[]))
            if forwarded:
                try:
                    address=str(ip_address(forwarded.rsplit(',',1)[-1].strip()))
                except ValueError:
                    pass
        token=client.set(address)
        try:
            if path.path=='/':
                return self.response(200,render_page().encode('utf-8'),'text/html; charset=utf-8')
            if path.path=='/demo':
                return self.response(200,(PROGRAM.parent/'index.html').read_bytes(),'text/html; charset=utf-8')
            if path.path=='/api/market-snapshot':
                return self.response(200,market_snapshot.snapshot or {})
            if path.path=='/healthz':
                demo=simple_data.snapshot_metadata().get('demo')
                mode='demo' if demo else 'live' if os.getenv('CAITOU_AKSHARE')=='1' else 'sample'
                return self.response(200,{'ok':True,'mode':mode,'version':VERSION_LABEL})
            if path.path=='/api/caitou-logo.svg':
                return self.response(200,(PROGRAM/'caitou-logo.svg').read_bytes(),'image/svg+xml')
            if path.path=='/api/history_list':
                return self.response(200,history_list(params))
            if path.path=='/api/history_company':
                return self.response(200,simple_data.company(code))
            if path.path=='/api/cycle-risk':
                if os.getenv('CAITOU_AKSHARE')!='1' or simple_data.snapshot_metadata().get('demo'):
                    raise RuntimeError('本站暂未开启联网财报。')
                if not simple_data.symbol(code).endswith(('.SH','.SZ')):
                    raise ValueError('周期风险目前覆盖沪深 A 股。')
                from cycle_risk import snapshot
                from public_research import is_financial
                cached=simple_data.cached_research(code) or {}
                research=cached.get('research') or {}
                industry=research.get('industry') or (research.get('current') or {}).get('industry')
                industry=industry or params.get('industry',[''])[0].strip()
                name=simple_data.CATALOG.get(code,'')
                if is_financial(industry,name,code):
                    return self.response(200,{'period':None,'items':[],'reason':'金融行业不适用这组工商业周转和现金流预警。'})
                simple_data.take_upstream_slot()
                try:
                    current = {} if cached.get('stale') else research.get('current') or {}
                    return self.response(200,snapshot(code,industry,name=name,
                        market_cap=current.get('market_cap'),quote_date=current.get('quote_day')))
                finally:
                    simple_data.SLOTS.release()
            if path.path=='/api/akshare_financials':
                section=params.get('section',[''])[0]
                mode={'history':'history-only','filings':'filings-only'}.get(section,params.get('history')==['1'])
                cache={'prefer_cache':True} if params.get('prefer_cache')==['1'] else {}
                return self.response(200,simple_data.online(code,history=mode,
                                                            cache_only=params.get('cache')==['1'],**cache))
        except Limited as error:
            return self.response(429,{'error':str(error)},retry_after=error.retry_after)
        except ValueError as error:
            return self.response(400,{'error':str(error)})
        except (OSError, RuntimeError) as error:
            return self.response(503,{'error':str(error) if isinstance(error,RuntimeError) else '数据暂不可用。'})
        finally:
            client.reset(token)
        self.response(404,{'error':'未找到。'})


if __name__=='__main__':
    if '--real' in sys.argv:
        os.environ.update(CAITOU_REAL_SAMPLE='1', CAITOU_ENABLE_AKSHARE='1')
    configure()
    if '--serve' in sys.argv:
        os.environ.pop('CAITOU_LOCAL_SCAN_DB',None)
    market_snapshot.start()
    port=int(os.getenv('PORT','8046'))
    address='0.0.0.0' if '--serve' in sys.argv else '127.0.0.1'
    with ThreadingHTTPServer((address,port),Gateway) as server:
        print(f'{VERSION_LABEL}  http://127.0.0.1:{port}/',flush=True)
        if '--open' in sys.argv:
            import webbrowser
            webbrowser.open(f'http://127.0.0.1:{port}/')
        server.serve_forever()
