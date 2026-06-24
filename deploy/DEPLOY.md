# Market Pilot 上线部署清单（runbook）

> 目标：把产品部署到 `marketpilot.worldon.ai`（服务器 `47.251.243.127`，账号 `intern`）。
> 架构：**nginx**（门口分流）→ 静态前端 + `/api` 反代到 **后端 serve.py**（只听 127.0.0.1:8000，公开模式）。

---

## 0. 角色分工（先看这个）

| 步骤 | 谁做 | 需要 sudo? |
|---|---|---|
| 构建前端、传文件、设 key、起后端测试 | **你（intern）** | 否 |
| 放 systemd 服务、配 nginx、reload、HTTPS 证书 | **需要 sudo** → 你有 sudo 就自己来，没有就交 **田/倦鸟** | 是 |

> 先确认一句：`sudo -v` 能过就说明你有 sudo；提示无权限就把 §4、§5 交给田/倦鸟。

---

## 1. 本地（你的 Windows）：构建前端

```powershell
cd "D:\market pilot"
npm run build          # 产出 dist/（纯静态文件，和服务器架构无关）
```
构建完会有 `D:\market pilot\dist\`（里面有 index.html + assets/）。

---

## 2. 本地 → 服务器：传文件（PowerShell 里跑）

```powershell
# 先在服务器建好项目目录
ssh intern@47.251.243.127 "mkdir -p /home/intern/marketpilot"

# 传后端（整个 collector 文件夹）
scp -r "D:\market pilot\collector" intern@47.251.243.127:/home/intern/marketpilot/

# 传前端构建产物，落地成 web/（注意 web 目录别提前建，让 dist 直接改名成 web）
scp -r "D:\market pilot\dist" intern@47.251.243.127:/home/intern/marketpilot/web

# 传部署物料
scp -r "D:\market pilot\deploy" intern@47.251.243.127:/home/intern/marketpilot/
```

---

## 3. 服务器上：放 key、删明文 key 文件

登录服务器：`ssh intern@47.251.243.127`，然后：

```bash
# ① 用环境变量文件存 DeepSeek key（serve.py 会优先读环境变量）
echo 'DEEPSEEK_KEY=把你本地 deepseek_key.txt 里那串粘进来' > /home/intern/marketpilot/.env
chmod 600 /home/intern/marketpilot/.env          # 只有自己能读

# ② 删掉跟着 collector 一起传上来的明文 key 文件（避免明文留在服务器）
rm -f /home/intern/marketpilot/collector/deepseek_key.txt
```

> 后端运行时纯标准库，**不需要 pip install 任何东西**。

---

## 4. 起后端（systemd 常驻）　⚠️ 需要 sudo

```bash
sudo cp /home/intern/marketpilot/deploy/marketpilot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now marketpilot
sudo systemctl status marketpilot        # 看到 active (running) 就对了
```
自测后端通不通（在服务器本机上）：
```bash
curl "http://127.0.0.1:8000/api/run?q=%E4%BD%A0%E5%A5%BD"   # 应返回 {"kind":"chat",...}
curl -i "http://127.0.0.1:8000/gov_agents"                  # 应是 404（公开模式已挡掉看板）
```

---

## 5. 配 nginx　⚠️ 需要 sudo

```bash
sudo cp /home/intern/marketpilot/deploy/nginx-marketpilot.conf /etc/nginx/conf.d/marketpilot.conf
sudo nginx -t            # 语法检查，必须 OK
sudo systemctl reload nginx
```

> **可能的坑（RHEL/阿里云 Linux 常见）**：nginx 以 `nginx` 用户运行，读不了 `/home/intern` 下的文件，
> 表现为打开网站 403。两种解法（问田/倦鸟他们的惯例优先）：
> 1. 放行目录穿越：`sudo chmod o+x /home/intern /home/intern/marketpilot /home/intern/marketpilot/web`
> 2. 若开了 SELinux（`getenforce` 显示 Enforcing）：`sudo chcon -R -t httpd_sys_content_t /home/intern/marketpilot/web`
> 或者干脆把 `web/` 放到 nginx 默认能读的目录（如 `/usr/share/nginx/marketpilot`），并改 conf 里的 `root`。

---

## 6. HTTPS

已确认：本机 nginx 全是 http(:80)、无任何证书，TLS 由**上层统一处理**（与现有 collab 配置同款）。
所以 **本机不用配证书**——我们的 conf 只 `listen 80` 即可。
（验收时若 `https://marketpilot.worldon.ai` 打不开、但 `http://` 能开，去问田/倦鸟上层 TLS 是否已覆盖这个子域名。）

---

## 7. 验收（用浏览器）

- 打开 `https://marketpilot.worldon.ai/` → 看到首页。
- 问「小红书上特斯拉的真实反响」→ 能跑出报告（约 40s）。
- 试 `https://marketpilot.worldon.ai/gov_agents` → **应该是 404 / 回首页**（原始数据没泄漏）。
- 直接试 `http://47.251.243.127:8000/gov_agents` → **应连不上**（后端只绑回环）。

---

## 8. 日常运维速查

```bash
sudo systemctl restart marketpilot     # 重启后端（改了后端代码后）
sudo systemctl stop marketpilot        # 停
journalctl -u marketpilot -f           # 实时看后端日志 / 报错
sudo systemctl reload nginx            # 改了 nginx 配置后
```

**更新代码**：本地改完 → `npm run build` → scp 覆盖 `web/`（前端）或 `collector/`（后端）→
前端刷新即可；后端 `sudo systemctl restart marketpilot`。

---

## 附：限流参数（在 marketpilot.service 里改）

- `MP_RATE_MAX`（默认 5）= 每 IP 每窗口最多请求次数
- `MP_RATE_WIN`（默认 60）= 窗口秒数
改完 `sudo systemctl daemon-reload && sudo systemctl restart marketpilot` 生效。

---

## 邮箱登录 API（FastAPI, 8001）

新增的注册/登录/报告服务跑在 `127.0.0.1:8001`（uvicorn 起 `api.app:app`），由
`marketpilot-api.service` 常驻，nginx 的 `/api/` 反代到它（与 serve.py:8000 互不影响）。

1. 服务器装依赖：`pip install -r collector/requirements.txt`
2. 配 Resend：在服务器 `collector/resend_key.txt` 放 API Key（勿进 git）；或写进 service 的 `RESEND_API_KEY` / `.env`。
3. DNS：在 Spaceship 给 marketpilot.worldon.ai 配 Resend 提供的 SPF/DKIM/DMARC 记录。
4. 装服务：`cp deploy/marketpilot-api.service /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now marketpilot-api`
5. nginx：合入 `/api/` location（已指向 8001），`nginx -t && systemctl reload nginx`
6. 验证：`curl https://marketpilot.worldon.ai/api/health` → `{"ok":true}`

> 注：生产 `COOKIE_SECURE=1`，cookie 只在 HTTPS 下下发，确保经 nginx 443 回源访问。
