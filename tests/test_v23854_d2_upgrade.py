import json
import os
import re
import sys
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / 'program'
if str(PROGRAM) not in sys.path:
    sys.path.insert(0, str(PROGRAM))

import cycle_risk
import d2_benchmark
import hosted


class V23854EdgeCaseTests(unittest.TestCase):
    def test_broad_cycle_extra_industries(self):
        for name in ('铜', '特种钢', '环境保护', '纯碱', '煤炭开采', '全国地产'):
            self.assertIs(d2_benchmark.broad_cycle_match(name), True, name)
        for name in ('日用化工', '电力设备', '航空', '化工机械', '美容护理', '日用化工品', '电力设备及新能源'):
            self.assertIs(d2_benchmark.broad_cycle_match(name), False, name)

    def test_latest_quarter_yoy_non_positive_base_and_q1(self):
        # Q1 turnaround from negative base
        q1_turnaround = {
            '2024-03-31': {'source': 'em', 'profit': -5e8, 'deduct': 0.0, 'revenue': 50e8},
            '2025-03-31': {'source': 'em', 'profit': 3e8, 'deduct': 2e8, 'revenue': 60e8},
        }
        res = d2_benchmark.latest_quarter_yoy(q1_turnaround, '2025-03-31')
        self.assertTrue(res['available'])
        self.assertIsNone(res['profit_yoy'])
        self.assertIsNone(res['deduct_yoy'])
        self.assertAlmostEqual(res['profit_yi'], 3.0)
        self.assertAlmostEqual(res['revenue_yoy'], 20.0)
        self.assertFalse(res['single_quarter_loss'])
        self.assertFalse(res['sharp_drop_warn'])
        self.assertIn('基期非正', res['reason'])

        # Q1 narrowing loss still flags single_quarter_loss and sharp_drop_warn
        q1_loss = {
            '2024-03-31': {'source': 'em', 'profit': -5e8, 'deduct': -6e8, 'revenue': 40e8},
            '2025-03-31': {'source': 'em', 'profit': -1e8, 'deduct': -2e8, 'revenue': 42e8},
        }
        res_loss = d2_benchmark.latest_quarter_yoy(q1_loss, '2025-03-31')
        self.assertIsNone(res_loss['profit_yoy'])
        self.assertTrue(res_loss['single_quarter_loss'])
        self.assertTrue(res_loss['sharp_drop_warn'])

    def test_price_anchors_bounds_and_disclaimer(self):
        missing = d2_benchmark.price_anchors(None, 10, 20)
        self.assertFalse(missing['available'])
        self.assertEqual(missing['disclaimer'], d2_benchmark.PRICE_DISCLAIMER)

        for bad_cap in (0, -5, 100.1):
            res = d2_benchmark.price_anchors(40, 12, 24, parent_normal_pe=15, deduct_normal_pe=16,
                                             target_ratio=-1, roe_cap=bad_cap)
            self.assertTrue(res['available'])
            self.assertEqual(res['target_ratio'], 0.5)
            self.assertIsNone(res['roe_cap'])
            self.assertIsNone(res['dual_min_price_capped'])
            self.assertEqual(res['disclaimer'], d2_benchmark.PRICE_DISCLAIMER)

        card = {
            'report_date': '2025-12-31',
            'industry': '家用电器',
            'broad_cycle_hit': False,
            'all_5y_roe_ge_8': True,
            'min_annual_roe': 18.0,
            'parent_normal_pe': 14.0,
            'parent_normal_ratio': 0.5,
            'deduct_normal_pe': 15.0,
            'deduct_normal_ratio': 0.54,
            'deduct_pe': 13.0,
        }
        cur = {'price': 50.0, 'pe': 14.0, 'roe': 35.0}
        md = d2_benchmark.render_decision_card_md('测试公司', '000333', card, cur, ratio=0.5, roe_cap=25.0)
        self.assertIn('封顶后低值', md)
        self.assertIn(d2_benchmark.PRICE_DISCLAIMER, md)

    def test_cycle_risk_tri_state_boundary_and_advance_only(self):
        income = {p: dict(OPERATE_INCOME=r, OPERATE_COST=c, NETPROFIT=n) for p, r, c, n in (
            ('2024-06-30', 200, 100, 40), ('2024-09-30', 300, 150, 60),
            ('2024-12-31', 400, 200, 80), ('2025-03-31', 100, 50, 20),
            ('2025-06-30', 200, 100, 40), ('2025-09-30', 300, 150, 60))}
        # CONTRACT_LIAB is None, ADVANCE_RECEIVABLES rises 10 -> 15 (no warning)
        balance = {
            '2024-06-30': dict(INVENTORY=30, ACCOUNTS_RECE=20, CONTRACT_LIAB=None, ADVANCE_RECEIVABLES=10),
            '2024-09-30': dict(INVENTORY=30, ACCOUNTS_RECE=20, CONTRACT_LIAB=None, ADVANCE_RECEIVABLES=10),
            '2025-06-30': dict(INVENTORY=30, ACCOUNTS_RECE=20, CONTRACT_LIAB=None, ADVANCE_RECEIVABLES=12),
            '2025-09-30': dict(INVENTORY=35, ACCOUNTS_RECE=20, CONTRACT_LIAB=None, ADVANCE_RECEIVABLES=15),
        }
        cash = {p: dict(NETCASH_OPERATE=n) for p, n in (
            ('2024-12-31', 80), ('2024-09-30', 60), ('2025-09-30', 60))}
        res = cycle_risk.assess(dict(GINCOME=income, GBALANCE=balance, GCASHFLOW=cash))
        self.assertIs(res['items'][3]['warning'], False)
        self.assertEqual(res['triggered_count'] + res['missing_count'], 0)
        self.assertFalse(res['tri_state_blocked'])
        self.assertIn('未达三态≥3提示线', res['tri_state_summary'])

        # Force exactly 2 missing -> still not blocked; 3 missing -> blocked
        cash_2 = {'2024-12-31': {}, '2024-09-30': {}, '2025-09-30': {}}
        balance['2025-09-30']['INVENTORY'] = None
        res_b = cycle_risk.assess(dict(GINCOME=income, GBALANCE=balance, GCASHFLOW=cash_2))
        self.assertEqual(res_b['triggered_count'] + res_b['missing_count'], 3)
        self.assertTrue(res_b['tri_state_blocked'])

    def test_cycle_risk_load_partial_gbalance_and_all_fail(self):
        def partial_gbalance(sec, table, fields):
            if table == 'GBALANCE':
                raise RuntimeError('upstream 502')
            return []

        with patch.dict(cycle_risk._CACHE, {}, clear=True), \
             patch('cycle_risk.fetch_rows', side_effect=partial_gbalance):
            res = cycle_risk.load('600519', '2026-12-24', 0)
            self.assertEqual(res['unavailable_tables'], ['GBALANCE'])
            self.assertEqual(cycle_risk._CACHE, {})

        with patch.dict(cycle_risk._CACHE, {}, clear=True), \
             patch('cycle_risk.fetch_rows', side_effect=OSError('down')):
            with self.assertRaises(OSError):
                cycle_risk.load('600519', '2026-12-24', 0)
            self.assertEqual(cycle_risk._CACHE, {})

    def test_cycle_risk_snapshot_rejects_fullwidth_and_non_shsz(self):
        for bad in ('０００３３３', '６００５１９', '３００００１', '00700.HK', '920599', '12345'):
            with self.assertRaises(ValueError, msg=bad):
                cycle_risk.snapshot(bad)


