import json
import os
import sys
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from urllib.request import ProxyHandler, build_opener

PROGRAM = Path(__file__).resolve().parent.parent / 'program'
if str(PROGRAM) not in sys.path:
    sys.path.insert(0, str(PROGRAM))

import cycle_risk
import d2_benchmark
import hosted
import simple_data


class CycleRiskCaliberATests(unittest.TestCase):
    def test_empty_income_returns_tri_state_fields(self):
        res = cycle_risk.assess({'GINCOME': {}, 'GBALANCE': {}, 'GCASHFLOW': {}})
        self.assertIsNone(res['period'])
        self.assertEqual(res['caliber'], 'A')
        self.assertEqual((res['triggered_count'], res['missing_count'], res['clear_count']), (0, 5, 0))
        self.assertTrue(res['tri_state_blocked'])
        self.assertIn('口径A', res['tri_state_summary'])

    def test_caliber_a_sums_contract_and_advance_receivables(self):
        self.assertIn('ADVANCE_RECEIVABLES', cycle_risk.TABLES['GBALANCE'])
        income = {p: dict(OPERATE_INCOME=r, OPERATE_COST=c, NETPROFIT=n) for p, r, c, n in (
            ('2024-06-30', 200, 100, 40), ('2024-09-30', 300, 150, 60),
            ('2024-12-31', 400, 200, 80), ('2025-03-31', 100, 40, 20),
            ('2025-06-30', 200, 90, 40), ('2025-09-30', 300, 150, 60))}
        # CONTRACT_LIAB drops 10 -> 5, ADVANCE_RECEIVABLES rises 0 -> 8, so combined rises 10 -> 13 (no warning)
        balance = {
            '2024-06-30': dict(INVENTORY=30, ACCOUNTS_RECE=20, CONTRACT_LIAB=10, ADVANCE_RECEIVABLES=0),
            '2024-09-30': dict(INVENTORY=30, ACCOUNTS_RECE=20, CONTRACT_LIAB=10, ADVANCE_RECEIVABLES=0),
            '2025-06-30': dict(INVENTORY=60, ACCOUNTS_RECE=40, CONTRACT_LIAB=6, ADVANCE_RECEIVABLES=5),
            '2025-09-30': dict(INVENTORY=70, ACCOUNTS_RECE=40, CONTRACT_LIAB=5, ADVANCE_RECEIVABLES=8),
        }
        cash = {p: dict(NETCASH_OPERATE=n) for p, n in (
            ('2024-12-31', 65), ('2024-09-30', 50), ('2025-09-30', 30))}
        res = cycle_risk.assess(dict(GINCOME=income, GBALANCE=balance, GCASHFLOW=cash))
        self.assertIs(res['items'][3]['warning'], False)
        self.assertEqual(res['caliber'], 'A')
        self.assertEqual((res['triggered_count'], res['missing_count'], res['clear_count']), (4, 0, 1))
        self.assertTrue(res['tri_state_blocked'])
        # Only None when BOTH fields are None
        balance['2025-09-30']['CONTRACT_LIAB'] = None
        balance['2025-09-30']['ADVANCE_RECEIVABLES'] = None
        res_missing = cycle_risk.assess(dict(GINCOME=income, GBALANCE=balance, GCASHFLOW=cash))
        self.assertIsNone(res_missing['items'][3]['warning'])

    def test_ttl_cache_skips_partial_errors_and_caches_clean_result(self):
        calls = []

        def fake_fetch(sec, table, fields):
            calls.append(table)
            if table == 'GCASHFLOW' and len(calls) <= 3:
                raise OSError('temporary timeout')
            return []

        with patch.dict(cycle_risk._CACHE, {}, clear=True), \
             patch('cycle_risk.fetch_rows', side_effect=fake_fetch):
            first = cycle_risk.load('000333', '2026-12-24', 0)
            self.assertEqual(first['unavailable_tables'], ['GCASHFLOW'])
            self.assertEqual(len(cycle_risk._CACHE), 0)
            second = cycle_risk.load('000333', '2026-12-24', 0)
            self.assertEqual(second['unavailable_tables'], [])
            self.assertEqual(len(cycle_risk._CACHE), 1)
            calls_after_second = len(calls)
            third = cycle_risk.load('000333', '2026-12-24', 0)
            self.assertEqual(len(calls), calls_after_second)
            self.assertEqual(third['caliber'], 'A')

    def test_snapshot_rejects_unicode_digits(self):
        with self.assertRaises(ValueError):
            cycle_risk.snapshot('０００３３３')


