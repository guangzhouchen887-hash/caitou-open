import unittest
import hosted
from cycle_risk import assess, pack, shift, snapshot


class CycleRiskTests(unittest.TestCase):
    def test_periods_cross_year(self):
        self.assertEqual(shift('2025-03-31', -1), '2024-12-31')
        self.assertEqual(shift('2025-12-31', 1), '2026-03-31')

    def test_all_five_warnings_from_same_quarter(self):
        income = {p: dict(OPERATE_INCOME=r, OPERATE_COST=c, NETPROFIT=n) for p, r, c, n in (
            ('2024-06-30', 200, 100, 40), ('2024-09-30', 300, 150, 60),
            ('2024-12-31', 400, 200, 80), ('2025-03-31', 100, 40, 20),
            ('2025-06-30', 200, 90, 40), ('2025-09-30', 300, 150, 60))}
        balance = {p: dict(INVENTORY=i, ACCOUNTS_RECE=r, CONTRACT_LIAB=c) for p, i, r, c in (
            ('2024-06-30', 30, 20, 10), ('2024-09-30', 30, 20, 10),
            ('2025-06-30', 60, 40, 6), ('2025-09-30', 70, 40, 5))}
        cash = {p: dict(NETCASH_OPERATE=n) for p, n in (
            ('2024-12-31', 65), ('2024-09-30', 50), ('2025-09-30', 30))}
        result = assess(dict(GINCOME=income, GBALANCE=balance, GCASHFLOW=cash))
        self.assertEqual(result['period'], '2025-09-30')
        self.assertEqual([item['warning'] for item in result['items']], [True] * 5)
        cash['2024-12-31'].clear()
        self.assertIsNone(assess(dict(GINCOME=income, GBALANCE=balance, GCASHFLOW=cash))['items'][-1]['warning'])

    def test_conflict_and_future_updates_are_excluded(self):
        common = dict(REPORT_DATE='2025-09-30', NOTICE_DATE='2025-10-30', UPDATE_DATE='2025-10-30')
        rows = [dict(common, NETPROFIT=1), dict(common, NETPROFIT=2),
                dict(common, NETPROFIT=3, UPDATE_DATE='2026-10-30')]
        self.assertEqual(pack(rows, '2026-01-05', ('NETPROFIT',)), {})
        self.assertEqual(pack(rows[:1], '2026-01-05', ('NETPROFIT',)), {'2025-09-30': {'NETPROFIT': 1}})

    def test_financial_sector_is_explicitly_inapplicable(self):
        from unittest.mock import patch

        with patch('cycle_risk.load') as load:
            self.assertEqual(snapshot('600000', '股份制银行')['items'], [])
            self.assertEqual(snapshot('000001')['items'], [])
            self.assertEqual(snapshot('600016', name='民生银行')['items'], [])
            load.assert_not_called()

    def test_hosted_cycle_risk_blocks_financial_without_upstream_call(self):
        import json, os, threading
        from http.server import ThreadingHTTPServer
        from urllib.request import urlopen
        from unittest.mock import patch
        old_ak = os.environ.get('CAITOU_AKSHARE')
        old_snap = os.environ.get('CAITOU_STARTER_SNAPSHOT')
        os.environ['CAITOU_AKSHARE'] = '1'
        os.environ['CAITOU_STARTER_SNAPSHOT'] = str(hosted.PROGRAM / 'filing_sample.json')
        server = ThreadingHTTPServer(('127.0.0.1', 0), hosted.Gateway)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f'http://127.0.0.1:{server.server_port}'
            with patch('cycle_risk.snapshot') as mocked:
                with urlopen(base + '/api/cycle-risk?code=600036') as resp:
                    data = json.load(resp)
                self.assertEqual(data['items'], [])
                self.assertIn('金融行业不适用', data['reason'])
                # Non-CMB bank with industry only in cached research.current.industry
                with patch('simple_data.cached_research', return_value={'research': {'current': {'industry': '银行'}}}):
                    with urlopen(base + '/api/cycle-risk?code=600000&industry=manufacturing') as resp:
                        data2 = json.load(resp)
                self.assertEqual(data2['items'], [])
                self.assertIn('金融行业不适用', data2['reason'])
                # Non-CMB uncached bank identified via CATALOG company name
                with patch('simple_data.cached_research', return_value=None), patch.dict('simple_data.CATALOG', {'600016': '民生银行'}):
                    with urlopen(base + '/api/cycle-risk?code=600016') as resp:
                        data3 = json.load(resp)
                self.assertEqual(data3['items'], [])
                self.assertIn('金融行业不适用', data3['reason'])
                mocked.assert_not_called()
        finally:
            server.shutdown()
            server.server_close()
            if old_ak is None: os.environ.pop('CAITOU_AKSHARE', None)
            else: os.environ['CAITOU_AKSHARE'] = old_ak
            if old_snap is None: os.environ.pop('CAITOU_STARTER_SNAPSHOT', None)
            else: os.environ['CAITOU_STARTER_SNAPSHOT'] = old_snap

    def test_attach_research_preserves_stale_and_filter_marks_uncached(self):
        import simple_data
        row = {'code': '000333', 'name': '美的集团'}
        simple_data.attach_research(row, {'stale': True, 'refresh_error': 'timeout', 'research': {'overview': {'ratio': {'value': 0.8}}}})
        self.assertTrue(row.get('stale'))
        self.assertEqual(row.get('refresh_error'), 'timeout')
        matched, excluded, summary = simple_data.filter_result(
            [{'code': '000002', 'name': '测试', 'uncached': True}], {'ratio': 1.0}, '本次公司搜索结果'
        )
        self.assertEqual(matched, [])
        self.assertEqual(excluded[0]['filter_state'], 'uncached')
        self.assertEqual(summary['uncached'], 1)
        self.assertEqual(summary['missing'], 1)

    def test_quality_checks_and_incremental_equity_observation_are_independent(self):
        from public_research import quality_checks, three_year_equity_observation
        self.assertFalse(quality_checks({}, {}, {}, '银行')['applicable'])
        self.assertFalse(quality_checks({}, {}, {}, '房地产开发')['applicable'])
        self.assertFalse(quality_checks({}, {}, {}, code='000001.SZ')['applicable'])
        self.assertFalse(quality_checks({}, {}, {}, name='民生银行')['applicable'])
        indicators = {
            f'{y}-12-31': {'profit': 1e8, 'deduct': 9e7 + (y - 2022) * 1e6}
            for y in range(2022, 2026)
        }
        balances = {
            f'{y}-12-31': {
                'assets': 1e9,
                'parent_equity': 5e8 + (y - 2022) * 1e8,
                'goodwill': 3e8,
                'receivables': 1e8,
                'inventory': 1e8,
            }
            for y in range(2022, 2026)
        }
        cashflow = {'2025-12-31': {'ocf': -5e7}}
        res = quality_checks(indicators, balances, cashflow, '家电')
        self.assertTrue(res['applicable'])
        by_key = {item['key']: item for item in res['items']}
        self.assertTrue(by_key['accruals']['warning'])
        self.assertTrue(by_key['risk_assets']['warning'])
        self.assertEqual(set(by_key), {'accruals', 'risk_assets'})
        increment = three_year_equity_observation(indicators, balances)
        self.assertEqual(increment['value'], 1.0)
        self.assertEqual(increment['span'], '2022–2025')
        self.assertEqual(increment['delta_profit'], 3e6)
        self.assertEqual(increment['delta_parent_equity'], 3e8)
        self.assertNotIn('warning', increment)
        # Missing inventory must not be silently treated as 0
        balances['2025-12-31']['inventory'] = None
        res2 = quality_checks(indicators, balances, cashflow, '家电')
        by_key2 = {item['key']: item for item in res2['items']}
        self.assertIn('缺 存货', by_key2['risk_assets']['reason'])
        self.assertIs(by_key2['risk_assets']['warning'], True)
        for goodwill in (1e7, None):
            with self.subTest(goodwill=goodwill):
                balances['2025-12-31'].update(goodwill=goodwill, receivables=None)
                result = quality_checks(indicators, balances, cashflow, '家电')
                risk = next(item for item in result['items'] if item['key'] == 'risk_assets')
                self.assertIsNone(risk['warning'])

        balances['2022-12-31'].pop('parent_equity')
        balances['2022-12-31']['equity'] = 5e8
        balances['2025-12-31']['equity'] = 8e8
        incomplete = three_year_equity_observation(indicators, balances)
        self.assertIsNone(incomplete['value'])
        self.assertIsNone(incomplete['delta_parent_equity'])
        self.assertEqual(incomplete['delta_profit'], 3e6)
        balances['2022-12-31']['parent_equity'] = 7.99e8
        small = three_year_equity_observation(indicators, balances)
        self.assertIsNone(small['value'])
        self.assertEqual(small['delta_parent_equity'], 1e6)
        self.assertEqual(small['status'], 'not_applicable')
