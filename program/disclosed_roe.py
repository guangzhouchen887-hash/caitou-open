"""Annual weighted ROE transcribed from the issuer's own reporting-year filing."""

_FILINGS = {
    '000333.SZ': (
        ('2016-12-31', '2017-03-31', 26.88, 'https://disc.static.szse.cn/disc/disk01/finalpage/2017-03-31/de0f0d93-7f68-400d-9216-b9d0adc31dc0.PDF'),
        ('2017-12-31', '2018-03-31', 25.88, 'https://static.cninfo.com.cn/finalpage/2018-03-31/1204557296.PDF#page=196'),
        ('2018-12-31', '2019-04-20', 25.66, 'https://static.cninfo.com.cn/finalpage/2019-04-20/1206062041.PDF'),
        ('2019-12-31', '2020-04-30', 26.43, 'https://disc.static.szse.cn/disc/disk02/finalpage/2020-04-30/598d347a-310a-416b-b8b6-172f29a6f974.PDF#page=8'),
        ('2020-12-31', '2021-04-30', 24.95, 'https://static.cninfo.com.cn/finalpage/2021-04-30/1209870402.PDF#page=127'),
        ('2021-12-31', '2022-04-30', 24.09, 'https://disc.static.szse.cn/disc/disk03/finalpage/2022-04-30/78bd6668-e076-4968-83a7-9c3155f4f3c2.PDF#page=9'),
        ('2022-12-31', '2023-04-29', 22.21, 'https://static.cninfo.com.cn/finalpage/2023-04-29/1216694955.PDF#page=4'),
        ('2023-12-31', '2024-03-28', 22.23, 'https://static.cninfo.com.cn/finalpage/2024-03-28/1219429369.PDF#page=4'),
        ('2024-12-31', '2025-03-29', 21.29, 'https://static.cninfo.com.cn/finalpage/2025-03-29/1222951198.PDF#page=4'),
        ('2025-12-31', '2026-03-31', 19.70, 'https://static.cninfo.com.cn/finalpage/2026-03-31/1225065145.PDF#page=276'),
    ),
}


def disclosed_roe(sec):
    return [
        dict(period=period, ann=ann, available_at=ann, roe=roe,
             source='公司原始年报披露', source_url=url)
        for period, ann, roe, url in _FILINGS.get(sec, ())
    ]
