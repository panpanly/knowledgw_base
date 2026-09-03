# 证书目录说明
# ============================================================
# 将你的 HTTPS 证书放入本目录，并命名为：
#   - fullchain.pem   （完整证书链）
#   - privkey.pem     （私钥）
#
# 推荐使用 Let's Encrypt 免费证书 + certbot 自动签发/续期。
# 在服务器上执行（示例，替换你的域名）：
#
#   docker run --rm -p 80:80 -v "$(pwd)/certbot/www:/var/www/certbot" \
#     -v "$(pwd)/certbot/conf:/etc/letsencrypt" \
#     certbot/certbot certonly --webroot -w /var/www/certbot \
#     -d api.你的域名.com
#
# 签发成功后，把证书软链/复制到这里：
#   cp certbot/conf/live/api.你的域名.com/fullchain.pem ./fullchain.pem
#   cp certbot/conf/live/api.你的域名.com/privkey.pem   ./privkey.pem
#
# 也可以用阿里云/腾讯云提供的免费 DV 证书，直接下载后放入本目录。
