# Kiree Companion

[English](README.md) · **简体中文**

**非官方项目。** Kiree Companion 独立开发，与 Kiree 没有关联，也未获其背书。[MIT 许可证](LICENSE)仅适用于本仓库的代码与文档。

[更新记录](CHANGELOG.zh-CN.md) · [安全与隐私](SECURITY.zh-CN.md) · [参与贡献](CONTRIBUTING.zh-CN.md)

Kiree Companion 是 Windows 版 Kiree 的辅助工具，按用户安装。它让 Kiree 在关闭窗口后留在托盘，为 Smart China 配置加密 DNS（DoH），并在网络连续失败时重连。它更新用户配置，保留 Kiree 安装文件。

想了解网络原理、代理和 TUN 规则，请看[这个文档](docs/networking.zh-CN.md)。

## 安装与连接

本项目以 **Kiree 1.1.5+47 的 Smart China 模式**为适配基准。请使用 Windows 10 22H2 或 Windows 11 x64，并安装包含 `pythonw.exe` 的 64 位完整版 Python 3.9 或更高版本，推荐 3.12。安装程序使用 Windows 自带的 .NET Framework 编译器和 Python 标准库。

1. 安装并登录官方 Kiree 客户端。选择 **Smart China**，连接一次以生成配置。
2. 断开连接并退出 Kiree。关闭旧版启动器，停用其他可能冲突的 TUN 客户端。
3. 在 GitHub 选择 **Code → Download ZIP**，完整解压后运行 **install.cmd**。
4. 从开始菜单打开 **Kiree Companion**，在 Kiree 中连接。首次连接或切换节点时，助手可能短暂重连一次。

如果安装程序找不到 Kiree 或 Python，请在仓库根目录运行以下命令，并替换为实际路径。

```powershell
.\install.cmd -KireePath "D:\Apps\Kiree\kiree.exe" -Python "D:\Python\python.exe"
```

安装程序将助手复制到 `%LOCALAPPDATA%\KireeCompanion`，并创建开始菜单快捷方式。安装后可以移动仓库。助手不会添加系统服务或开机任务。

## 使用托盘

| 操作 | 结果 |
|---|---|
| 单击 **×** | 隐藏窗口，Kiree 继续运行。Alt+F4 保持原有行为。 |
| 单击托盘图标或再次打开快捷方式 | 恢复窗口。 |
| 在托盘菜单中停用托盘助手 | 停止拦截关闭按钮。Python 监控程序继续运行，直到 Kiree 退出。 |
| 在托盘菜单中退出 Kiree | 请求断开连接，等待隧道进程退出，再强制结束客户端。 |

托盘助手在关闭按钮上方放置一个近乎透明的控件。如果客户端更新后按钮移位，请停用托盘助手。

开始菜单快捷方式和命令行入口 `Kiree-Direct.cmd --hidden` 会为其启动的进程清除 `HTTP_PROXY`、`HTTPS_PROXY` 和 `ALL_PROXY`，并在 `NO_PROXY` 中设置本机例外。已运行的应用、Windows 系统代理和 Clash 设置不受影响。

## Smart China 如何处理流量

| 组件 | 工作方式 |
|---|---|
| DNS | 腾讯 DoH（`1.12.12.12`）直连，Cloudflare（`1.1.1.1`）和 Google（`8.8.8.8`）走代理。国内解析服务可能收到海外域名的查询。 |
| 分流 | 在匹配的原版 TUN 配置中，`routeOnly=false` 允许 Xray 使用识别出的域名作为目标。`IPOnDemand` 在匹配 IP 规则时解析域名。规则顺序保持不变，重新解析可能选中不同的 CDN 地址。 |
| 节点选择 | 对匹配的多节点配置，新连接由 `random` 改用 `leastPing`，优先选择在线且延迟最低的节点。Xray 通过 Google HTTPS 并行探测，每轮结束后等待 20 秒。单节点和不匹配的自定义策略保留原设置。 |
| 无可用节点 | `block-out` 暂停代理流量，直到有节点通过探测。启动阶段或探测站点不可达时都可能出现这种情况。 |

