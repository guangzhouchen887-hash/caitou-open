from unittest import TestCase
from program.trade_credit import diagnosis


def fixture():
    years = [str(y)+'-12-31' for y in range(2019,2025)]
    return {
        'GINCOME': {p: dict(NETPROFIT=50) for p in years},
        'GCASHFLOW': {p: dict(NETCASH_OPERATE=120, CONSTRUCT_LONG_ASSET=20,
                            CASH_DIVIDEND=40) for p in years},
        'GBALANCE': {p: dict(ACCOUNTS_PAYABLE=70, NOTE_PAYABLE=25, PREPAYMENT=5,
                             CONTRACT_LIAB=15, ADVANCE_RECEIVABLES=10, NOTE_RECE=5,
                             ACCOUNTS_RECE=5, FINANCE_RECE=5) for p in years}}


class CashTests(TestCase):
    def test_cash(self):
        d = diagnosis(fixture(), market_cap=1000, quote_date='2025-05-01')
        self.assertEqual(d['cash']['five_year_total'], 500)
        self.assertEqual(d['cash']['yield_pct'], 10)
        r = d['latest']
        self.assertEqual((r['fcf'], r['fcf_profit_pct'], r['dividend_cover']), (100,200,2.5))
        self.assertAlmostEqual(r['capex_ocf_pct'],100/6)

    def test_quarter(self):
        f = fixture()
        for year, ocf, capex, profit in [(2024,40,20,10),(2025,20,30,40)]:
            p = str(year)+'-06-30'
            f['GCASHFLOW'][p] = dict(NETCASH_OPERATE=ocf,CONSTRUCT_LONG_ASSET=capex)
            f['GINCOME'][p] = dict(NETPROFIT=profit)
        d = diagnosis(f)
        self.assertEqual(d['latest']['fcf'], 70)
        self.assertEqual(d['latest']['fcf_profit_pct'], 87.5)
        self.assertEqual(d['cash']['five_year_total'], 500)
        f['GCASHFLOW']['2024-06-30']['CONSTRUCT_LONG_ASSET'] = -10
        self.assertIsNone(diagnosis(f)['latest']['fcf'])

    def test_conflict_and_denominators(self):
        f = fixture()
        f['CAPEX'] = {}
        d = diagnosis(f)
        self.assertIsNone(d['latest']['fcf'])
        self.assertIsNone(d['cash']['five_year_total'])
        self.assertEqual(d['latest']['ocf'],120)
        self.assertEqual(d['latest']['net'],100)
        f['CAPEX']['2024-12-31'] = dict(CONSTRUCT_LONG_ASSET=0)
        f['GINCOME']['2024-12-31']['NETPROFIT'] = -1
        f['GCASHFLOW']['2024-12-31'] = dict(NETCASH_OPERATE=-5,ASSIGN_DIVIDEND_PORFIT=99)
        d = diagnosis(f)
        self.assertEqual(d['cash']['years_available'],1)
        self.assertEqual(d['latest']['fcf'],-5)
        for k in ('dividend_cover','capex_ocf_pct','fcf_profit_pct'):
            self.assertIsNone(d['latest'][k])

    def test_bad_quote(self):
        for cap, day in [(0,'2025-01-01'),(True,'2025-01-01'),(5,'2024-08-01'),
                         (10,'2025-02-30'),(20,'2999-12-31'),(5,'')]:
            self.assertIsNone(diagnosis(fixture(),market_cap=cap,quote_date=day)['cash']['yield_pct'])

    def test_contributions(self):
        f = fixture()
        now = f['GBALANCE']['2024-12-31']
        now.update(ACCOUNTS_RECE=30, FINANCE_RECE=13, CONTRACT_LIAB=3,
                   ACCOUNTS_PAYABLE=80, PREPAYMENT=10)
        d = diagnosis(f)
        self.assertEqual(d['net_change'],-40)
        self.assertEqual(d['attribution'][0]['impact'],-25)
        self.assertEqual(sum(i['impact'] for i in d['attribution']),-40)
        now.update(ACCOUNTS_RECE=None,NOTE_ACCOUNTS_RECE=35)
        d = diagnosis(f)
        self.assertEqual(d['attribution'][0]['label'],'应收票据及应收账款')
        self.assertEqual(sum(i['impact'] for i in d['attribution']),-40)
        del now['FINANCE_RECE']
        self.assertFalse(diagnosis(f)['attribution'])
