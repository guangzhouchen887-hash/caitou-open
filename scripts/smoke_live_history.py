"""Check the public history promised for the seven audited sample companies."""

import argparse
import json
import math
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


SAMPLES = ('000333', '600519', '002032', '600036', '000651', '000858', '002415')
MIN_VERIFIED_POINTS = 20
BEIJING = timezone(timedelta(hours=8))


def fetch(base, path):
    request = Request(base + path, headers={'User-Agent': 'Caitou live history check'})
    with urlopen(request, timeout=45) as response:
        return json.load(response)


def live_status(base):
    for attempt in range(2):
        try:
            return fetch(base, '/healthz')
        except (URLError, TimeoutError) as error:
            if attempt or (isinstance(error, HTTPError) and error.code not in (502,503,504)):
                raise
            print('Health check transient failure; retrying after instance warm-up.', flush=True)
            time.sleep(8)


def check_company(base, code, today):
    result = fetch(base, f'/api/akshare_financials?code={code}&section=history')
    checked = datetime.fromisoformat(result['checked_at'])
    if checked.tzinfo is None or checked.astimezone(BEIJING).date() != today:
        raise ValueError('history was not checked today in Beijing time')
    history = result['research']['history']
    points = history['points']
    distinct_dates = {point['quote_date'] for point in points}
    calculated = [point for point in points if point.get('ratio') is not None]
    verified = [
        point for point in calculated
        if len(point.get('roe_years', ())) == 5
        and all(row.get('date_basis') == 'filing' and (row.get('source_url') or '').startswith('https://')
                for row in point['roe_years'])
    ]
    count = len(verified)
    for point in verified:
        years = point['roe_years']
        periods = [int(row['period'][:4]) for row in years]
        if (periods != list(range(periods[0],periods[0]+5))
                or any(not row['period'].endswith('-12-31') or not row['period'] < row['available_at'] < point['quote_date']
                       for row in years)):
            raise ValueError(f"{point['quote_date']}: invalid filing dates or non-consecutive years")
        roe = mean(row['roe'] for row in years)
        if (not math.isclose(point['roe'],roe,rel_tol=1e-9,abs_tol=1e-9) or roe <= 0
                or not math.isclose(point['ratio'],point['pe']/roe,rel_tol=1e-9,abs_tol=1e-9)):
            raise ValueError(f"{point['quote_date']}: history formula mismatch")
    print(f'{code}: {len(points)} PE points, {len(calculated)} calculated, {count} with cited filing ROE', flush=True)
    if (result.get('stale') or len(distinct_dates) != len(points)
            or count < MIN_VERIFIED_POINTS or count != len(calculated)
            or history['coverage']['verified_roe_points'] != count):
        raise ValueError(f'{code}: stale or insufficient filing coverage')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--site', default='https://caitou-full-web.onrender.com')
    url = parser.parse_args().site.rstrip('/')
    manifest = Path(__file__).resolve().parent.parent/'program'/'VERSION.json'
    expected = 'v'+json.loads(manifest.read_text('utf-8'))['version']
    status = live_status(url)
    label = str(status.get('version') or '').split()
    if not status.get('ok') or status.get('mode') != 'live' or label[:1] != [expected]:
        raise SystemExit(f'Expected live {expected}, received {status!r}')
    today = datetime.now(BEIJING).date()
    print(status['version'], flush=True)
    errors = []
    for code in SAMPLES:
        try:
            check_company(url, code, today)
        except (OSError, KeyError, TypeError, ValueError) as error:
            errors.append(f'{code}: {error}')
    if errors:
        raise SystemExit('\n'.join(errors))


if __name__ == '__main__':
    main()
