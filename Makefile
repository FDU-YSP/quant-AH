# ==============================================================================
# Quant-AH Makefile — 本地一键启停、量化模块运行与 Docker 镜像打包移植
# 兼容 GNU Make 3.81+ (macOS / Linux)
# 用法速览: 运行 `make` 或 `make help` 查看全部命令
# ==============================================================================

SHELL := /usr/bin/env bash
.DEFAULT_GOAL := help

# ------------------------------------------------------------------------------
# 可覆盖配置参数 (示例: make serve PORT=9000 / make docker-build IMAGE_TAG=v0.1.0)
# ------------------------------------------------------------------------------
CONDA_ENV      ?= d2l
VENV_PYTHON    ?= python3
HOST           ?= 127.0.0.1
PORT           ?= 8688
DAYS           ?= 5

IMAGE_NAME     ?= quant-ah
IMAGE_TAG      ?= latest
IMAGE          := $(IMAGE_NAME):$(IMAGE_TAG)
CONTAINER_NAME ?= quant-ah
IMAGE_ARCHIVE  ?= $(IMAGE_NAME)-$(IMAGE_TAG).tar.gz
PLATFORM       ?= linux/amd64
CN_PIP_MIRROR  ?= https://pypi.tuna.tsinghua.edu.cn/simple

# 自动解析本地可用 Python 解释器（与 quant.sh 保持一致：优先 .venv -> Conda d2l -> python3）
PYTHON ?= $(shell \
	for c in "$(QUANT_PYTHON)" \
		".venv/bin/python" \
		"venv/bin/python" \
		"$$HOME/.conda/envs/$(CONDA_ENV)/bin/python" \
		"/opt/miniconda3/envs/$(CONDA_ENV)/bin/python" \
		"/opt/anaconda3/envs/$(CONDA_ENV)/bin/python" \
		"$$HOME/miniconda3/envs/$(CONDA_ENV)/bin/python" \
		"$$HOME/anaconda3/envs/$(CONDA_ENV)/bin/python"; do \
		if [ -n "$$c" ] && [ -x "$$c" ]; then echo "$$c"; exit 0; fi; \
	done; \
	command -v python3 || echo python)

DOCKER_BUILD_ARGS := $(if $(PIP_INDEX_URL),--build-arg PIP_INDEX_URL=$(PIP_INDEX_URL),) \
                     $(if $(TORCH_INDEX_URL),--build-arg TORCH_INDEX_URL=$(TORCH_INDEX_URL),)

.PHONY: help env-info install \
	start up start-bg start-web start-hk1347 start-us-short start-a-hype serve stop down restart status logs \
	scan morning-brief review hk1347 us-scan limit-up limit-up-verify backtest analytics \
	test clean \
	docker-build docker-build-cn docker-build-amd64 docker-save docker-load \
	docker-up docker-up-web docker-down docker-restart docker-logs docker-ps docker-shell docker-test

# ==============================================================================
# 0. 帮助说明与环境检查
# ==============================================================================
help: ## 显示所有支持的 Make 命令说明
	@printf "\033[1;36mQuant-AH 项目管理与容器化构建命令清单\033[0m\n"
	@printf "当前本地 Python: \033[33m%s\033[0m | 默认镜像: \033[33m%s\033[0m\n" "$(PYTHON)" "$(IMAGE)"
	@awk 'BEGIN {FS = ":.*##"} \
		/^# [0-9]+\./ { printf "\n\033[1;34m%s\033[0m\n", substr($$0, 3) } \
		/^[a-zA-Z0-9_-]+:.*?##/ { printf "  \033[32m%-20s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

env-info: ## 查看当前解析的本地 Python 环境与 Docker 状态
	@echo "Resolved PYTHON : $(PYTHON)"
	@"$(PYTHON)" --version
	@command -v docker >/dev/null 2>&1 && docker --version || echo "Docker CLI      : 未安装或未启动"

install: ## 在当前目录新建 .venv 虚拟环境并安装全量依赖
	$(VENV_PYTHON) -m venv .venv
	./.venv/bin/pip install --upgrade pip setuptools wheel
	./.venv/bin/pip install -r requirements.txt
	./.venv/bin/pip install --no-deps -e .
	@echo "✅ 本地虚拟环境 .venv 安装完成，可直接运行 make start"

