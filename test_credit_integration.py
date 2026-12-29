import json,hosted,cycle_risk
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch


class CreditIntegration(TestCase):
    def test_conflict_does_not_erase_cycle_or_fall_back(self):
        date='2026-01-10'
        current=dict(REPORT_DATE='2025-12-31',NOTICE_DATE=date,UPDATE_DATE=date,
                     INVENTORY=10,ACCOUNTS_RECE=5,CONTRACT_LIAB=2,ADVANCE_RECEIVABLES=0,
                     NOTE_RECE=1,FINANCE_RECE=1,NOTE_PAYABLE=1,ACCOUNTS_PAYABLE=5,PREPAYMENT=1)
        previous=dict(current,REPORT_DATE='2024-12-31',INVENTORY=7,CONTRACT_LIAB=3)
        def fake(sec,table,fields):
            if table=='GBALANCE':
                return [previous,current,dict(current,FINANCE_RECE=55)]
            return [current]
        with patch.dict(cycle_risk._CACHE,{},clear=True),patch.object(cycle_risk,'fetch_rows',side_effect=fake) as calls:
            data=cycle_risk.load('000651',date,industry='家电')
            self.assertTrue(data['items'][3]['warning'])
            self.assertEqual(data['trade_credit']['latest']['period'],'2025-12-31')
            self.assertIsNone(data['trade_credit']['latest']['net'])
            self.assertEqual(cycle_risk.load('000651',date,industry='房地产')['trade_credit']['state'],'excluded')
            self.assertCountEqual([c.args[1] for c in calls.call_args_list],cycle_risk.TABLES.keys())

    def test_demo_and_hosted(self):
        for page in (hosted.render_page(),Path('index.html').read_text('utf8')):
            self.assertNotIn('__TRADE_CREDIT_JS__',page)
            self.assertIn('function tradeCreditCard(',page)
        example=json.loads(Path('program/demo_snapshot.json').read_text('utf8'))['rows'][0]
        self.assertTrue(example['demo_research']['trade_credit']['demo'])

    def test_capex_conflict_preserves_ocf_and_cycle(self):
        day = '2026-05-06'
        row = dict(REPORT_DATE='2025-12-31', NOTICE_DATE=day, UPDATE_DATE=day,
                   NETCASH_OPERATE=50, NETPROFIT=100, CONSTRUCT_LONG_ASSET=25)

        def fake(sec, table, fields):
            if table == 'GCASHFLOW':
                self.assertIn('CONSTRUCT_LONG_ASSET', fields)
                return [row, dict(row, CONSTRUCT_LONG_ASSET=70)]
            return [row]

        with patch.dict(cycle_risk._CACHE, {}, clear=True), patch.object(cycle_risk,'fetch_rows',side_effect=fake) as calls:
            result, tables = cycle_risk._read_tables('000651', day)
            self.assertEqual(calls.call_count, 3)
            self.assertTrue(result['items'][4]['warning'])
            self.assertEqual(tables['GCASHFLOW']['2025-12-31']['NETCASH_OPERATE'], 50)
            self.assertEqual(tables['CAPEX']['2025-12-31'], {})

    def test_old_or_future_quote_excluded(self):
        with patch.object(cycle_risk,'load') as load:
            for day in ('1990-01-01', '2099-12-31', 'invalid'):
                cycle_risk.snapshot('000651','家电', market_cap=1234,quote_date=day)
                self.assertIsNone(load.call_args.kwargs['market_cap'])
