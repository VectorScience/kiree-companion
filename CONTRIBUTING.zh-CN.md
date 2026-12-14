# 参与贡献

[English](CONTRIBUTING.md) · **简体中文**

在 Windows x64 上准备完整版 Python 和 .NET Framework 编译器。在仓库根目录运行 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1 -Action test`。离线套件不依赖 Kiree，使用临时目录隔离配置写入。

每项修复都应配套回归测试。请使用模拟数据和本机服务替身，保留自定义分流规则，尊重手动断开操作，避免记录凭据。仅在自己的测试设备上检查实时连接。请勿附上原始日志或配置。

同步更新中英文文档。提交合并请求时说明改动、测试结果和已知限制。请使用 GitHub 匿名邮箱提交。贡献按 [MIT 许可证](LICENSE)分发。
