from datetime import date
import unittest
from unittest.mock import patch

from scripts.smoke_live_history import check_company


class LiveSmokeTests(unittest.TestCase):
    def sample(self):
        roe = [dict(roe=20,date_basis='filing',source_url='https://example.org/report.pdf',
                    period=f'{year}-12-31',available_at=f'{year+1}-04-30') for year in range(2020,2025)]
        points = [dict(quote_date=f'2025-06-{day:02}',pe=12,roe=20,ratio=.6,roe_years=roe)
                  for day in range(1,22)]
        return {'checked_at':'2026-12-03T08:17:00+08:00','research':{
            'history':{'points':points,'coverage':{'verified_roe_points':21}}
        }}

    @patch('scripts.smoke_live_history.fetch')
    def test_rejects_stale_or_wrong_calculation(self, fetch):
        today=date(2026,12,3)
        fetch.return_value=self.sample()
        check_company('https://example.org','000333',today)
        with self.assertRaisesRegex(ValueError,'not checked today'):
            check_company('https://example.org','000333',date(2026,12,4))
        fetch.return_value['research']['history']['points'][0]['ratio']=.5
        with self.assertRaisesRegex(ValueError,'formula mismatch'):
            check_company('https://example.org','000333',today)
