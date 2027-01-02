import json
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import hosted
from disclosed_roe import disclosed_roe
from public_research import historical_ratio
from scripts import smoke_live_history as smoke

ROOT = Path(__file__).resolve().parent.parent


class BriefAndHistory(unittest.TestCase):
    def test_frozen_63_windows(self):
        data=json.loads((ROOT/'docs/roe_windows.json').read_text('utf8'))
        self.assertEqual(set(data), {'000651','000858','002415'})
        for code,rows in data.items():
            self.assertIn(code,smoke.SAMPLES)
            # 固定真实行情日期，单测使用可复算的模拟 PE，避免分发第三方行情序列。
            values=[dict(date=day,value=10+i/10) for i,(day,_) in enumerate(rows)]
            h=historical_ratio([],values,date(2026,12,25),filings=disclosed_roe(code+'.SZ'))
            self.assertEqual(h['coverage']['verified_roe_points'],21)
            self.assertEqual(len(h['points']),21)
            for i,(point,(day,avg)) in enumerate(zip(h['points'],rows)):
                self.assertEqual(point['quote_date'],day)
                self.assertAlmostEqual(point['roe'],avg)
                self.assertAlmostEqual(point['ratio'],(10+i/10)/avg)
                for r in point['roe_years']:
                    self.assertLess(r['available_at'],day)
                    self.assertTrue(r['source_url'].startswith('https://static.cninfo.com.cn/'))
                    self.assertIn('#page=',r['source_url'])

    def test_adjusted_roe_becomes_visible_after_disclosure(self):
        from public_research import historical_roe_inputs
        filings=disclosed_roe('000858.SZ')
        for day,expected in [('2024-04-29',25.30),('2024-04-30',25.31)]:
            years,missing=historical_roe_inputs([],filings,day)
            self.assertFalse(missing)
            self.assertEqual(next(y['roe'] for y in years if y['period']=='2021-12-31'),expected)

    def test_reject_same_day_revision(self):
        years=disclosed_roe('000651.SZ')[0:5]
        day='2021-12-31'
        years[0]['available_at']=day
        data={'checked_at':day+'T12:00:00+08:00','research':{'history':{
            'points':[dict(quote_date=day,roe_years=years,ratio=1)]}}}
        with patch.object(smoke,'fetch',return_value=data):
            with self.assertRaisesRegex(ValueError,'invalid filing dates'):
                smoke.check_company('', '000651',date.fromisoformat(day))

    def test_print_entry_and_citations(self):
        for page in [hosted.render_page(),(ROOT/'index.html').read_text('utf8')]:
            for marker in ['一页研究报告','@page{size:A4','function makeBrief','打印 / 保存 PDF']:
                self.assertIn(marker,page)
            for marker in ['__BRIEF_JS__','__LATEST_FILINGS__','innerHTML','insertAdjacentHTML']:
                self.assertNotIn(marker,page)
            for code in ('000651','000858','002415'):
                self.assertIn('href="#code='+code+'"',page)
        self.assertIn('!program/brief.js',(ROOT/'.dockerignore').read_text('utf8'))
