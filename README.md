# 蓝筹股策略筛选面板 · 交接说明书

一个本地运行的 A 股蓝筹筛选面板：用真实的年报数据，按「龟龟三因子 + 回报率估值法」把 5000+ 只股票算成一张可筛选的指标表。策略原文见 [STRATEGY.md](./STRATEGY.md)，AI 协作约定见 [AGENTS.md](./AGENTS.md)。

---

## 1. 30 秒跑起来

```powershell
cd bluechip-screener
pip install -r requirements.txt      # pandas / flask / requests
python -m screener.app
```

浏览器会自动打开 http://127.0.0.1:8770 （端口可用环境变量 `PORT` 改）。

Windows 也可以直接双击 `run.bat`。

> 包内已带一份数据快照 `screener/data/stocks.csv`（5384 只、估值日 2026-11-27），**不联网也能直接打开面板**。

---

## 2. 目录结构

```
bluechip-screener/
├─ README.md                  ← 本文件：安装、运行、字段、口径、扩展
├─ STRATEGY.md                ← 策略原文口径（从视频逐帧整理，含公式与来源）
├─ AGENTS.md                  ← 给接手 AI 的作业约定与坑位清单
├─ requirements.txt
├─ run.bat
└─ screener/
   ├─ app.py                  Flask 服务：页面 + /api/data、/api/refresh、/api/status
   ├─ build_data.py           指标计算与落盘（核心逻辑都在这）
   ├─ eastmoney.py            数据抓取（东财 datacenter 批量报表 + 腾讯日线），带缓存与重试
   ├─ static/index.html       单页面板（原生 HTML/CSS/JS，零外部依赖，可离线）
   └─ data/
      ├─ stocks.csv           指标快照（面板读取的就是它）
      ├─ meta.json            数据日期、生成时间、样本数
      └─ raw/                 抓取缓存（首次运行后生成，可安全删除）
```

---

## 3. 数据怎么来

只用了两个公开接口，无需 token：

| 用途 | 接口 | 关键字段 |
|---|---|---|
| 估值（市值/PE/PB/股本） | `datacenter-web.eastmoney.com` `RPT_VALUEANALYSIS_DET` | `TOTAL_MARKET_CAP` `PE_TTM` `PB_MRQ` `CLOSE_PRICE` `TOTAL_SHARES` |
| 业绩（营收/净利/ROE/毛利率/股息率） | `RPT_LICO_FN_CPD` | `TOTAL_OPERATE_INCOME` `PARENT_NETPROFIT` `WEIGHTAVG_ROE` `XSMLL` `ZXGXL` |
| 现金流（经营现金流/资本开支/销售收现） | `RPT_DMSK_FN_CASHFLOW` | `NETCASH_OPERATE` `CONSTRUCT_LONG_ASSET` `SALES_SERVICES` |
| 资产负债（货币资金/有息负债/应收/负债率） | `RPT_DMSK_FN_BALANCE` | `MONETARYFUNDS` `SHORT_LOAN` `LONG_LOAN` `BOND_PAYABLE` `ACCOUNTS_RECE` `DEBT_ASSET_RATIO` |
| 利润表（财务费用） | `RPT_DMSK_FN_INCOME` | `FINANCE_EXPENSE` |
| 分红（每股派息） | `RPT_SHAREBONUS_DET` | `PRETAX_BONUS_RMB`（每 10 股税前派息） |
| 波动率（近一年日线） | `web.ifzq.gtimg.cn` 腾讯前复权日 K | 收盘价序列 |

- 覆盖范围：沪深全 A，2021–2025 五个完整年度年报 + 最新估值快照。
- 抓取按"报表 × 年度"落盘到 `data/raw/`，**同一天内重复运行直接复用缓存**（20 小时过期）。
- 单只股票的波动率只对**总市值 ≥100 亿**的标的抓取，其余显示"—"。

### 刷新数据

面板右上角「刷新数据」→ 后台子进程执行 `python -m screener.build_data`，页面每 4 秒轮询 `/api/status`，完成后自动重载表格。

命令行方式：

```powershell
python -m screener.build_data            # 增量（当天缓存复用）
python -m screener.build_data --force    # 忽略缓存全量重抓
python -m screener.build_data --no-vol   # 跳过波动率（快很多，约 30 秒）
```

