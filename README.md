# Kiree Companion

**English** · [简体中文](README.zh-CN.md)

**Unofficial project.** Kiree Companion is independently developed and is neither affiliated with nor endorsed by Kiree. The [MIT License](LICENSE) covers this repository’s code and documentation.

[Release notes](CHANGELOG.md) · [Security and privacy](SECURITY.md) · [Contributing](CONTRIBUTING.md)

Kiree Companion is a per-user helper for Windows. It keeps Kiree in the notification area, configures DNS over HTTPS (DoH) for Smart China, and reconnects the tunnel after repeated network failures. It updates the user profile and leaves Kiree’s installation files intact.

For a walkthrough of network interfaces, proxies, and TUN routing rules, read the [networking guide](docs/networking.md).

## Install and connect

The reference configuration is **Kiree 1.1.5+47 with Smart China**. Use Windows 10 22H2 or Windows 11 x64 and a full 64-bit Python installation (3.9 or later, preferably 3.12) with `pythonw.exe`. Setup uses the Windows .NET Framework compiler and Python’s standard library.

1. Install the official Kiree client, sign in, select **Smart China**, and connect once to generate the profile.
2. Disconnect and exit Kiree. Close any older Kiree launcher and turn off competing TUN clients.
3. Download the repository under **Code → Download ZIP** and extract the entire archive. Run **install.cmd**.
4. Open **Kiree Companion** from Start and connect in Kiree. The first connection or a server change may trigger a brief reconnect.

If setup cannot find either program, run this command from the repository root with your own paths.

```powershell
.\install.cmd -KireePath "D:\Apps\Kiree\kiree.exe" -Python "D:\Python\python.exe"
```

Setup copies the helper to `%LOCALAPPDATA%\KireeCompanion` and creates a Start menu shortcut. You can move the repository afterward. Setup adds no service or startup task.

## Use the tray

| Action | Result |
|---|---|
| Click **×** | Hide the window and keep Kiree running. Alt+F4 retains its usual behavior. |
| Click the tray icon or reopen the shortcut | Restore the window. |
| Disable the tray helper from its menu | Stop intercepting clicks. The Python watcher continues until Kiree exits. |
| Exit Kiree from the tray menu | Request a disconnect, wait for the tunnel process to exit, then terminate the client. |

The helper places a nearly transparent control over the close button. Disable it if a client update moves the button.

The shortcut and the optional `Kiree-Direct.cmd --hidden` launcher clear `HTTP_PROXY`, `HTTPS_PROXY`, and `ALL_PROXY` for the processes they start and set local bypasses in `NO_PROXY`. Existing apps, Windows proxy settings, and Clash settings stay unchanged.

## How Smart China handles traffic

| Component | Behavior |
|---|---|
| DNS | Tencent DoH (`1.12.12.12`) uses the direct route. Cloudflare (`1.1.1.1`) and Google (`8.8.8.8`) use the proxy. The domestic resolver may receive queries for overseas domains. |
| Routing | On a recognized stock TUN profile, `routeOnly=false` lets Xray use a detected hostname as the destination. `IPOnDemand` resolves it for IP rules. Rule order stays intact. A fresh lookup can select a different CDN address. |
| Server selection | For matching multi-server pools, `leastPing` replaces `random` for new connections. Xray checks servers in parallel against Google over HTTPS and waits 20 seconds after each round. Single-server and unrecognized custom policies keep their selection settings. |
| No healthy server | `block-out` stops proxy traffic until a server passes the check. This can happen at startup or if the probe site itself is unreachable. |

The watcher checks for profile changes and asks Kiree’s local agent to reload settings when needed. Reload attempts are at least a minute apart and can interrupt traffic. After a Kiree upgrade, verify the active settings below.

## When the tunnel reconnects

The watcher starts checking about 15 seconds after a session loads. Every 20 seconds, Windows `curl.exe` probes Google, Cloudflare, ChatGPT’s public `robots.txt`, YouTube, and `get-ace.vercel.app` in parallel over IPv4. Each request bypasses environment proxies and has a six-second timeout.

- **One site fails.** The watcher schedules three early retries. After three consecutive network failures, it can temporarily select another node for that site alone; an unsuccessful probe reverts the selection. Once the site recovers, it returns to automatic selection after about two minutes. Any HTTPS response, including 403, resets that site’s failure count.
- **The outage persists.** A reconnect requires at least two sites to each have four consecutive network failures at the same time. Reconnects are at least five minutes apart, with at most three attempts in a rolling 30-minute window. Two consecutive healthy rounds clear the outage budget.
- **You disconnect manually.** The watcher checks the client, configuration, and session before acting and skips recovery when the tunnel is disconnected.
- **You disconnect manually.** The watcher checks the client and session before acting and skips recovery when the tunnel is already disconnected.

## Verify and troubleshoot

With Kiree connected, run these commands in PowerShell. Expect three HTTPS resolver URLs. On a managed Smart China profile, look for `False` and `IPOnDemand`. A managed multi-server pool also shows `leastPing`.

```powershell
$cfg = Get-Content "$env:APPDATA\com.fyrolabs\kiree\xray\config.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$cfg.dns.servers | ForEach-Object { if ($_ -is [string]) { $_ } else { $_.address } }
($cfg.inbounds | Where-Object tag -eq 'tun-in').sniffing.routeOnly
$cfg.routing.domainStrategy
$cfg.routing.balancers.strategy.type
$cfg.observatory
Get-Content "$env:LOCALAPPDATA\KireeCompanion\DoH.log" -Tail 10
```

| Log entry | What to check |
|---|---|
| `ValueError` | Check the selected mode, custom DNS settings, and profile compatibility. |
| `curl6`, `curl28`, `curl60` | Check name resolution, request timeout, or certificate validation, respectively. |
| `retry`, `threshold` | The watcher is retrying or has reached the failure threshold. |
| `cooldown`, `budget` | The log shows how long the watcher must wait before another attempt. |

Probe timings are cumulative milliseconds from request start. During failures, the watcher can compare a domestic site, an IP-only request, and an independent DoH result. A different IP alone does not establish DNS interference. The watcher retains one rotated log.

Run **test.cmd** for offline tests. For a live, read-only check, open WeChat and join a Feishu meeting, then run `python tests/app_routes.py` from the repository root. See [how to interpret the results](docs/networking.md#check-the-path). This check cannot trigger a reconnect.

**Keep diagnostics private.** The full profile can contain credentials. Logs can reveal remote addresses. The route check hides IPs, ports, process IDs, and RTC times by default. Use `--verbose` only for local diagnosis.

## Update or remove

- **Update** — Disconnect, exit Kiree and the helper, extract the new release, and run **install.cmd** again.
- **Remove** — Keep Python installed, disconnect, exit Kiree, and run **uninstall.cmd**. Setup restores managed settings that still match the expected layout and removes the helper and shortcut. It may stop if the profile has changed. Launch the official client to regenerate its runtime configuration.

## Source files

- [KireeTray.cs](src/KireeTray.cs) handles the tray, window restoration, and shutdown.
- [Kiree-Direct.cmd](src/Kiree-Direct.cmd) provides the command-line launcher.
- [kiree_doh.py](src/kiree_doh.py) manages profile updates, checks, and recovery.
- [setup.ps1](setup.ps1) builds, installs, tests, and removes the helper.

The repository excludes Kiree, account credentials, subscriptions, server lists, and prebuilt binaries.
