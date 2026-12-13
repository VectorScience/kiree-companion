# Kiree Companion

给 Windows 版 Kiree 增加代理环境隔离、关闭到托盘和按规则分流的加密 DNS。独立运行，不修改 Kiree 安装文件。适配基线为 Kiree 1.1.5+47 的 Smart China 配置。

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
- **DNS**　仅替换 provider_config.json 中 networkConfig.serviceData.dns.servers 的三个地址。腾讯 1.12.12.12 走原直连规则，Cloudflare 1.1.1.1 和 Google 8.8.8.8 走原代理规则，均使用 HTTPS /dns-query。保留国内 IP 校验和分流顺序。原有策略可能先向国内上游查询海外域名。此功能不保证所有应用都通过 Kiree 解析，也不排除节点本身失效。
- **重连**　Python 监听本用户的配置文件，随 Kiree 退出。运行配置被覆盖时通过 Kiree 本机 agent 重新加载，可能短暂断网，尝试间隔至少一分钟。仅处理已识别的 DNS 地址和路由标签。客户端升级后若格式或接口变化，请先验证。没有添加系统服务或开机任务。

## 检查和卸载

双击 test.cmd 运行离线测试。以下 PowerShell 命令只显示运行配置中的 DNS 地址和助手日志。

    $cfg = Get-Content "$env:APPDATA\com.fyrolabs\kiree\xray\config.json" -Raw | ConvertFrom-Json
    $cfg.dns.servers | ForEach-Object { if ($_ -is [string]) { $_ } else { $_.address } }
    Get-Content "$env:LOCALAPPDATA\KireeCompanion\DoH.log" -Tail 10

三个地址应以 https:// 开头。若看到 ValueError，检查是否使用了其他模式或自定义 DNS。请勿分享整个配置文件。

断开并退出 Kiree，双击 **uninstall.cmd**。仅对本助手接管且仍匹配的配置还原三个原始地址，移除助手快捷方式与安装文件。下一次从官方入口连接时会重新生成运行配置。若配置结构已经变化，卸载可能停止以保护自定义设置。卸载前请保留 Python。

## 源码

- src/KireeTray.cs　托盘、单实例、窗口恢复与断开保护
- src/Kiree-Direct.cmd　命令行启动入口
- src/kiree_doh.py　DNS 地址替换、原子写入、重连校验和失败恢复
- setup.ps1　安装、编译、测试和卸载

仓库不含 Kiree 客户端、订阅、账户凭据、节点数据或预编译二进制文件。