耗时参考：仅复用缓存约 20–40 秒；全量重抓约 3–5 分钟；加波动率再多 1–2 分钟（1547 只，8 线程）。

---

## 4. 字段字典（`data/stocks.csv`）

标识与行情

| 字段 | 含义 |
|---|---|
| `code` / `name` / `industry` | 代码 / 名称 / 东财行业（二级） |
| `mcap_yi` | 总市值（亿元） |
| `pe` / `pb` / `price` | PE(TTM) / PB(MRQ) / 收盘价 |

因子1 商业模式

| 字段 | 含义 |
|---|---|
| `roe_avg` / `roe_min` | 近五年加权 ROE 均值 / 最低值（%） |
| `gm_avg` / `gm_std` | 近五年毛利率均值 / 标准差 |
| `cash_ratio` | 收现比 = 近三年"销售商品提供劳务收到的现金"÷ 近三年营收 |
| `capex_ratio` | 重复性资本开支 = 近五年购建长期资产支出 ÷ 近五年经营现金流 |
| `ocf_to_np` | 近五年经营现金流合计 ÷ 近五年净利润合计 |
| `ar_ratio` | 应收账款 ÷ 最新年度营收 |
| `debt_ratio` | 资产负债率（%） |
| `model_score` | 商业模式综合评分 0–100 |

因子2 穿透回报

| 字段 | 含义 |
|---|---|
| `payout_avg` / `payout_std` / `payout_years` | 近五年分红率均值 / 标准差 / 有分红记录年数 |
| `div_yield` | 近一年每股派息 ÷ 现价（%） |
| `np_cons_yi` | 保守净利润 = 近三年归母净利润最小值（亿元） |
| `through_yield` | 穿透回报率 = `np_cons × min(分红率,1) ÷ 市值`（%） |

因子3 现金结余与估值

| 字段 | 含义 |
|---|---|
| `net_cash_yi` | 净现金 = 货币资金 −（短期借款＋长期借款＋应付债券）（亿元） |
| `fcf_yield` | (经营现金流 − 资本开支 − 财务费用) ÷ 市值（%） |
| `core_mcap_yi` | 核心业务市值 = 市值 − min(max(净现金,0), 50%×市值)（亿元） |
| `core_yield` | 经营收益率 = 保守净利润 ÷ 核心业务市值（%） |
| `cash_return` / `g1` / `g2` / `ret_R` | 现金回报 / 自然增长 / 积极再投资 / 要求回报率（%） |

仓位与其他

| 字段 | 含义 |
|---|---|
| `vol_1y` | 近一年年化波动率（%，腾讯日线，250 根） |
| `elasticity` | 低波动 / 中等 / 高弹性 / 未计算 |
| `pos_cap` | 由弹性档推出的单只仓位上限（8 / 5 / 3，%） |
| `tags` | 逗号分隔标签：三因子优选、现金奶牛、稳定分红、派息稳定、表面高估机会、低估值陷阱、强周期 |
| `is_cyclical` / `is_financial` / `is_mainboard` | 是否强周期 / 是否金融 / 是否沪深主板 |
| `years_count` | 有年报数据的年数（1–5） |
| `rev_YYYY` / `np_YYYY` / `roe_YYYY` / `div_YYYY` | 逐年营收、归母净利、加权 ROE、每股派息（画详情图用） |

### 关键口径（与 STRATEGY.md 一一对应）

```
穿透回报率 = min(np 近3年) × clip(分红率均值, 0, 1) ÷ 总市值
可支配现金结余收益率 = (ocf_2025 − capex_2025 − max(财务费用,0)) ÷ 总市值
经营收益率 = min(np 近3年) ÷ (总市值 − 净现金，净现金最多抵一半市值)
g1 = clip(营收 2021→2025 CAGR, −5%, 15%)
g2 = (1 − 分红率) × 五年平均 ROE
R  = 分红率×经营收益率 + g1 + g2
```

`model_score` 权重：ROE 均值 28 ＋ ROE 最低 18 ＋ 毛利率 14 ＋ 收现比 14 ＋ 资本开支 12 ＋ 应收 8 ＋ 毛利率波动 6 － 强周期 15，最后截断到 0–100。

---

## 5. 面板怎么用

