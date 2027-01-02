from datetime import date
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent/'program'))
from public_research import (current_ratio, detail_valuation, dual_roe_diagnosis, dupont_reports, fetch_indicators, historical_ratio, public_magic,
                             normalize, rank_daily, recent_operating, research_overview, statements, with_revenue)


class PublicResearchTests(unittest.TestCase):
    def test_finance_is_excluded_from_common_board_with_latest_value_preserved(self):
        def observation(value, industry=''):
            return {'industry':industry,'current':{'ratio':value,'quote_day':'2026-12-02'}}
        rows=[
            {'code':'600036','research':observation(.4)},
            {'code':'601398','industry':'银行','research':observation(.3)},
            {'code':'000333','industry':'家电','research':observation(.6)},
        ]
        board=rank_daily(rows,{'600036':[observation(.2)]})['ratio']
        self.assertEqual([row['code'] for row in board['rows']],['000333'])
        self.assertEqual(board['coverage']['eligible'],1)
        latest={row['code']:row for row in board['latest_rows']}
        self.assertEqual(latest['600036']['value'],.4)
        self.assertIn('金融行业',latest['600036']['comparison_notice'])
        self.assertIn('金融行业',latest['601398']['comparison_notice'])

    def test_history_never_backdates_a_vendor_snapshot_without_version_date(self):
        reports = normalize([dict(SECUCODE='600111.SH', REPORT_DATE=f'{year}-12-31',
                                   NOTICE_DATE=f'{year+1}-04-20', ROEJQ=20)
                             for year in range(2020,2025)],'600111.SH',{'roe':'ROEJQ'})
        result = historical_ratio(reports,[{'date':'2025-06-30','value':15}],date(2026,12,3))
        self.assertFalse(result['coverage']['disclosure_years'])
        self.assertIsNone(result['points'][0]['ratio'])
        self.assertTrue(all('未给出版本日期' in row['reason'] for row in result['points'][0]['roe_missing']))

    def test_supor_uses_revised_comparison_after_publication_and_moutai_has_original_coverage(self):
        from disclosed_roe import disclosed_roe
        from public_research import historical_roe_inputs
        supor=disclosed_roe('002032.SZ')
        before,_=historical_roe_inputs([],supor,'2019-03-28')
        after,_=historical_roe_inputs([],supor,'2019-03-29')
        self.assertEqual(next(row['roe'] for row in before if row['period']=='2017-12-31'),26.87)
        self.assertEqual(next(row['roe'] for row in after if row['period']=='2017-12-31'),26.15)
        series=historical_ratio([], [{'date':'2025-06-30','value':20}],date(2026,12,3),
                                filings=disclosed_roe('600519.SH'))
        self.assertAlmostEqual(series['points'][0]['roe'],32.356)
        self.assertEqual(series['coverage']['verified_roe_points'],1)

    def test_midea_uses_original_filings_before_later_vendor_refresh(self):
        from disclosed_roe import disclosed_roe
        originals = disclosed_roe('000333.SZ')
        vendor = [{**row,'available_at':'2026-03-31','roe':99} for row in originals]
        quote = [{'date':'2025-06-30','value':18}]
        day = date(2026,12,3)
        without = historical_ratio(vendor,quote,day)['points'][0]
        self.assertIsNone(without['ratio'])
        self.assertEqual(len(without['roe_missing']),5)
        point = historical_ratio(vendor,quote,day,filings=originals)['points'][0]
        self.assertAlmostEqual(point['roe'],22.954)
        self.assertAlmostEqual(point['ratio'],18/22.954)
        self.assertTrue(all(row['source_url'] for row in point['roe_years']))

    def test_history_uses_a_documented_correction_only_after_its_disclosure_day(self):
        from disclosed_roe import disclosed_roe
        originals = disclosed_roe('000333.SZ')
        correction = {**next(row for row in originals if row['period']=='2024-12-31'),
                      'available_at':'2025-06-30','roe':19}
        prices = [{'date':'2025-06-30','value':18},{'date':'2025-09-30','value':18}]
        before, after = historical_ratio([],prices,date(2026,12,3),filings=[*originals,correction])['points']
        self.assertEqual(before['roe_years'][-1]['roe'],21.29)
        self.assertEqual(after['roe_years'][-1]['roe'],19)

    def test_statement_fallback_keeps_successful_periods_and_enforces_usable_dates(self):
        periods = [f'{year}-12-31' for year in range(2025, 2019, -1)]
        primary = dict(SECUCODE='000333.SZ', REPORT_DATE=periods[0], NOTICE_DATE='2026-03-25', NETPROFIT=10)
        secondary = dict(SECUCODE='000333.SZ', REPORT_DATE=periods[-1], NOTICE_DATE='2021-03-30',
                         UPDATE_DATE='2023-05-12', NETPROFIT=20)
        responses = [json.dumps({'data':[primary]}), OSError('上游超时'), json.dumps({'result':{'data':[
            {**primary,'NETPROFIT':99}, secondary, {**secondary,'SECUCODE':'000001.SZ'},
            {**secondary,'REPORT_DATE':periods[1],'NOTICE_DATE':'9999-99-99'},
        ]}})]
        with patch('public_research.read_public',side_effect=responses) as request:
            rows = statements('000333.SZ','lrb',periods)
        self.assertEqual(rows,[primary,secondary])
        fallback = request.call_args.args[1]
        self.assertEqual(fallback['reportName'],'RPT_F10_FINANCE_GINCOME')
        self.assertNotIn(periods[0],fallback['filter'])
        self.assertIn(periods[-1],fallback['filter'])
        self.assertEqual(normalize(rows,'000333.SZ',{'net':'NETPROFIT'})[-1]['available_at'],'2023-05-12')

    def test_statement_fallback_failure_preserves_successful_rows(self):
        record = dict(SECUCODE='000333.SZ', REPORT_DATE='2025-12-31', NOTICE_DATE='2026-03-25')
        with patch('public_research.read_public',side_effect=[json.dumps({'data':[record]}), OSError()]):
            self.assertEqual(statements('000333.SZ','zcfzb',['2025-12-31','2024-12-31']),[record])

    def test_indicator_paging_preserves_first_page_when_second_fails(self):
        row = dict(SECUCODE='000333.SZ', REPORT_DATE='2025-12-31', NOTICE_DATE='2026-03-31', ROEJQ=20)
        first = json.dumps({'result':{'pages':2,'data':[row]}})
        with patch('public_research.read_public',side_effect=[first,OSError()]) as request:
            records = fetch_indicators('000333.SZ',use_akshare=False)
        self.assertEqual([(r['period'],r['roe']) for r in records],[('2025-12-31',20)])
        self.assertEqual([(call.args[1]['pageSize'],call.args[1]['pageNumber'])
                          for call in request.call_args_list],[(50,1),(50,2)])

    def test_dual_roe_uses_exact_parent_equity_endpoints_and_shared_pe(self):
        current=dict(state='ok',report_date='2026-09-30',quote_day='2026-11-20',
                     ttm_profit=20,pe=10,roe=10,ratio=1,roe_years=[dict(roe=x) for x in (8,9,10,11,12)])
        balances={'2025-09-30':dict(parent_equity=80,source='test'),
                  '2026-09-30':dict(parent_equity=120,source='test')}
        result=dual_roe_diagnosis(current,balances)
        self.assertEqual((result['ttm_roe'],result['ttm_ratio'],result['relative'],result['below_ttm']),
                         (20,.5,.5,5))
        self.assertEqual(dual_roe_diagnosis(current,{'2026-09-30':balances['2026-09-30']})['state'],'review')
        balances['2025-09-30']['parent_equity']=0
        self.assertEqual(dual_roe_diagnosis(current,balances)['state'],'not_applicable')

    def test_detail_roe_available_without_positive_ttm_profit_or_confirmed_dividends(self):
        periods = [f'{year}-12-31' for year in range(2021, 2026)]
        indicators = {period: {'roe': roe, 'profit': 20}
                      for period, roe in zip(periods, (8, 10, 40, 12, 14))}
        indicators.update({'2026-09-30': {'profit': -20}, '2025-09-30': {'profit': 10}})
        balances = {period: {'parent_equity': 100, 'source': '同一报表来源'}
                    for period in ('2025-09-30', '2026-09-30')}
        quote = {'market_cap': 200, 'quote_day': '2026-11-20', 'state': 'not_applicable'}
        income = {periods[-1]: {'profit': 20}}
        observed = detail_valuation(indicators, balances, income, quote)
        self.assertEqual(observed['roe']['median_roe'], 12)
        self.assertEqual(observed['roe']['annual_roe'], 14)
        self.assertEqual(observed['ttm']['ttm_roe'], -10)
        self.assertIsNone(observed['scenario']['assumed'])
        self.assertIn('缺少同财年', observed['scenario']['reason'])

        disclosed = detail_valuation(indicators, balances, income, quote,
                                     cash_dividends={periods[-1]: 10})
        self.assertEqual(disclosed['scenario']['historical'], 11)
        self.assertEqual(disclosed['scenario']['assumed'], 8)

        missing_newest = detail_valuation(indicators, balances, income, quote,
                                          latest_announced='2026-12-31', latest_annual_announced='2026-12-31')
        self.assertEqual(missing_newest['roe']['annual_period'], '2026-12-31')
        self.assertIsNone(missing_newest['roe']['median_roe'])
        self.assertNotIn('ttm_roe', missing_newest['ttm'])
        self.assertIsNone(missing_newest['scenario']['historical'])

    @staticmethod
    def operating_row(period, available, value, source='公开财报测试源'):
        return dict(period=period,ann=available,available_at=available,deduct=value,source=source)

    def test_operating_q3_uses_standalone_not_cumulative_and_excludes_later_restatement(self):
        row=self.operating_row
        inputs=[
            row('2026-09-30','2026-10-28',15e6),
            row('2026-06-30','2026-08-15',17e6),
            row('2026-06-30','2026-11-08',6e6),
            row('2025-09-30','2025-10-25',12e6),
            row('2025-06-30','2025-08-20',8e6),
        ]
        result=recent_operating(inputs,'2026-11-25','化工')
        self.assertEqual((result['state'],result['current'],result['previous'],result['yoy']),
                         ('severe',-2e6,4e6,-150))
        self.assertEqual(result['inputs'][2]['available_at'],'2026-08-15')
        missing=recent_operating([record for record in inputs if record['available_at']!='2026-08-15'],'2026-11-25','化工')
        self.assertEqual(missing['state'],'review')
        self.assertIsNone(missing['yoy'])

    def test_operating_q1_inclusive_decline_and_small_or_loss_base(self):
        row=self.operating_row
        for current,base,state,yoy in [(5e6,10e6,'severe',-50),(6e6,10e6,'normal',-40),
                                       (-5e6,9e5,'review',None),(-5e6,-2e6,'review',None)]:
            with self.subTest(current=current,base=base):
                result=recent_operating([row('2026-03-31','2026-04-20',current),
                                         row('2025-03-31','2025-04-20',base)],'2026-05-05','制造')
                self.assertEqual((result['state'],result['yoy']),(state,yoy))

    def test_operating_q4_requires_comparable_q3_inputs(self):
        row=self.operating_row
        records=[row('2025-12-31','2026-03-20',15e6),row('2025-09-30','2025-10-10',8e6),
                 row('2024-12-31','2025-03-20',16e6),row('2024-09-30','2024-10-10',8e6)]
        self.assertEqual(recent_operating(records,'2026-04-01','制造')['current'],7e6)
        records[-1]['source']='另一来源'
        self.assertEqual(recent_operating(records,'2026-04-01','制造')['state'],'review')

    def test_operating_changed_restatement_and_sector_do_not_trigger(self):
        row=self.operating_row
        records=[row('2026-09-30','2026-10-22',12e6),row('2026-06-30','2026-08-15',14e6),
                 row('2025-09-30','2025-10-25',12e6),row('2025-06-30','2025-08-20',8e6)]
        self.assertEqual(recent_operating(records,'2026-11-25','银行')['state'],'not_applicable')
        self.assertEqual(recent_operating(records,'2026-11-25',None)['state'],'review')
        self.assertEqual(recent_operating(records,'2026-11-25','制造')['state'],'severe')
        records.append(row('2026-09-30','2026-11-10',10e6))
        revised=recent_operating(records,'2026-11-25','制造')
        self.assertEqual(revised['state'],'review')
        self.assertIn('重述',revised['reason'])
        self.assertIsNone(revised['yoy'])

    def test_operating_exclusion_is_opt_in_and_retains_review_cases(self):
        from simple_data import filter_result
        def company(code,state,roe=None):
            return dict(code=code,name=code,roe=roe,research={'recent_operating':{'state':state,
                         'reason':'示例说明','period':'2026-09-30','yoy':-55 if state=='severe' else None}})
        rows=[company('01','severe'),company('02','review',20),company('03','normal',20)]
        self.assertEqual(len(filter_result(rows,{},'日榜')[0]),3)
        accepted,rejected,summary=filter_result(rows,{'roe':10},'日榜',True)
        self.assertEqual([item['code'] for item in accepted],['02','03'])
        self.assertEqual((summary['excluded'],summary['missing'],summary['operating_review']),(1,0,1))
        self.assertEqual(rejected[0]['filter_reasons'][-1]['key'],'recent_operating')

    def test_excluded_company_is_still_available_by_code(self):
        from simple_data import RESEARCH_CACHE, company, list_rows
        item={'code':'600873','name':'梅花生物','reports':[{'period':'2026-09-30'}]}
        data={'checked_at':'2026-11-25T09:00:00+08:00',
              'research':{'recent_operating':{'state':'severe','reason':'由盈转亏','period':'2026-09-30'}}}
        with (patch('simple_data.starter_snapshot',return_value=[item]),
              patch('simple_data.snapshot_metadata',return_value={}),
              patch.dict('os.environ',{'CAITOU_AKSHARE':'1'}),
              patch.dict(RESEARCH_CACHE,{('600873',False):data},clear=True)):
            options={'q':['600873'],'exclude_deterioration':['1']}
            result=list_rows(options,daily=True)
            self.assertEqual(result['rows'],[])
            self.assertEqual(result['excluded_rows'][0]['code'],'600873')
            self.assertEqual(company('600873')['name'],'梅花生物')

    def test_ttm_and_available_versions(self):
        reports = [dict(period=f'{y}-12-31',available_at=f'{y+1}-04-03',roe=20,profit=100)
                   for y in range(2020,2026)]
        reports += [dict(period='2025-09-30',available_at='2025-10-30',profit=60),
                    dict(period='2026-09-30',available_at='2026-10-29',profit=80),
                    dict(period='2026-09-30',available_at='2026-11-24',profit=1)]
        quote = dict(day='2026-11-24',cap=1200)
        result = current_ratio(reports,quote,date(2026,11,24))
        self.assertEqual((result['pe'],result['roe'],result['ratio']),(10,20,.5))
        self.assertIsNone(current_ratio(reports,quote,date(2026,12,4))['ratio'])
        history = historical_ratio(reports,[dict(date='2025-12-30',value=20),
                                            dict(date='2026-03-31',value=22)],date(2026,11,24))
        self.assertEqual([p['ratio'] for p in history['points']],[1,1.1])
        self.assertTrue(all(p['report_date']=='2025-09-30' for p in history['points']))

    def test_dupont_consolidated_profit_is_independent_of_disclosed_roe(self):
        balance = {'2024-12-31':dict(period='2024-12-31',source='fixture',assets=100,equity=50),
                   '2025-12-31':dict(period='2025-12-31',source='fixture',assets=300,equity=150)}
        income = {'2025-12-31':dict(net=40,revenue=400,profit=30)}
        annual = dupont_reports(balance,income,{'2025-12-31':{'roe':32}})
        self.assertEqual((annual[0]['margin'],annual[0]['implied_roe'],annual[0]['reported_roe']),(10,40,32))
        self.assertIsNone(dupont_reports(balance,{}, {})[0]['implied_roe'])
        bank=dupont_reports(balance,income,{'2025-12-31':{'roe':32}},'银行')
        self.assertIsNone(bank[0]['implied_roe'])
        self.assertIn('金融行业',bank[0]['reason'])

    def test_history_does_not_attribute_vendor_pe_to_observable_financial_report(self):
        reports = [dict(period=f'{y}-12-31',ann=f'{y+1}-04-03',available_at=f'{y+1}-04-03',roe=20,profit=100)
                   for y in range(2020,2025)]
        reports.append(dict(period='2025-06-30',ann='2025-08-15',available_at='2025-11-01',profit=60))
        point=historical_ratio(reports,[dict(date='2025-09-30',value=22)],date(2026,11,24))['points'][0]
        self.assertEqual(point['latest_visible_report_date'],'2025-06-30')
        self.assertEqual(point['report_date'],'2024-12-31')
        self.assertIsNone(point['pe_report_date'])
        self.assertEqual(point['ratio'],1.1)
        self.assertNotIn('ttm_profit',point)
        enriched=historical_ratio(reports,[dict(date='2025-09-30',value=22,price=12,market_cap=2200,
                                        source='东方财富历史TTM PE')],date(2026,11,24))['points'][0]
        self.assertEqual((enriched['price'],enriched['ttm_profit']),(12,100))
        self.assertIn('估算',enriched['profit_basis'])
        self.assertEqual([item['period'] for item in point['roe_years']],[f'{y}-12-31' for y in range(2020,2025)])
        result=current_ratio(reports,{'day':'2025-09-30','cap':1000},date(2025,9,30))
        self.assertIsNone(result['ratio'])
        self.assertEqual(result['state'],'history_unavailable')

    def test_negative_equity_and_near_zero_roe_do_not_produce_ratio(self):
        indicators=[dict(period=f'{y}-12-31',available_at=f'{y+1}-04-01',roe=.01,profit=100) for y in range(2020,2025)]
        quote={'day':'2025-09-30','cap':1000}
        result=current_ratio(indicators,quote,date(2025,9,30))
        self.assertIsNone(result['ratio'])
        self.assertIn('低于0.1%',result['reason'])
        result=current_ratio(indicators,quote,date(2025,9,30),{'2024-12-31':{'parent_equity':-10}})
        self.assertIn('净资产非正',result['reason'])

    def test_ttm_report_age_is_evaluated_at_the_quote_date(self):
        reports = [dict(period=f'{y}-12-31',ann=f'{y+1}-04-03',available_at=f'{y+1}-04-03',roe=20,profit=100)
                   for y in range(2020,2025)]
        quote={'day':'2026-02-04','cap':1000}
        self.assertEqual(current_ratio(reports,quote,date(2026,2,10))['ratio'],.5)
        self.assertEqual(current_ratio(reports,{**quote,'day':'2026-02-05'},date(2026,2,10))['state'],'missing_inputs')
        self.assertEqual(current_ratio(reports,quote,date(2026,2,12))['state'],'upstream_unavailable')

    def test_history_skips_conflicting_dates_and_does_not_decompose_across_sources(self):
        reports = [dict(period=f'{y}-12-31',ann=f'{y+1}-04-03',available_at=f'{y+1}-04-03',roe=20)
                   for y in range(2020,2025)]
        quote = dict(date='2025-09-30',value=22,price=12,market_cap=2200,source='东方财富')
        earlier = {**quote,'date':'2025-09-29','price':None}
        values = [quote, {**quote,'market_cap':4400}, earlier, {**earlier,'price':12},
                  dict(date='2025-12-31',value=25,source='百度')]
        points = historical_ratio(reports,values,date(2026,11,24))['points']
        self.assertEqual([p['quote_date'] for p in points],['2025-09-29','2025-12-31'])
        self.assertEqual((points[0]['price'],points[0]['ttm_profit']),(12,100))
        self.assertNotIn('pe_change',points[1])

    def test_overview_uses_all_annual_fields_and_preserves_distinct_revenue(self):
        annual={f'{y}-12-31':dict(roe=i,profit=100,deduct=50) for i,y in enumerate(range(2020,2025),1)}
        cash={period:dict(ocf=80) for period in annual}
        balance={'2024-12-31':{'assets':1000,'liabilities':600}}
        result=research_overview(annual,balance,cash,{'ratio':.8},'2025-05-01')
        self.assertEqual({k:v['value'] for k,v in result.items()},
                         {'roe':3,'std':2**.5,'ratio':.8,'debt':60,'cash':.8,'positive':5})
        cash.pop('2022-12-31')
        self.assertIsNone(research_overview(annual,balance,cash,{},'2025-05-01')['cash']['value'])
        compare=with_revenue({'revenue':456},{'revenue':458,'revenue_operating':456})
        self.assertEqual(compare['revenue_label'],'营业总收入')
        self.assertEqual(len(compare['revenue_sources']),3)
        self.assertIn('不同',compare['revenue_reason'])

    def test_magic_guards_finance_small_capital_and_missing_ebit(self):
        period = '2025-12-31'
        balance = dict(assets=1000,cash=30,fixed=100,current_assets=450,current_liabilities=130,
                       minority=10,SHORT_LOAN=20,LONG_LOAN=40)
        quote = dict(day='2026-11-24',cap=500,industry='电子')
        compute = lambda b,q,i:public_magic(q,{period:b},{period:i},period)
        result = compute(balance,quote,{'ebit':100})
        self.assertEqual((result['ev'],result['capital']),(540,410))
        self.assertIn('行业',compute(balance,{**quote,'industry':'银行'},{'ebit':100})['reason'])
        self.assertIn('行业',compute(balance,{**quote,'industry':'电力行业'},{'ebit':100})['reason'])
        self.assertEqual(compute(balance,{**quote,'industry':'电力设备'},{'ebit':100})['state'],'ok')
        self.assertIn('过小',compute({**balance,'current_liabilities':520},quote,{'ebit':100})['reason'])
        self.assertIn('EBIT',compute(balance,quote,{})['reason'])

    def test_boards_split_reference_dates_and_keep_ties(self):
        def make(code,day,year,ratio,dupont,ey,roc):
            return {'code':code,'research':{'current':dict(ratio=ratio,quote_day=day),
                    'dupont':[dict(implied_roe=dupont,period=year)],
                    'magic':dict(earnings_yield=ey,return_on_capital=roc,period='2026-09-30',quote_day=day)}}
        rows=[make('01','2026-11-24','2025-12-31',.5,20,10,20),
              make('02','2026-11-24','2025-12-31',.4,10,20,10),
              make('03','2026-11-23','2024-12-31',.1,50,50,50)]
        boards = rank_daily(rows)
        self.assertEqual([r['code'] for r in boards['ratio']['rows']],['02','01'])
        self.assertEqual([r['code'] for r in boards['dupont']['rows']],['01','02'])
        self.assertEqual([r['place'] for r in boards['magic']['rows']],[1,1])

    def test_nonfinite_inputs_do_not_break_common_board(self):
        def item(code, ey, roc):
            return {'code':code,'research':{'magic':{'quote_day':'2026-11-24','period':'2026-09-30',
                                                      'earnings_yield':ey,'return_on_capital':roc}}}
        board=rank_daily([item('01',5,10),item('02',float('nan'),20),item('03',5,float('inf'))])['magic']
        self.assertEqual([row['code'] for row in board['rows']],['01'])
        self.assertIsNone(board['latest_rows'][2]['value'])

    def test_manual_refresh_does_not_join_a_cached_request(self):
        from concurrent.futures import Future
        from simple_data import REQUESTS, query

        sec='000333.SZ'
        cached=Future()
        cached.set_result({'kind':'cached'})
        with (patch.dict(REQUESTS,{(sec,7,False):cached},clear=True),
              patch('simple_data._execute_query',return_value={'kind':'fresh'}) as fetch):
            self.assertEqual(query(sec,7),{'kind':'cached'})
            self.assertEqual(query(sec,('fresh',8)),{'kind':'fresh'})
            fetch.assert_called_once_with(sec,('fresh',8),False)

    def test_common_trade_day_uses_sufficient_coverage_and_latest_view_stays_unranked(self):
        def result(day, ratio):
            return {'current':{'quote_day':day,'ratio':ratio},
                    'magic':{'quote_day':day,'period':'2026-09-30','earnings_yield':5,'return_on_capital':10}}
        yesterday,today='2026-11-24','2026-11-25'
        rows=[{'code':code,'research':result(today if i<3 else yesterday,i+1)}
              for i,code in enumerate(str(i).zfill(2) for i in range(20))]
        before=rank_daily(rows)
        self.assertEqual(before['ratio']['group'],yesterday)
        self.assertEqual(len(before['ratio']['rows']),17)
        self.assertEqual(before['ratio']['coverage'],dict(eligible=20,required=11,qualified=True,
                                                           latest_group=today,fallback=True))
        self.assertEqual(before['ratio']['latest_rows'][0]['group'],today)
        self.assertNotIn('place',before['ratio']['latest_rows'][0])
        self.assertEqual(before['magic']['group'],(yesterday,'2026-09-30'))

        # A current refresh must preserve the previous common-group observation.
        old=rows[3]['research']
        rows[3]['research']=result(today,1234)
        after=rank_daily(rows,{'03':[old]})
        self.assertEqual(after['ratio']['group'],yesterday)
        previous=next(item for item in after['ratio']['rows'] if item['code']=='03')
        self.assertEqual((previous['value'],previous['observation']['quote_day']),(4,yesterday))
        self.assertEqual(after['ratio']['latest_rows'][3]['value'],1234)

        # 上游较晚返回旧行情时，逐股视图仍应显示最新已取得的交易日。
        earlier_query=rows[3]['research']
        rows[3]['research']=old
        lagged=rank_daily(rows,{'03':[earlier_query]})['ratio']['latest_rows'][3]
        self.assertEqual((lagged['value'],lagged['group']),(1234,today))

    def test_board_sync_preserves_prior_observation_on_detail_refresh(self):
        from simple_data import DAILY_REPORTS, RESEARCH_CACHE, RESEARCH_OBSERVATIONS, public_list, record_research
        today,yesterday='2026-11-25','2026-11-24'
        codes=[str(i).zfill(6) for i in range(20)]
        def research(day,ratio,checked):
            return {'checked_at':checked,'rows':[{'period':'2026-09-30'}],'research':{
                        'current':{'quote_day':day,'quote_time':day+'T15:00:00+08:00','ratio':ratio}}}
        def sample(*args,**kwargs):
            return {'daily_date':today,'online':True,'rows':[{'code':code} for code in codes]}
        with (patch.dict(RESEARCH_CACHE,{},clear=True),patch.dict(RESEARCH_OBSERVATIONS,{},clear=True),
              patch.dict(DAILY_REPORTS,{'date':today,'rows':{},'retries':{},'pending':True},clear=True),
              patch('simple_data.list_rows',side_effect=sample)):
            for i,code in enumerate(codes):
                day=today if i<3 else yesterday
                record_research(code,False,research(day,i+1,today+'T15:00:00+08:00'))
            self.assertEqual(len(public_list({})['boards']['ratio']['rows']),17)
            record_research(codes[3],True,research(today,1234,today+'T15:01:00+08:00'))
            board=public_list({})['boards']['ratio']
            self.assertEqual(board['group'],yesterday)
            self.assertEqual(len(board['rows']),17)
            prior=next(row for row in board['rows'] if row['code']==codes[3])
            self.assertEqual(prior['value'],4)
            self.assertEqual(board['latest_rows'][3]['value'],1234)

