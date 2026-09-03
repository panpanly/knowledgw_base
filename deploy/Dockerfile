# ============================================================
# 掌柜智库 RAG 系统 - 生产镜像
# 注意：本项目所有模型均为云端 API（DashScope / AutoDL BGE-M3 / MinerU），
#       本地无需 GPU，普通 CPU 服务器即可运行。
# ============================================================
FROM python:3.11-slim

# 设置时区 + 语言环境，避免中文乱码
ENV TZ=Asia/Shanghai \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# 先复制依赖文件，利用 Docker 层缓存（依赖不变则无需重装）
COPY deploy/requirements.txt /app/requirements.txt

# 使用清华源加速安装
RUN pip install --no-cache-dir \
    -r /app/requirements.txt \
    -i https://pypi.tuna.tsinghua.edu.cn/simple

# 复制项目代码
COPY . /app

# 数据输出目录（导入的文件会按日期存到这里，挂载卷持久化）
RUN mkdir -p /app/output

EXPOSE 8000 8001

# 由 docker-compose 分别指定启动命令（导入服务/查询服务共用一个镜像）
CMD ["uvicorn", "web.api.query_service:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "1"]
