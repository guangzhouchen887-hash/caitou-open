import json
import os
import unittest
from unittest.mock import patch
from urllib.request import HTTPError, ProxyHandler, build_opener, Request
from http.server import ThreadingHTTPServer
from threading import Thread

import hosted


class ReleaseTests(unittest.TestCase):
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
                    with opener.open(url+'/',timeout=3) as response:
                        home=response.read().decode()
                        self.assertIn(hosted.VERSION_LABEL,home)
                        self.assertIn('https://github.com/guangzhouchen887-hash/caitou-open',home)
                    with opener.open(url+'/demo',timeout=3) as response:
                        demo=response.read().decode()
                        self.assertIn('菜投虚构 TTM PE',demo)
                        self.assertIn(hosted.VERSION_LABEL,demo)
                        self.assertIn('各公司最新数据',demo)
                    with opener.open(url+'/api/history_list',timeout=3) as response:
                        self.assertEqual(len(json.load(response)['rows']),20)
                        self.assertIsNone(response.headers.get('Set-Cookie'))
                    with self.assertRaises(HTTPError) as scan:
                        opener.open(Request(url+'/api/start',data=b'{}'),timeout=3)
                    self.assertEqual(scan.exception.code,404)
                    with self.assertRaises(HTTPError) as blocked:
                        opener.open(url+'/api/akshare_financials?code=000333',timeout=3)
                    self.assertEqual(blocked.exception.code,503)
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
