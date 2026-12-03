"""Validate the reviewed data catalog and check parity with the live-format module."""
import json
import math
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from program.disclosed_roe import _COMPARATIVES, _FILINGS, disclosed_roe

CATALOG = Path(__file__).with_name('disclosed_roe_catalog.json')
FIELDS = {'period', 'ann', 'available_at', 'roe', 'source', 'date_basis', 'source_url', 'conflict'}


def iso(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise ValueError('Expected an ISO disclosure date')
    return date.fromisoformat(value)


def validate(catalog):
    if set(catalog) != {'schema_version', 'companies'} or catalog['schema_version'] != 1:
        raise ValueError('Unsupported ROE catalog schema')
    for code, rows in catalog['companies'].items():
        if not re.fullmatch(r'\d{6}\.(?:SH|SZ|BJ)', code) or not rows:
            raise ValueError(f'{code}: missing company records')
        versions = set()
        for row in rows:
            if set(row) != FIELDS:
                raise ValueError(f'{code}: invalid fields')
            period, available = iso(row['period']), iso(row['available_at'])
            ann = iso(row['ann']) if row['ann'] is not None else None
            url = urlsplit(row['source_url'] or '')
            if (period.month, period.day) != (12, 31) or available <= period or (ann and not period < ann <= available):
                raise ValueError(f'{code}: invalid disclosure chronology')
            if url.scheme != 'https' or not url.hostname or not url.path or url.username is not None:
                raise ValueError(f'{code}: missing disclosure URL')
            if row['date_basis'] != 'filing' or not row['source'] or type(row['conflict']) is not bool:
                raise ValueError(f'{code}: missing provenance or conflict status')
            value = row['roe']
            if row['conflict']:
                if value is not None:
                    raise ValueError(f'{code}: conflicting version must have blank ROE')
            elif type(value) not in (float, int) or not math.isfinite(value):
                raise ValueError(f'{code}: invalid ROE')
            key = (period, available)
            if key in versions:
                raise ValueError(f'{code}: duplicate annual disclosure version')
            versions.add(key)
    return catalog['companies']


def check_catalog():
    companies = validate(json.loads(CATALOG.read_text(encoding='utf-8')))
    if set(companies) != set(_FILINGS) | set(_COMPARATIVES):
        raise ValueError('Catalog and runtime cover different companies')
    for code, rows in companies.items():
        if any(row['conflict'] for row in rows) or [
            {key: value for key, value in row.items() if key != 'conflict'} for row in rows
        ] != disclosed_roe(code):
            raise ValueError(f'{code}: catalog differs from the deployed-format review data')
    return sum(map(len, companies.values()))


if __name__ == '__main__':
    print(f'Validated {check_catalog()} annual ROE disclosure versions')
