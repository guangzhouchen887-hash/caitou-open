"""公开版使用的TTM累计利润拼接。"""
from math import isfinite

def trailing_value(reports, period, field):
    if not isinstance(period, str) or len(period) != 10 or period[5:] not in ('03-31','06-30','09-30','12-31'):
        return None
    year = int(period[:4])
    periods = [period]
    if not period.endswith('12-31'):
        periods += [f'{year-1}-12-31', f'{year-1}{period[4:]}']
    values = [reports.get(p, {}).get(field) for p in periods]
    if not all(isinstance(v,(int,float)) and not isinstance(v,bool) and isfinite(v) for v in values):
        return None
    return values[0] if len(values) == 1 else values[0] + values[1] - values[2]
