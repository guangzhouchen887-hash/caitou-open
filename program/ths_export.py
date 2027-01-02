"""读取同花顺自选股行情导出，金额单位必须显式提供。"""
import csv
import io
import math
import os
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

TZ = timezone(timedelta(hours=8))


def positive(raw):
    value = float(raw.strip().replace(',', ''))
    if not math.isfinite(value) or value <= 0:
        raise ValueError('invalid number')
    return value


@lru_cache(maxsize=1)
def read_snapshot(path, modified, size):
    if not 0 < size <= 8 * 1024 * 1024:
        return {}
    with path.open('rb') as source:
        raw = source.read(size + 1)
    if len(raw) != size:
        return {}
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = raw.decode('gb18030')
    reader = csv.DictReader(io.StringIO(text), delimiter='\t' if '\t' in text.splitlines()[0] else ',')
    reader.fieldnames = [h.strip().replace('（','(').replace('）',')') for h in reader.fieldnames]
    if len(set(reader.fieldnames)) != len(reader.fieldnames):
        return {}
    out = {}
    for row in reader:
        code = (row.get('代码') or row.get('证券代码') or '').strip().lstrip("'")
        if not re.fullmatch('[036][0-9]{5}', code):
            continue
        if code in out:
            out[code] = None
            continue
        out[code] = None
        try:
            stamp = datetime.strptime((row.get('行情时间') or row.get('更新时间') or '').strip(),
                                      '%Y-%m-%d %H:%M:%S').replace(tzinfo=TZ)
            price = positive(row.get('现价') or row.get('最新价') or '')
            cap = row.get('总市值(元)') or row.get('总市值(亿元)') or row.get('总市值') or ''
            if row.get('总市值(元)'):
                total = positive(cap)
            elif row.get('总市值(亿元)'):
                total = positive(cap)*1e8
            else:
                match = re.fullmatch(r'([0-9,.]+)(万亿|亿|万|元)元?',cap.strip())
                if not match:
                    continue
                total = positive(match[1])*{'万亿':1e12,'亿':1e8,'万':1e4,'元':1}[match[2]]
            if math.isfinite(total):
                out[code] = (total, stamp, row.get('所属行业'), '同花顺（导入）',
                             row.get('名称') or row.get('证券简称'), price)
        except (ValueError, OverflowError):
            continue
    return out


def quote(sec, today):
    filename = os.getenv('CAITOU_THS_CSV')
    if not filename or not re.fullmatch(r'(?:6\d{5}\.SH|[03]\d{5}\.SZ)',sec):
        return None
    try:
        path = Path(filename)
        if not path.is_absolute() or not path.is_file():
            return None
        stat = path.stat()
        item = read_snapshot(path, stat.st_mtime_ns, stat.st_size).get(sec[:6])
        if item and item[1].weekday()<5 and 0 <= (today-item[1].date()).days <= 7 and item[1] <= datetime.now(TZ):
            return item
    except (OSError, ValueError, csv.Error, IndexError, TypeError):
        return None
