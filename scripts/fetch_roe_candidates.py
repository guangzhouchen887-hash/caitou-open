"""Semi-automated CNINFO annual report candidate fetcher for disclosed_roe_catalog.json.

IMPORTANT: This script NEVER guesses or fabricates ROE numbers. It only collects
official announcement dates and CNINFO PDF URLs with ``roe: null`` and
``status: "TODO_VERIFY_FROM_PDF"`` so a human contributor can verify each figure
from the official PDF before appending to ``disclosed_roe_catalog.json``.
"""

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BEIJING = timezone(timedelta(hours=8))
CNINFO_QUERY_URL = 'https://www.cninfo.com.cn/new/hisAnnouncement/query'
CNINFO_PDF_BASE = 'https://static.cninfo.com.cn/'

# Curated 20 high-interest CSI 300 companies outside the 7 already audited
# (000333, 600519, 002032, 600036, 000651, 000858, 002415).
HS300_TOP_CANDIDATES = (
    ('600900', 'SH', '长江电力'),
    ('600887', 'SH', '伊利股份'),
    ('601318', 'SH', '中国平安'),
    ('600276', 'SH', '恒瑞医药'),
    ('600030', 'SH', '中信证券'),
    ('601088', 'SH', '中国神华'),
    ('600309', 'SH', '万华化学'),
    ('601888', 'SH', '中国中免'),
    ('603288', 'SH', '海天味业'),
    ('600809', 'SH', '山西汾酒'),
    ('601899', 'SH', '紫金矿业'),
    ('600690', 'SH', '海尔智家'),
    ('002594', 'SZ', '比亚迪'),
    ('000568', 'SZ', '泸州老窖'),
    ('002304', 'SZ', '洋河股份'),
    ('002142', 'SZ', '宁波银行'),
    ('000001', 'SZ', '平安银行'),
    ('300750', 'SZ', '宁德时代'),
    ('300760', 'SZ', '迈瑞医疗'),
    ('002352', 'SZ', '顺丰控股'),
)

EXCLUDED_TITLE_KEYWORDS = (
    '摘要', '英文', '取消', '关于', '提示性', '更正', '补充',
    '半年度', '季度', '社会责任', 'ESG', '审计报告', '内部控制',
    '修订', '延期', '回复', '问询', '说明',
)


def infer_exchange(code):
    """Return 'SH' or 'SZ' for a 6-digit A-share code."""
    text = str(code or '').strip()
    if not re.fullmatch(r'\d{6}', text):
        raise ValueError(f'Invalid 6-digit A-share code: {code!r}')
    return 'SH' if text.startswith(('60', '68', '90')) else 'SZ'


def is_annual_report_title(title):
    """Return True only for official Chinese full annual report titles."""
    text = re.sub(r'\s+', '', str(title or ''))
    if not text or '年度报告' not in text:
        return False
    if not re.search(r'(?:20\d{2})年年度报告|(?<!\d)(?:20\d{2})年度报告', text):
        return False
    return not any(bad in text for bad in EXCLUDED_TITLE_KEYWORDS)


def infer_report_year(title):
    """Extract the 4-digit reporting year from an annual report title."""
    text = re.sub(r'\s+', '', str(title or ''))
    match = re.search(r'(20[1-3]\d)年?年度报告', text)
    if not match:
        return None
    year = int(match.group(1))
    return year if 2010 <= year <= 2035 else None


def build_candidate_entry(code, exchange, title, announcement_time_ms, adjunct_url):
    """Build a schema-compatible candidate entry (with roe left null for human verification)."""
    year = infer_report_year(title)
    if year is None:
        return None
    ts_sec = float(announcement_time_ms) / 1000.0
    ann_day = datetime.fromtimestamp(ts_sec, tz=BEIJING).date().isoformat()
    clean_url = str(adjunct_url or '').lstrip('/')
    if not clean_url:
        return None
    return {
        'period': f'{year}-12-31',
        'ann': ann_day,
        'available_at': ann_day,
        'roe': None,
        'date_basis': 'filing',
        'source': '公司原始年报披露',
        'source_url': CNINFO_PDF_BASE + clean_url,
        'conflict': False,
        'title': str(title or '').strip(),
        'status': 'TODO_VERIFY_FROM_PDF',
    }


def query_cninfo_annual_reports(code, start_year=2016, end_year=2025, opener=urlopen):
    """Query CNINFO for official annual report PDFs and deduplicate by report period."""
    exchange = infer_exchange(code)
    column = 'sse' if exchange == 'SH' else 'szse'
    payload = urlencode({
        'pageNum': 1,
        'pageSize': 50,
        'column': column,
        'tabName': 'fulltext',
        'stock': str(code),
        'category': 'category_ndbg_szsh',
        'searchkey': '',
        'secid': '',
        'sortName': '',
        'sortType': '',
        'isHLtitle': 'true',
    }).encode('utf-8')
    req = Request(
        CNINFO_QUERY_URL,
        data=payload,
        headers={
            'User-Agent': 'Mozilla/5.0 (Caitou ROE candidate helper)',
            'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
        },
        method='POST',
    )
    with opener(req, timeout=20) as resp:
        raw = json.load(resp)
    by_period = {}
    for item in raw.get('announcements') or []:
        title = re.sub(r'<[^>]+>', '', str(item.get('announcementTitle') or ''))
        if not is_annual_report_title(title):
            continue
        year = infer_report_year(title)
        if year is None or not (start_year <= year <= end_year):
            continue
        entry = build_candidate_entry(
            code, exchange, title,
            item.get('announcementTime') or 0,
            item.get('adjunctUrl') or '',
        )
        if not entry:
            continue
        period = entry['period']
        # Keep the earliest official filing per period as the initial disclosure record.
        prev = by_period.get(period)
        if prev is None or entry['ann'] < prev['ann']:
            by_period[period] = entry
    return [by_period[p] for p in sorted(by_period)]


def main(argv=None):
    parser = argparse.ArgumentParser(description='Fetch CNINFO annual report candidate metadata (roe left null).')
    parser.add_argument('codes', nargs='*', help='6-digit A-share stock codes')
    parser.add_argument('--preset', choices=('hs300-top',), help='Use curated preset stock list')
    parser.add_argument('--list-preset', action='store_true', help='List preset stocks and exit without network calls')
    parser.add_argument('--years', nargs=2, type=int, default=(2016, 2025), metavar=('START', 'END'))
    parser.add_argument('--out', type=Path, help='Output JSON file path')
    args = parser.parse_args(argv)

    if args.list_preset:
        for code, exch, name in HS300_TOP_CANDIDATES:
            print(f'{code}.{exch}\t{name}')
        return 0

    targets = list(args.codes)
    if args.preset == 'hs300-top':
        targets.extend(code for code, _, _ in HS300_TOP_CANDIDATES)
    targets = list(dict.fromkeys(targets))
    if not targets:
        parser.error('Provide at least one stock code or --preset hs300-top')

    start_year, end_year = args.years
    result = {'schema_version': 1, 'status': 'CANDIDATES_ONLY_VERIFY_PDF', 'companies': {}}
    for code in targets:
        exch = infer_exchange(code)
        result['companies'][f'{code}.{exch}'] = query_cninfo_annual_reports(code, start_year, end_year)

    text = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.out:
        args.out.write_text(text, encoding='utf-8')
        print(f'Wrote candidates for {len(targets)} companies to {args.out}')
    else:
        print(text, end='')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
