import io
import json
from pathlib import Path
import unittest

from scripts import fetch_roe_candidates as frc

ROOT = Path(__file__).resolve().parent.parent


class FetchRoeCandidatesTests(unittest.TestCase):
    def test_is_annual_report_title_filters_noise(self):
        self.assertTrue(frc.is_annual_report_title('2024年年度报告'))
        self.assertTrue(frc.is_annual_report_title('贵州茅台：2023年年度报告'))
        self.assertTrue(frc.is_annual_report_title('2022年度报告'))
        for noisy in (
            '2024年年度报告摘要',
            '2024年年度报告（英文版）',
            '关于2024年年度报告更正公告',
            '2024年半年度报告',
            '2024年第一季度报告',
            '2024年年度报告（修订版）',
            '2024年度内部控制审计报告',
            '2024年度ESG报告',
        ):
            self.assertFalse(frc.is_annual_report_title(noisy), noisy)

    def test_infer_report_year_and_exchange(self):
        self.assertEqual(frc.infer_report_year('2025年年度报告'), 2025)
        self.assertIsNone(frc.infer_report_year('无年份标题'))
        self.assertEqual(frc.infer_exchange('600887'), 'SH')
        self.assertEqual(frc.infer_exchange('688981'), 'SH')
        self.assertEqual(frc.infer_exchange('002594'), 'SZ')
        self.assertEqual(frc.infer_exchange('300750'), 'SZ')
        with self.assertRaises(ValueError):
            frc.infer_exchange('12345')

    def test_build_candidate_entry_leaves_roe_null(self):
        entry = frc.build_candidate_entry(
            '600887', 'SH', '2024年年度报告',
            1745884800000, 'finalpage/2025-04-29/123456.PDF',
        )
        self.assertEqual(entry['period'], '2024-12-31')
        self.assertIsNone(entry['roe'])
        self.assertEqual(entry['status'], 'TODO_VERIFY_FROM_PDF')
        self.assertEqual(entry['date_basis'], 'filing')
        self.assertEqual(entry['source_url'], 'https://static.cninfo.com.cn/finalpage/2025-04-29/123456.PDF')
        self.assertFalse(entry['conflict'])

    def test_preset_disjoint_from_existing_catalog(self):
        catalog = json.loads((ROOT / 'disclosed_roe_catalog.json').read_text('utf-8'))
        existing = set(catalog['companies'].keys())
        preset_keys = {f'{code}.{exch}' for code, exch, _ in frc.HS300_TOP_CANDIDATES}
        self.assertEqual(len(preset_keys), 20)
        self.assertTrue(existing.isdisjoint(preset_keys), existing & preset_keys)

    def test_query_cninfo_annual_reports_deduplicates_earliest(self):
        payload = {
            'announcements': [
                {
                    'announcementTitle': '<em>2023年年度报告</em>',
                    'announcementTime': 1714348800000,  # 2024-04-29
                    'adjunctUrl': 'finalpage/2024-04-29/early.PDF',
                },
                {
                    'announcementTitle': '2023年年度报告摘要',
                    'announcementTime': 1714348800000,
                    'adjunctUrl': 'finalpage/2024-04-29/summary.PDF',
                },
                {
                    'announcementTitle': '2023年年度报告',
                    'announcementTime': 1714521600000,  # 2024-05-01 (later)
                    'adjunctUrl': 'finalpage/2024-05-01/later.PDF',
                },
            ]
        }

        class FakeResp(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *args): return False

        rows = frc.query_cninfo_annual_reports(
            '600887', 2020, 2025,
            opener=lambda req, timeout=20: FakeResp(json.dumps(payload).encode('utf-8')),
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['period'], '2023-12-31')
        self.assertTrue(rows[0]['source_url'].endswith('early.PDF'))
        self.assertIsNone(rows[0]['roe'])
