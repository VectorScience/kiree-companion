# Changelog

**English** · [简体中文](CHANGELOG.zh-CN.md)

## v1.0.0

First public release for Windows. The reference client is Kiree 1.1.5+47 in Smart China mode.

- Launch with isolated proxy variables and keep Kiree in the tray. The tray uses Chinese on Chinese Windows installations and English elsewhere.
- Apply split DNS over HTTPS, hostname correction, latency-based server selection, and bounded recovery.
- Verify rollback after a failed reload and charge recovery attempts only when disconnection starts.
- Restore installer-managed files after a failed installation or upgrade. Hide sensitive route diagnostics by default.
- Include bilingual guides, Windows tests, and an optional WeChat and Feishu route check.

Known limitations include dependency on Kiree’s profile format and window layout. A failing probe site can interrupt otherwise healthy connections.