# ==============================================================================
# 1. 本地服务一键启停管理 (基于 quant.sh / main.py)
# ==============================================================================
start: ## 本地一键后台启动全套系统 (Web :8688 + 日历守护 + 打开浏览器)
	QUANT_PORT=$(PORT) ./quant.sh start

up: start ## start 的别名

start-bg: ## 本地静默后台启动全套系统 (不自动弹出浏览器)
	QUANT_PORT=$(PORT) ./quant.sh start --no-open

start-web: ## 本地仅启动轻量 Web 服务 (不启动 live-monitor 定时守护)
	QUANT_PORT=$(PORT) ./quant.sh start --web-only

start-hk1347: ## 本地仅启动华虹宏力 (01347.HK) 专属实时盯盘页
	QUANT_PORT=$(PORT) ./quant.sh start --hk1347-only

start-us-short: ## 本地仅启动美股高位短期做空筛选专页 (/us-short)
	QUANT_PORT=$(PORT) ./quant.sh start --us-short-only

start-a-hype: ## 本地仅启动 A股游资炒作因子·放量涨停买点专页 (/a-hype)
	QUANT_PORT=$(PORT) ./quant.sh start --a-hype-only

serve: ## 前台调试启动 FastAPI Web 服务 (Ctrl+C 退出)
	"$(PYTHON)" main.py serve --host $(HOST) --port $(PORT)

stop: ## 本地一键安全停止所有后台服务并释放端口
	QUANT_PORT=$(PORT) ./quant.sh stop

down: stop ## stop 的别名

restart: ## 本地平滑重启后台服务 (不重复弹窗)
	QUANT_PORT=$(PORT) ./quant.sh restart --no-open

status: ## 查看本地后台服务运行状态与健康检查
	QUANT_PORT=$(PORT) ./quant.sh status

logs: ## 实时查看本地后台服务日志 (Ctrl+C 退出查看)
	QUANT_PORT=$(PORT) ./quant.sh logs

# ==============================================================================
# 2. 本地量化业务子模块单次执行
# ==============================================================================
scan: ## 单次执行盘中 A+H 全市场信号扫描并持久化因子快照
	"$(PYTHON)" main.py scan-once

morning-brief: ## 生成 08:45 盘前双市场策略早报
	"$(PYTHON)" main.py morning-brief

review: ## 执行当日收盘+30min 大盘走势复盘与信号验证
	"$(PYTHON)" main.py daily-review

hk1347: ## 终端拉取港股华虹宏力 (01347.HK) 实时报价与 4 档买卖点位
	"$(PYTHON)" main.py hk1347

us-scan: ## 运行美股 (NASDAQ/NYSE + ETF + 中概ADR比价) 实时扫描
	"$(PYTHON)" main.py us-scan

limit-up: ## 扫描当日 A 股涨停封板池并保存本地快照
	"$(PYTHON)" main.py limit-up --save

limit-up-verify: ## 读取本地最新涨停池快照执行次日行情验证
	"$(PYTHON)" main.py limit-up --verify

backtest: ## 执行跨市场扣费历史回测 (可通过 DAYS=10 指定周期)
	"$(PYTHON)" main.py backtest --days $(DAYS)

analytics: ## 输出本地持久化决策数仓与五因子回归检验报告
	"$(PYTHON)" main.py decision-analytics

# ==============================================================================
# 3. 自动化测试与缓存清理
# ==============================================================================
test: ## 运行全量 pytest 单元测试套件
	"$(PYTHON)" -m pytest -v

clean: ## 清理 Python 编译缓存与测试临时目录 (保留 data/ 与 reports/)
	find . -type d \( -name "__pycache__" -o -name ".pytest_cache" -o -name "*.egg-info" \) -prune -exec rm -rf {} +
	find . -type f \( -name "*.pyc" -o -name "*.pyo" \) -delete
	@echo "✅ 临时缓存已清理完毕"

# ==============================================================================
# 4. Docker 容器镜像构建、离线打包移植与容器编排
# ==============================================================================
docker-build: ## 构建当前架构的 Docker 容器镜像
	docker build $(DOCKER_BUILD_ARGS) -t $(IMAGE) .

