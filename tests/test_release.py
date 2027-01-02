import json
import os
import unittest
from unittest.mock import patch
from urllib.request import HTTPError, ProxyHandler, build_opener, Request
from http.server import ThreadingHTTPServer
from threading import Thread

import hosted
from request_budget import Budget, Limited


class ReleaseTests(unittest.TestCase):
    def test_daily_retries_only_failed_codes_and_preserves_cached_reports(self):
        sd=hosted.simple_data
        successful={'rows':[{'period':'2025-12-31'}],'checked_at':'2026-12-02'}
        stale={**successful,'stale':True,'refresh_error':'上游暂不可用'}
        state={'date':None,'rows':{},'retries':{},'pending':False}
        now=[1000]
        codes=['000333','002032']
        outcomes={'000333':successful,'002032':stale}

        def list_rows(*args,**kwargs):
            return dict(daily_date='2026-12-02',online=True,rows=[{'code':code} for code in codes])

        def fetch(code):
            result=outcomes[code]
            if isinstance(result,Exception):
                raise result
            return result

        with (patch.object(sd,'DAILY_REPORTS',state),
              patch.object(sd,'monotonic',side_effect=lambda:now[0]),
              patch.object(sd,'list_rows',side_effect=list_rows),
              patch.object(sd,'cached_research',return_value=None),
              patch.object(sd,'online',side_effect=fetch) as online,
              patch.object(sd,'Thread') as thread):
            def run_scheduled_batch():
                job=thread.call_args.kwargs
                job['target'](*job['args'])

            self.assertTrue(sd.public_list({})['daily_pending'])
            run_scheduled_batch()
            status=sd.public_list({})
            self.assertEqual((status['daily_reports'],status['daily_failed'],status['daily_retry_seconds']),
                             (2,1,330))
            thread.assert_called_once()
            now[0]+=330
            outcomes['002032']=Limited(1000)
            sd.public_list({})
            run_scheduled_batch()
            status=sd.public_list({})
            self.assertEqual((status['daily_reports'],status['daily_retry_seconds']),(2,1000))
            now[0]+=1000
            outcomes['002032']=successful
            sd.public_list({})
            run_scheduled_batch()
            self.assertEqual(sd.public_list({})['daily_failed'],0)
            self.assertEqual([call.args[0] for call in online.call_args_list].count('000333'),1)
            self.assertEqual([call.args[0] for call in online.call_args_list].count('002032'),3)

    def test_successful_company_refresh_clears_daily_retry(self):
        from datetime import datetime, timedelta
        sd=hosted.simple_data
        day='2026-12-02'
        began=datetime.fromisoformat(day+'T10:00:00+08:00')
        state=dict(date=day,rows={'000333':None},retries={'000333':(1,1000,began.timestamp())},pending=False)
        result=dict(daily_date=day,online=True,rows=[{'code':'000333'}])
        saved=dict(checked_at=(began+timedelta(seconds=1)).isoformat(),rows=[{'period':'2025-12-31'}])
        with (patch.object(sd,'DAILY_REPORTS',state),patch.object(sd,'cached_research',return_value=saved),
              patch.object(sd,'list_rows',return_value=result),patch.object(sd,'Thread') as thread):
            response=sd.public_list({})
        self.assertEqual((response['daily_reports'],response['daily_failed'],response['daily_retry_seconds']),(1,0,None))
        thread.assert_not_called()

    def test_upstream_budget_uses_rolling_windows_and_independent_clients(self):
        now=[0]
        budget=Budget(minute=2,day=3,clock=lambda:now[0])
        budget.charge('a')
        budget.charge('a')
        with self.assertRaises(Limited) as minute:
            budget.charge('a')
        self.assertEqual(minute.exception.retry_after,60)
        budget.charge('b')
        budget.charge(None)
        now[0]=60
        budget.charge('a')
        with self.assertRaises(Limited) as day:
            budget.charge('a')
        self.assertEqual(day.exception.retry_after,86340)
        now[0]=86400
        budget.charge('a')

    def test_default_demo_offline_with_three_complete_boards(self):
        with patch.dict(os.environ, {'CAITOU_PUBLIC_SNAPSHOT':'','CAITOU_ENABLE_AKSHARE':'0'}):
            hosted.configure()
            with patch('simple_data.online',side_effect=AssertionError('demo attempted network')):
                daily=hosted.history_list({})
                self.assertTrue(daily['demo'])
                self.assertEqual(len(daily['rows']),20)
                self.assertEqual({k:len(v['rows']) for k,v in daily['boards'].items()},
                                 {'ratio':20,'dupont':20,'magic':20})
                search=hosted.history_list({'q':['青禾制造']})
                self.assertEqual(search['rows'][0]['code'],'997001')
                item=hosted.simple_data.company('997001')['demo_research']
                self.assertAlmostEqual(item['current']['ratio'],item['current']['pe']/item['current']['roe'])
                self.assertGreater(len(item['history']['points']),2)
                reference=item['valuation_reference']
                self.assertEqual(reference['roe']['median_roe'],11)
                self.assertEqual(reference['scenario']['period'],'2025-12-31')
                self.assertAlmostEqual(reference['scenario']['historical'],30/11+11*.7)
                self.assertAlmostEqual(reference['scenario']['assumed'],30/11+6*.7)
                self.assertEqual(item['incremental_equity_return_3y']['span'],'2022–2025')
                box=item['dupont'][0]
                self.assertAlmostEqual(box['implied_roe'],box['margin']*box['turnover']*box['multiplier'])
                self.assertGreater(item['magic']['return_on_capital'],0)

    def test_public_server_rejects_scan_and_network_in_default_mode(self):
        with patch.dict(os.environ, {'CAITOU_PUBLIC_SNAPSHOT':'','CAITOU_ENABLE_AKSHARE':'0'}):
            hosted.configure()
            with ThreadingHTTPServer(('127.0.0.1',0),hosted.Gateway) as server:
                thread=Thread(target=server.serve_forever,daemon=True)
                thread.start()
                self.addCleanup(thread.join,3)
                try:
                    url=f'http://127.0.0.1:{server.server_port}'
                    opener=build_opener(ProxyHandler({}))
                    with opener.open(url+'/healthz',timeout=3) as response:
                        health=json.load(response)
                        self.assertEqual(health,{'ok':True,'mode':'demo','version':hosted.VERSION_LABEL})
                    with opener.open(url+'/',timeout=3) as response:
                        home=response.read().decode()
                        self.assertIn(hosted.VERSION_LABEL,home)
                        self.assertIn('https://github.com/guangzhouchen887-hash/caitou-open',home)
                    with opener.open(url+'/demo',timeout=3) as response:
                        demo=response.read().decode()
                        self.assertIn('菜投虚构 TTM PE',demo)
                        self.assertIn(hosted.VERSION_LABEL,demo)
                        self.assertIn('各公司最新数据',demo)
                        self.assertIn('function firstLookRoe',demo)
                        self.assertIn('下一步查什么',demo)
                    with opener.open(url+'/api/history_list',timeout=3) as response:
                        self.assertEqual(len(json.load(response)['rows']),20)
                        self.assertIsNone(response.headers.get('Set-Cookie'))
                    with self.assertRaises(HTTPError) as scan:
                        opener.open(Request(url+'/api/start',data=b'{}'),timeout=3)
                    self.assertEqual(scan.exception.code,404)
                    with self.assertRaises(HTTPError) as blocked:
                        opener.open(url+'/api/akshare_financials?code=000333',timeout=3)
                    self.assertEqual(blocked.exception.code,503)
                    with patch('simple_data.online',side_effect=Limited(12)) as lookup:
                        with self.assertRaises(HTTPError) as limited:
                            opener.open(url+'/api/akshare_financials?code=000333&fresh=1',timeout=3)
                        self.assertEqual(limited.exception.code,429)
                        self.assertEqual(limited.exception.headers['Retry-After'],'12')
                        lookup.assert_called_once_with('000333',history=False,cache_only=False)
                finally:
                    server.shutdown()

    def test_real_home_has_four_original_filing_links_before_network(self):
        with patch.dict(os.environ, {'CAITOU_PUBLIC_SNAPSHOT':'','CAITOU_REAL_SAMPLE':'1','CAITOU_ENABLE_AKSHARE':'0'}):
            hosted.configure()
            result=hosted.history_list({})
            self.assertFalse(result['demo'])
            self.assertFalse(result['online'])
            self.assertEqual(len(result['rows']),4)
            self.assertEqual({row['code'] for row in result['featured']},{'000333','002032','600519','601899'})
            for row in result['featured']:
                self.assertTrue(row['source_url'].startswith(('https://static.cninfo.com.cn/','https://www.sse.com.cn/')))
            found=hosted.history_list({'q':['美的集团']})['rows']
            self.assertEqual(found[0]['code'],'000333')
