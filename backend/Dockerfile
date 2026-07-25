# MediaPilot 后端 Dockerfile
# 多阶段构建：依赖安装 → 生产运行时
# 构建上下文为 ./backend；代码以 backend 包的形式放在 /app/backend，
# 与代码里的绝对导入（from backend.config... / uvicorn backend.main:app）保持一致。

# ========== 第一阶段：依赖安装 ==========
FROM python:3.11-slim AS dependencies

WORKDIR /app

# 安装系统依赖（gcc 用于编译 psycopg2 等，ffmpeg 用于音视频处理）
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    python3-dev \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# 复制依赖文件并安装（服务端精简依赖，不含 PyQt5/torch/playwright）
COPY requirements-server.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements-server.txt


# ========== 第二阶段：生产镜像 ==========
FROM python:3.11-slim

WORKDIR /app

# 运行时环境变量
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    API_HOST=0.0.0.0 \
    API_PORT=8000

# 安装运行时系统依赖（ffmpeg 用于音视频转写/剪辑）
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# 创建非 root 用户
RUN useradd --create-home --shell /bin/bash mediapilot

# 从依赖阶段复制已安装的包
COPY --from=dependencies /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=dependencies /usr/local/bin /usr/local/bin

# 复制应用代码为 backend 包（/app/backend），保证 from backend.xxx 绝对导入可用
COPY --chown=mediapilot:mediapilot . /app/backend

# 数据目录（SQLite 库 / 上传文件 / 日志），挂载卷持久化
RUN mkdir -p /app/data/uploads /app/data/logs && chown -R mediapilot:mediapilot /app/data

USER mediapilot

# 健康检查
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

EXPOSE 8000

# 先跑数据库迁移，再启动服务
CMD ["sh", "-c", "alembic -c backend/alembic.ini upgrade head && uvicorn backend.main:app --host 0.0.0.0 --port 8000"]
