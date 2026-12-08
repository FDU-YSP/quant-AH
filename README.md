# Quant-AH | A股 + 港股H股 + A股场内ETF + 美股独立量化模块 分析与自动复盘系统

> **零交易权限（Non-Custodial）**：本系统绝不连接或托管任何券商实盘交易账户，涵盖 **A+H 双市场主引擎**（12大行业板块、66只A+H龙头股、18只A股场内ETF、AH折溢价与收盘+30min自动复盘）以及**完全独立计算与展示的「🇺🇸 美股独立量化模块」**（覆盖 NASDAQ/NYSE 8大核心赛道、38只美股龙头、6只美股核心ETF、Reg NMS 美分精度、SEC/FINRA 规费摩擦与 5 组中概股 ADR↔港股实时跨市场比价）。

## 1. 核心架构与设计文档
- 完整系统架构设计书：[`DESIGN.md`](./DESIGN.md)
- 四工作台动态交互控制台：[`web/index.html`](./web/index.html)
  - 界面一：`🏛️ 系统架构`（动态 SVG 架构、跨市场日历、微观规则对比）
  - 界面二：`📈 A+H 信号台`（内设 **🧭 12大板块轮动总览**、**🎯 A+H个股买卖推荐与精确买卖价**、**📊 A股场内ETF量化推荐 (`0.001`精度/免印花税/跨境T+0)**、**📈 复盘验证**、**🎛️ 沙盘**）
  - 界面三：`🇺🇸 美股独立模块`（独立包 `src/quant_ah/us_market/`，内设 **🎯 38只美股美元买卖决策**、**🧭 美股8大赛道景气热度**、**📊 6只美股核心ETF (`SPY`/`QQQ`/`SOXX`/`XLK`/`XLF`/`KWEB`)**、**🌏 中概ADR↔港股套利比价 & 20日净值曲线**）
  - 界面四：`🗄️ 决策数仓与回归`（基于 **Apache Parquet + DuckDB** 的本地分析型列式数仓 `data/analytics/*.parquet`，每次刷新自动落盘全市场因子宽表，支持 **T+1/T+3/T+5 后验收益回填、盘中评级异动追踪、五因子截面 RankIC/OLS 多元线性回归检验与一键 CSV 导出**）
- 港股华虹宏力（`01347.HK`）专属独立实时页面：[`web/hk1347.html`](./web/hk1347.html)（路由 `/hk1347`）
  - 独立后端包 `src/quant_ah/hk1347/`，仅针对 **港股华虹宏力/华虹半导体 (`01347.HK`)** 直连港交所 LV1 零延迟实时报价（`r_hk01347`）与 1 分钟实时分时曲线，无需等待全市场 66 股扫描；
  - 支持页面内**独立手动刷新 / 5s·10s·30s 自动轮询刷新**以及**盘中假设价格沙盘推演**，严格按港交所价位表（Spread Table）与双边约 `0.28%` 印花税及规费摩擦动态刷新 **4 档建议买入点位（首选低吸/积极承接/强支撑伏击/右侧放量突破）** 与 **4 档建议卖出及风控点位（港股 T+0 日内高抛/第一波段止盈/主升止盈/硬性止损）**，并实时联动科创板 `688347.SH` AH 折溢价。

## 2. 环境与依赖（Conda: `d2l`）
```bash
conda run -n d2l pip install -r requirements.txt
```

## 3. 快速运行命令
```bash
# 1) 默认全链路自检演练（盘中双轮扫描 + 收盘后30分钟自动复盘验证）
conda run -n d2l python main.py

# 2) 启动交互式动态展示页与实时 Web 控制台（默认 http://127.0.0.1:8688）
conda run -n d2l python main.py serve

# 3) 08:45 盘前双市场策略早报
conda run -n d2l python main.py morning-brief

# 4) 单次盘中 A+H 信号扫描（全系命令默认直连沪深/港股实时行情、实时汇率与快讯；离线演练可加 --offline）
conda run -n d2l python main.py scan-once

# 5) 执行当日收盘+30min 大盘走势复盘与买卖信号真实验证（自动归档至 reports/daily/）
conda run -n d2l python main.py daily-review

# 6) 计入 A/H 差异化税费、港交所分段价位表与涨跌停过滤的历史回测
conda run -n d2l python main.py backtest --days 5

# 7) 独立运行美股 (NASDAQ/NYSE + 美股ETF + 中概ADR↔港股比价) 实时量化扫描
conda run -n d2l python main.py us-scan

# 7b) 独立拉取港股华虹宏力 (01347.HK) 实时价格并刷新动态建议买入/卖出点位（Web 独立页: http://127.0.0.1:8688/hk1347）
conda run -n d2l python main.py hk1347

# 8) 查看本地持久化决策数仓 (Parquet+DuckDB)、回溯历史PIT样本并输出五因子回归检验报告 / 导出CSV
conda run -n d2l python main.py decision-analytics --backfill-days 10 --export-csv data/analytics/decisions_export.csv

# 9) 启动按 A/H 交易日历定时运行的守护进程（08:45早报 + 盘中轮询 + 收盘+30m自动复盘）
conda run -n d2l python main.py live-monitor
```

## 4. 自动化测试
```bash
conda run -n d2l pytest -v
```
