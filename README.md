# Quant-AH | A股 + 港股H股 + A股场内ETF + 美股独立模块 + 华虹宏力(01347.HK)实时盯盘系统

> **零交易权限（Non-Custodial）**：本系统绝不连接或托管任何券商实盘交易账户，涵盖 **A+H 双市场主引擎**（12大行业板块、66只A+H龙头股、18只A股场内ETF、AH折溢价与收盘+30min自动复盘）、**🇺🇸 美股独立量化模块**（覆盖 NASDAQ/NYSE 8大核心赛道、38只美股龙头、6只美股核心ETF与5组中概股 ADR↔港股实时比价），以及 **🇭🇰 港股华虹宏力 (`01347.HK`) 独立实时盯盘与买卖弹窗提醒模块**。

---

## 1. 系统服务与页面全景梳理

整套系统由 **2 个后台常驻服务** 和 **2 个 Web 交互入口** 组成：

| 组件类型 | 名称 | 对应入口 / 进程 | 作用说明 |
| :--- | :--- | :--- | :--- |
| **后台服务 1** | **Web 实时控制台与 API 服务** | `python main.py serve`（默认监听 `127.0.0.1:8688`） | 提供全部前端页面、港交所/沪深/美股实时行情拉取、因子计算与决策数仓 API |
| **后台服务 2** | **交易日历自动复盘守护进程** | `python main.py live-monitor` | 按沪深港交易日历在后台自动执行：`08:45` 盘前早报、盘中轮询扫描、`收盘+30min` 自动复盘归档 |
| **Web 页面 1** | **全市场五工作台主控台** | [`http://127.0.0.1:8688/`](http://127.0.0.1:8688/) | 包含：`🏛️ 系统架构`、`📈 A+H 信号台`、`🔥 A股涨停封板`（按板块区分展示当日封死涨停股 + 30分钟自动刷新/手动刷新 + 次日续涨六维精选）、`🇺🇸 美股独立模块`、`🗄️ 决策数仓与回归` |
| **Web 页面 2** | **华虹宏力 (`01347.HK`) 独立盯盘页** | [`http://127.0.0.1:8688/hk1347`](http://127.0.0.1:8688/hk1347) | 直连港交所 LV1 零延迟行情与 1 分钟分时，独立 5s/10s/30s 自动刷新 4 档买入/卖出建议点位，支持 **到价浏览器弹窗 + 桌面系统通知 + 提示音 + 标签页闪烁** 四通道提醒，并实时联动科创板 `688347.SH` AH 折溢价 |

---

## 2. 🚀 一键启动与一键退出指南（推荐：`make` 或 `./quant.sh`）

项目根目录已内置 [`Makefile`](./Makefile) 与生命周期管理脚本 [`quant.sh`](./quant.sh)，会自动识别 `.venv` 或 `d2l` Conda 环境、管理后台进程 PID、清理旧端口残留并执行健康检查（随时运行 `make help` 可查看全部快捷命令）。

### 2.1 一键启动整套系统
在项目根目录下直接运行：

```bash
# 一键后台启动全套服务（Web 8688 服务 + 日历自动复盘守护进程），并自动在浏览器打开主控台与 01347.HK 盯盘页
make start          # 等价于 ./quant.sh start
```

常用按需启动与管理命令：
```bash
make start-hk1347   # 专注盯盘模式：仅启动 Web 服务并打开 01347.HK 独立页面（等价于 ./quant.sh start --hk1347-only）
make start-web      # 轻量 Web 模式：仅启动 Web 服务，不启动 live-monitor（等价于 ./quant.sh start --web-only）
make start-bg       # 静默后台启动，不弹出浏览器（等价于 ./quant.sh start --no-open）
make status         # 查看本地服务健康状态
make logs           # 实时追踪运行日志
make stop           # 一键安全退出所有后台服务并释放端口
```

详细脚本参数（直接调用 `./quant.sh` 时）：
```bash
# 专注盯盘模式：仅启动 Web 实时服务并只打开「华虹宏力 01347.HK」独立页面（不启动全市场定时守护）
./quant.sh start --hk1347-only

# 轻量 Web 模式：仅启动 Web 服务（包含主控台与 01347.HK 页），不启动 live-monitor 定时守护进程
./quant.sh start --web-only

# 静默后台启动：启动后台服务，但不自动弹出浏览器窗口
./quant.sh start --no-open
```

> **提示**：首次打开 `http://127.0.0.1:8688/hk1347` 盯盘时，可点击页面「盘中到价实时监控」栏中的 **「🔔 开启系统桌面通知」** 授权浏览器通知，也可点击 **「🧪 测试买入/卖出弹窗」** 预览弹窗与提示音效果。

### 2.2 查看运行状态、日志与一键重启
```bash
# 查看 Web 服务 (:8688) 与 live-monitor 守护进程是否在后台运行及实时健康状态
./quant.sh status

# 代码修改后一键平滑重启（自动终止旧进程、释放端口并重新拉起最新代码）
./quant.sh restart --no-open

# 实时查看后台服务运行日志（按 Ctrl + C 仅退出日志查看，不会停止后台服务）
./quant.sh logs
```

### 2.3 🛑 一键退出系统与彻底关闭后台服务
当你完成盯盘或复盘、需要完全退出系统并清理所有后台进程时：

1. 直接关闭浏览器中的控制台标签页；
2. 在终端项目根目录执行以下命令：

```bash
# 一键安全退出所有后台服务（Web 服务 + live-monitor 守护进程 + 清理残留子进程 + 释放 8688 端口）
./quant.sh stop
```

执行后终端输出 `✅ 所有后台服务已彻底安全退出，端口 8688 已完全释放` 即代表所有后台进程均已干净退出（脚本严格只清理服务端监听进程，绝不会误关你的浏览器）。可随时再次运行 `./quant.sh status` 确认状态均为 `⚪ 未运行`。

---

## 3. 环境安装与单模块手动运行命令

### 3.1 环境与依赖安装（支持新电脑 `venv` 或 `Conda` 一键迁移）

要求 **Python >= 3.11**，所有显式与底层运行时依赖均已完整声明在 [`requirements.txt`](./requirements.txt) 与 [`pyproject.toml`](./pyproject.toml) 中：

```bash
# 方式 A（推荐 · 任意新电脑标准虚拟环境，无需安装 Conda）
python3 -m venv .venv
./.venv/bin/pip install -U pip
./.venv/bin/pip install -r requirements.txt
./quant.sh start   # quant.sh 会自动识别项目目录下的 .venv/bin/python

# 方式 B（Conda 环境：新建独立环境或复用已有 d2l 环境）
conda create -n quant-ah python=3.11 -y
conda run -n quant-ah pip install -r requirements.txt
QUANT_CONDA_ENV=quant-ah ./quant.sh start
```

### 3.2 前台调试启动与手动退出
如果希望在当前终端窗口前台直接观察实时请求输出（不使用后台守护）：
```bash
# 前台启动 Web 服务（退出时在当前终端直接按 Ctrl + C 即可停止）
conda run -n d2l python main.py serve
```

若曾手动启动导致 `8688` 端口被旧进程占用，可直接运行 `./quant.sh stop` 自动清理，或手动排查监听进程：
```bash
lsof -iTCP:8688 -sTCP:LISTEN
```

### 3.3 各独立子模块单次 CLI 命令速查
```bash
# 1) 默认全链路自检演练（盘中双轮扫描 + 收盘后30分钟自动复盘验证）
conda run -n d2l python main.py

# 2) 08:45 盘前双市场策略早报
conda run -n d2l python main.py morning-brief

# 3) 单次盘中 A+H 信号扫描（离线演练可加 --offline）
conda run -n d2l python main.py scan-once

# 4) 执行当日收盘+30min 大盘走势复盘与买卖信号真实验证（自动归档至 reports/daily/）
conda run -n d2l python main.py daily-review

# 5) 计入 A/H 差异化税费、港交所分段价位表与涨跌停过滤的历史回测
conda run -n d2l python main.py backtest --days 5

# 6) 独立运行美股 (NASDAQ/NYSE + 美股ETF + 中概ADR↔港股比价) 实时量化扫描
conda run -n d2l python main.py us-scan

# 7) 终端单次拉取港股华虹宏力 (01347.HK) 实时价格与 4 档动态建议买入/卖出点位
conda run -n d2l python main.py hk1347

# 8) 扫描当日 A 股全市场封板涨停股（按板块分组）并输出「次日极大可能续涨」六维量化精选
#    Web 界面【🔥 A股涨停封板】右上角可点击【💾 保存涨停池到本地 (次日复盘)】落盘至 data/limit_up/ (Parquet+CSV+MD)，次日一键对比验证
conda run -n d2l python main.py limit-up --save --note "收盘封板池"
conda run -n d2l python main.py limit-up --verify

# 9) 查看本地持久化决策数仓 (Parquet+DuckDB)、回溯历史PIT样本并输出五因子回归检验报告 / 导出CSV
conda run -n d2l python main.py decision-analytics --backfill-days 10 --export-csv data/analytics/decisions_export.csv
```

---

## 4. 🐳 Docker 容器化打包与跨环境迁移

项目已内置多阶段构建 [`Dockerfile`](./Dockerfile)、[`docker-entrypoint.sh`](./docker-entrypoint.sh) 与 [`docker-compose.yml`](./docker-compose.yml)，将 Python 环境、底层动态库、PyTorch CPU 推理核及全部项目源码一键封装为标准镜像（兼容 `linux/amd64` 与 Apple Silicon `linux/arm64`，容器内时区固定为 `Asia/Shanghai`）。

### 4.1 构建容器镜像与本地启动（支持 `make` 一键执行）
```bash
# 1) 构建镜像（国内清华源加速可直接用: make docker-build-cn）
make docker-build
# 等价于: docker build -t quant-ah:latest .

# 2) 一键后台启动全套容器服务（自动挂载 data/ 与 reports/ 持久化）
make docker-up
# 停止容器: make docker-down | 查看日志: make docker-logs | 查看状态: make docker-ps
```

### 4.2 离线导出镜像并移植到其他服务器 / 新电脑
```bash
# 若在 Mac Apple Silicon 上打包并移植到 x86_64 Linux 服务器，指定目标平台构建：
make docker-build-amd64

# 导出镜像压缩包 (生成 quant-ah-latest.tar.gz)
make docker-save

# 在目标机器上导入镜像并直接运行（目标机器无需安装 Python / Conda）
make docker-load && make docker-up
```

### 4.3 容器内执行单次 CLI 子命令或回归测试
```bash
docker run --rm quant-ah:latest hk1347 --offline
docker run --rm quant-ah:latest pytest -v
```

---

## 5. 核心架构文档与自动化测试
- 完整系统架构设计书：[`DESIGN.md`](./DESIGN.md)
- 运行全量单元测试套件：
```bash
conda run -n d2l pytest -v
```
