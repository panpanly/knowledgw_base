# 掌柜智库 RAG 系统 · 腾讯云部署手册

> 本手册是 `DEPLOY.md` 的腾讯云专项版，所有产品名、控制台路径、命令均对齐腾讯云。
> 目标：把 FastAPI 后端发布到公网，前端通过 `https://api.你的域名.com` 调用。

---

## 一、腾讯云产品清单

| 产品 | 用途 | 是否必需 |
|------|------|----------|
| **轻量应用服务器 / 云服务器 CVM** | 运行 Docker 容器 | 必需 |
| **DNSPod（域名解析）** | 解析域名到服务器 IP | 有域名则必需 |
| **SSL 证书**（免费 DV） | HTTPS 加密 | 建议 |
| **CDN（可选）** | 加速静态资源 | 可选 |

> 推荐用**轻量应用服务器**（Lighthouse），比 CVM 便宜、有固定公网 IP、控制台直观，
> 适合个人/小团队。选「Docker 基础镜像」或 Ubuntu 系统。

---

## 二、购买并初始化服务器

### 2.1 购买（轻量应用服务器）

1. 登录 [腾讯云控制台](https://console.cloud.tencent.com/) → 搜「轻量应用服务器」。
2. 点击「新建」，选配置：
   - **地域**：离你用户最近（国内用户选上海/广州）
   - **镜像**：选 **Ubuntu 22.04 LTS**（若下拉有「Docker 基础镜像」更好）
   - **套餐**：最低 **2核4G**，建议 **4核8G**（Milvus + MongoDB + 两个 API 同时跑）
   - **带宽**：5M 起步
3. 购买完成后，记录下**公网 IP**。

### 2.2 安全组 / 防火墙放行端口

轻量服务器用「防火墙」，CVM 用「安全组」，操作类似：

- 进入实例 → **防火墙**（或安全组）→ 添加规则：

| 端口 | 协议 | 说明 |
|------|------|------|
| 22   | TCP  | SSH 登录（必需） |
| 80   | TCP  | HTTP（HTTPS 跳转 + 证书校验用） |
| 443  | TCP  | HTTPS（对外主入口） |

> ⚠️ **不要放行** 19530（Milvus）、27017（MongoDB）、9000（MinIO）到公网！
> 这些只在内网容器间通信，暴露出去会被扫描攻击。如需调试，用 SSH 隧道。

### 2.3 登录服务器

```bash
# 本地终端（Windows 用 PowerShell / Git Bash）
ssh -i 你的密钥.pem ubuntu@你的公网IP
# 轻量服务器默认用户名可能是 ubuntu，CVM 可能是 root 或 ubuntu，以控制台为准
```

---

## 三、安装 Docker 环境

```bash
# 一键安装 Docker（含 docker compose 插件）
curl -fsSL https://get.docker.com | sh

# 把当前用户加入 docker 组，免 sudo
sudo usermod -aG docker $USER
newgrp docker

# 验证
docker --version
docker compose version
```

> 国内服务器拉镜像慢，建议配置镜像加速器（腾讯云内网镜像源）：
> ```bash
> sudo mkdir -p /etc/docker
> sudo tee /etc/docker/daemon.json <<'EOF'
> {
>   "registry-mirrors": ["https://mirror.ccs.tencentyun.com"]
> }
> EOF
> sudo systemctl daemon-reload && sudo systemctl restart docker
> ```

---

## 四、上传代码

**方式一：git 拉取（推荐）**
```bash
git clone <你的仓库地址> knowledge_base
cd knowledge_base
```

**方式二：本地打包上传（无 git 时）**

本地 Windows 执行：
```powershell
# 在 F:\workSpace\wh260316 目录下
tar --exclude='knowledge_base/.venv' --exclude='knowledge_base/.git' --exclude='knowledge_base/.idea' -czf kb.tar.gz knowledge_base
```
上传到服务器（本地执行）：
```bash
scp -i 你的密钥.pem kb.tar.gz ubuntu@你的公网IP:~/
```
服务器解压：
```bash
tar -xzf kb.tar.gz
```

---

## 五、配置环境变量

```bash
cd knowledge_base/deploy
cp .env.production .env
vim .env     # 填写真实值
```

必填项（从你本地 `.env` 复制真实值）：
| 变量 | 来源 |
|------|------|
| `OPENAI_API_KEY` | 阿里云 DashScope 密钥 |
| `BGE_M3_BASE_URL` | AutoDL BGE-M3 服务地址（含端口） |
| `MINERU_API_TOKEN` | MinerU 令牌 |
| `DASHSCOPE_API_KEY` | DashScope MCP 搜索密钥 |
| `MINIO_SECRET_KEY` | 改强密码 |
| `MONGO_ROOT_PASSWORD` | 改强密码 |

> 注意：`MILVUS_URL`、`MONGO_URL`、`MINIO_ENDPOINT` 已改为容器内服务名
> （`milvus`/`mongo`/`minio`），**不要**再填 `192.168.65.100` 这种本机 Docker Desktop 地址。

---

## 六、域名解析 + HTTPS 证书

### 6.1 添加解析记录

1. 若域名也在腾讯云（或已托管到 DNSPod），进入 **DNSPod 控制台** → 我的域名。
2. 找到你的域名 → 「解析」→ 添加记录：

| 主机记录 | 记录类型 | 记录值 |
|----------|----------|--------|
| `api`    | A        | 服务器公网 IP |

> 若域名在别的注册商，也可把 DNS 服务器改到 DNSPod 托管，或直接在原注册商处加 A 记录。

### 6.2 申请免费 SSL 证书（腾讯云）

1. 控制台搜「**SSL 证书**」→「申请免费证书」→ 选「免费版 DV 证书」。
2. 绑定域名 `api.你的域名.com`，用 **DNS 验证**（自动完成，最快）。
3. 申请通过后「下载」证书，选 **Nginx** 格式，会得到两个文件：
   - `你的域名_bundle.crt`（或 `fullchain.pem`）
   - `你的域名.key`（私钥）

4. 上传到服务器：
```bash
# 本地执行
scp 你的域名_bundle.crt ubuntu@IP:~/cert/
scp 你的域名.key       ubuntu@IP:~/cert/

# 服务器执行
cd knowledge_base/deploy/nginx/ssl
cp ~/cert/你的域名_bundle.crt ./fullchain.pem
cp ~/cert/你的域名.key        ./privkey.pem
```

> 腾讯云免费证书有效期 3 个月，到期需手动续期（控制台有提醒）。
> 想免维护也可用 certbot + Let's Encrypt 自动续期（见 `DEPLOY.md`）。

### 6.3 替换域名

把 `deploy/nginx/nginx.conf` 里两处 `api.你的域名.com` 替换成真实域名：
```bash
sed -i 's/api.你的域名.com/api.真实域名.com/g' nginx/nginx.conf
```

---

## 七、构建并启动

```bash
cd knowledge_base/deploy
docker compose up -d --build
```

首次构建拉基础镜像 + 装依赖，约 5~10 分钟（用国内源会快很多）。

```bash
docker compose ps                 # 看各容器状态，应全部 Up / healthy
docker compose logs -f query-api  # 查询服务日志
docker compose logs -f import-api # 导入服务日志
```

---

## 八、验证

```bash
# 健康检查
curl https://api.真实域名.com/health
# 期望 {"ok": true}

# 查询（非流式）
curl -X POST https://api.真实域名.com/query \
  -H "Content-Type: application/json" \
  -d '{"query":"你好","session_id":"test001","is_stream":false}'

# 上传（导入服务，走 /import 前缀）
curl -F "files=@test.pdf" https://api.真实域名.com/import/upload
```

前端调用地址：
- 查询：`https://api.真实域名.com/query`
- 流式 SSE：`https://api.真实域名.com/stream/{session_id}`
- 历史：`https://api.真实域名.com/history/{session_id}`
- 上传：`https://api.真实域名.com/import/upload`
- 进度：`https://api.真实域名.com/import/status/{task_id}`

---

## 九、重要注意事项 ⚠️

1. **单 worker**：任务状态和 SSE 队列在进程内存，已强制 `--workers 1`，别改多进程。
2. **别暴露中间件端口**：Milvus/Mongo/MinIO 不要放行公网，只走内网。
3. **密钥不入库**：`.env` 已排除在镜像外，别提交含真实密钥的 `.env` 到 git。
4. **数据迁移**：本地已有的 Milvus 向量、MinIO 文件需单独迁移，重跑不会自动带过去。
5. **MinIO 建桶**：首次启动后登录 MinIO 控制台（`http://IP:9001`，仅调试时临时放行）
   手动创建 `knowledge-base` 桶。

---

## 十、腾讯云专属排查

| 现象 | 排查 |
|------|------|
| 443 打不开 | 检查防火墙/安全组是否放行 443，nginx 容器是否 Up |
| 证书报错 | 确认 fullchain.pem 是「完整链」（含中间证书），腾讯云下载选 Nginx 格式 |
| 拉镜像超时 | 已配腾讯云镜像加速，仍慢可换 `https://docker.m.daocloud.io` |
| 80 端口证书校验失败 | 腾讯云证书用 DNS 验证，无需 80 端口；若用 certbot 才需 80 |
| 内存不足容器被杀 | 升配到 4G+，或给 Milvus/Mongo 加内存限制 |

---

## 十一、可选：接入 CDN 加速

前端静态资源（chat.html / import.html 等）可走腾讯云 CDN 加速，但 API 动态接口
**不要**走 CDN（会导致 SSE 流式被缓存/中断）。建议：
- API 域名直接指向源站（当前 Nginx 方案）
- 静态页面单独一个域名挂 CDN

---

## 十二、成本估算（参考）

| 项目 | 月成本 |
|------|--------|
| 轻量服务器 2核4G 5M | 约 ¥50~80 |
| 轻量服务器 4核8G 8M | 约 ¥100~150 |
| DNSPod 域名解析 | 免费（域名本身另算） |
| SSL 证书（DV） | 免费 |
| DashScope / AutoDL / MinerU API | 按量，取决于调用量 |