class V23854HttpAndUiAuditTests(unittest.TestCase):
    def test_http_combined_d2_filters_and_rendered_html(self):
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
                        r_cyc = json.load(resp)
                    with opener.open(url + '/api/history_list?min_roe8=1', timeout=3) as resp:
                        r_roe = json.load(resp)
                    with opener.open(url + '/api/history_list?exclude_cycle=1&min_roe8=1', timeout=3) as resp:
                        r_both = json.load(resp)

                    cyc_codes = {r['code'] for r in r_cyc['rows']}
                    roe_codes = {r['code'] for r in r_roe['rows']}
                    both_codes = {r['code'] for r in r_both['rows']}
                    self.assertEqual(both_codes, cyc_codes & roe_codes)
                    self.assertTrue(all(r['broad_cycle'] is False for r in r_both['rows']))
                    self.assertTrue(all(r['all_5y_roe_ge_8'] is True for r in r_both['rows']))
                    self.assertEqual(r_both['filter_summary']['matched'], len(both_codes))

                    for ep in ('/', '/demo'):
                        with opener.open(url + ep, timeout=3) as resp:
                            self.assertEqual(resp.status, 200)
                            html = resp.read().decode('utf-8')
                        for token in (
                            hosted.VERSION_LABEL, 'applyD2Preset',
                            'exclude_cycle', 'min_roe8', 'sustainabilityCard',
                            'copyDecisionCard', 'refreshPriceAnchors', 'tri_state_summary',
                            'unavailable_tables', '封顶后低值',
                        ):
                            self.assertIn(token, html, f'{ep} missing {token}')
                finally:
                    server.shutdown()

    def test_research_backtest_preserves_original_and_adds_cross_market(self):
        html = (PROGRAM / 'research_backtest.html').read_text('utf-8')
        for original in ('+21.46%', '−16.60%', '0.404', '+24.01%', '−19.51%', '0.488',
                         '+27.72%', '−23.69%', '0.126', '56.1%', '61.2%', '59.3%'):
            self.assertIn(original, html)
        for added in ('<details><summary>跨周期与跨市场实证摘要', '+259.80%', '−25.43%', '75.8%',
                      'US_D2_ORIG', 'ROE_CAP30', 'EX_IND', 'ALL_NONFIN', '+429.99%', '+515.43%',
                      '+142.41%', '+220.30%', '门 1', '门 2', '门 3', '门 4'):
            self.assertIn(added, html)

    def test_static_xss_and_preset_preservation(self):
        dangerous = re.compile(r'\b(innerHTML|outerHTML|document\.write|insertAdjacentHTML|eval\s*\(|new\s+Function)\b')
        for rel in ('program/simple.html', 'program/verdict_cards.js', 'program/research_backtest.html', 'scripts/build_demo.py'):
            self.assertIsNone(dangerous.search((ROOT / rel).read_text('utf-8')), rel)
        js = hosted.render_page()
        self.assertIn('main_board_only:current.main_board_only,max_lot_cost:current.max_lot_cost,roe_cap:current.roe_cap', js)
        self.assertIn('navigator.clipboard?.writeText', js)
        self.assertIn('fallbackArea.hidden=false;fallbackArea.focus();fallbackArea.select()', js)


if __name__ == '__main__':
    unittest.main()
