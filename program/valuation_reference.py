"""两版共用的研究参考计算。金额均为元，回报率均为百分数。"""

from math import isfinite
from statistics import median


def number(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and isfinite(value)


def annual_roe_reference(annual_periods, values):
    """values 按年报期末日索引，只给连续五年计算中位数。"""
    if not annual_periods:
        return {'annual_period': None, 'annual_roe': None, 'median_roe': None, 'median_periods': []}
    last = max(annual_periods)
    year = int(last[:4])
    periods = [f'{y}-12-31' for y in range(year - 4, year + 1)]
    annual = values.get(last)
    series = [values.get(period) for period in periods]
    return {'annual_period': last, 'annual_roe': annual if number(annual) else None,
            'median_roe': median(series) if all(map(number, series)) else None, 'median_periods': periods}


def scenario_returns(market_cap, annual_profit, cash_dividend, median_roe):
    """以同财年的归母利润和实派现金匹配分红率。"""
    result = {'historical': None, 'assumed': None, 'assumed_reinvestment_roe': 6.0}
    if not number(market_cap) or market_cap <= 0:
        return {**result, 'reason': '缺少有效市值'}
    if not number(annual_profit) or annual_profit <= 0:
        return {**result, 'reason': '同财年归母净利润缺失或非正'}
    if not number(cash_dividend) or cash_dividend < 0:
        return {**result, 'reason': '缺少同财年经确认的完整现金分红'}
    if cash_dividend > annual_profit:
        return {**result, 'reason': '现金分红超过当年归母净利润，留存增长假设不适用'}
    payout = cash_dividend / annual_profit
    dividend_yield = cash_dividend / market_cap * 100
    retention = 1 - payout
    historical = dividend_yield + retention * median_roe if number(median_roe) else None
    return {**result, 'historical': historical, 'assumed': dividend_yield + retention * 6.0,
            'dividend_yield': dividend_yield, 'retention_rate': retention * 100,
            'market_cap': market_cap, 'annual_profit': annual_profit, 'cash_dividend': cash_dividend,
            'reason': '缺少连续五年年报 ROE，历史中位数情景暂不可估' if historical is None else ''}


def incremental_equity_return(start_period, end_period, start_profit, end_profit,
                              start_parent_equity, end_parent_equity):
    """三年扣非归母利润差除以归母净资产差。保留原值，即使回报率不适用。"""
    delta_profit = end_profit - start_profit if all(map(number, (start_profit, end_profit))) else None
    delta_equity = (end_parent_equity - start_parent_equity
                    if all(map(number, (start_parent_equity, end_parent_equity))) else None)
    result = {'start_period': start_period, 'end_period': end_period, 'value': None,
              'span': f'{start_period[:4]}–{end_period[:4]}',
              'start_profit': start_profit, 'end_profit': end_profit, 'delta_profit': delta_profit,
              'start_parent_equity': start_parent_equity, 'end_parent_equity': end_parent_equity,
              'delta_parent_equity': delta_equity, 'equity_basis': '归母净资产'}
    if delta_profit is None or delta_equity is None:
        return {**result, 'status': 'missing', 'reason': '缺少两端扣非归母净利润或归母净资产原值'}
    if min(start_parent_equity, end_parent_equity) <= 0 or delta_equity <= max(1e6, start_parent_equity * 0.05):
        return {**result, 'status': 'not_applicable', 'reason': '归母净资产非正，或三年净资产增量过小或收缩'}
    value = round(delta_profit / delta_equity * 100, 2)
    return {**result, 'value': value, 'status': 'observed', 'reason': f'Δ扣非归母净利润 ÷ Δ归母净资产 = {value:.2f}%'}
