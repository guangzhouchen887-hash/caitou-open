"""Check the public history promised for the four audited sample companies."""

import argparse
import json
from urllib.request import Request, urlopen


SAMPLES = ('000333', '600519', '002032', '600036')
MIN_VERIFIED_POINTS = 20


def fetch(base, path):
    request = Request(base + path, headers={'User-Agent': 'Caitou live history check'})
    with urlopen(request, timeout=45) as response:
        return json.load(response)


def check_company(base, code):
    result = fetch(base, f'/api/akshare_financials?code={code}&section=history')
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
    print(f'{code}: {len(points)} PE points, {len(calculated)} calculated, {count} with cited filing ROE', flush=True)
    if (result.get('stale') or len(distinct_dates) != len(points)
            or count < MIN_VERIFIED_POINTS or count != len(calculated)
            or history['coverage']['verified_roe_points'] != count):
        raise ValueError(f'{code}: stale or insufficient filing coverage')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--site', default='https://caitou-full-web.onrender.com')
    url = parser.parse_args().site.rstrip('/')
    status = fetch(url, '/healthz')
    if not status.get('ok') or status.get('mode') != 'live' or not status.get('version'):
        raise SystemExit(f'Expected live public mode with a version: {status!r}')
    print(status['version'], flush=True)
    errors = []
    for code in SAMPLES:
        try:
            check_company(url, code)
        except (OSError, KeyError, TypeError, ValueError) as error:
            errors.append(f'{code}: {error}')
    if errors:
        raise SystemExit('\n'.join(errors))


if __name__ == '__main__':
    main()
