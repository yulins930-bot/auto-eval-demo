# Railway 上线与对内访问（最快路径）

目标：网站部署到公网，但只允许内部人员访问（不走内网/VPN）。

## 你现在已有的部署文件

- `demo/requirements-demo.txt`：已包含 `gunicorn`
- `Procfile`：平台默认 web 启动命令
- `railway.json`：Railway 启动命令与健康检查

## 第 1 步：推送代码到 GitHub 私有仓库

1. 新建一个 GitHub 私有仓库。
2. 把当前项目推上去。
3. 确认以下文件已经在仓库里：
   - `demo/app.py`
   - `prototype/index.html`
   - `demo/requirements-demo.txt`
   - `Procfile`
   - `railway.json`

## 第 2 步：Railway 一键部署

1. 打开 [Railway](https://railway.app/)，`New Project` -> `Deploy from GitHub repo`。
2. 选择你的仓库并部署。
3. 在服务里确认：
   - 启动命令会使用 `railway.json` 的 `startCommand`
   - Health Check Path 为 `/api/health`
4. 部署成功后，点击 `Generate Domain`，会得到 `*.up.railway.app` 域名。

## 第 3 步：绑定自定义域名（建议）

1. 在 Railway 服务中添加自定义域名（例如 `ai-eval.yourdomain.com`）。
2. 按 Railway 指示在 DNS 添加 CNAME 记录。

## 第 4 步：Cloudflare Access 做“仅内部可访问”

1. 域名放在 Cloudflare（DNS 托管即可）。
2. 进入 Cloudflare Zero Trust：
   - `Access` -> `Applications` -> `Add application`
   - 类型选 `Self-hosted`
   - Domain 填你的站点域名（如 `ai-eval.yourdomain.com`）
3. 配置访问策略（Policy）：
   - `Allow` -> `Emails ending in` -> `@你的公司域名.com`
   - 或者只填指定邮箱白名单
4. 保存后生效。未授权用户访问会先被拦截到登录页。

## 第 5 步：上线后立即验证

1. 用公司邮箱访问：应可登录并进入系统。
2. 用非白名单邮箱访问：应被拒绝。
3. 跑一遍全链路：
   - 上传数据
   - 第 1 步上传/删除/替换规则文档
   - 澄清、准备、run sample、导出

## 注意事项（当前版本）

- 运行数据写在本地目录（`demo/uploads` / `backups` / `prepared` / `snapshots`）。
- Railway 容器重建后这些目录可能丢失；当前适合“内测/演示”。
- 若要长期保存，请下一步接对象存储（OSS/S3）或挂持久卷。