class D2BenchmarkTests(unittest.TestCase):
    def test_broad_cycle_match_and_exclusions(self):
        self.assertFalse(d2_benchmark.broad_cycle_match('日用化工'))
        self.assertFalse(d2_benchmark.broad_cycle_match('化工机械'))
        self.assertFalse(d2_benchmark.broad_cycle_match('电力设备'))
        self.assertFalse(d2_benchmark.broad_cycle_match('航空'))
        self.assertFalse(d2_benchmark.broad_cycle_match('美容护理'))
        self.assertTrue(d2_benchmark.broad_cycle_match('铝'))
        self.assertTrue(d2_benchmark.broad_cycle_match('水泥'))
        self.assertTrue(d2_benchmark.broad_cycle_match('化工原料'))
        self.assertTrue(d2_benchmark.broad_cycle_match('银行'))
        self.assertTrue(d2_benchmark.broad_cycle_match('航运'))
        self.assertIsNone(d2_benchmark.broad_cycle_match(''))

    def test_cninfo_url_strict_ascii(self):
        self.assertEqual(
            d2_benchmark.cninfo_url('000333.SZ'),
            'https://www.cninfo.com.cn/new/disclosure/stock?stockCode=000333',
        )
        self.assertIsNone(d2_benchmark.cninfo_url('０００３３３'))
        self.assertIsNone(d2_benchmark.cninfo_url('00700.HK'))

    def test_latest_quarter_yoy_and_sharp_drop(self):
        reports = {
            '2024-06-30': {'source': 'em', 'profit': 10e8, 'deduct': 9e8, 'revenue': 100e8},
            '2024-09-30': {'source': 'em', 'profit': 20e8, 'deduct': 19e8, 'revenue': 150e8},
            '2025-06-30': {'source': 'em', 'profit': 12e8, 'deduct': 11e8, 'revenue': 110e8},
            '2025-09-30': {'source': 'em', 'profit': 16e8, 'deduct': 14e8, 'revenue': 140e8},
        }
        q = d2_benchmark.latest_quarter_yoy(reports, '2025-09-30')
        self.assertTrue(q['available'])
        self.assertAlmostEqual(q['profit_yi'], 4.0)
        self.assertAlmostEqual(q['profit_yoy'], -60.0)
        self.assertTrue(q['sharp_drop_warn'])
        self.assertFalse(q['single_quarter_loss'])
        # Mixed source must fail closed
        reports['2024-06-30']['source'] = 'other'
        q_mixed = d2_benchmark.latest_quarter_yoy(reports, '2025-09-30')
        self.assertFalse(q_mixed['available'])

    def test_sustainability_observation_and_markdown(self):
        annual = []
        reports = {}
        balances = {}
        for y in range(2021, 2026):
            p = f'{y}-12-31'
            profit = (10 + (y - 2021) * 2) * 1e8
            deduct = profit * 0.7 if y == 2025 else profit * 0.95
            revenue = 100e8
            row = {'period': p, 'source': 'em', 'profit': profit, 'deduct': deduct, 'revenue': revenue, 'roe': 20.0 + (y - 2021)}
            annual.append(row)
            reports[p] = row
            balances[p] = {'parent_equity': 50e8}
        current = {'price': 40.0, 'pe': 12.0, 'roe': 22.0, 'ratio': 12.0 / 22.0,
                   'market_cap': 200e8, 'ttm_profit': 18e8, 'report_date': '2025-12-31'}
        card = d2_benchmark.sustainability_observation(annual, reports, current, balances, '家电', '000333.SZ', roe_cap=20.0)
        self.assertFalse(card['broad_cycle_hit'])
        self.assertTrue(card['all_5y_roe_ge_8'])
        self.assertTrue(card['parent_equity_status']['all_positive'])
        self.assertIn('B ≡ A', card['profit_distribution']['collinearity_note'])
        self.assertTrue(card['ttm_non_recurring']['divergence_warn'])
        self.assertIsNotNone(card['price_anchors']['dual_min_price'])
        self.assertIsNotNone(card['price_anchors']['dual_min_price_capped'])
        self.assertEqual(len(card['manual_checklist']), 4)
        md = d2_benchmark.render_decision_card_md('美的集团', '000333', card, current, ratio=0.5, roe_cap=20.0)
        self.assertIn('D2.2 盈利持续性观察卡', md)
        self.assertIn('仅作估值刻度参考，不构成买卖建议', md)


class DemoAndFilterIntegrationTests(unittest.TestCase):
    def test_parse_personal_filters_signature_preserved(self):
        res = simple_data.parse_personal_filters(lambda k: '')
        self.assertEqual(len(res), 3)
        self.assertEqual(simple_data.parse_d2_filters(lambda k: '1' if k in ('exclude_cycle', 'min_roe8') else ''), (True, True))

    def test_demo_exclude_cycle_and_min_roe8(self):
        with patch.dict(os.environ, {'CAITOU_PUBLIC_SNAPSHOT': '', 'CAITOU_ENABLE_AKSHARE': '0'}):
            hosted.configure()
            with ThreadingHTTPServer(('127.0.0.1', 0), hosted.Gateway) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                self.addCleanup(thread.join, 3)
                try:
                    url = f'http://127.0.0.1:{server.server_port}'
                    opener = build_opener(ProxyHandler({}))
                    with opener.open(url + '/api/history_list?exclude_cycle=1', timeout=3) as resp:
                        data = json.load(resp)
                    industries = {r['industry'] for r in data['rows']}
                    self.assertNotIn('航运', industries)
                    self.assertNotIn('建材', industries)
                    self.assertNotIn('畜禽养殖', industries)
                    self.assertIn('日用化工', industries)
                    self.assertIn('电力设备', industries)
                    self.assertGreater(data['filter_summary']['excluded'], 0)

                    with opener.open(url + '/api/history_list?min_roe8=1', timeout=3) as resp:
                        data8 = json.load(resp)
                    self.assertTrue(all(r['all_5y_roe_ge_8'] for r in data8['rows']))
                    self.assertGreater(data8['filter_summary']['excluded'], 0)

                    with opener.open(url + '/api/history_company?code=997001', timeout=3) as resp:
                        comp = json.load(resp)
                    self.assertIn('sustainability_card', comp['demo_research'])
                    self.assertFalse(comp['demo_research']['broad_cycle'])

                    with opener.open(url + '/demo', timeout=3) as resp:
                        html = resp.read().decode('utf-8')
                    for token in ('exclude_cycle', 'min_roe8', 'applyD2Preset', 'sustainabilityCard', 'copyDecisionCard', '跨周期与跨市场实证摘要', '56.1%'):
                        self.assertIn(token, html)
                finally:
                    server.shutdown()


if __name__ == '__main__':
    unittest.main()
