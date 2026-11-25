from datetime import date
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parent/'program'))
from public_research import (current_ratio, dupont_reports, historical_ratio, public_magic,
                             rank_daily, research_overview, with_revenue)


class PublicResearchTests(unittest.TestCase):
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
