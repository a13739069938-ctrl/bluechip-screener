# -*- coding: utf-8 -*-
"""东方财富数据中心批量报表抓取（带磁盘缓存）。

只使用 datacenter-web.eastmoney.com 的公开接口：
    RPT_VALUEANALYSIS_DET  个股估值（总市值/PE/PB）
    RPT_LICO_FN_CPD        业绩报表（营收/净利润/ROE/毛利率/股息率）
    RPT_DMSK_FN_CASHFLOW   现金流量表摘要（经营现金流/资本开支/销售收现）
    RPT_DMSK_FN_BALANCE    资产负债表摘要（货币资金/有息负债/应收/资产负债率）
    RPT_SHAREBONUS_DET     分红送配（每股派息）
"""
import os
import time

import pandas as pd
import requests

BASE_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
RAW_DIR = os.path.join(DATA_DIR, "raw")


def _session():
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Referer": "https://data.eastmoney.com/"})
    return s


S = _session()


def _get(params, retries=4):
    """优先走系统代理，代理不可用时退回直连。"""
    last = None
    for i in range(retries):
        try:
            r = S.get(BASE_URL, params=params, timeout=30)
            return r.json()
        except requests.exceptions.ProxyError as e:
            last = e
            S.trust_env = False
        except Exception as e:  # 网络抖动
            last = e
            time.sleep(1 + i)
    raise RuntimeError("请求失败: %s" % last)


def fetch_report(report, filter_str, page_size=500, sort_columns=None, sort_types=1):
    """分页抓完整张报表。"""
    params = {
        "reportName": report,
        "columns": "ALL",
        "pageNumber": 1,
        "pageSize": page_size,
        "filter": filter_str,
        "source": "WEB",
        "client": "WEB",
    }
    if sort_columns:
        params["sortColumns"] = sort_columns
        params["sortTypes"] = sort_types
    first = _get(params)
    res = first.get("result")
    if not res or not res.get("data"):
        return pd.DataFrame()
    rows = list(res["data"])
    pages = int(res.get("pages") or 1)
    for p in range(2, pages + 1):
        params["pageNumber"] = p
        j = _get(params)
        r2 = j.get("result")
        if not r2 or not r2.get("data"):
            break
        rows.extend(r2["data"])
    return pd.DataFrame(rows)


def cached_report(report, filter_str, tag, force=False, max_age_hours=20):
    """报表落盘缓存，同一天重复运行不再抓取。"""
    os.makedirs(RAW_DIR, exist_ok=True)
    path = os.path.join(RAW_DIR, "%s.csv" % tag)
    if not force and os.path.exists(path):
        age = (time.time() - os.path.getmtime(path)) / 3600.0
        if age < max_age_hours:
            df = pd.read_csv(path, dtype={"SECURITY_CODE": str})
            if len(df):
                return df
    df = fetch_report(report, filter_str)
    if len(df):
        df.to_csv(path, index=False, encoding="utf-8-sig")
    return df


def latest_trade_date():
    """估值报表里最新交易日。"""
    j = _get({"reportName": "RPT_VALUEANALYSIS_DET", "columns": "TRADE_DATE",
              "pageNumber": 1, "pageSize": 1, "sortColumns": "TRADE_DATE",
              "sortTypes": -1, "source": "WEB", "client": "WEB"})
    res = j.get("result") or {}
    data = res.get("data") or []
    if not data:
        return None
    return str(data[0]["TRADE_DATE"])[:10]


def fetch_valuation(trade_date, force=False):
    df = cached_report("RPT_VALUEANALYSIS_DET",
                       "(TRADE_DATE='%s')" % trade_date,
                       "valuation_%s" % trade_date, force=force)
    return df


def fetch_year(report, year, tag_prefix, force=False):
    if report == "RPT_LICO_FN_CPD":
        flt = "(REPORTDATE='%s-12-31')" % year
    else:
        flt = "(REPORT_DATE='%s-12-31')" % year
    tag = "%s_%s" % (tag_prefix, year)
    return cached_report(report, flt, tag, force=force)


def fetch_kline_vol(code, days=250):
    """腾讯前复权日线，返回近一年年化波动率（%）。"""
    prefix = "sh" if code.startswith("6") else ("bj" if code.startswith(("8", "4")) else "sz")
    url = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
    try:
        r = S.get(url, params={"param": "%s%s,day,,,%d,qfq" % (prefix, code, days)},
                  timeout=20)
        js = r.json()
        node = js["data"]["%s%s" % (prefix, code)]
        bars = node.get("qfqday") or node.get("day") or []
        if len(bars) < 60:
            return None
        close = pd.Series([float(b[2]) for b in bars])
        ret = close.pct_change().dropna()
        return float(ret.std() * (252 ** 0.5) * 100)
    except Exception:
        return None
