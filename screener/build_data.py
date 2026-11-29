# -*- coding: utf-8 -*-
"""按“龟龟三因子 + 回报率估值法”的口径计算蓝筹股指标，产出 data/stocks.csv。

用法：
    python -m screener.build_data          # 增量（当天缓存复用）
    python -m screener.build_data --force  # 强制重新抓取
"""
import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from screener import eastmoney as em
else:
    from . import eastmoney as em

YEARS = [2021, 2022, 2023, 2024, 2025]
BALANCE_YEARS = [2024, 2025]
INCOME_YEARS = [2024, 2025]

# 强周期行业（产品同质化 → 价格战 → 产能出清），对应“周期性有多强”因子
CYCLICAL_KEYS = ["煤炭", "石油", "钢铁", "有色", "化学", "化纤", "橡胶", "水泥", "玻璃",
                 "航运", "养殖", "饲料", "农牧", "林业", "房地产", "普钢", "工业金属",
                 "能源金属", "小金属", "燃气", "航空机场", "航运港口"]
FIN_KEYS = ["银行", "保险", "证券", "多元金融", "金融服务"]


def num(df, col):
    if col not in df.columns:
        return pd.Series(np.nan, index=df.index)
    return pd.to_numeric(df[col], errors="coerce")


def pick(df, mapping):
    """按 {新列名: 原列名} 抽取，缺失列补 NaN。"""
    out = pd.DataFrame({"SECURITY_CODE": df["SECURITY_CODE"].astype(str)})
    for new, old in mapping.items():
        if old not in df.columns:
            out[new] = np.nan
        elif new in ("name", "industry"):
            out[new] = df[old].astype(str)
        else:
            out[new] = pd.to_numeric(df[old], errors="coerce")
    return out


def load_reports(force):
    trade_date = em.latest_trade_date()
    if not trade_date:
        raise RuntimeError("无法获取最新交易日")
    val = em.fetch_valuation(trade_date, force=force)
    val = pick(val, {"name": "SECURITY_NAME_ABBR", "industry": "BOARD_NAME",
                     "mcap": "TOTAL_MARKET_CAP", "pe": "PE_TTM", "pb": "PB_MRQ",
                     "price": "CLOSE_PRICE", "shares": "TOTAL_SHARES",
                     "board_code": "TRADE_MARKET"})
    val["mcap_yi"] = val["mcap"] / 1e8

    lico, cf, bs, inc, bonus = {}, {}, {}, {}, {}
    for y in YEARS:
        lico[y] = pick(em.fetch_year("RPT_LICO_FN_CPD", y, "lico", force),
                       {"rev": "TOTAL_OPERATE_INCOME", "np": "PARENT_NETPROFIT",
                        "roe": "WEIGHTAVG_ROE", "gm": "XSMLL", "div_yield": "ZXGXL"})
        cf[y] = pick(em.fetch_year("RPT_DMSK_FN_CASHFLOW", y, "cf", force),
                     {"ocf": "NETCASH_OPERATE", "capex": "CONSTRUCT_LONG_ASSET",
                      "sales_cash": "SALES_SERVICES"})
        bonus[y] = pick(em.fetch_year("RPT_SHAREBONUS_DET", y, "bonus", force),
                        {"div_per10": "PRETAX_BONUS_RMB"})
    for y in BALANCE_YEARS:
        bs[y] = pick(em.fetch_year("RPT_DMSK_FN_BALANCE", y, "bs", force),
                     {"cash": "MONETARYFUNDS", "short_loan": "SHORT_LOAN",
                      "long_loan": "LONG_LOAN", "bond": "BOND_PAYABLE",
                      "ar": "ACCOUNTS_RECE", "debt_ratio": "DEBT_ASSET_RATIO",
                      "equity": "TOTAL_EQUITY", "assets": "TOTAL_ASSETS"})
    for y in INCOME_YEARS:
        inc[y] = pick(em.fetch_year("RPT_DMSK_FN_INCOME", y, "inc", force),
                      {"fin_exp": "FINANCE_EXPENSE", "cost": "OPERATE_COST"})
    return trade_date, val, lico, cf, bs, inc, bonus


