# AGENTS.md — 给接手 AI 的作业约定

你在维护一个**本地 A 股蓝筹筛选面板**。先读 [STRATEGY.md](./STRATEGY.md)（方法是什么）和 [README.md](./README.md)（工程长什么样），再动手。

## 1. 这个项目在做什么

用公开年报数据把沪深 5000+ 只股票算成一张指标表，按「龟龟三因子（商业模式 / 穿透回报率 / 可支配现金结余）＋ 回报率估值法」筛选蓝筹，并给出弹性差仓位上限。输出是一个本地 Flask 页面。

代码只有 4 个文件，**没有前端构建、没有数据库、没有第三方行情 SDK**：

```
screener/app.py           Flask：/、/api/data、/api/refresh、/api/status
screener/build_data.py    唯一计算逻辑：抓报表 → 算指标 → 写 data/stocks.csv
screener/eastmoney.py     HTTP：东财 datacenter + 腾讯日线，带缓存/重试
screener/static/index.html 单页面板（原生 JS，筛选与渲染都在这里）
```

数据流：`eastmoney.fetch_*()` → `build_data.build()` → `data/stocks.csv` → `app.py` 读 CSV → `/api/data` → `index.html` 渲染。

## 2. 环境与命令

- Python 3.9+，依赖 `pandas`、`flask`、`requests`（见 requirements.txt）；Windows PowerShell 环境。
- 重建指标：`python -m screener.build_data`（`--force` 全量重抓，`--no-vol` 跳过波动率）
- 启动：`python -m screener.app`（默认 8770，`PORT` 可改）；`run.bat` 同理。
- 验证接口：`curl.exe http://127.0.0.1:8770/api/data`

## 3. 改动前必须知道的坑

1. **不要使用 `push2.eastmoney.com`**。本机该域名会被重置（`RemoteDisconnected`），行情/市值一律走 `datacenter-web.eastmoney.com` 的 `RPT_VALUEANALYSIS_DET` 或腾讯 `qt.gtimg.cn` / `web.ifzq.gtimg.cn`。
2. **报表日期字段名不一致**：`RPT_LICO_FN_CPD` 用 `REPORTDATE`，`RPT_DMSK_FN_*` / `RPT_SHAREBONUS_DET` 用 `REPORT_DATE`。写错返回 `9501 列不存在`。
3. **代理**：`_get()` 先走系统代理，遇到 `ProxyError` 会自动 `trust_env=False` 重试。不要把这段"容错"删掉，也不要在沙箱里禁用网络。
4. **缓存**：`screener/data/raw/*.csv` 是抓取缓存，20 小时内复用。改字段映射后要么传 `--force`，要么手动删对应缓存，否则会读到旧列。
5. **B 站视频不要再抓一遍**。当时未登录状态下没有字幕/AI 总结，是靠下载低码流 + 抽帧读 PPT 得到的口径，结论已固化在 STRATEGY.md。重新抓收益极低。
6. **金融股口径不适用**：银行/保险/证券的 `cash_ratio`、`core_yield`、`fcf_yield` 被主动置空，默认门槛也剔除了它们。不要"补全"这些值，会得到误导性结果。
7. **不要为了好看改口径**。`through_yield`、`core_yield`、`ret_R` 的每个简化都在 STRATEGY.md 写明了理由（保守净利润取三年最低、净现金最多抵五成市值、g1 截断在 −5%~15%）。要改先改文档并说明影响。

## 4. 常见任务的标准做法

**加一个筛选条件**
1. `index.html` 左侧面板加 `input`（给唯一 id）；
2. `applyFilters()` 里加一行 `if (...) return false;`，缺失值按"不通过"处理保持一致性；
3. `bindLabels()` 的 `pairs` 里登记（如果是数值联动显示）；
4. 刷新页面验证：命中数应随输入变化，且控制台无报错。

**加一个指标**
1. `build_data.py` 里算出 `df["new_field"]`，加入 `keep` 列表；
2. 需要新报表字段就在 `load_reports()` 的 `pick(...)` 映射里加；
3. `README.md` 字段字典补一行，`index.html` 的 `COLS` 加列（`fmt` 记得在 `cell()` 里实现）；
4. 用 `--no-vol` 重跑，检查 `stocks.csv` 里该列非空比例是否合理。

**调整门槛默认值**：只改 `index.html` 输入框的 `value`，不要在后端加默认值逻辑（前后端两处默认值会打架）。

## 5. 验收标准

改完必须能通过：

1. `python -m screener.build_data --no-vol` 正常结束并输出「完成：N 条」；
2. `python -m screener.app` 后 `/api/data` 返回 200，`rows` 非空；
3. 页面：表格有行、列头排序有效、点行开抽屉、抽屉里五年柱状图与分解公式正常；
4. 至少验证一次筛选联动（例如把穿透回报率从 2.5 改到 5，命中数应减少）；
5. 浏览器控制台无 JS 报错。

## 6. 风格约定

- 全部注释、界面文案、文档使用中文；变量名与字段名用英文 snake_case。
- 不引入前端框架/构建链；`index.html` 保持单文件、零外链，必须能离线打开。
- 不新增数据库、不落地二进制文件；数据只以 CSV 形式存在 `screener/data/`。
- 任何口径变更都要同步改 `STRATEGY.md` / `README.md`，并在页脚免责声明里保持"非投资建议"的表述。
