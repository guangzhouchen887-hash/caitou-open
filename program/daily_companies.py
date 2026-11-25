"""公开版轮换目录，仅含公司简称及证券代码。"""
from datetime import datetime, timedelta, timezone
from random import Random

LIMIT = 20
CATALOG = dict(line.split(maxsplit=1) for line in """
000001 平安银行
000002 万科A
000063 中兴通讯
000100 TCL科技
000333 美的集团
000338 潍柴动力
000425 徐工机械
000538 云南白药
000568 泸州老窖
000651 格力电器
000661 长春高新
000725 京东方A
000858 五粮液
000895 双汇发展
002032 苏泊尔
002050 三花智控
002142 宁波银行
002230 科大讯飞
002304 洋河股份
002352 顺丰控股
002415 海康威视
002594 比亚迪
002714 牧原股份
300014 亿纬锂能
300015 爱尔眼科
300059 东方财富
300124 汇川技术
300308 中际旭创
300750 宁德时代
600009 上海机场
600036 招商银行
600104 上汽集团
600276 恒瑞医药
600309 万华化学
600436 片仔癀
600519 贵州茅台
600585 海螺水泥
600660 福耀玻璃
600690 海尔智家
600809 山西汾酒
600873 梅花生物
600887 伊利股份
600900 长江电力
601012 隆基绿能
601088 中国神华
601318 中国平安
601398 工商银行
601857 中国石油
601888 中国中免
601899 紫金矿业
603288 海天味业
603444 吉比特
603501 豪威集团
603899 晨光股份
688012 中微公司
688111 金山办公
688981 中芯国际
""".strip().splitlines())


def beijing_day():
    return datetime.now(timezone(timedelta(hours=8))).date()


def rotate(codes, day, limit=LIMIT):
    ordered = sorted(set(codes))
    if len(ordered) <= limit:
        return ordered
    Random('caitou-daily-companies').shuffle(ordered)
    start = day.toordinal() * limit % len(ordered)
    return (ordered + ordered)[start:start + limit]
