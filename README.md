# Kiree Companion

给 Windows 版 Kiree 增加代理环境隔离、关闭到托盘、按规则分流的加密 DNS 和连接恢复。独立运行，不修改 Kiree 安装文件。适配基线为 Kiree 1.1.5+47 的 Smart China 配置。

想了解网络原理、代理和 TUN 规则，请看[这个文档](docs/networking.md)。

## 换电脑安装

1. 在 Windows 10 22H2 或 Windows 11 x64 安装官方 Kiree，登录并选择 Smart China，连接一次生成配置，随后断开并彻底退出。退出其他版本的托盘助手。
2. 安装完整版 Python 3.9 以上（推荐 3.12，包含 pythonw.exe 和 py 启动器）。使用 Windows 自带 .NET Framework 4.x 编译器，无需 Visual Studio、pip 依赖或管理员权限。
3. 登录 GitHub，点击 **Code → Download ZIP** 并完整解压。双击 **install.cmd**。
4. 在开始菜单搜索 **Kiree Companion**，从这里启动，再在 Kiree 中点击连接。保留官方快捷方式供排查。首次加载或切换节点时，助手可能自动重连一次。

如果安装位置特殊，可在仓库目录运行

    .\install.cmd -KireePath "D:\Apps\Kiree\kiree.exe" -Python "D:\Python\python.exe"

安装目标为当前用户的 %LOCALAPPDATA%\KireeCompanion。安装后可以移动仓库目录。升级时退出客户端、解压新版并重新安装。不要同时运行旧版 KireeLauncher 和本助手。

## 用法与边界

- **启动**　开始菜单直接调用本机编译的 KireeTray.exe，避免控制台闪烁。安装目录的 Kiree-Direct.cmd 提供等效命令行入口，可传 --hidden。只在启动进程树中清除 HTTP_PROXY、HTTPS_PROXY、ALL_PROXY，设置本机 NO_PROXY。不会改变已启动的客户端、系统代理、Clash 或其他程序。使用前自行关闭冲突的 TUN。
- **托盘**　助手在原生标题栏关闭按钮上方放置近透明的小窗口。鼠标点击 × 隐藏，单击托盘图标或再次启动恢复。Alt+F4 不受拦截。右键可单独停用托盘助手（DNS 维护仍随 Kiree 运行），或选择退出 Kiree。后者先请求断开，确认隧道进程已退出后强制结束客户端。若窗口布局变化，请停用助手。
- **DNS**　替换 provider_config.json 中 networkConfig.serviceData.dns.servers 的三个地址。腾讯 1.12.12.12 走原直连规则，Cloudflare 1.1.1.1 和 Google 8.8.8.8 走原代理规则，均使用 HTTPS /dns-query。保留国内 IP 校验和分流顺序。原有策略可能先向国内上游查询海外域名。此功能不保证所有应用都通过 Kiree 解析，也不排除节点本身失效。
- **规则分流**　对匹配原始配置的 Smart China TUN 同时设置 routeOnly=false 和 IPOnDemand。Xray 可使用嗅探到的 HTTP 或 TLS 域名纠正错误目标地址，并在匹配国内和私有 IP 规则前解析域名。原有规则和顺序不变。未识别域名的连接仍依赖原始 IP，域名重新解析可能改变 CDN 地址。自定义 domainStrategy 保持原样。
- **重连**　Python 监听本用户的配置文件，随 Kiree 退出。运行配置被覆盖时通过 Kiree 本机 agent 重新加载，可能短暂断网，尝试间隔至少一分钟。仅处理已识别的 DNS 地址和路由标签。客户端升级后若格式或接口变化，请先验证。没有添加系统服务或开机任务。

## 节点选择与故障恢复

