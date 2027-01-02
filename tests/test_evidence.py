import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'program'))
import unittest
import investment_thesis as it

class EvidenceTests(unittest.TestCase):
    def test_missing_history_never_implies_low_price(self):
        v=it.analyze_thesis(dict(roe_5y=20,pe_ttm=100))
        self.assertNotEqual(v['core_bets']['primary_bet'],'steady_compounder_low_val')

    def test_no_dividend_no_high_yield(self):
        v=it.analyze_thesis(dict(roe_5y=20,pe_5y_parent=8,fcf_5y_ratio=1))
        self.assertNotIn('cash_return_dividend',[b['id'] for b in v['core_bets']['bets']])

    def test_two_annual_anchors(self):
        v=it.analyze_thesis(dict(price=10,roe_5y=20,pe_ttm=20,pe_5y_parent=10,pe_5y_deduct=12))
        self.assertEqual(v['valuation_matrix']['anchor_prices']['orig_dual_min'],8.33)
