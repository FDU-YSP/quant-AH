# Quant-AH | A股 + 港股H股 + A股场内ETF 全板块量化信号与自动复盘系统

> **零交易权限（Non-Custodial）**：本系统绝不连接或托管任何券商实盘交易账户，专注于**12大核心行业板块轮动扫描、66只A+H龙头股、18只A股场内高流动性ETF（宽基/半导体/AI/红利/跨境T+0/黄金）、跨市场 AH 折溢价、南向聪明钱与实时公告消息**的融合研判，及时输出明确的**强烈推荐买入/卖出分级、精确建议买入价格区间、目标止盈卖出价与止损卖出价**，并在**每个开盘日收盘后 30 分钟**自动执行当日大盘复盘与信号策略审计闭环。

## 1. 核心架构与设计文档
- 完整系统架构设计书：[`DESIGN.md`](./DESIGN.md)
- 双界面动态交互控制台：[`web/index.html`](./web/index.html)
  - 界面一：`🏛️ 系统架构与介绍`（动态 SVG 架构、跨市场日历、微观规则对比）
  - 界面二：`📈 策略与实时交易信号`（内设 **🧭 12大板块轮动总览**、**🎯 A+H个股买卖推荐与精确买卖价**、**📦 A股场内ETF量化推荐 (`0.001`精度/免印花税/跨境T+0)**、**📊 复盘验证**、**🧪 沙盒**）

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

# 7) 启动按 A/H 交易日历定时运行的守护进程（08:45早报 + 盘中轮询 + 收盘+30m自动复盘）
conda run -n d2l python main.py live-monitor
```

## 4. 自动化测试
```bash
conda run -n d2l pytest -v
```
