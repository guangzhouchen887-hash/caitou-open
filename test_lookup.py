import json
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import BoundedSemaphore, Event
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent / 'program'))
from lookup import public_lookup


class PublicLookupTests(unittest.TestCase):
    def test_company_without_snapshot_resolves_exact_name_and_preserves_offline_lookup(self):
        from simple_data import company, Limited
        matches={'605117':{'name':'德业股份'},'605118':{'name':'其他公司'}}
        with (patch('simple_data.starter_snapshot',return_value=[]),
              patch('simple_data.snapshot_metadata',return_value={}),
              patch('simple_data.directory_lookup',return_value=(matches,'')) as lookup):
            with patch.dict('os.environ',{'CAITOU_AKSHARE':'1'}):
                self.assertEqual(company('605117')['name'],'德业股份')
                self.assertEqual(company('605119')['name'],'605119')
                lookup.side_effect=Limited(1)
                self.assertEqual(company('605117')['name'],'605117')
            with patch.dict('os.environ',{'CAITOU_AKSHARE':'0'}):
                lookup.reset_mock()
                self.assertEqual(company('605117')['name'],'605117')
                lookup.assert_not_called()

    def test_company_names_across_markets_and_unavailable_directory(self):
        from simple_data import company
        from lookup import public_company_suggestions
        cases={'605117':'德业股份','001979':'招商蛇口','301269':'华大九天',
               '688041':'海光信息','920002':'万达轴承','00941.HK':'中国移动'}
        def directory(code,exact,hk,bucket):
            self.assertEqual(exact,code if hk else None)
            self.assertEqual(hk,code.endswith('.HK'))
            return ({code:{'name':cases[code]}} if code in cases else {}),''
        with (patch('simple_data.starter_snapshot',return_value=[]),
              patch('simple_data.snapshot_metadata',return_value={}),
              patch.dict('os.environ',{'CAITOU_AKSHARE':'1'}),
              patch('simple_data.directory_lookup',side_effect=directory) as lookup):
            for code,name in cases.items():
                with self.subTest(code=code):
                    self.assertEqual(company(code)['name'],name)
            for unsupported in ('200001','900901','873690'):
                self.assertEqual(company(unsupported)['name'],unsupported)
            self.assertEqual(lookup.call_count,len(cases))
        bad=[None,{'Code':605117,'Classify':'AStock','Name':'数字代码'},
             {'Code':'605117','Classify':'AStock','Name':'德业股份'},
             {'Code':'605117','Classify':'AStock','Name':'冲突简称'},
             {'Code':'001979','Classify':'AStock','Name':' 招商蛇口 '},
             {'Code':'001979','Classify':'AStock','Name':'招商蛇口'},
             {'Code':'301269','Classify':'HK','Name':'其他市场'},
             {'Code':'688041','Classify':'23','QuoteID':'1.688041','Name':'海光信息'},
             {'Code':'688041','Classify':'23','QuoteID':'1.688001','Name':'错配'},
             {'Code':'920002','Classify':'NEEQ','QuoteID':'0.920002','Name':'XD万达轴'},
             {'Code':'873690','Classify':'NEEQ','QuoteID':'0.873690','Name':'旧代码'}]
        with patch('lookup.read_public',return_value=json.dumps({'QuotationCodeTable':{'Data':bad}})):
            matches=public_company_suggestions('fixture')
            self.assertEqual(set(matches),{'001979','688041','920002'})
            self.assertEqual(matches['001979']['name'],'招商蛇口')
        with patch('lookup.read_public',return_value='{"QuotationCodeTable":[]}'):
            self.assertEqual(public_company_suggestions('fixture'),{})

    def test_single_company_can_use_recent_cache_without_blocking_manual_refresh(self):
        from datetime import datetime, timedelta
        from simple_data import BEIJING, online
        recent={'checked_at':(datetime.now(BEIJING)-timedelta(seconds=30)).isoformat(),
                'rows':[{'period':'2026-09-30'}]}
        with (patch.dict('os.environ',{'CAITOU_AKSHARE':'1'}),
              patch('simple_data.snapshot_metadata',return_value={}),
              patch('simple_data.cached_research',return_value=recent) as saved,
              patch('simple_data.query',side_effect=RuntimeError('offline')) as query):
            result=online('605117',prefer_cache=True)
            self.assertTrue(result['cached'])
            self.assertFalse(result['stale'])
            query.assert_not_called()
            self.assertTrue(online('605117')['stale'])
            saved.return_value={**recent,'checked_at':'2020-01-01T12:00:00+08:00'}
            self.assertTrue(online('605117',prefer_cache=True)['stale'])
            self.assertEqual(query.call_count,2)

    def test_live_symbols_reject_b_and_legacy_beijing_codes(self):
        from simple_data import symbol
        for code, expected in [('600519','600519.SH'),('688001','688001.SH'),('000333','000333.SZ'),
                               ('300750','300750.SZ'),('920002','920002.BJ'),('00700','00700.HK')]:
            self.assertEqual(symbol(code),expected)
        for code in ('900901','200012'):
            with self.assertRaisesRegex(ValueError,'B 股'):
                symbol(code)
        with self.assertRaisesRegex(ValueError,'920'):
            symbol('873690')

    def test_upstream_failure_cached_across_buckets_then_retried(self):
        from simple_data import FAILED_REQUESTS, UpstreamFailure, query
        now=[1000]
        with (patch.dict(FAILED_REQUESTS,{},clear=True),
              patch('simple_data.monotonic',side_effect=lambda:now[0]),
              patch('simple_data._execute_query',side_effect=[UpstreamFailure('timeout'),{'ok':True}]) as fetch):
            for bucket in (4,5):
                with self.assertRaisesRegex(UpstreamFailure,'timeout'):
                    query('000333.SZ',bucket)
            self.assertEqual(fetch.call_count,1)
            now[0]+=300
            self.assertEqual(query('000333.SZ',6),{'ok':True})

    def test_malformed_worker_payload_is_a_retryable_upstream_failure(self):
        from simple_data import UpstreamFailure, _execute_query
        for mode, stdout in [(False,'not json'),(False,'[]'),(False,'{"rows": "wrong"}'),
                             ('history-only','{"rows": [], "research": {"history": []}}')]:
            with (self.subTest(mode=mode, stdout=stdout),
                  patch.dict('os.environ', {'CAITOU_INPROCESS_FETCH': '0'}),
                  patch('simple_data.charge'),
                  patch('simple_data.subprocess.run',return_value=SimpleNamespace(returncode=0,stdout=stdout))):
                with self.assertRaisesRegex(UpstreamFailure,'数据格式不可用'):
                    _execute_query('000333.SZ',123,mode)

    def test_inprocess_timeout_returns_while_worker_retains_slot(self):
        from simple_data import Limited, UpstreamFailure, _execute_query

        started, finish, released = Event(), Event(), Event()

        class ObservableSlot(BoundedSemaphore):
            def release(self):
                super().release()
                released.set()

        def blocked_fetch(*args):
            started.set()
            finish.wait(5)
            return {'rows': [{}]}

        slots = ObservableSlot(1)
        with (ThreadPoolExecutor(max_workers=1) as caller,
              patch.dict('os.environ', {'CAITOU_INPROCESS_FETCH': '1'}),
              patch('simple_data.charge'),
              patch('simple_data.SLOTS', slots),
              patch('simple_data.FETCH_TIMEOUT_SECONDS', .05),
              patch('simple_data._run_inprocess', side_effect=blocked_fetch)):
            try:
                request = caller.submit(_execute_query, '000333.SZ', 124)
                self.assertTrue(started.wait(2))
                with self.assertRaisesRegex(UpstreamFailure, '请求超时'):
                    request.result(timeout=2)
                self.assertFalse(released.is_set())
                with self.assertRaises(Limited):
                    _execute_query('600519.SH', 124)
            finally:
                finish.set()
            self.assertTrue(released.wait(2))
            self.assertTrue(slots.acquire(blocking=False))
            slots.release()

    def test_inprocess_history_uses_shared_response_validation(self):
        from simple_data import UpstreamFailure, _execute_query

        with (patch.dict('os.environ', {'CAITOU_INPROCESS_FETCH': '1'}),
              patch('simple_data.charge'),
              patch('simple_data._run_inprocess', side_effect=[
                  {'rows': [], 'research': {'history': {'state': 'available'}}},
                  {'rows': [], 'research': {'history': {'state': 'upstream_unavailable'}}},
              ]) as fetch):
            self.assertIn('checked_at', _execute_query('000333.SZ', 125, 'history-only'))
            with self.assertRaisesRegex(UpstreamFailure, '历史估值来源暂不可用'):
                _execute_query('000333.SZ', 126, 'history-only')
            self.assertEqual(fetch.call_args.args, ('000333.SZ', 'history-only'))
        _execute_query.cache_clear()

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

    def test_filter_counts_distinguish_failure_from_missing_inputs(self):
        from simple_data import list_rows
        rows=[{'code':'000001','name':'A','roe':20},{'code':'000002','name':'B','roe':8},{'code':'000003','name':'C'}]
        with patch('simple_data.starter_snapshot',return_value=rows):
            result=list_rows({'roe':['10']})
        self.assertEqual(result['filter_summary'],{'scope':'当前已收录样本','before':3,'matched':1,'excluded':1,'missing':1})
        self.assertEqual([row['filter_state'] for row in result['excluded_rows']],['excluded','missing'])

    def test_search_normalizes_full_width_codes_and_checks_exchange(self):
        from simple_data import search_query
        self.assertEqual(search_query(' ＳＺ０００３３３ '),'000333')
        self.assertEqual(search_query(' 000333.SZ '),'000333')
        self.assertEqual(search_query('  美的 集团 '),'美的集团')
        with self.assertRaisesRegex(ValueError,'交易所'):
            search_query('SH000333')

    def test_upstream_error_serves_previous_result_with_original_check_time(self):
        from simple_data import online, RESEARCH_CACHE
        saved={'checked_at':'2026-11-25T08:00:00+08:00','rows':[{'period':'2025-12-31'}]}
        with patch('simple_data.snapshot_metadata',return_value={}), patch.dict('os.environ',{'CAITOU_AKSHARE':'1'}), patch.dict(RESEARCH_CACHE,{'unused':{}},clear=True):
            with patch('simple_data.query',return_value=saved):
                self.assertFalse(online('000333')['stale'])
            with patch('simple_data.query',side_effect=RuntimeError('上游超时')) as request:
                self.assertTrue(online('000333',cache_only=True)['cached'])
                request.assert_not_called()
                recovered=online('000333')
                self.assertTrue(recovered['stale'])
                self.assertEqual(recovered['checked_at'],saved['checked_at'])
                self.assertIn('上游超时',recovered['refresh_error'])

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
