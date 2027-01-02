import json
import os
from pathlib import Path
import sys
import unittest
from datetime import date, datetime
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'program'))
import hk_research as hk
import simple_data


def quote_body(code='00700', currency='HKD'):
    parts = [''] * 40
    parts[0:4] = ['100', '股份', code, '123.5']
    parts[30] = '2025/11/25 16:08:10'
    parts[-3:] = [currency, '1', '50']
    return f'v_hk{code}="' + '~'.join(parts) + '";'


class HongKongResearchTests(unittest.TestCase):
    def test_market_qualified_codes_keep_distinct_share_classes(self):
        for value in ['00700', 'HK700', '700.HK', 'hk.00700', 'ＨＫ７００']:
            self.assertEqual(simple_data.search_query(value), '00700.HK')
        self.assertEqual(simple_data.search_query('700'), '700')
        self.assertEqual(simple_data.search_query('700', hk_market=True), '00700.HK')
        self.assertEqual(simple_data.search_query('002594'), '002594')
        self.assertEqual(simple_data.search_query('01211'), '01211.HK')
        self.assertEqual(simple_data.search_query('80700'), '80700.HK')
        with self.assertRaises(ValueError):
            simple_data.search_query('00000')

    def test_search_only_accepts_hk_equity_and_correct_exact_code(self):
        def item(code, asset='3', market='HK'):
            return {'Code': code, 'Name': code, 'Classify': market, 'JYS': market,
                    'TypeUS': asset, 'QuoteID': '116.' + code}
        data = {'QuotationCodeTable': {'Data': [item('002594', market='AStock'), item('01211'),
                                                item('81211'), item('15111', asset='6')]}}
        with patch.object(hk, 'read_public', return_value=json.dumps(data)):
            self.assertEqual(set(hk.suggestions('BYD')), {'01211.HK', '81211.HK'})
            self.assertEqual(set(hk.suggestions('01211', '01211.HK')), {'01211.HK'})

    def test_quote_uses_explicit_currency_and_correct_code(self):
        quote = hk.parse_quote(quote_body(), '00700.HK')
        self.assertEqual(quote['currency'], 'HKD')
        self.assertEqual(quote['price'], 123.5)
        self.assertEqual(quote['time'], '2025-11-25T16:08:10+08:00')
        self.assertEqual(hk.parse_quote(quote_body('80700', 'CNY'), '80700.HK')['currency'], 'CNY')
        self.assertIsNone(hk.parse_quote(quote_body('80700', 'CNY'), '00700.HK'))
        self.assertIsNone(hk.parse_quote(quote_body(currency=''), '00700.HK'))
        self.assertIsNone(hk.parse_quote(quote_body().replace('2025/', '2099/'), '00700.HK'))

    def test_reports_only_use_matching_native_currency_and_preserve_fiscal_year(self):
        row = {'SECUCODE': '00700.HK', 'START_DATE': '2023-04-01', 'REPORT_DATE': '2024-03-31',
               'DATE_TYPE_CODE': '001', 'CURRENCY': 'HKD', 'ROE_AVG': 13.4,
               'OPERATE_INCOME': 1000, 'HOLDER_PROFIT': 120}
        meta = {**row, 'CURRENCY': '人民币', 'REPORT_TYPE': '年报'}
        wrong = {**meta, 'SECUCODE': '80700.HK'}
        today = date(2025, 11, 1)
        result = hk.parse_reports([row], [meta, wrong], '00700.HK', today)[0]
        self.assertTrue(result['annual'])
        self.assertEqual((result['period'], result['currency'], result['revenue']), ('2024-03-31', 'CNY', 1000))
        self.assertIsNone(result['ann'])
        for metadata in [[wrong], [meta, {**meta, 'CURRENCY': '港元'}]]:
            result = hk.parse_reports([row], metadata, '00700.HK', today)[0]
            self.assertEqual(result['roe'], 13.4)
            self.assertIsNone(result['currency'])
            self.assertIsNone(result['profit'])
        self.assertEqual(hk.parse_reports([row, {**row, 'ROE_AVG': 50}], [meta], '00700.HK', today), [])

    def test_old_quotes_are_preserved_as_stale_with_the_original_time(self):
        def quote_at(day):
            now=datetime.fromisoformat(f'2025-12-{day:02}T17:00:00+08:00')
            return hk.parse_quote(quote_body(),'00700.HK',now=now)
        self.assertFalse(quote_at(2)['stale'])
        self.assertTrue(quote_at(3)['stale'])
        self.assertEqual(quote_at(3)['time'],'2025-11-25T16:08:10+08:00')

    def test_hk_routes_keep_search_and_cache_separate_from_a_share_ranking(self):
        with patch.object(simple_data, 'snapshot_metadata', return_value={}), patch.dict(os.environ, {'CAITOU_AKSHARE':'1'}):
            with patch.object(hk, 'search', return_value=({'01211.HK': hk.identity('01211.HK')}, '')) as lookup:
                result = simple_data.public_list({'q':['比亚迪'], 'market':['HK'], 'roe':['20']})
                lookup.assert_called_once_with('比亚迪', online=True, exact=None)
                self.assertEqual([row['code'] for row in result['rows']], ['01211.HK'])
                self.assertEqual(result['rows'][0]['market'], 'HK')
                self.assertIsNone(result['daily_date'])
            self.assertEqual(simple_data.company('HK1211')['code'], '01211.HK')
            self.assertEqual(simple_data.company('002594')['code'], '002594')
            data = {'rows': [], 'quote': {'price': 12}, 'checked_at': '2025-11-25T13:00:00+08:00'}
            with patch.object(simple_data, 'query', return_value=data) as query, patch.object(simple_data, 'record_research', return_value=data):
                self.assertEqual(simple_data.online('01211', history='history-only'), data)
                self.assertEqual(query.call_args.args[0], '01211.HK')
                self.assertIs(query.call_args.args[2], False)

    def test_offline_demo_does_not_call_live_provider(self):
        with patch.object(simple_data, 'snapshot_metadata', return_value={'demo': True}), patch.object(hk, 'suggestions') as lookup:
            result = simple_data.public_list({'q':['00700']})
            lookup.assert_not_called()
            self.assertEqual(result['rows'][0]['code'], '00700.HK')
            self.assertFalse(result['online'])


if __name__ == '__main__':
    unittest.main()