class FastFilingTests(unittest.TestCase):
    def test_basics_can_return_without_quote_or_advanced_statements(self):
        from unittest.mock import patch
        from public_research import fetch_filings
        basic={'period':'2025-09-30','available_at':'2025-10-31','profit':42}
        with (patch('public_research.fetch_indicators',return_value=[basic]) as indicators,
              patch('cycle_risk.fetch_rows') as fallback):
            data=fetch_filings('002027.SZ')
            self.assertEqual(data['rows'],[basic])
            self.assertEqual(data['research'],{})
        indicators.assert_called_once_with('002027.SZ',use_akshare=False,page_size=20,pages=1)
        fallback.assert_not_called()

    def test_income_fallback_does_not_fabricate_roe_or_wrong_company(self):
        from unittest.mock import patch
        from public_research import fetch_filings
        row={'SECUCODE':'605099.SH','REPORT_DATE':'2025-09-30','NOTICE_DATE':'2025-10-30',
             'OPERATE_INCOME':100,'PARENT_NETPROFIT':20}
        with (patch('public_research.fetch_indicators',return_value=[]),
              patch('cycle_risk.fetch_rows',return_value=[row,{**row,'SECUCODE':'605117.SH'}])):
            data=fetch_filings('605099.SH')
            self.assertEqual(len(data['rows']),1)
            self.assertEqual(data['rows'][0]['profit'],20)
            self.assertNotIn('roe',data['rows'][0])
            self.assertEqual(data['source'],'东方财富合并利润表')