def series_frame(reports, col, prefix):
    """把逐年报表拼成宽表列 col_2021 .. col_2025。"""
    out = None
    for y, df in reports.items():
        s = df.groupby("SECURITY_CODE")[col].sum().rename("%s_%d" % (prefix, y))
        out = s.to_frame() if out is None else out.join(s, how="outer")
    return out


def build(force=False, with_vol=True):
    trade_date, val, lico, cf, bs, inc, bonus = load_reports(force)

    df = val.set_index("SECURITY_CODE")
    df = df[~df["name"].astype(str).str.contains("ST|退", na=False)]
    df = df[df["mcap"] > 0]

    for y in YEARS:
        for src, col, prefix in ((lico, "rev", "rev"), (lico, "np", "np"),
                                 (lico, "roe", "roe"), (lico, "gm", "gm"),
                                 (cf, "ocf", "ocf"), (cf, "capex", "capex"),
                                 (cf, "sales_cash", "sales_cash")):
            s = src[y].groupby("SECURITY_CODE")[col].first().rename("%s_%d" % (prefix, y))
            df = df.join(s, how="left")
        # 分红：同一年多次分红求和，每 10 股派息 → 每股
        d = bonus[y].groupby("SECURITY_CODE")["div_per10"].sum() / 10.0
        df = df.join(d.rename("div_%d" % y), how="left")

    bs25 = bs[2025].groupby("SECURITY_CODE").first()
    df = df.join(bs25[["cash", "short_loan", "long_loan", "bond", "ar",
                       "debt_ratio", "equity"]], how="left")
    df = df.join(inc[2025].groupby("SECURITY_CODE")[["fin_exp"]].first(), how="left")

    rev_cols = ["rev_%d" % y for y in YEARS]
    np_cols = ["np_%d" % y for y in YEARS]
    roe_cols = ["roe_%d" % y for y in YEARS]
    gm_cols = ["gm_%d" % y for y in YEARS]
    ocf_cols = ["ocf_%d" % y for y in YEARS]
    capex_cols = ["capex_%d" % y for y in YEARS]
    sc_cols = ["sales_cash_%d" % y for y in YEARS]
    div_cols = ["div_%d" % y for y in YEARS]

    rev = df[rev_cols]
    nps = df[np_cols]
    ocf = df[ocf_cols]
    capex = df[capex_cols]
    sc = df[sc_cols]
    div = df[div_cols]

    df["years_count"] = nps.notna().sum(axis=1)
    df["rev_last"] = rev[rev_cols[-1]]
    df["np_last"] = nps[np_cols[-1]]
    df["rev_yi"] = df["rev_last"] / 1e8
    df["np_yi"] = df["np_last"] / 1e8

    df["roe_avg"] = df[roe_cols].mean(axis=1)
    df["roe_min"] = df[roe_cols].min(axis=1)
    df["gm_avg"] = df[gm_cols].mean(axis=1)
    df["gm_std"] = df[gm_cols].std(axis=1)

    # 收现比：销售商品收到现金 / 营业收入（近三年）
    df["cash_ratio"] = (sc[sc_cols[-3:]].sum(axis=1) / rev[rev_cols[-3:]].sum(axis=1)).replace([np.inf, -np.inf], np.nan)
    # 应收占营收比
    df["ar_ratio"] = (df["ar"] / df["rev_last"]).replace([np.inf, -np.inf], np.nan)
    # 重复性资本开支：资本开支 / 经营现金流（近五年合计）
    df["capex_ratio"] = (capex[capex_cols].sum(axis=1) / ocf[ocf_cols].sum(axis=1)).replace([np.inf, -np.inf], np.nan)
    df["ocf_to_np"] = (ocf[ocf_cols].sum(axis=1) / nps[np_cols].sum(axis=1)).replace([np.inf, -np.inf], np.nan)

    # 分红率（每年 每股派息 × 总股本 / 归母净利润），取近五年均值与波动
    with np.errstate(divide="ignore", invalid="ignore"):
        raw = div.values * df["shares"].values[:, None] / nps.values
    payout = pd.DataFrame(raw, index=df.index, columns=div_cols)
    payout = payout.replace([np.inf, -np.inf], np.nan)
    payout = payout.where((payout >= 0) & (payout <= 2))
    df["payout_avg"] = payout.mean(axis=1)
    df["payout_std"] = payout.std(axis=1)
    df["payout_years"] = payout.notna().sum(axis=1)

    # 股息率（近一年每股派息 / 现价）
    df["div_yield"] = (df["div_%d" % YEARS[-1]] / df["price"] * 100).replace([np.inf, -np.inf], np.nan)

    # 保守净利润：近三年最小值（对应“你预测的保守未来净利润”）
    df["np_cons"] = nps[np_cols[-3:]].min(axis=1)
    df["payout_use"] = df["payout_avg"].clip(0, 1)
    df["through_yield"] = (df["np_cons"] * df["payout_use"] / df["mcap"] * 100)

    # 可支配现金结余 = 经营现金流 - 资本开支 - 融资成本
    fin_mask = df["industry"].astype(str).apply(lambda s: any(k in s for k in FIN_KEYS))
    df["net_cash"] = df[["cash"]].sum(axis=1) - df[["short_loan", "long_loan", "bond"]].sum(axis=1, min_count=1).fillna(0)
    df["net_cash_yi"] = df["net_cash"] / 1e8
    fin_cost = df["fin_exp"].clip(lower=0).fillna(0)
    df["disposable_cash"] = df["ocf_%d" % YEARS[-1]] - df["capex_%d" % YEARS[-1]] - fin_cost
    df["fcf_yield"] = (df["disposable_cash"] / df["mcap"] * 100)
    df.loc[fin_mask, "fcf_yield"] = np.nan
    df.loc[fin_mask, "cash_ratio"] = np.nan

    # 核心业务市值 = 市值 - 净现金（净现金最多抵扣五成市值，避免过度乐观）
    net_cash = df["net_cash"].fillna(0)
    deduct = net_cash.clip(lower=0, upper=0.5 * df["mcap"])
    df["core_mcap"] = df["mcap"] - deduct
    df["core_mcap_yi"] = df["core_mcap"] / 1e8
    df["np_cons_yi"] = df["np_cons"] / 1e8
    df["core_yield"] = np.where(df["core_mcap"] > 0,
                                df["np_cons"] / df["core_mcap"] * 100, np.nan)
    df.loc[fin_mask, "core_yield"] = np.nan

    # 自然增长 g1（营收 CAGR，封顶 -5%~15%）
    rev_first = rev[rev_cols[0]]
    n = (rev.notna().sum(axis=1) - 1).replace(0, np.nan)
    df["rev_cagr"] = ((df["rev_last"] / rev_first) ** (1 / n) - 1) * 100
    df["g1"] = df["rev_cagr"].clip(-5, 15)

    # 积极再投资回报 g2 = (1 - 分红率) × ROE
    df["g2"] = (1 - df["payout_use"]) * df["roe_avg"]
    # 现金回报 = 分红率 × 经营收益率
    df["cash_return"] = df["payout_use"] * df["core_yield"]
    # 回报率估值法：要求回报率 R = 现金回报 + 自然增长 + 积极再投资
    df["ret_R"] = df[["cash_return", "g1", "g2"]].sum(axis=1, min_count=2)

    # 行业属性
    ind = df["industry"].astype(str)
    df["is_cyclical"] = ind.apply(lambda s: any(k in s for k in CYCLICAL_KEYS))
    df["is_financial"] = ind.apply(lambda s: any(k in s for k in FIN_KEYS))
    df["is_mainboard"] = df.index.str[:2].isin(["60", "00"])

    # 商业模式评分（0-100）
    score = pd.Series(0.0, index=df.index)
    score += df["roe_avg"].clip(0, 30) / 30 * 28
    score += df["roe_min"].clip(0, 20) / 20 * 18
    score += df["gm_avg"].clip(0, 60) / 60 * 14
    score += ((df["cash_ratio"] - 0.7) / 0.5).clip(0, 1) * 14
    score += ((0.5 - df["capex_ratio"]) / 0.5).clip(0, 1) * 12
    score += ((0.05 - df["ar_ratio"]) / 0.05).clip(0, 1) * 8
    score += ((0.1 - df["gm_std"].fillna(0)) / 0.1).clip(0, 1) * 6
    score -= np.where(df["is_cyclical"], 15, 0)
    df["model_score"] = score.clip(0, 100)

    # 波动率（弹性）与仓位上限
    if with_vol:
        codes = df[df["mcap_yi"] >= 100].index.tolist()
        print("计算波动率：%d 只" % len(codes), flush=True)
        vols = {}
        with ThreadPoolExecutor(max_workers=8) as ex:
            for i, (c, v) in enumerate(zip(codes, ex.map(em.fetch_kline_vol, codes))):
                vols[c] = v
                if (i + 1) % 100 == 0:
                    print("  %d/%d" % (i + 1, len(codes)), flush=True)
        df["vol_1y"] = pd.Series(vols)
    else:
        df["vol_1y"] = np.nan

    df["elasticity"] = pd.cut(df["vol_1y"], [0, 25, 40, 1000],
                              labels=["低波动", "中等", "高弹性"]).astype(object)
    df.loc[df["vol_1y"].isna(), "elasticity"] = "未计算"
    pos_map = {"低波动": 8, "中等": 5, "高弹性": 3}
    df["pos_cap"] = df["elasticity"].map(pos_map)

    # 标签
    def tags(r):
        t = []
        cr = r.cash_ratio if pd.notna(r.cash_ratio) else float("nan")
        cx = r.capex_ratio if pd.notna(r.capex_ratio) else float("nan")
        dy = r.div_yield if pd.notna(r.div_yield) else float("nan")
        pa = r.payout_avg if pd.notna(r.payout_avg) else 0.0
        pe = r.pe if pd.notna(r.pe) else float("nan")
        fcf = r.fcf_yield if pd.notna(r.fcf_yield) else float("nan")
        if r.is_cyclical:
            t.append("强周期")
        if cr >= 1.05 and cx < 0.3:
            t.append("现金奶牛")
        if dy >= 3 and pa >= 0.4:
            t.append("稳定分红")
        if pe > 25 and fcf > 6:
            t.append("表面高估机会")
        if pe < 10 and cr < 0.8:
            t.append("低估值陷阱")
        if pd.notna(r.payout_std) and r.payout_std < 0.1 and (r.payout_years or 0) >= 4:
            t.append("派息稳定")
        if r.model_score >= 70 and r.ret_R >= 12:
            t.append("三因子优选")
        return ",".join(t)

    df["tags"] = df.apply(tags, axis=1)

    keep = ["name", "industry", "mcap_yi", "pe", "pb", "price", "div_yield", "payout_avg",
            "payout_std", "payout_years", "roe_avg", "roe_min", "gm_avg", "gm_std",
            "cash_ratio", "capex_ratio", "ocf_to_np", "ar_ratio", "debt_ratio",
            "net_cash_yi", "core_mcap_yi", "core_yield", "through_yield", "fcf_yield",
            "rev_yi", "np_yi", "np_cons_yi", "rev_cagr", "g1", "g2", "cash_return", "ret_R",
            "model_score", "vol_1y", "elasticity", "pos_cap", "tags",
            "is_cyclical", "is_financial", "is_mainboard", "years_count"] + \
           rev_cols + np_cols + roe_cols + div_cols

    out = df[keep].copy()
    out.index.name = "code"
    out = out.reset_index()
    out["code"] = out["code"].astype(str).str.zfill(6)

    os.makedirs(em.DATA_DIR, exist_ok=True)
    csv_path = os.path.join(em.DATA_DIR, "stocks.csv")
    out.to_csv(csv_path, index=False, encoding="utf-8-sig")
    meta = {
        "trade_date": trade_date,
        "generated_at": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total": int(len(out)),
        "years": YEARS,
        "with_vol": int(out["vol_1y"].notna().sum()),
    }
    with open(os.path.join(em.DATA_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print("完成：%s 条，交易日 %s → %s" % (len(out), trade_date, csv_path), flush=True)
    return meta


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="忽略缓存重新抓取")
    ap.add_argument("--no-vol", action="store_true", help="跳过波动率计算（更快）")
    a = ap.parse_args()
    build(force=a.force, with_vol=not a.no_vol)
