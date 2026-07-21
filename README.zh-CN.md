# Market Pilot

Market Pilot 是一个强调证据基础的市场研究原型，用于把公开市场信号转化为可追溯的研究流程。

[在线产品](https://marketpilot.worldon.ai/) · [English](README.md)

## 为什么开发它

AI 可以快速总结大量市场讨论，但表述流畅的总结不等于可核查的证据。Market Pilot 探索一种更严格的工作流：保留有来源依据的信号，区分直接证据与推断，隐藏个人标识，并在最终报告中清楚呈现不确定性。

## 当前能力

- 基于已采集的公开信号构建研究样本组。
- 生成去标识化的用户画像卡片，供分析使用。
- 通过关注证据边界的提示词对研究问题进行路由与回答。
- 总结共识、分歧、局限和支持性信号。
- 在英文和简体中文之间切换完整的公开页面与登录后体验。
- 读取已缓存的报告本地化版本，不重新采集数据或运行研究。
- 提供由 FastAPI 服务支持的 React 产品界面。

本仓库是产品原型。演示数据必须标注为已脱敏；数据连接器或由模型驱动的运行需要使用你自己获得授权的服务商凭据。

## 架构

- 前端：React 18、Vite 6、Tailwind CSS 4
- 后端：FastAPI
- 本地路由：前端调用 `/api`；Vite 将请求代理到 `http://localhost:8001`
- 研究流程：采集、脱敏、样本组构建、证据感知回答、聚合和报告呈现
- 本地化：英文公开 URL 无前缀，中文公开 URL 使用 `/zh`，并提供账户语言解析与经过校验的报告本地化缓存

组件关系见 [docs/architecture.md](docs/architecture.md)。

## 本地运行

环境要求：Node.js 24+、npm 11+、Python 3.13+ 和 Git。

```powershell
git clone https://github.com/Dgeloe4-yb/market-pilot.git
Set-Location market-pilot
npm.cmd ci
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r collector\requirements.txt
```

查看 `.env.example`，然后只把需要的变量导出到进程环境中。应用不会自动加载 `.env` 文件。

启动 API：

```powershell
Set-Location collector
..\.venv\Scripts\python.exe -m uvicorn api.app:app --port 8001
```

在另一个终端中回到仓库根目录并启动前端：

```powershell
npm.cmd run dev
```

前端运行于 `http://localhost:5173`。在通过进程环境提供你自己获得授权的 API 凭据前，部分研究工作流不可用。

## 测试

```powershell
npm.cmd run build
Get-ChildItem collector\test_*.py | ForEach-Object {
  Push-Location collector
  try { ..\.venv\Scripts\python.exe $_.Name } finally { Pop-Location }
  if ($LASTEXITCODE -ne 0) { throw "Failed: $($_.Name)" }
}
```

## 数据与隐私

不要提交凭据、原始抓取数据、用户图片、本地数据库或生产运行输出。只能采集和处理你有权使用的数据。公开示例必须为合成数据，或明确标注为已脱敏数据。

## 参与贡献

参见 [CONTRIBUTING.md](CONTRIBUTING.md)。安全问题请按 [SECURITY.md](SECURITY.md) 提交。

## 许可证

Apache-2.0。详见 [LICENSE](LICENSE)。