监控程序检测到配置变化后，会在需要时请求 Kiree 本机服务重新加载配置。重载尝试至少间隔一分钟，期间可能短暂断网。升级 Kiree 后，请按下文检查实际生效的设置。

## 何时自动重连

会话加载约 15 秒后，监控程序开始每 20 秒调用 Windows `curl.exe`，通过 IPv4 并行探测 Google、Cloudflare、ChatGPT 的公开 `robots.txt`、YouTube 和 `get-ace.vercel.app`。每个请求限时 6 秒，忽略环境变量指定的代理。

- **单站失败。** 提前复测 3 次。同一站连续 3 次网络失败后，可暂时为该站单独切换节点；探测不通会撤销切换。站点恢复后约两分钟回到自动选择。通过 HTTPS 收到任何 HTTP 响应，包括 403，都会清零该站计数。
- **故障持续。** 至少两个站点各自连续 4 次网络失败且仍同时失败，才会触发重连。重连至少间隔 5 分钟，滚动 30 分钟内最多尝试 3 次。连续两轮所有站点均可达会清空重连计数。
- **手动断开。** 监控程序在操作前检查客户端、配置和会话状态。隧道已断开时，跳过恢复操作。

## 验证与排查

连接 Kiree 后，在 PowerShell 中执行以下命令。正常情况下应看到三个 HTTPS 解析地址。助手接管的 Smart China 配置应显示 `False` 和 `IPOnDemand`，接管的多节点配置还应显示 `leastPing`。

```powershell
$cfg = Get-Content "$env:APPDATA\com.fyrolabs\kiree\xray\config.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$cfg.dns.servers | ForEach-Object { if ($_ -is [string]) { $_ } else { $_.address } }
($cfg.inbounds | Where-Object tag -eq 'tun-in').sniffing.routeOnly
$cfg.routing.domainStrategy
$cfg.routing.balancers.strategy.type
$cfg.observatory
Get-Content "$env:LOCALAPPDATA\KireeCompanion\DoH.log" -Tail 10
```

| 日志条目 | 含义与检查方法 |
|---|---|
| `ValueError` | 检查当前模式、自定义 DNS 和配置兼容性。 |
| `curl6`、`curl28`、`curl60` | 分别检查域名解析、请求超时和证书校验。 |
| `retry`、`threshold` | 正在复测，或已达到重连阈值。 |
| `cooldown`、`budget` | 日志会显示距离下次允许重连还需等待多久。 |

探测耗时以毫秒计，从请求开始累计。发生故障时，监控程序还会对比国内站点、直接访问 IP 和独立 DoH 查询的结果。仅凭 IP 不同无法判定 DNS 受到干扰。日志轮转时保留上一份记录。

运行 **test.cmd** 执行离线测试。要只读检查实际连接，请打开微信并加入飞书会议，在仓库根目录运行 `python tests/app_routes.py`。详见[如何解读结果](docs/networking.zh-CN.md#验证连接路径)。这项检查不会触发重连。

**请保护诊断数据。** 完整配置可能包含凭据，日志可能暴露远端地址。分流检查默认隐藏 IP、端口、进程 ID 和 RTC 时间。仅在本机排查时使用 `--verbose`。

## 更新与卸载

- **更新**　断开连接，退出 Kiree 和助手，解压新版并重新运行 **install.cmd**。
- **卸载**　保留 Python，断开连接并退出 Kiree，运行 **uninstall.cmd**。安装程序会还原仍符合预期结构的受管设置，并移除助手和快捷方式。若配置结构已变化，卸载可能中止。随后从官方入口启动 Kiree，重新生成运行配置。

## 源码

- [KireeTray.cs](src/KireeTray.cs) 管理托盘、窗口恢复和退出流程。
- [Kiree-Direct.cmd](src/Kiree-Direct.cmd) 提供命令行入口。
- [kiree_doh.py](src/kiree_doh.py) 更新配置、检查连接并处理故障恢复。
- [setup.ps1](setup.ps1) 负责编译、安装、测试和卸载。

仓库不包含 Kiree 客户端、账户凭据、订阅、节点列表或预编译程序。
