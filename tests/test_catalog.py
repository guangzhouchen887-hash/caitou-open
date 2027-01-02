from pathlib import Path
import unittest
from program.disclosed_roe import disclosed_roe, latest_citations, validate

class CatalogTests(unittest.TestCase):
    def test_independent_rows_and_latest_original(self):
        sec = '000858.SZ'
        rows = disclosed_roe(sec)
        latest = max((r for r in rows if r['ann']==r['available_at']), key=lambda r:r['period'])
        self.assertEqual(latest_citations()['000858']['url'], latest['source_url'])
        rows[0].clear()
        self.assertIn('roe', disclosed_roe(sec)[0])
        self.assertEqual(disclosed_roe('unknown'), [])

    def test_invalid_public_records(self):
        sec = '000651.SZ'
        first = dict(disclosed_roe(sec)[0], conflict=False)
        for changes in [dict(conflict=True,roe=None),dict(available_at=first['period']),
                        dict(roe=float('nan')),dict(source_url='http://example.org'),{}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate({'schema_version':1,'companies':{sec:[dict(first,**changes)] if changes else [first,first]}})

    def test_container_includes_catalog(self):
        root = Path(__file__).resolve().parent.parent
        self.assertIn('!disclosed_roe_catalog.json',(root/'.dockerignore').read_text().splitlines())
        self.assertIn('disclosed_roe_catalog.json',(root/'Dockerfile').read_text())
