"""Standalone fixtures for the read-only commercial credit diagnostic."""
from copy import deepcopy
import json
import unittest

from program.trade_credit import diagnosis


def balance(**kwargs):
    row = dict(ACCOUNTS_PAYABLE=85, NOTE_PAYABLE=15, PREPAYMENT=10, CONTRACT_LIAB=40,
               ADVANCE_RECEIVABLES=10, ACCOUNTS_RECE=20, NOTE_RECE=10, FINANCE_RECE=5,
               CONTRACT_ASSET=8, INVENTORY=120, TOTAL_LIABILITIES=600, TOTAL_ASSETS=1000)
    return {**row, **kwargs}


NOW, THEN = '2025-09-30', '2024-09-30'


def reports(**kwargs):
    return {
        'GBALANCE': {NOW: balance(**kwargs), THEN: balance(), '2023-09-30': balance()},
        'GINCOME': {p: {'OPERATE_INCOME': i} for p, i in (
            (NOW, 300), (THEN, 400), ('2023-09-30', 350), ('2024-12-31', 600), ('2023-12-31', 575))},
        'GCASHFLOW': {p: {'NETCASH_OPERATE': i} for p, i in (
            (NOW, 60), (THEN, 40), ('2023-09-30', 30), ('2024-12-31', 100), ('2023-12-31', 80))},
    }


