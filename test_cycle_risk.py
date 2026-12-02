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
        self.assertEqual(snapshot('600000', '银行')['items'], [])
