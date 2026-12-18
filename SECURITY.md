# Security and privacy

**English** · [简体中文](SECURITY.zh-CN.md)

Security fixes target the latest stable release. [Report a vulnerability privately](https://github.com/VectorScience/kiree-companion/security/advisories/new). If the form is unavailable, open an issue requesting a private contact method without including any details of the vulnerability.

Include affected versions, impact, and minimal steps using synthetic data. Never submit credentials, subscription URLs, raw profiles, logs, or screenshots. Revoke any exposed credentials immediately.

## Data handled locally

- Companion reads and replaces the per-user Kiree profile. It contacts Kiree’s local agent to control the tunnel. The installer builds the tray from source. Run it as a regular user from a trusted checkout.
- The watcher keeps a current and a rotated log under `%LOCALAPPDATA%\KireeCompanion`. They may include times, probe IPs, and network timings. Do not publish them.
- The optional route check reads process and connection metadata and recent Feishu RTC statistics. Default output omits IPs, ports, process IDs, and RTC times. Keep `--verbose` output private.

## Network activity

The DNS resolvers and probe sites described in the [README](README.md) can see requests and their source IPs. Outage diagnostics may also contact QQ and Cloudflare. A probe can trigger a reconnect and interrupt active work. Disconnect Kiree and exit the helper before changing profiles manually.
