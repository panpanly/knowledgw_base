#!/bin/bash
# ============================================================
# 掌柜智库 RAG 系统 · 腾讯云一键部署脚本（无域名版）
# 用法：在服务器上执行  bash deploy.sh
# 前置条件：服务器已安装 Docker（腾讯云 Docker 基础镜像已预装）
# ============================================================

set -e  # 遇到错误立即退出

echo "========================================"
echo "  掌柜智库 RAG 系统 - 一键部署"
echo "========================================"

# ---------- 0. 检查 Docker ----------
if ! command -v docker &> /dev/null; then
    echo "❌ Docker 未安装，正在安装..."
    curl -fsSL https://get.docker.com | sh
    sudo usermod -aG docker $USER
    newgrp docker
else
    echo "✅ Docker 已安装: $(docker --version)"
fi

if ! docker compose version &> /dev/null; then
    echo "❌ docker compose 插件未安装，正在安装..."
    sudo apt-get update && sudo apt-get install -y docker-compose-plugin
else
    echo "✅ docker compose 已安装: $(docker compose version)"
fi

# ---------- 1. 配置腾讯云镜像加速 ----------
echo ""
echo "📦 配置腾讯云镜像加速..."
sudo mkdir -p /etc/docker
sudo tee /etc/docker/daemon.json <<'EOF'
{
  "registry-mirrors": ["https://mirror.ccs.tencentyun.com"]
}
EOF
sudo systemctl daemon-reload && sudo systemctl restart docker
echo "✅ 镜像加速已配置"

# ---------- 2. 拉取代码 ----------
echo ""
echo "📥 拉取项目代码..."

# 仓库地址（如拼写有误请修改）
GIT_REPO="https://github.com/panpanly/knowledgw_base.git"

# 如果当前目录已有代码，跳过；否则 git clone
if [ -d "knowledge_base" ]; then
    echo "✅ 代码目录已存在，跳过拉取"
    cd knowledge_base
elif [ -d "knowledgw_base" ]; then
    echo "✅ 代码目录已存在（knowledgw_base），跳过拉取"
    cd knowledgw_base
else
    git clone "$GIT_REPO"
    # clone 成功后进入目录（目录名与仓库名一致）
    cd "$(basename "$GIT_REPO" .git)"
fi

# ---------- 3. 进入 deploy 目录 ----------
cd deploy || { echo "❌ deploy 目录不存在"; exit 1; }

# ---------- 4. 复制无域名版 Nginx 配置 ----------
echo ""
echo "🔧 配置 Nginx（无域名版）..."
cp nginx/nginx-no-domain.conf nginx/nginx.conf
echo "✅ Nginx 配置已更新"

# ---------- 5. 配置环境变量 ----------
echo ""
echo "🔐 配置环境变量..."
if [ ! -f ".env" ]; then
    cp .env.production .env
    echo "⚠️  .env 文件已创建，请编辑填入真实密钥值后再继续！"
    echo "    执行: vim ~/knowledge_base/deploy/.env"
    echo ""
    echo "必须填写的项："
    echo "  - OPENAI_API_KEY      (DashScope 密钥)"
    echo "  - BGE_M3_BASE_URL     (AutoDL BGE-M3 服务地址)"
    echo "  - MINERU_API_TOKEN    (MinerU 令牌)"
    echo "  - DASHSCOPE_API_KEY   (MCP 搜索密钥)"
    echo "  - MINIO_SECRET_KEY    (改强密码)"
    echo "  - MONGO_ROOT_PASSWORD (改强密码)"
    exit 0
else
    echo "✅ .env 已存在"
fi

# ---------- 6. 构建并启动 ----------
echo ""
echo "🚀 构建并启动所有服务..."
echo "   （首次构建约 5~10 分钟，请耐心等待）"
docker compose up -d --build

# ---------- 7. 等待健康检查 ----------
echo ""
echo "⏳ 等待服务就绪..."
sleep 15

echo ""
echo "📊 容器状态："
docker compose ps

# ---------- 8. 获取公网 IP ----------
PUBLIC_IP=$(curl -s ifconfig.me 2>/dev/null || echo "未知")

echo ""
echo "========================================"
echo "  🎉 部署完成！"
echo "========================================"
echo ""
echo "公网访问地址："
echo "  查询服务: http://${PUBLIC_IP}/health"
echo "  导入服务: http://${PUBLIC_IP}/import/upload"
echo ""
echo "前端调用地址："
echo "  查询:     http://${PUBLIC_IP}/query"
echo "  流式:     http://${PUBLIC_IP}/stream/{session_id}"
echo "  历史:     http://${PUBLIC_IP}/history/{session_id}"
echo "  上传:     http://${PUBLIC_IP}/import/upload"
echo "  进度:     http://${PUBLIC_IP}/import/status/{task_id}"
echo ""
echo "常用命令："
echo "  查看日志: docker compose logs -f query-api"
echo "  查看状态: docker compose ps"
echo "  重启服务: docker compose restart"
echo "  停止服务: docker compose down"
echo ""
echo "⚠️  注意："
echo "  1. 首次启动后需登录 MinIO 控制台创建 knowledge-base 桶"
echo "     http://${PUBLIC_IP}:9001 (用户名/密码见 .env)"
echo "  2. 若 Milvus 集合不存在，首次查询/导入会自动创建"
echo "  3. 数据持久化在 Docker Volume 中，容器重启不丢失"
echo ""