1. 顶部 4 张卡片是可折叠的策略口径说明；下面一条是组合三步骤。
2. 左侧筛选：硬性门槛（市值/主板/周期/金融/年报年数）→ 因子1（评分、负债率）→ 因子2/3（穿透回报、现金结余、支付率）→ 估值/仓位（经营收益率、R、波动率、搜索）。
3. 右侧表格点任意列头排序；点行打开右侧抽屉，里面有单项指标分解、五年经营轨迹柱状图（绿柱营收、浅柱净利、柱顶 ROE）、仓位建议。
4. 统计区显示命中数、平均穿透回报率、平均 R、以及**行业集中度**（对应"同一风险敞口合并限仓"）。
5. 默认门槛（`static/index.html` 里的 `value` 属性）：市值 ≥100 亿、评分 ≥50、穿透回报 ≥2.5%、支付率 ≥25%、经营收益率 ≥3%、R ≥10%、负债率 ≤70%、波动率 ≤100%。当前快照命中 31 只。

### 怎么改

| 想改什么 | 改哪里 |
|---|---|
| 默认筛选门槛 | `screener/static/index.html` 左侧 `<input id="...">` 的 `value`（`mcapMin` `scoreMin` `throughMin` `payoutMin` `coreMin` `retMin` `volMax` `debtMax` `minYears`）；改 HTML 后刷新页面即生效，无需重启 |
| 加减筛选条件 | 同上（加 DOM）＋ `applyFilters()` 加一行判断 |
| 指标算法 | `screener/build_data.py` 里对应 `df["xxx"] = ...` |
| 强周期行业名单 | `build_data.py` 顶部 `CYCLICAL_KEYS` / `FIN_KEYS` |
| 波动率覆盖范围 | `build_data.py` 中 `df["mcap_yi"] >= 100` |
| 评分权重 | `build_data.py` 的 `score += ...` 七行 |
| 表格列 | `static/index.html` 顶部 `COLS` 数组（`fmt` 决定渲染方式） |
| 端口 | 环境变量 `PORT`，默认 8770 |

---

## 6. 常见问题

**① 抓取报 `ProxyError / RemoteDisconnected`**
`eastmoney.py` 的 `_get()` 会先走系统代理，失败后自动切直连（`trust_env=False`）重试。若公司网络强制代理仍失败，可临时设置 `NO_PROXY=*`。

**② `push2.eastmoney.com` 相关代码不要用**
该域名在本机被重置（连接被意外关闭），所以行情/市值全部改走 `datacenter-web` 与腾讯。不要"优化"回去。

**③ 报表返回「列不存在」**
东财不同报表的日期字段名不同：`RPT_LICO_FN_CPD` 用 `REPORTDATE`，其余用 `REPORT_DATE`。写错就是 9501 错误。

**④ 某只股票指标是空的**
- 金融股（银行/保险/证券）：现金流与应收口径不适用，`cash_ratio` `core_yield` `fcf_yield` 被主动置空；
- 市值 <100 亿：没有抓波动率，`vol_1y` 为空；
- 新股/退市：`years_count` <4 会被默认门槛过滤。

**⑤ 分红率出现 >100%**
特别分红或一次性派息所致。`through_yield` 里已截断到 100%，但 `payout_avg` 原值保留，方便你人工识别。

**⑥ 数据过期**
`meta.json` 里有 `trade_date` 与 `generated_at`，页面顶部也会显示。点「刷新数据」即可更新。

---

## 7. 自检清单（接手后先跑一遍）

```powershell
# 1) 指标表能算出来
python -m screener.build_data --no-vol
# 2) 服务能起
python -m screener.app
# 3) 接口有数据（另开一个终端）
curl.exe http://127.0.0.1:8770/api/data
# 4) 页面能渲染：浏览器打开 http://127.0.0.1:8770 ，确认表格有行、点行能开抽屉、改筛选条件命中数会变
```

预期：第 1 步输出「完成：5xxx 条，交易日 YYYY-MM-DD」；第 3 步返回含 `meta` 与 `rows` 的 JSON；第 4 步默认门槛命中 30 只上下。

---

## 8. 免责

数据来自公开接口，口径为自建近似（保守净利润、分红率、净现金抵扣均有简化），非经常性损益未结构化识别。本工具仅用于研究，不构成任何投资建议。