class TradeCreditTests(unittest.TestCase):
    def test_calculations_and_windows(self):
        data = reports()
        before = deepcopy(data)
        result = diagnosis(data, '家用电器')
        self.assertEqual(data, before)
        self.assertEqual(result['state'], 'ok')
        self.assertEqual(result['structure'], '双端净占款')
        row = result['latest']
        self.assertEqual((row['upstream'], row['downstream'], row['net']), (90, 15, 105))
        self.assertEqual((row['extended'], row['six'], row['after_inventory']), (97, 110, -15))
        self.assertEqual((row['revenue'], row['ocf'], row['debt_ratio']), (500, 120, 60))
        self.assertEqual((row['up_ratio'], row['down_ratio'], row['ratio']), (18, 3, 21))
        self.assertAlmostEqual(row['days'], 76.65)
        self.assertEqual(result['ocf_change'], 30)
        self.assertAlmostEqual(result['ratio_change'], 21 - 105 / 625 * 100)
        self.assertEqual([r['period'] for r in result['same']], [NOW, THEN, '2023-09-30'])
        self.assertEqual([r['period'] for r in result['annual']], [f'{y}-12-31' for y in range(2024, 2019, -1)])
        self.assertIsNone(result['annual'][0]['net'])

    def test_december_no_double_count_and_no_future_period(self):
        data = reports()
        data['GBALANCE']['2025-12-31'] = balance()
        data['GINCOME']['2025-12-31'] = {'OPERATE_INCOME': 450}
        data['GCASHFLOW']['2025-12-31'] = {'NETCASH_OPERATE': 90}
        result = diagnosis(data)
        self.assertEqual(result['latest'], result['annual'][0])
        self.assertEqual(result['latest']['revenue'], 450)
        self.assertEqual(result['latest']['ocf'], 90)
        self.assertEqual(result['annual'][0]['period'], '2025-12-31')

    def test_rollforward_needs_all_parts(self):
        data = reports()
        del data['GINCOME'][THEN]
        row = diagnosis(data)['latest']
        self.assertEqual(row['net'], 105)
        self.assertIsNone(row['revenue'])
        self.assertIsNone(row['ratio'])
        self.assertIsNone(row['days'])
        data['GINCOME'][THEN] = {'OPERATE_INCOME': 900}
        row = diagnosis(data)['latest']
        self.assertEqual(row['revenue'], 0)
        self.assertIsNone(row['days'])

    def test_missing_financing_preserves_only_reference(self):
        for bad in (None, float('nan'), -3, True, float('inf')):
            with self.subTest(bad=bad):
                result = diagnosis(reports(FINANCE_RECE=bad))
                self.assertEqual(result['state'], 'missing')
                self.assertEqual(result['latest']['six'], 110)
                self.assertIsNone(result['latest']['net'])
                self.assertIsNone(result['latest']['after_inventory'])
                self.assertIsNone(result['net_change'])
                json.dumps(result, allow_nan=False)
        row = diagnosis(reports(FINANCE_RECE=0, CONTRACT_ASSET=None, INVENTORY=None))['latest']
        self.assertEqual(row['net'], 110)
        self.assertIsNone(row['extended'])
        self.assertIsNone(row['after_inventory'])

    def test_conflict_does_not_fall_back_to_older_rows(self):
        data = reports()
        data['GBALANCE']['2025-12-31'] = {}
        result = diagnosis(data)
        self.assertEqual(result['latest']['period'], '2025-12-31')
        self.assertEqual(result['state'], 'missing')
        self.assertIn('冲突', ''.join(result['latest']['notes']))

    def test_combined_and_split_values(self):
        for accounts, notes in ((None, None), (85, 15), (85, None)):
            r = diagnosis(reports(NOTE_ACCOUNTS_PAYABLE=100, ACCOUNTS_PAYABLE=accounts,
                                  NOTE_PAYABLE=notes, NOTE_ACCOUNTS_RECE=30, NOTE_RECE=None))
            self.assertEqual(r['latest']['net'], 105)
        for changes in [dict(NOTE_ACCOUNTS_RECE=99), dict(NOTE_ACCOUNTS_PAYABLE=2, NOTE_PAYABLE=None),
                        dict(PREPAYMENT=None), dict(NOTE_RECE=None)]:
            self.assertIsNone(diagnosis(reports(**changes))['latest']['net'])

    def test_narrow_window_is_consistent(self):
        d = reports()
        d['GBALANCE'][THEN]['ADVANCE_RECEIVABLES'] = None
        r = diagnosis(d)
        self.assertIn('未纳入预收', r['basis'])
        self.assertEqual([s['net'] for s in r['same']], [95] * 3)
        self.assertEqual(r['latest']['raw']['预收款项'], 10)

    def test_payment_pressure_boundary_and_cashflow_caveat(self):
        r = diagnosis(reports(ACCOUNTS_PAYABLE=105), '家电')
        self.assertEqual(r['payable_change'], 20)
        self.assertEqual(r['payable_yoy'], 20)
        self.assertAlmostEqual(r['revenue_yoy'], -20)
        self.assertIn('逾期', ''.join(r['alerts']))
        self.assertIn('不能直接', ''.join(r['alerts']))
        for data in (reports(ACCOUNTS_PAYABLE=104), reports(ACCOUNTS_PAYABLE=105, ACCOUNTS_RECE=800)):
            self.assertNotIn('逾期', ''.join(diagnosis(data)['alerts']))
        data = reports(ACCOUNTS_PAYABLE=105)
        data['GINCOME'][NOW]['OPERATE_INCOME'] = 500
        self.assertNotIn('逾期', ''.join(diagnosis(data)['alerts']))
        data['GBALANCE'][THEN] = balance(ACCOUNTS_PAYABLE=0, NOTE_PAYABLE=0)
        self.assertIsNone(diagnosis(data)['payable_yoy'])

    def test_all_signs_and_trends(self):
        for custom, label in [
            (dict(ACCOUNTS_RECE=60), '供应商信用支持'), (dict(PREPAYMENT=110), '客户预收支持'),
            (dict(PREPAYMENT=110, ACCOUNTS_RECE=60), '双端资金垫付'),
            (dict(PREPAYMENT=100, ACCOUNTS_RECE=35), '双端净额为零')]:
            self.assertEqual(diagnosis(reports(**custom))['structure'], label)
        data = reports(ACCOUNTS_RECE=90)
        data['GBALANCE'][THEN]['ACCOUNTS_RECE'] = 50
        data['GINCOME']['2022-12-31'] = {'OPERATE_INCOME': 500}
        data['GINCOME']['2022-09-30'] = {'OPERATE_INCOME': 350}
        self.assertIn('连续两次', ''.join(diagnosis(data)['alerts']))

    def test_scope(self):
        for industry in ('金融', '证券', '园区开发', '全国地产', '房屋建筑', '装修装饰', '工程建设'):
            r = diagnosis(reports(), industry)
            self.assertEqual(r['state'], 'excluded')
            self.assertIsNone(r['latest'])
        self.assertEqual(diagnosis(reports(), '建筑材料')['state'], 'ok')
        self.assertEqual(diagnosis(reports(), name='招商银行')['state'], 'excluded')
        self.assertIn('行业待核', ''.join(diagnosis(reports())['alerts']))
        self.assertEqual(diagnosis({})['state'], 'missing')