docker-build-cn: ## 使用清华 PyPI 镜像源加速构建 Docker 镜像
	docker build --build-arg PIP_INDEX_URL=$(CN_PIP_MIRROR) $(if $(TORCH_INDEX_URL),--build-arg TORCH_INDEX_URL=$(TORCH_INDEX_URL),) -t $(IMAGE) .

docker-build-amd64: ## 跨架构构建 x86_64 Linux 服务器镜像 (适用于 Mac M芯片打包移植)
	docker buildx build --platform $(PLATFORM) $(DOCKER_BUILD_ARGS) -t $(IMAGE) --load .

docker-save: ## 将构建好的镜像导出为离线压缩包 (默认 quant-ah-latest.tar.gz) 便于跨机拷贝
	docker save $(IMAGE) | gzip > $(IMAGE_ARCHIVE)
	@ls -lh $(IMAGE_ARCHIVE)
	@echo "✅ 镜像已导出至 $(IMAGE_ARCHIVE)，拷贝到目标机器后运行: make docker-load && make docker-up"

docker-load: ## 在目标机器从离线压缩包导入 Docker 镜像
	@test -f "$(IMAGE_ARCHIVE)" || (echo "❌ 未找到镜像包 $(IMAGE_ARCHIVE)" && exit 1)
	gunzip -c $(IMAGE_ARCHIVE) | docker load
	@echo "✅ 镜像导入完成，可运行 make docker-up 启动容器"

docker-up: ## 后台启动容器服务 (自动兼容 docker compose 与纯 docker run，挂载 data/reports)
	@mkdir -p data reports/daily
	@if docker compose version >/dev/null 2>&1; then \
		QUANT_PORT=$(PORT) docker compose up -d; \
	else \
		docker rm -f $(CONTAINER_NAME) >/dev/null 2>&1 || true; \
		docker run -d --name $(CONTAINER_NAME) \
			-p $(PORT):8688 \
			-v "$$(pwd)/data:/app/data" \
			-v "$$(pwd)/reports:/app/reports" \
			--restart unless-stopped \
			$(IMAGE); \
	fi
	@echo "✅ 容器已启动: http://127.0.0.1:$(PORT)  (华虹: /hk1347 | 美股做空: /us-short)"

docker-up-web: ## 后台启动轻量 Web 模式容器 (不运行容器内 live-monitor)
	@mkdir -p data reports/daily
	@if docker compose version >/dev/null 2>&1; then \
		QUANT_PORT=$(PORT) QUANT_MODE=web-only docker compose up -d; \
	else \
		docker rm -f $(CONTAINER_NAME) >/dev/null 2>&1 || true; \
		docker run -d --name $(CONTAINER_NAME) \
			-p $(PORT):8688 \
			-e QUANT_MODE=web-only \
			-v "$$(pwd)/data:/app/data" \
			-v "$$(pwd)/reports:/app/reports" \
			--restart unless-stopped \
			$(IMAGE); \
	fi

docker-down: ## 停止并移除容器实例 (保留本地挂载的 data/ 与 reports/ 数据)
	@if docker compose version >/dev/null 2>&1; then \
		docker compose down; \
	else \
		docker rm -f $(CONTAINER_NAME) >/dev/null 2>&1 || true; \
	fi
	@echo "🛑 容器已停止并清理"

docker-restart: ## 重启运行中的容器服务
	@if docker compose version >/dev/null 2>&1; then \
		QUANT_PORT=$(PORT) docker compose restart; \
	else \
		docker restart $(CONTAINER_NAME); \
	fi

docker-logs: ## 实时追踪容器内部运行日志
	docker logs -f --tail 100 $(CONTAINER_NAME)

docker-ps: ## 查看容器运行状态与健康检查结果
	docker ps -a --filter "name=$(CONTAINER_NAME)"

docker-shell: ## 进入运行中的容器交互式终端
	docker exec -it $(CONTAINER_NAME) bash

docker-test: ## 在全新临时容器中运行全量 pytest 测试套件
	docker run --rm $(IMAGE) pytest -v
