# syntax=docker/dockerfile:1
# ==============================================================================
# Quant-AH 多阶段容器镜像构建文件 (兼容 linux/amd64 与 Apple Silicon linux/arm64)
#
# 构建命令:
#   docker build -t quant-ah:latest .
# 国内网络加速构建 (可选):
#   docker build --build-arg PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple -t quant-ah:latest .
# 跨架构构建 (例如在 Mac M 系列芯片打包部署到 x86_64 Linux 服务器):
#   docker buildx build --platform linux/amd64 -t quant-ah:latest --load .
# ==============================================================================

ARG PYTHON_IMAGE=python:3.12-slim-bookworm

# ------------------------------------------------------------------------------
# Stage 1: Builder — 编译并安装 Python 虚拟环境依赖
# ------------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS builder

ARG PIP_INDEX_URL=https://pypi.org/simple
# 默认安装轻量级 CPU 版 PyTorch（避免在无 GPU 服务器拉取 ~2.5GB CUDA 依赖；如需 CUDA 可覆盖为 https://pypi.org/simple）
ARG TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_INDEX_URL=${PIP_INDEX_URL}

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

WORKDIR /build

# 优先单独复制依赖清单，最大化利用 Docker 构建层缓存
COPY requirements.txt ./
RUN pip install --upgrade pip setuptools wheel \
    && pip install --index-url "${TORCH_INDEX_URL}" --extra-index-url "${PIP_INDEX_URL}" "torch>=2.2.0" \
    && pip install -r requirements.txt

# 安装项目自身包元数据与源码
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-deps .

# ------------------------------------------------------------------------------
# Stage 2: Runtime — 精简生产运行镜像
# ------------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS runtime

ENV DEBIAN_FRONTEND=noninteractive \
    TZ=Asia/Shanghai \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:${PATH}" \
    PYTHONPATH=/app/src \
    QUANT_HOST=0.0.0.0 \
    QUANT_PORT=8688 \
    QUANT_MODE=all

# 安装时区、HTTPS 证书、tini 进程守护、curl 健康检查及底层动态链接库 (OpenMP / V8 / XML)
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        libatomic1 \
        libgomp1 \
        libxml2 \
        libxslt1.1 \
        procps \
        tini \
        tzdata \
    && ln -snf "/usr/share/zoneinfo/${TZ}" /etc/localtime \
    && echo "${TZ}" > /etc/timezone \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 从构建阶段复制完整的 Python 虚拟环境
COPY --from=builder /opt/venv /opt/venv

# 复制项目运行代码、配置、前端静态资源与测试套件
COPY main.py quant.sh pyproject.toml README.md DESIGN.md ./
COPY configs ./configs
COPY src ./src
COPY web ./web
COPY tests ./tests
COPY docker-entrypoint.sh /app/docker-entrypoint.sh

# 预创建持久化目录并赋权，兼容默认 root 及 `--user uid:gid` 挂载模式
RUN chmod +x /app/docker-entrypoint.sh /app/quant.sh \
    && mkdir -p /app/data /app/reports/daily /tmp/quant-ah \
    && chmod -R a+rwx /app/data /app/reports /tmp/quant-ah

EXPOSE 8688

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD if [ "${QUANT_MODE}" = "monitor-only" ] || [ "${QUANT_MODE}" = "monitor" ]; then \
            pgrep -f "main.py live-monitor" >/dev/null || exit 1; \
        else \
            curl -fsS "http://127.0.0.1:${QUANT_PORT:-8688}/api/status" >/dev/null || exit 1; \
        fi

ENTRYPOINT ["/usr/bin/tini", "--", "/app/docker-entrypoint.sh"]
