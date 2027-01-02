import unittest, tempfile, os
from datetime import date
from unittest.mock import patch
from pathlib import Path
import hosted
import public_research as pr
import ths_export as ths

class ExportTest(unittest.TestCase):
    def test_quote(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'quotes.csv'
            with patch.dict(os.environ, CAITOU_THS_CSV=str(p)):
                for enc in ['gb18030','utf-8-sig']:
                    head='代码,名称,总市值（亿元）,现价,行情时间\n'
                    line='000333,测试,12.5,15,2025-01-03 15:00:00\n'
                    p.write_bytes((head+line).encode(enc))
                    d=date(2025,1,3)
                    q=pr.market_quote('000333.SZ',d)
                    self.assertEqual((q['cap'],q['price'],q['source']),(1250000000,15,'同花顺（导入）'))
                    self.assertIsNone(ths.quote('000333.SZ',date(2025,1,15)))
                    self.assertIsNone(ths.quote('000333.SZ',date(2025,1,2)))
                    p.write_bytes((head+line+line).encode(enc))
                    self.assertIsNone(ths.quote('000333.SZ',d))
                    p.write_bytes((head.replace('（亿元）','')+line).encode(enc))
                    with patch.object(pr,'urlopen',side_effect=OSError) as mock:
                        self.assertEqual(pr.market_quote('000333.SZ',d),{})
                        self.assertTrue(mock.called)
