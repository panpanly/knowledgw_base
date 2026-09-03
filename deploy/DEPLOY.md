# 掌柜智库 RAG 系统 · 云服务器部署指南

> 目标：把本地 FastAPI 后端发布到公网，前端通过 `https://api.你的域名.com` 调用。
>
> 💡 **使用腾讯云？** 请优先阅读同目录下的 `TENCENT_DEPLOY.md`，
> 内含腾讯云控制台操作、安全组、免费 SSL 证书、镜像加速等专项步骤。

---

## 一、架构总览

```
前端 (浏览器/App)
        │
        ▼
  Nginx (443, HTTPS)  ── 唯一对外入口
        │
        ├─ /          → query-api  (查询服务, 8001)
        └─ /import/*  → import-api (导入服务, 8000)
                          │
        ┌─────────────────┼──────────────────┐
        ▼                 ▼                  ▼
     Milvus(19530)    MongoDB(27017)     MinIO(9000)
     向量库            会话历史             对象存储

  外部云端依赖（无需本地部署）：
    - DashScope    : LLM (qwen-flash / qwen3-vl-flash) + 重排序
    - AutoDL       : BGE-M3 向量服务 (HTTP)
    - MinerU       : PDF 文档解析
```

> 关键结论：你的 embedding / reranker / LLM / 文档解析**全部是云端 API**，
> 本地**不需要 GPU**，普通 2C4G 的 CPU 云服务器即可运行。

---

## 二、服务器准备

1. 购买一台云服务器（阿里云/腾讯云均可），最低配置：
   - **CPU**: 2 核
   - **内存**: 4G（建议 8G，因为 Milvus + MongoDB + 两个 API + Nginx 同时跑）
   - **系统**: Ubuntu 22.04 / 24.04
   - **带宽**: 按量或 5M 起步

2. 安全组放行端口：**80、443**（必须），可选 19530/27017/9000（仅调试用，生产建议关闭）。

3. 登录服务器，安装 Docker 和 docker compose：
   ```bash
   # Docker
   curl -fsSL https://get.docker.com | sh
   # docker compose 插件
   sudo apt-get install -y docker-compose-plugin
   ```

---

## 三、上传代码

在服务器上（或本地打包后 scp 上传）：

```bash
# 方式一：git 拉取（推荐）
git clone <你的仓库地址> knowledge_base
cd knowledge_base

# 方式二：本地打包上传
# 本地执行： tar --exclude='.venv' --exclude='.git' -czf kb.tar.gz knowledge_base
# 上传后解压： tar -xzf kb.tar.gz
```

---

## 四、配置环境变量

```bash
cd deploy
cp .env.production .env
vim .env     # 填写真实值
```

必填项：
| 变量 | 说明 |
|------|------|
| `OPENAI_API_KEY` | 阿里云 DashScope 密钥 |
| `BGE_M3_BASE_URL` | AutoDL BGE-M3 服务地址 |
| `MINERU_API_TOKEN` | MinerU 文档解析令牌 |
| `DASHSCOPE_API_KEY` | MCP 网络搜索密钥 |
| `MINIO_SECRET_KEY` | 改强密码（至少 8 位） |
| `MONGO_ROOT_PASSWORD` | 改强密码 |

---

## 五、配置域名与 HTTPS 证书

1. 在域名服务商处添加 A 记录：`api.你的域名.com → 服务器公网 IP`

2. 把 `deploy/nginx/nginx.conf` 里两处 `api.你的域名.com` 替换成你的真实域名。

3. 签发证书（Let's Encrypt 免费）：
   ```bash
   cd deploy
   mkdir -p certbot/www certbot/conf
   docker run --rm -p 80:80 \
     -v "$(pwd)/certbot/www:/var/www/certbot" \
     -v "$(pwd)/certbot/conf:/etc/letsencrypt" \
     certbot/certbot certonly --webroot -w /var/www/certbot \
     -d api.你的域名.com
   ```
   然后把证书复制到 `deploy/nginx/ssl/`：
   ```bash
   cp certbot/conf/live/api.你的域名.com/fullchain.pem nginx/ssl/fullchain.pem
   cp certbot/conf/live/api.你的域名.com/privkey.pem   nginx/ssl/privkey.pem
   ```

> 若暂时没有域名，可先跳过 HTTPS，用 `http://服务器IP` 直连测试
> （把 nginx.conf 里 80 端口的 `return 301` 临时改为直接转发）。

---

## 六、构建并启动

```bash
cd deploy
docker compose up -d --build
```

首次构建需拉取基础镜像 + 安装依赖，约 5~10 分钟。

查看状态与日志：
```bash
docker compose ps                # 各容器状态
docker compose logs -f query-api # 查询服务日志
docker compose logs -f import-api
```

---

## 七、验证

```bash
# 健康检查（查询服务）
curl https://api.你的域名.com/health
# 期望返回 {"ok": true}

# 查询接口（非流式）
curl -X POST https://api.你的域名.com/query \
  -H "Content-Type: application/json" \
  -d '{"query":"你好","session_id":"test001","is_stream":false}'

# 导入服务（通过 /import 前缀）
curl -F "files=@test.pdf" https://api.你的域名.com/import/upload
```

前端调用地址：
- 查询：`https://api.你的域名.com/query`
- 流式：`https://api.你的域名.com/stream/{session_id}`
- 历史：`https://api.你的域名.com/history/{session_id}`
- 上传：`https://api.你的域名.com/import/upload`
- 进度：`https://api.你的域名.com/import/status/{task_id}`

---

## 八、重要注意事项 ⚠️

1. **必须单 worker**：你的任务状态和 SSE 队列存在进程内存里，已强制 `--workers 1`，
   不要改成多 worker，否则流式/进度轮询会错乱。

2. **内存状态不持久**：容器重启后，未完成的任务状态会丢失；会话历史在 MongoDB
   里，向量在 Milvus 里，这些是持久化的。

3. **密钥安全**：`.env` 已加入 `.dockerignore`，不会打进镜像。生产环境务必不要把
   含真实密钥的 `.env` 提交到 git 仓库。

4. **Milvus 数据迁移**：如果你本地已有向量数据，需要单独迁移 Milvus 数据目录，
   或用 Milvus 的备份/恢复工具（`bulkinsert`/`backup`）。

5. **MinIO 初始化**：首次启动后需登录 MinIO 控制台（`:9001`）手动创建
   `knowledge-base` 桶，或用 mc 客户端创建。

---

## 九、常见问题排查

| 现象 | 排查 |
|------|------|
| 容器起不来 | `docker compose logs <服务名>` 看报错 |
| 查询报 Milvus 连接失败 | `docker compose ps` 确认 milvus 状态 healthy |
| 上传报 MinIO 错误 | 确认已建 `knowledge-base` 桶 |
| SSE 流式没数据 | 确认前端请求的是 443 入口，且 nginx `proxy_buffering off` |
| 向量维度不匹配 | Milvus 集合 schema 需与 BGE-M3 输出维度一致 |
