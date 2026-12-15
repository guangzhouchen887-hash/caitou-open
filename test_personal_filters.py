import json
import os
import sys
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

PROGRAM = Path(__file__).resolve().parent / 'program'
if str(PROGRAM) not in sys.path:
    sys.path.insert(0, str(PROGRAM))

import hosted
import simple_data


class PersonalFilterUnitTests(unittest.TestCase):
    def test_budget_and_cap_boundaries(self):
        row = dict(code='600001', name='样本', roe=40, pe=12, price=50, ratio=0.3)
        def check(**changes):
            return simple_data.filter_result([{**row, **changes}], {'ratio':0.4}, '测试',
                                             max_lot_cost=5000, roe_cap=30)
        self.assertEqual(len(check()[0]), 1)
        for changes in (dict(pe=None), dict(roe=None), dict(stale=True), dict(price=0)):
            self.assertEqual(check(**changes)[1][0]['filter_state'], 'missing')
        for changes in (dict(price=50.01), dict(pe=12.01)):
            self.assertEqual(check(**changes)[1][0]['filter_state'], 'excluded')

    def test_board_of_classification(self):
        self.assertEqual(simple_data.board_of('600519'), '沪深主板')
        self.assertEqual(simple_data.board_of('605117'), '沪深主板')
        self.assertEqual(simple_data.board_of('000651'), '沪深主板')
        self.assertEqual(simple_data.board_of('300274'), '创业板')
        self.assertEqual(simple_data.board_of('688981'), '科创板')
        self.assertEqual(simple_data.board_of('920599'), '北交所')
        self.assertEqual(simple_data.board_of('830799'), '北交所')
        self.assertEqual(simple_data.board_of('430047'), '北交所')
        self.assertEqual(simple_data.board_of('997001'), '其他')

    def test_filter_result_personal_rules_and_no_mutation(self):
        rows = [
            {'code': '000651', 'name': '格力电器', 'roe': 23.56, 'pe': 9.06, 'ratio': 0.3845, 'price': 40.12},
            {'code': '600132', 'name': '重庆啤酒', 'roe': 75.57, 'pe': 17.69, 'ratio': 0.2341, 'price': 40.55},
            {'code': '600809', 'name': '山西汾酒', 'roe': 40.6, 'pe': 17.94, 'ratio': 0.4419, 'price': 152.0},
            {'code': '300274', 'name': '阳光电源', 'roe': 28.0, 'pe': 17.3, 'ratio': 0.6179, 'price': 68.0},
            {'code': '000885', 'name': '城发环境', 'roe': 15.87, 'pe': 6.28, 'ratio': 0.3957, 'price': None},
        ]
        matched, excluded, summary = simple_data.filter_result(
            rows,
            {'ratio': 0.5},
            '测试范围',
            main_board_only=True,
            max_lot_cost=10000.0,
            roe_cap=30.0,
        )
        self.assertEqual([r['code'] for r in matched], ['000651'])
        self.assertEqual(summary['matched'], 1)
        self.assertEqual(summary['missing'], 1)
        self.assertEqual(summary['excluded'], 3)

        by_code = {r['code']: r for r in excluded}
        self.assertEqual(by_code['000885']['filter_state'], 'missing')
        self.assertIn('缺少有效股价', by_code['000885']['filter_reasons'][0]['reason'])
        self.assertEqual(by_code['300274']['filter_state'], 'excluded')
        sg_reasons = {r['key']: r for r in by_code['300274']['filter_reasons']}
        self.assertIn('创业板', sg_reasons['main_board_only']['reason'])
        self.assertIn('高于上限', by_code['600809']['filter_reasons'][0]['reason'])
        self.assertIn('ROE封顶 30%', by_code['600132']['filter_reasons'][0]['reason'])
        # Original roe & ratio must remain untouched
        self.assertEqual(rows[1]['roe'], 75.57)
        self.assertEqual(rows[1]['ratio'], 0.2341)


class PersonalFilterHttpTests(unittest.TestCase):
    def test_http_endpoints_and_invalid_params(self):
        with patch.dict(os.environ, {'CAITOU_PUBLIC_SNAPSHOT': '', 'CAITOU_ENABLE_AKSHARE': '0'}):
            hosted.configure()
            with ThreadingHTTPServer(('127.0.0.1', 0), hosted.Gateway) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                self.addCleanup(thread.join, 3)
                try:
                    url = f'http://127.0.0.1:{server.server_port}'
                    opener = build_opener(ProxyHandler({}))

                    with opener.open(url + '/healthz', timeout=3) as resp:
                        health = json.load(resp)
                        self.assertEqual(health['version'], hosted.VERSION_LABEL)
                        self.assertIn('v2.38.53', health['version'])

                    for ep in ('/', '/demo'):
                        with opener.open(url + ep, timeout=3) as resp:
                            self.assertEqual(resp.status, 200)
                            body = resp.read().decode('utf-8')
                            self.assertIn('v2.38.53', body)
                            for key in ('main_board_only', 'max_lot_cost', 'roe_cap'):
                                self.assertIn(key, body)

                    # Demo codes (997xxx) are excluded by main_board_only=1
                    with opener.open(url + '/api/history_list?main_board_only=1', timeout=3) as resp:
                        res = json.load(resp)
                        self.assertEqual(res['total'], 0)
                        self.assertEqual(res['filter_summary']['excluded'], 20)

                    # max_lot_cost=5000 keeps only rows with price <= 50 in demo_snapshot
                    with opener.open(url + '/api/history_list?max_lot_cost=5000', timeout=3) as resp:
                        res = json.load(resp)
                        self.assertGreater(res['total'], 0)
                        self.assertTrue(all(r['price'] * 100 <= 5000 for r in res['rows']))

                    # Invalid numeric parameters return 400
                    for bad in ('max_lot_cost=-1', 'roe_cap=120&ratio=1', 'roe_cap=30', 'max_lot_cost=nan'):
                        with self.assertRaises(HTTPError) as err:
                            opener.open(url + '/api/history_list?' + bad, timeout=3)
                        self.assertEqual(err.exception.code, 400)
                finally:
                    server.shutdown()


if __name__ == '__main__':
    unittest.main()
