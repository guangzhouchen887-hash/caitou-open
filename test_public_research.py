from datetime import date
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parent/'program'))
from public_research import current_ratio, dupont_reports, historical_ratio, public_magic, rank_daily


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