- **节点探测**　仅匹配原版多节点 random 配置。Xray 使用原有 Google HTTPS 探测地址并行检查节点，一轮全部完成后等待 20 秒。单节点及不匹配的自定义策略保持原样。
- **隔离与恢复**　leastPing 只从已探测在线的候选里选延迟最低者。失效节点下轮恢复即可重新参与，不删除订阅，不固定城市。新策略只影响新连接。启动时尚未测通或全员离线时，代理流量暂时被 block-out 拦下，避免退回失效的首节点或直连。探测站点若被全面屏蔽，可能误判所有节点。
- **隧道检查**　连接稳定约 15 秒后，每 20 秒用 Windows curl.exe 同时检查 Google、Cloudflare、ChatGPT 的公开 robots.txt 和 YouTube，每项限时 6 秒。请求走系统 IPv4 路由，不使用环境代理。各站收到 HTTPS 响应（包括 403）就视为该站网络可达，单站无法播放不会触发整条隧道重启。
- **自动重连**　每站独立计数。任一站首次网络失败后，提前复测 3 次，同一站连续 4 次失败才重连。收到 HTTP 响应清零该站计数，其他站点成功不影响它。重连前复查客户端、配置和服务状态。持续故障时重连至少间隔 5 分钟，滚动 30 分钟最多 3 次。连续两轮四站全通后清空该次故障配额，下一次独立故障仍与上次重连至少间隔 60 秒。日志记录 retry、cooldown、budget 或 threshold 和限流剩余秒数。手动断开或服务已退出时不会主动拨号。单站长时间故障也可能打断其他正常连接。配置刷新引起的重载与故障重连分开限频。
- **日志**　DoH.log 逐轮记录固定探测站点的状态码、DNS/TCP/TLS/完成的累计毫秒数及目标 IP。curl6 表示解析失败，curl28 表示超时，curl60 表示证书校验失败。异常时并行检测国内站点、免解析 IP 和 Cloudflare DoH 返回的地址（保留原域名及证书校验），并按节点序号记录连接数，仅用于诊断。IP 不同也可能来自 CDN 调度，连接数不能证明某次请求走了哪个节点。保留一份轮转日志，不要分享客户端配置。

查看策略可运行以下命令。

    $cfg = Get-Content "$env:APPDATA\com.fyrolabs\kiree\xray\config.json" -Raw | ConvertFrom-Json
    $cfg.routing.balancers | ConvertTo-Json -Depth 4
    $cfg.observatory

## 检查和卸载

双击 test.cmd 运行离线测试。以下 PowerShell 命令只显示运行配置中的 DNS 地址和助手日志。

    $cfg = Get-Content "$env:APPDATA\com.fyrolabs\kiree\xray\config.json" -Raw | ConvertFrom-Json
    $cfg.dns.servers | ForEach-Object { if ($_ -is [string]) { $_ } else { $_.address } }
    Get-Content "$env:LOCALAPPDATA\KireeCompanion\DoH.log" -Tail 10

三个地址应以 https:// 开头。若看到 ValueError，检查是否使用了其他模式或自定义 DNS。请勿分享整个配置文件。

断开并退出 Kiree，双击 **uninstall.cmd**。仅对本助手接管且仍匹配的部分还原三个原始地址、原有节点策略及嗅探和解析设置，移除助手快捷方式与安装文件。下一次从官方入口连接时会重新生成运行配置。若配置结构已经变化，卸载可能停止以保护自定义设置。卸载前请保留 Python。

## 源码

- src/KireeTray.cs　托盘、单实例、窗口恢复与断开保护
- src/Kiree-Direct.cmd　命令行启动入口
- src/kiree_doh.py　DNS 地址替换、原子写入、重连校验和失败恢复
- setup.ps1　安装、编译、测试和卸载

仓库不含 Kiree 客户端、订阅、账户凭据、节点数据或预编译二进制文件。

## 微信与飞书会议分流实测

打开微信、飞书并加入会议后，在仓库根目录执行 `python tests/app_routes.py`。只读检查已建立的 IPv4 TCP 连接，使用本机 Kiree GeoIP 库判断目标地址。输出包含远端 IP，请勿公开分享。此检查独立于断网重连探测。

- physical 表示物理网卡源地址。TUN/direct-match 表示 Xray 同时有到相同 IP 和端口的物理网卡连接，无法唯一关联每条会话。
- unconfirmed 表示出口未确认，域名重新解析可能改变目标地址。CN 仅代表地址分类。
- 单列 video_conference_sdk 和加载 VolcEngineRTC.dll 的飞书进程，显示其 IPv4 UDP 本地绑定。绑定网卡不能证明实际发送路径。未采到连接不算通过。此检查不能确认共享进程的具体业务或 UDP 音视频流。
