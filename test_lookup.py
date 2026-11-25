import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent / 'program'))
from lookup import public_lookup


class PublicLookupTests(unittest.TestCase):
    def test_history_rejects_future_wrong_basis_and_conflicting_quote_dates(self):
        from simple_data import ratio_history
        valid=dict(quote_date='2026-05-08',report_date='2025-12-31',available_at='2026-04-20',pe=20,roe=20,source='fixture',pe_basis='TTM')
        with patch('simple_data.snapshot_metadata',return_value={}):
            self.assertEqual(len(ratio_history({'valuation_history':[valid,valid]})['points']),1)
            for invalid in ({'available_at':'2026-05-09'},{'pe_basis':'动态'},{'source':''},{'quote_date':'2026-02-31'}):
                self.assertEqual(ratio_history({'valuation_history':[{**valid,**invalid}]})['points'],[])
            self.assertEqual(ratio_history({'valuation_history':[valid,{**valid,'pe':21}]})['points'],[])

    def test_roe_chart_uses_five_known_years_and_matches_filter(self):
        from simple_data import roe_history
        reports=[dict(period=f'{y}-12-31',ann=f'{y+1}-04-01',roe=v) for y,v in zip(range(2021,2026),[16,18,20,22,24])]
        row=dict(quote_time='2026-05-01 15:00',reports=reports,roe=20,std=8**.5)
        self.assertEqual(roe_history(row)['std'],row['std'])
        self.assertIsNone(roe_history({**row,'reports':reports[1:]})['std'])
        self.assertIsNone(roe_history({**row,'std':5})['std'])

    def test_dupont_uses_opening_balances_and_does_not_mix_sources(self):
        from simple_data import dupont
        prior={'period':'2024-12-31','assets':100,'equity':50,'source':'公告'}
        current={'period':'2025-12-31','assets':300,'equity':150,'revenue':400,'net_margin':10,'roe':30,'source':'公告'}
        result=dupont([current,prior])[0]
        self.assertEqual((result['turnover'],result['multiplier'],result['implied_roe'],result['reported_roe']),(2,2,40,30))
        self.assertIsNone(dupont([current,{**prior,'source':'其他'}])[0]['turnover'])
        self.assertIsNone(dupont([current])[0]['multiplier'])
        partial=dupont([{**current,'net_margin':None},prior])[0]
        self.assertEqual((partial['turnover'],partial['multiplier']),(2,2))
        self.assertIsNone(partial['implied_roe'])
        self.assertEqual(partial['reverse_margin'],7.5)
        self.assertIsNone(partial['margin'])
        self.assertEqual(dupont([{**current,'roe':0},prior])[0]['reverse_margin'],0)
        self.assertEqual(dupont([{**current,'roe':-30},prior])[0]['reverse_margin'],-7.5)
        self.assertIsNone(dupont([{**current,'equity':-100},prior])[0]['reverse_margin'])
        self.assertIsNone(dupont([{**current,'revenue':0},prior])[0]['reverse_margin'])

    def test_optional_filters_exclude_missing_only_when_selected(self):
        from simple_data import list_rows
        rows=[{'code':'000001','name':'A','debt':30,'positive':4},{'code':'000002','name':'B','positive':5}]
        with patch('simple_data.starter_snapshot',return_value=rows):
            self.assertEqual(list_rows({})['total'],2)
            self.assertEqual(list_rows({'debt':['30'],'positive':['4']})['total'],1)
            self.assertEqual(list_rows({'debt':['0']})['total'],0)
            with self.assertRaises(ValueError):list_rows({'positive':['4.5']})

    def test_ratio_uses_only_necessary_inputs_and_point_in_time(self):
        from simple_data import descriptive_metrics
        rows=[{'period':f'{year}-12-31','ann':f'{year+1}-04-01','roe':20,'profit':100}
              for year in range(2021,2026)]
        rows.extend([{'period':'2025-09-30','ann':'2025-10-30','profit':60},
                     {'period':'2026-09-30','ann':'2026-10-30','profit':80},
                     {'period':'2026-12-31','ann':'2027-04-01','profit':1}])
        self.assertEqual(descriptive_metrics(rows,1200,'2026-11-06')['ratio'],0.5)
        self.assertEqual(descriptive_metrics(rows,1200,'2026-10-01')['metric_report_date'],'2025-12-31')
        rows.pop(0)
        self.assertIsNone(descriptive_metrics(rows,1200,'2026-11-06')['ratio'])

    def test_search_excludes_same_named_hong_kong_security(self):
        matches = {'QuotationCodeTable': {'Data': [
            {'Code': '000333', 'Name': 'Midea Group', 'Classify': 'AStock'},
            {'Code': '00300', 'Name': 'Midea Group', 'Classify': 'HK'},
        ]}}
        quote = [''] * 31
        quote[2], quote[3], quote[30] = '000333', '92.88', '20261117101815'
        with patch('lookup.read_public', side_effect=[json.dumps(matches), 'v_sz000333="'+'~'.join(quote)+'";']):
            rows = public_lookup('Midea Group')
        self.assertEqual([r['code'] for r in rows], ['000333'])
        self.assertEqual(rows[0]['price'], 92.88)
        self.assertEqual(rows[0]['quote_time'], '20261117101815')

    def test_financial_query_rejects_invalid_code(self):
        from simple_data import symbol
        with self.assertRaises(ValueError):
            symbol('not a code')
