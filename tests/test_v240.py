import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import hosted
from request_budget import Limited

ROOT = Path(__file__).resolve().parent.parent


class ResearchPoolTests(unittest.TestCase):
    def test_stale_cache_during_rate_limit(self):
        sd = hosted.simple_data
        old = {'checked_at':'2025-01-01T10:00:00+08:00', 'rows':[{'period':'2024-12-31'}]}
        with (patch.dict(os.environ, CAITOU_AKSHARE='1'),
              patch.object(sd, 'snapshot_metadata', return_value={}),
              patch.object(sd, 'cached_research', return_value=old) as cache,
              patch.object(sd, 'query', side_effect=Limited(13)) as query):
            data = sd.online('000333', cache_only=True)
            query.assert_not_called()
            self.assertTrue(data['stale'])
            data = sd.online('000333', prefer_cache=True)
            self.assertTrue(data['cached'] and data['stale'])
            self.assertEqual(data['retry_after'], 13)
            self.assertNotIn('retry_after', old)
            cache.return_value = None
            with self.assertRaises(Limited):
                sd.online('000333')

    def test_both_entrypoints_contain_pool_and_sources(self):
        for page in (hosted.render_page(), (ROOT/'index.html').read_text('utf8')):
            for marker in ['id="poolFile"', 'function evidenceStrip(', 'function readPoolCSV(', 'id="poolLimits"']:
                self.assertIn(marker, page)
            for marker in ['__POOL_JS__','__QUERY_JS__','innerHTML','insertAdjacentHTML']:
                self.assertNotIn(marker, page)

    def test_packaging_and_documentation(self):
        meta = json.loads((ROOT/'program/VERSION.json').read_text('utf8'))
        self.assertIn('当前程序版本 **v'+meta['version']+'**', (ROOT/'README.md').read_text('utf8'))
        for script in ('pool.js','query.js'):
            self.assertIn('!program/'+script,(ROOT/'.dockerignore').read_text('utf8').splitlines())
        self.assertIn('hosted.py', (ROOT/'启动菜投.cmd').read_text('utf8'))
