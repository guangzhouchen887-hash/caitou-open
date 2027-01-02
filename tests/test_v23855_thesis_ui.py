"""开源版 v2.38.55 专项测试：investment_thesis、A1/A2/A3 修复、3步工作流与零 XSS。"""
import json
import os
import re
import sys
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / 'program'
if str(PROGRAM) not in sys.path:
    sys.path.insert(0, str(PROGRAM))

import d2_benchmark
import hosted
import investment_thesis as it


class V23855ThesisAndUiTests(unittest.TestCase):
    def test_a3_airlines_match_broad_cycle(self):
        self.assertTrue(d2_benchmark.broad_cycle_match('航空运输'))
        self.assertFalse(d2_benchmark.broad_cycle_match('航空装备'))
        self.assertFalse(d2_benchmark.broad_cycle_match('日用化工'))
        self.assertTrue(d2_benchmark.broad_cycle_match('环保'))

    def test_a1_collinearity_and_a2_dual_direction_anchors(self):
        annual = [
            {'period': f'{y}-12-31', 'profit': p, 'deduct': p * 0.95, 'revenue': p * 5, 'roe': 15.0}
            for y, p in zip(range(2021, 2026), [1e8, 1e8, 1e8, 3e8, 3e8])
        ]
        card = d2_benchmark.sustainability_observation(
            annual, {r['period']: {**r, 'source': 't'} for r in annual},
            {'price': 20.0, 'pe': 10.0, 'roe': 15.0, 'market_cap': 2e9, 'report_date': '2025-12-31'},
            {}, '食品加工', '600001'
        )
        pd = card['profit_distribution']
        self.assertTrue(pd['peak_in_recent2'])
        self.assertAlmostEqual(pd['top2_share_pct'], pd['recent2_retention_pct'], places=2)
        self.assertIn('B ≡ A', pd['collinearity_note'])
        pa = card['price_anchors']
        self.assertIn('drawdown_to_anchor_pct', pa)
        self.assertIn('premium_over_anchor_pct', pa)

    def test_investment_thesis_in_demo_and_http_pages(self):
        snap = json.loads((PROGRAM / 'demo_snapshot.json').read_text(encoding='utf-8'))
        first = snap['rows'][0]['demo_research']['investment_thesis']
        self.assertEqual(first['version'], it.VERSION)
        self.assertIn('core_bets', first)
        self.assertIn('stress_tests', first)
        self.assertIn('falsification_triggers', first)

        with patch.dict(os.environ, {'CAITOU_PUBLIC_SNAPSHOT': '', 'CAITOU_ENABLE_AKSHARE': '0'}):
            hosted.configure()
            with ThreadingHTTPServer(('127.0.0.1', 0), hosted.Gateway) as server:
                t = Thread(target=server.serve_forever, daemon=True)
                t.start()
                self.addCleanup(t.join, 3)
                try:
                    url = f'http://127.0.0.1:{server.server_port}'
                    opener = build_opener(ProxyHandler({}))
                    for ep in ('/', '/demo'):
                        with opener.open(url + ep, timeout=3) as resp:
                            self.assertEqual(resp.status, 200)
                            html = resp.read().decode('utf-8')
                        for tok in ('workflowBar', 'verdictCard', 'filterSummary', 'applyFiltersNow', 'renderVerdictCard', hosted.VERSION_LABEL):
                            self.assertIn(tok, html, f'{ep} missing {tok}')
                    with opener.open(url + '/api/history_list', timeout=3) as resp:
                        data = json.load(resp)
                    self.assertIn('investment_thesis', data['rows'][0]['research'])
                finally:
                    server.shutdown()

    def test_zero_xss_tokens(self):
        bad = re.compile(r'\b(innerHTML|outerHTML|document\.write|insertAdjacentHTML|eval\s*\(|new\s+Function)\b')
        for rel in ('program/simple.html', 'program/research_backtest.html', 'scripts/build_demo.py', 'program/investment_thesis.py'):
            txt = (ROOT / rel).read_text(encoding='utf-8')
            self.assertIsNone(bad.search(txt), f'unsafe token in {rel}')


if __name__ == '__main__':
    unittest.main()
